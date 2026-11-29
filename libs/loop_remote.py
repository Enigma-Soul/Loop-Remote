import asyncio
import hmac
import json
import logging
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from libs.nightscout import Nightscout, NightscoutError

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: Identifier
    source: Identifier
    measured_at: AwareDatetime
    glucose_mg_dl: Annotated[float, Field(gt=0, le=1000)]


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    probe_id: Identifier
    watch_id: Identifier
    ttl_seconds: Annotated[int, Field(ge=5, le=300)] = 60


class ImportReading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: Identifier
    source: Identifier
    measured_at: AwareDatetime
    value: Annotated[float, Field(gt=0, le=1000)]
    unit: Literal["mg/dL", "mmol/L"]
    direction: (
        Literal[
            "DoubleUp",
            "SingleUp",
            "FortyFiveUp",
            "Flat",
            "FortyFiveDown",
            "SingleDown",
            "DoubleDown",
            "NONE",
            "NOT COMPUTABLE",
            "RATE OUT OF RANGE",
        ]
        | None
    ) = None


@contextmanager
def database(path: Path):
    connection = sqlite3.connect(path, timeout=20)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def create_app(service: str, db: Path, credentials: Path) -> FastAPI:
    auth = authorization(credentials)
    nightscout = Nightscout.from_environment() if service == "bridge" else None

    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=bridge_lifespan(db, nightscout) if nightscout else None,
    )

    @app.middleware("http")
    async def enforce_https(request: Request, call_next):
        if request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS required"}, status_code=400)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    if service == "loop":
        configure_loop(app, db, auth)
    elif nightscout is not None:
        configure_bridge(app, db, auth, nightscout)
    else:
        raise ValueError("Unknown service")
    return app


def authorization(path: Path):
    def for_role(role):
        def authorize(
            credential: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        ) -> str:
            if credential is None:
                raise HTTPException(401, "Bearer token required")
            try:
                devices = json.loads(path.read_text(encoding="utf-8"))
                for device, config in devices.items():
                    token = config["token"]
                    if hmac.compare_digest(
                        credential.credentials.encode(), token.encode()
                    ):
                        if len(token) >= 32 and role in config["roles"]:
                            return device
                        raise HTTPException(403, "Role required")
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                raise HTTPException(503, "Credentials unavailable") from None
            raise HTTPException(401, "Invalid token")

        return authorize

    return for_role


def check_time(measured_at):
    if measured_at > datetime.now(UTC) + timedelta(minutes=2):
        raise HTTPException(422, "Reading timestamp is in the future")


