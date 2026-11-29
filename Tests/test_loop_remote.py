import json
import unittest
from datetime import UTC, datetime, timedelta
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
            "ios": {"token": "i" * 32, "roles": ["upload"]},
            "reader": {"token": "r" * 32, "roles": ["read"]},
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

    def test_monitoring(self):
        client = self.client()
        read = self.headers("reader")
        upload = self.headers("ios")
        status = "/v1/status"
        telemetry = "/v1/telemetry"
        self.assertEqual(
            client.get("http://testserver" + status, headers=read).status_code, 400
        )
        self.assertEqual(client.get(status, headers=upload).status_code, 403)
        self.assertEqual(client.get(status, headers=read).json()["state"], "missing")
        now = datetime.now(UTC)
        reading = {
            "event_id": "older",
            "source": "ios",
            "glucose_mg_dl": 110,
            "measured_at": (now - timedelta(hours=1)).isoformat(),
        }
        self.assertTrue(
            client.post(telemetry, json=reading, headers=upload).json()["accepted"]
        )
        self.assertEqual(client.get(status, headers=read).json()["state"], "stale")
        newer = {**reading, "event_id": "newer", "measured_at": now.isoformat()}
        self.assertTrue(
            client.post(telemetry, json=newer, headers=upload).json()["accepted"]
        )
        self.assertFalse(
            client.post(telemetry, json=reading, headers=upload).json()["accepted"]
        )
        conflict = {**reading, "glucose_mg_dl": 120}
        self.assertEqual(
            client.post(telemetry, json=conflict, headers=upload).status_code, 409
        )
        self.assertEqual(
            client.get(status, headers=read).json()["reading"]["event_id"], "newer"
        )
        del self.devices["reader"]
        self.credentials.write_text(json.dumps(self.devices), encoding="utf-8")
        self.assertEqual(client.get(status, headers=read).status_code, 401)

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
