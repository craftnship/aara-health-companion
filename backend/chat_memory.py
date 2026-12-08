"""Bounded, resettable, session-scoped conversational memory for Ask Aara.

Stored in the same SQLite database as the rest of the patient's data, so the hosted demo's
per-visitor database isolation applies automatically. Sessions are identified by a random
server-issued id, expire after SESSION_TTL, and keep only small bounded lists.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

MAX_TURNS = 20          # transcript messages kept for display / restore
MAX_QUESTIONS = 5       # recent user questions kept for reference resolution
SESSION_TTL = timedelta(hours=2)
_SESSION_ID = re.compile(r"^[0-9a-f]{32}$")


def create_table(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS chat_sessions (id TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at TEXT NOT NULL)")


def new_state(language: str) -> dict:
    return {"language": language, "turns": [], "recentQuestions": [], "lastMedicineId": None, "lastRecord": None,
            "lastCandidates": [], "symptomConversationId": None, "pending": None}


def valid_id(session_id: Optional[str]) -> bool:
    return bool(session_id and _SESSION_ID.fullmatch(session_id))


def load(conn, session_id: Optional[str], language: str, now: datetime) -> tuple[str, dict, bool]:
    """Return (id, state, is_new). Unknown, malformed or expired ids start a fresh session."""
    if valid_id(session_id):
        row = conn.execute("SELECT state, updated_at FROM chat_sessions WHERE id=?", (session_id,)).fetchone()
        if row and now - datetime.fromisoformat(row[1]) <= SESSION_TTL:
            return session_id, json.loads(row[0]), False
    return secrets.token_hex(16), new_state(language), True


def get(conn, session_id: str, now: datetime) -> Optional[dict]:
    if not valid_id(session_id):
        return None
    row = conn.execute("SELECT state, updated_at FROM chat_sessions WHERE id=?", (session_id,)).fetchone()
    if not row or now - datetime.fromisoformat(row[1]) > SESSION_TTL:
        return None
    return json.loads(row[0])


def save(conn, session_id: str, state: dict, now: datetime) -> None:
    state["turns"] = state["turns"][-MAX_TURNS:]
    state["recentQuestions"] = state["recentQuestions"][-MAX_QUESTIONS:]
    conn.execute("INSERT INTO chat_sessions (id, state, updated_at) VALUES (?,?,?) "
                 "ON CONFLICT(id) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
                 (session_id, json.dumps(state, ensure_ascii=False), now.isoformat()))
    conn.execute("DELETE FROM chat_sessions WHERE updated_at < ?", ((now - SESSION_TTL).isoformat(),))


def reset(conn, session_id: str) -> bool:
    if not valid_id(session_id):
        return False
    return conn.execute("DELETE FROM chat_sessions WHERE id=?", (session_id,)).rowcount > 0


def add_turn(state: dict, role: str, text: str, now: datetime, **extra) -> None:
    state["turns"].append({"role": role, "text": text, "at": now.isoformat(), **extra})
    if role == "user":
        state["recentQuestions"].append(text)