def configure_loop(app, db, auth):
    with database(db) as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS readings (
                device TEXT, event_id TEXT, measured REAL, payload TEXT,
                PRIMARY KEY (device, event_id)
            );
            CREATE INDEX IF NOT EXISTS readings_measured ON readings(measured DESC);
            CREATE TABLE IF NOT EXISTS probes (
                probe_id TEXT PRIMARY KEY, watch_id TEXT, expires REAL, received REAL
            );
        """)

    @app.post("/v1/telemetry")
    def upload(reading: Reading, device: str = Depends(auth("upload"))):
        check_time(reading.measured_at)
        payload = reading.model_copy(
            update={"measured_at": reading.measured_at.astimezone(UTC)}
        ).model_dump_json()
        with database(db) as con:
            inserted = con.execute(
                "INSERT OR IGNORE INTO readings VALUES (?, ?, ?, ?)",
                (device, reading.event_id, reading.measured_at.timestamp(), payload),
            ).rowcount
            if not inserted:
                previous = con.execute(
                    "SELECT payload FROM readings WHERE device=? AND event_id=?",
                    (device, reading.event_id),
                ).fetchone()
                if previous["payload"] != payload:
                    raise HTTPException(409, "Event already has a different payload")
        return {"accepted": bool(inserted)}

    @app.get("/v1/status")
    def status(device: str = Depends(auth("read"))):
        with database(db) as con:
            row = con.execute(
                "SELECT measured, payload FROM readings ORDER BY measured DESC, rowid DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return {"state": "missing", "reading": None, "age_seconds": None}
        age = max(0, int(datetime.now(UTC).timestamp() - row["measured"]))
        return {
            "state": "stale" if age >= 900 else "current",
            "reading": json.loads(row["payload"]),
            "age_seconds": age,
        }

    @app.post("/v1/sim/probes")
    def create_probe(probe: Probe, device: str = Depends(auth("sim-control"))):
        expires = datetime.now(UTC).timestamp() + probe.ttl_seconds
        with database(db) as con:
            con.execute(
                "INSERT OR IGNORE INTO probes VALUES (?, ?, ?, NULL)",
                (probe.probe_id, probe.watch_id, expires),
            )
            row = con.execute(
                "SELECT watch_id, expires, received FROM probes WHERE probe_id=?",
                (probe.probe_id,),
            ).fetchone()
            if row["watch_id"] != probe.watch_id:
                raise HTTPException(409, "Probe already belongs to another watch")
        return dict(row)

    @app.get("/v1/sim/probes")
    def pending(device: str = Depends(auth("sim-watch"))):
        with database(db) as con:
            rows = con.execute(
                "SELECT probe_id, expires FROM probes "
                "WHERE watch_id=? AND received IS NULL AND expires>? ORDER BY expires, probe_id LIMIT 20",
                (device, datetime.now(UTC).timestamp()),
            ).fetchall()
        return [dict(row) for row in rows]

    @app.post("/v1/sim/probes/{probe_id}/receipt")
    def receipt(probe_id: str, device: str = Depends(auth("sim-watch"))):
        now = datetime.now(UTC).timestamp()
        with database(db) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT expires, received FROM probes WHERE probe_id=? AND watch_id=?",
                (probe_id, device),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Probe not found")
            if row["received"] is not None:
                return {"received": row["received"]}
            if row["expires"] <= now:
                raise HTTPException(410, "Probe expired")
            con.execute(
                "UPDATE probes SET received=? WHERE probe_id=?", (now, probe_id)
            )
        return {"received": now}


def configure_bridge(app, db, auth, nightscout):
    with database(db) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS outbox (
                device TEXT, event_id TEXT, payload TEXT, sent INTEGER DEFAULT 0,
                PRIMARY KEY (device, event_id)
            )
        """)

    @app.post("/v1/import", status_code=202)
    def import_reading(reading: ImportReading, device: str = Depends(auth("import"))):
        check_time(reading.measured_at)
        entry = nightscout.entry(device, reading)
        if not 0 < entry["sgv"] <= 1000:
            raise HTTPException(422, "Glucose outside supported range after conversion")
        payload = json.dumps(entry, sort_keys=True)
        with database(db) as con:
            con.execute(
                "INSERT OR IGNORE INTO outbox (device, event_id, payload) VALUES (?, ?, ?)",
                (device, reading.event_id, payload),
            )
            row = con.execute(
                "SELECT payload, sent FROM outbox WHERE device=? AND event_id=?",
                (device, reading.event_id),
            ).fetchone()
            if row["payload"] != payload:
                raise HTTPException(409, "Event already has a different payload")
        return {"state": "sent" if row["sent"] else "queued"}

    @app.post("/v1/flush")
    def flush(device: str = Depends(auth("flush"))):
        try:
            return {"sent": flush_outbox(db, nightscout)}
        except NightscoutError:
            raise HTTPException(502, "Nightscout delivery failed") from None


def flush_outbox(db, nightscout):
    sent = 0
    # SQLite 写锁串行化查重与写入。发送失败时，队列记录留待重试。
    for _ in range(20):
        with database(db) as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT rowid, payload FROM outbox WHERE sent=0 ORDER BY rowid LIMIT 1"
            ).fetchone()
            if row is None:
                break
            nightscout.send(json.loads(row["payload"]))
            con.execute("UPDATE outbox SET sent=1 WHERE rowid=?", (row["rowid"],))
            sent += 1
    return sent


def bridge_lifespan(db, nightscout):
    async def worker(stop):
        while not stop.is_set():
            try:
                await run_in_threadpool(flush_outbox, db, nightscout)
            except (NightscoutError, sqlite3.OperationalError):
                logger.warning("Pending Nightscout delivery will be retried")
            try:
                await asyncio.wait_for(stop.wait(), timeout=15)
            except TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        task = asyncio.create_task(worker(stop))
        try:
            yield
        finally:
            stop.set()
            await task

    return lifespan
