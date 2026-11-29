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
