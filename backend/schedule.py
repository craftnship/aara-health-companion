"""Active medication schedule stored in SQLite.

The schedule starts from the synthetic baseline (same medicine ids as before, so existing
dose confirmations stay attached). Medicines are changed ONLY by an explicitly confirmed
prescription activation; nothing here starts, stops or changes a dose on its own.
Discontinued medicines are kept (status 'discontinued'), never deleted, and every change
is recorded in ``medication_history``.
"""
from __future__ import annotations

import json

# Verification of a schedule entry. Patient confirmation is NEVER clinical verification.
SYNTHETIC_VERIFIED = "synthetic_verified"   # built-in synthetic demo schedule
PATIENT_CONFIRMED = "patient_confirmed"     # from a prescription the patient reviewed; not clinician-verified
FIELDS = ("name", "name_ta", "name_hi", "strength", "time", "instruction", "instruction_ta", "instruction_hi",
          "dose", "frequency", "duration", "formulation", "route")
# Sprint 2 (additive): details recorded from a reviewed prescription. Baseline rows leave them NULL ("not recorded").
DETAIL_COLUMNS = ("dose", "frequency", "duration", "formulation", "route")


def create_tables(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS medications (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, name TEXT NOT NULL, "
                 "name_ta TEXT, name_hi TEXT, strength TEXT NOT NULL, time TEXT NOT NULL, instruction TEXT, instruction_ta TEXT, "
                 "instruction_hi TEXT, status TEXT NOT NULL DEFAULT 'active', verification TEXT NOT NULL, source TEXT NOT NULL, "
                 "prescription_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, discontinued_at TEXT)")
    import prescriptions  # local import: prescriptions imports schedule
    prescriptions._ensure_columns(conn, "medications", {c: "TEXT" for c in DETAIL_COLUMNS})
    conn.execute("CREATE TABLE IF NOT EXISTS medication_history (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id TEXT NOT NULL, "
                 "change TEXT NOT NULL, before TEXT, after TEXT, prescription_id TEXT, changed_at TEXT NOT NULL)")


def seed_baseline(conn, patient_id, baseline, now_iso):
    """Insert the synthetic baseline schedule once (a fresh volume or an upgraded database).

    Race-safe: concurrent first requests may both see an empty table; INSERT OR IGNORE makes the
    second seed a no-op instead of a duplicate-key error."""
    if conn.execute("SELECT 1 FROM medications WHERE patient_id=? LIMIT 1", (patient_id,)).fetchone():
        return False
    for med in baseline:
        conn.execute("INSERT OR IGNORE INTO medications (id, patient_id, name, name_ta, name_hi, strength, time, instruction, instruction_ta, "
                     "instruction_hi, status, verification, source, prescription_id, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?, 'active', ?, 'baseline', NULL, ?, ?)",
                     (med["id"], patient_id, med["name"], med.get("name_ta"), med.get("name_hi"), med["strength"], med["time"],
                      med.get("instruction"), med.get("instruction_ta"), med.get("instruction_hi"), SYNTHETIC_VERIFIED, now_iso, now_iso))
    return True


def _row(r, cols):
    med = dict(zip(cols, r))
    med["verified"] = med["verification"] == SYNTHETIC_VERIFIED  # legacy field: the verified synthetic schedule
    return med


def medicines(conn, patient_id, status="active"):
    cur = conn.execute("SELECT * FROM medications WHERE patient_id=? AND status=? ORDER BY time, created_at, id", (patient_id, status))
    cols = [c[0] for c in cur.description]
    return [_row(r, cols) for r in cur.fetchall()]


def get(conn, patient_id, medicine_id):
    cur = conn.execute("SELECT * FROM medications WHERE patient_id=? AND id=?", (patient_id, medicine_id))
    cols = [c[0] for c in cur.description]
    r = cur.fetchone()
    return _row(r, cols) if r else None


def _snapshot(med):
    return json.dumps({k: med.get(k) for k in ("id", "status", "verification", "source", "prescription_id") + FIELDS}, ensure_ascii=False)


def add(conn, patient_id, medicine_id, values, prescription_id, now_iso):
    conn.execute(f"INSERT INTO medications (id, patient_id, {', '.join(FIELDS)}, status, verification, source, prescription_id, "
                 f"created_at, updated_at) VALUES (?,?,{','.join('?' * len(FIELDS))}, 'active', ?, 'prescription', ?, ?, ?)",
                 (medicine_id, patient_id, *(values.get(f) for f in FIELDS), PATIENT_CONFIRMED, prescription_id, now_iso, now_iso))
    _history(conn, medicine_id, "added", None, get(conn, patient_id, medicine_id), prescription_id, now_iso)


def update(conn, patient_id, medicine_id, values, prescription_id, now_iso):
    """Same id, so existing dose confirmations remain linked to this medicine."""
    before = get(conn, patient_id, medicine_id)
    sets = ", ".join(f"{f}=?" for f in FIELDS)
    conn.execute(f"UPDATE medications SET {sets}, verification=?, source='prescription', prescription_id=?, updated_at=? "
                 "WHERE patient_id=? AND id=? AND status='active'",
                 (*(values.get(f) for f in FIELDS), PATIENT_CONFIRMED, prescription_id, now_iso, patient_id, medicine_id))
    _history(conn, medicine_id, "updated", before, get(conn, patient_id, medicine_id), prescription_id, now_iso)


def discontinue(conn, patient_id, medicine_id, prescription_id, now_iso):
    """Marks the medicine inactive; the row and its dose confirmations are kept."""
    before = get(conn, patient_id, medicine_id)
    conn.execute("UPDATE medications SET status='discontinued', discontinued_at=?, updated_at=?, prescription_id=? "
                 "WHERE patient_id=? AND id=? AND status='active'", (now_iso, now_iso, prescription_id, patient_id, medicine_id))
    _history(conn, medicine_id, "discontinued", before, get(conn, patient_id, medicine_id), prescription_id, now_iso)


def _history(conn, medicine_id, change, before, after, prescription_id, now_iso):
    conn.execute("INSERT INTO medication_history (medicine_id, change, before, after, prescription_id, changed_at) VALUES (?,?,?,?,?,?)",
                 (medicine_id, change, _snapshot(before) if before else None, _snapshot(after) if after else None, prescription_id, now_iso))


def history(conn, medicine_id=None):
    q = "SELECT medicine_id, change, before, after, prescription_id, changed_at FROM medication_history"
    rows = conn.execute(q + (" WHERE medicine_id=?" if medicine_id else "") + " ORDER BY id", (medicine_id,) if medicine_id else ()).fetchall()
    return [{"medicineId": r[0], "change": r[1], "before": json.loads(r[2]) if r[2] else None, "after": json.loads(r[3]) if r[3] else None,
             "prescriptionId": r[4], "changedAt": r[5]} for r in rows]


def reset_to_baseline(conn, patient_id, baseline, now_iso):
    """DEMO ONLY: restore the synthetic baseline. Dose confirmations are not touched."""
    conn.execute("DELETE FROM medications WHERE patient_id=?", (patient_id,))
    conn.execute("DELETE FROM medication_history")
    seed_baseline(conn, patient_id, baseline, now_iso)
