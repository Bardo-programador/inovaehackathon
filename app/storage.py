"""SQLite: cache de respostas (útil no modo demo) e o Radar de Boatos (anônimo)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Iterator

from app.config import settings
from app.models import CheckResult
from app.services.local_sources import normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS radar (
    claim_key TEXT PRIMARY KEY,
    claim TEXT NOT NULL,
    topic TEXT NOT NULL,
    place TEXT,
    verdict TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def input_key(kind: str, payload: bytes | str) -> str:
    if isinstance(payload, str):
        payload = " ".join(normalize(payload).split()).encode()
    return f"{kind}:" + hashlib.sha256(payload).hexdigest()


def get_cached(key: str) -> CheckResult | None:
    with connect() as conn:
        row = conn.execute("SELECT result FROM cache WHERE key = ?", (key,)).fetchone()
    if not row:
        return None
    result = CheckResult.from_dict(json.loads(row["result"]))
    result.from_cache = True
    return result


def put_cached(key: str, result: CheckResult) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache (key, result, created_at) VALUES (?, ?, ?)",
            (key, json.dumps(result.to_dict(), ensure_ascii=False), datetime.now(UTC).isoformat()),
        )


def log_rumor(result: CheckResult) -> None:
    """Registra a alegação (nunca dados da pessoa) para o Radar de Boatos."""
    claim = result.claim.claim.strip()
    if not claim:
        return
    key = " ".join(sorted(set(normalize(claim).split())))[:300]
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO radar (claim_key, claim, topic, place, verdict, count, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(claim_key) DO UPDATE SET
                count = count + 1, last_seen = excluded.last_seen, verdict = excluded.verdict
            """,
            (key, claim, result.claim.topic, result.claim.place, result.verdict.value, now, now),
        )


def radar_rows(limit: int = 50) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT claim, topic, place, verdict, count, first_seen, last_seen "
            "FROM radar ORDER BY count DESC, last_seen DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
