import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from libs.loop_remote import create_app, database


class RemoteTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.credentials = self.root / "credentials.json"
        self.devices = {
            "watch": {"token": "w" * 32, "roles": ["sim-watch"]},
            "control": {"token": "c" * 32, "roles": ["sim-control"]},
            "importer": {"token": "b" * 32, "roles": ["import"]},
            "flush": {"token": "f" * 32, "roles": ["flush"]},
        }
        self.credentials.write_text(json.dumps(self.devices), encoding="utf-8")

    def headers(self, device):
        return {"Authorization": "Bearer " + self.devices[device]["token"]}

    def client(self, service="loop"):
        return TestClient(
            create_app(service, self.root / f"{service}.db", self.credentials),
            base_url="https://testserver",
        )

    def test_remote_monitoring_routes_removed(self):
        client = self.client()
        watch = self.headers("watch")
        self.assertEqual(client.get("/v1/status", headers=watch).status_code, 404)
        self.assertEqual(client.post("/v1/telemetry", headers=watch).status_code, 404)
        with database(self.root / "loop.db") as con:
            tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'")
            self.assertEqual({row["name"] for row in tables}, {"probes"})

    def test_probe_requires_https_and_valid_role(self):
        client = self.client()
        url = "/v1/sim/probes"
        watch = self.headers("watch")
        self.assertEqual(
            client.get("http://testserver" + url, headers=watch).status_code, 400
        )
        self.assertEqual(
            client.get(url, headers=self.headers("control")).status_code, 403
        )
        del self.devices["watch"]
        self.credentials.write_text(json.dumps(self.devices), encoding="utf-8")
        self.assertEqual(client.get(url, headers=watch).status_code, 401)

    def test_probe_receipts_and_expiry(self):
        client = self.client()
        control = self.headers("control")
        watch = self.headers("watch")
        url = "/v1/sim/probes"
        client.post(
            url, json={"probe_id": "first", "watch_id": "watch"}, headers=control
        )
        client.post(
            url, json={"probe_id": "other", "watch_id": "another"}, headers=control
        )
        self.assertEqual(client.get(url, headers=watch).json()[0]["probe_id"], "first")
        self.assertEqual(
            client.post(url + "/other/receipt", headers=watch).status_code, 404
        )
        receipt = client.post(url + "/first/receipt", headers=watch).json()
        self.assertEqual(
            receipt, client.post(url + "/first/receipt", headers=watch).json()
        )
        self.assertEqual(client.get(url, headers=watch).json(), [])
        client.post(
            url, json={"probe_id": "late", "watch_id": "watch"}, headers=control
        )
        with database(self.root / "loop.db") as con:
            con.execute("UPDATE probes SET expires=0 WHERE probe_id='late'")
        self.assertEqual(
            client.post(url + "/late/receipt", headers=watch).status_code, 410
        )

    def test_probe_status_distinguishes_delivery_from_receipt(self):
        client = self.client()
        url = "/v1/sim/probes"
        control = self.headers("control")
        watch = self.headers("watch")
        request = {"probe_id": "first", "watch_id": "watch"}
        first = client.post(url, json=request, headers=control).json()
        self.assertEqual(first["probe_id"], "first")
        self.assertEqual(first["expires"] - first["accepted"], 60)
        self.assertEqual(first["state"], "pending")
        self.assertIsNone(first["delivered"])
        self.assertIsNone(first["received"])
        self.assertEqual(client.post(url, json=request, headers=control).json(), first)
        status_url = url + "/first"
        self.assertEqual(client.get(status_url, headers=watch).status_code, 403)
        self.assertEqual(client.get(url + "/missing", headers=control).status_code, 404)
        self.assertEqual(client.get(status_url, headers=control).json(), first)

        self.assertEqual(
            client.post(status_url + "/delivery", headers=control).status_code, 403
        )
        delivery = client.post(status_url + "/delivery", headers=watch).json()
        self.assertTrue(delivery["first_delivery"])
        self.assertEqual(
            client.post(status_url + "/delivery", headers=watch).json(),
            {**delivery, "first_delivery": False},
        )
        self.assertEqual(client.get(url, headers=watch).json(), [])
        self.assertEqual(
            client.get(status_url, headers=control).json(),
            {**first, "state": "delivered", "delivered": delivery["delivered"]},
        )

        receipt = client.post(status_url + "/receipt", headers=watch).json()
        with database(self.root / "loop.db") as con:
            con.execute("UPDATE probes SET expires=0 WHERE probe_id='first'")
        self.assertEqual(
            client.post(status_url + "/receipt", headers=watch).json(), receipt
        )
        confirmed = client.get(status_url, headers=control).json()
        self.assertEqual(confirmed["state"], "confirmed")
        self.assertEqual(confirmed["received"], receipt["received"])

    def test_expiry_distinguishes_unknown_delivery(self):
        client = self.client()
        url = "/v1/sim/probes"
        control = self.headers("control")
        watch = self.headers("watch")
        for probe in ("delivered", "pending"):
            client.post(
                url, json={"probe_id": probe, "watch_id": "watch"}, headers=control
            )
        client.post(url + "/delivered/delivery", headers=watch)
        with database(self.root / "loop.db") as con:
            con.execute("UPDATE probes SET expires=0")
        self.assertEqual(
            client.get(url + "/delivered", headers=control).json()["state"], "unknown"
        )
        self.assertEqual(
            client.get(url + "/pending", headers=control).json()["state"], "expired"
        )
        self.assertEqual(
            client.post(url + "/pending/delivery", headers=watch).status_code, 410
        )
        self.assertEqual(
            client.post(url + "/delivered/receipt", headers=watch).status_code, 410
        )

    def test_migrates_legacy_simulator_database(self):
        with database(self.root / "loop.db") as con:
            con.execute(
                "CREATE TABLE probes (probe_id TEXT PRIMARY KEY, watch_id TEXT, "
                "expires REAL, received REAL)"
            )
            future = datetime.now(UTC).timestamp() + 60
            con.executemany(
                "INSERT INTO probes VALUES (?, 'watch', ?, ?)",
                [("confirmed", future, 123), ("pending", future, None)],
            )
        self.client()
        client = self.client()
        url = "/v1/sim/probes"
        control = self.headers("control")
        watch = self.headers("watch")
        confirmed = client.get(url + "/confirmed", headers=control).json()
        self.assertEqual(confirmed["received"], 123)
        self.assertEqual(confirmed["accepted"], 123)
        self.assertEqual(confirmed["state"], "confirmed")
        self.assertIsNone(confirmed["delivered"])
        self.assertEqual(
            client.post(url + "/confirmed/delivery", headers=watch).status_code, 409
        )
        pending = client.get(url + "/pending", headers=control).json()
        self.assertEqual(pending["state"], "pending")
        self.assertLessEqual(pending["accepted"], pending["expires"])
        self.assertEqual(
            client.post(url + "/pending/receipt", headers=watch).status_code, 200
        )
        new = client.post(
            url, json={"probe_id": "new", "watch_id": "watch"}, headers=control
        ).json()
        self.assertEqual(new["state"], "pending")

    def test_bridge_reconciles_ambiguous_write(self):
        entries = []

        def nightscout(request):
            self.assertEqual(request.url.scheme, "https")
            if request.method == "GET":
                return httpx.Response(200, json=entries)
            self.assertEqual(request.url.path, "/api/v1/entries")
            entries.extend(json.loads(request.content))
            raise httpx.ReadTimeout("response lost", request=request)

        real_client = httpx.Client
        with (
            patch.dict(
                "os.environ",
                {"NIGHTSCOUT_URL": "https://mock", "NIGHTSCOUT_TOKEN": "test"},
            ),
            patch(
                "libs.nightscout.httpx.Client",
                side_effect=lambda **kw: real_client(
                    transport=httpx.MockTransport(nightscout), **kw
                ),
            ),
        ):
            client = self.client("bridge")
            reading = {
                "event_id": "si-1",
                "source": "synthetic",
                "measured_at": datetime.now(UTC).isoformat(),
                "value": 5.5,
                "unit": "mmol/L",
            }
            send = self.headers("importer")
            flush = self.headers("flush")
            self.assertEqual(
                client.post("/v1/import", headers=send, json=reading).status_code, 202
            )
            self.assertEqual(client.post("/v1/flush", headers=flush).status_code, 502)
            self.assertEqual(
                client.post("/v1/flush", headers=flush).json(), {"sent": 1}
            )
            self.assertEqual(
                client.post("/v1/import", headers=send, json=reading).json()["state"],
                "sent",
            )
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["sgv"], 99)
        self.assertNotIn("direction", entries[0])
