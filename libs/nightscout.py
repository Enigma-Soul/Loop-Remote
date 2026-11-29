import hashlib
import os
import ssl
from datetime import UTC
from urllib.parse import urlsplit

import httpx


class NightscoutError(Exception):
    pass


class Nightscout:
    def __init__(self, base_url, token, ca_file=None):
        parts = urlsplit(base_url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or any((parts.username, parts.password, parts.query, parts.fragment))
        ):
            raise ValueError("NIGHTSCOUT_URL must be an HTTPS base URL")
        if not token:
            raise ValueError("NIGHTSCOUT_TOKEN is required")
        self.entries_url = base_url.rstrip("/") + "/api/v1/entries"
        self.token = token
        self.tls = ssl.create_default_context()
        if ca_file:
            self.tls.load_verify_locations(cafile=ca_file)

    @classmethod
    def from_environment(cls):
        return cls(
            os.environ.get("NIGHTSCOUT_URL", ""),
            os.environ.get("NIGHTSCOUT_TOKEN", ""),
            os.environ.get("NIGHTSCOUT_CA_FILE"),
        )

    @staticmethod
    def entry(device, reading):
        stamp = int(reading.measured_at.timestamp() * 1000)
        identity = hashlib.sha256(f"{device}/{reading.event_id}".encode()).hexdigest()[
            :24
        ]
        value = reading.value * (18.01559 if reading.unit == "mmol/L" else 1)
        result = {
            "type": "sgv",
            "device": f"{reading.source}:{identity}",
            "date": stamp,
            "dateString": reading.measured_at.astimezone(UTC).isoformat(
                timespec="milliseconds"
            ),
            "sgv": round(value),
        }
        if reading.direction is not None:
            result["direction"] = reading.direction
        return result

    def send(self, entry):
        try:
            with httpx.Client(verify=self.tls, timeout=5, trust_env=False) as client:
                query = client.get(
                    self.entries_url + "/sgv.json",
                    params={
                        "token": self.token,
                        "find[device]": entry["device"],
                        "find[date]": entry["date"],
                        "count": 1,
                    },
                )
                query.raise_for_status()
                matches = query.json()
                if not isinstance(matches, list):
                    raise NightscoutError("Unexpected Nightscout response")
                if matches:
                    if not isinstance(matches[0], dict) or any(
                        matches[0].get(field) != entry[field]
                        for field in ("device", "date", "sgv")
                    ):
                        raise NightscoutError("Nightscout result does not match event")
                    return
                result = client.post(
                    self.entries_url, params={"token": self.token}, json=[entry]
                )
                result.raise_for_status()
        except (httpx.HTTPError, ValueError):
            raise NightscoutError("Nightscout request failed") from None
