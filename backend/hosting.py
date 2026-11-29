"""Hosted public-demo mode (e.g. Vercel Services).

Serverless functions have no durable disk: instances are recycled and scaled out, so a single
shared SQLite file would mix visitors' data and disappear unpredictably. In hosted demo mode:

- each visitor gets a random, HttpOnly session cookie and their OWN temporary SQLite file,
  seeded with the synthetic demo data on first use;
- the files are temporary: removed after SESSION_TTL_SECONDS, capped at MAX_SESSIONS, and lost
  whenever an instance is recycled (a visitor may then start again from the synthetic seed);
- document uploads are refused, so public visitors cannot place real medical records in
  shared or temporary storage.

Hosted mode is on when AARA_HOSTED_DEMO=1, and automatically on Vercel (VERCEL=1) unless
AARA_HOSTED_DEMO=0. Docker Compose is unaffected: it keeps one SQLite file in the /data volume.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

SESSION_COOKIE = "aara_demo_session"
SESSION_TTL_SECONDS = 2 * 60 * 60
MAX_SESSIONS = 300
_SESSION_ID = re.compile(r"^[0-9a-f]{32}$")
# Endpoints that never touch visitor data, so they never create a session file.
SESSIONLESS_PATHS = {"/api/health", "/api/features"}

UPLOADS_DISABLED_MESSAGE = ("Uploads are turned off on the public demo so that no real medical records are stored. "
                            "Use the synthetic demo prescription instead.")


def is_hosted_demo() -> bool:
    flag = os.getenv("AARA_HOSTED_DEMO", "").strip()
    if flag in ("0", "1"):
        return flag == "1"
    return os.getenv("VERCEL", "").strip() == "1"


def session_dir() -> Path:
    return Path(os.getenv("AARA_DEMO_SESSION_DIR") or "/tmp/aara-demo-sessions")


def valid_session_id(value: str | None) -> bool:
    return bool(value and _SESSION_ID.fullmatch(value))


def session_db_path(session_id: str) -> Path:
    if not valid_session_id(session_id):
        raise ValueError("invalid session id")
    return session_dir() / f"{session_id}.db"


def prune(now: float | None = None) -> int:
    """Delete expired visitor databases, then the oldest ones beyond MAX_SESSIONS. Returns files removed."""
    directory = session_dir()
    if not directory.is_dir():
        return 0
    now = now or time.time()
    # Concurrent visitors may prune at the same time: a file can vanish between listing and stat().
    stamped = []
    for p in directory.glob("*.db"):
        if not valid_session_id(p.stem):
            continue
        try:
            stamped.append((p.stat().st_mtime, p))
        except FileNotFoundError:
            continue
    stamped.sort()
    expired = [p for mtime, p in stamped if now - mtime > SESSION_TTL_SECONDS]
    keep = [p for mtime, p in stamped if now - mtime <= SESSION_TTL_SECONDS]
    excess = keep[: max(0, len(keep) - MAX_SESSIONS)]
    removed = 0
    for path in expired + excess:
        for victim in (path, path.with_suffix(".db-journal")):
            try:
                victim.unlink()
                removed += victim == path
            except FileNotFoundError:
                pass
    return removed


def deployment_info() -> dict:
    hosted = is_hosted_demo()
    return {
        "hostedDemo": hosted,
        "uploadsEnabled": not hosted,
        "storage": "temporary-per-visitor" if hosted else "sqlite-volume",
        "notice": ("Public demo with synthetic data only. Do not enter real health information. Your demo data is temporary "
                   "and may reset at any time.") if hosted else None,
        "sessionTtlSeconds": SESSION_TTL_SECONDS if hosted else None,
    }
