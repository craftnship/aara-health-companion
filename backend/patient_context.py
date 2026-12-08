"""Read-only, structured access to the patient's recorded data for the conversation orchestrator.

Reuses the existing tables and modules (schedule, prescriptions, health profile, symptom summaries).
Every item carries its source record id. Nothing is inferred: missing data stays missing.
Recorded prescriptions/schedule entries are kept distinct from patient-reported items
(dose confirmations, symptom summaries and concerns).
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

import schedule


def create_table(conn) -> None:
    # Patient-reported concerns saved (after explicit confirmation) for clinician review.
    conn.execute("CREATE TABLE IF NOT EXISTS patient_concerns (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id TEXT NOT NULL, "
                 "text TEXT NOT NULL, medicine_id TEXT, kind TEXT NOT NULL, created_at TEXT NOT NULL)")


class PatientContextService:
    def __init__(self, conn, patient_id: str, load_profile):
        self.conn, self.patient_id, self._load_profile = conn, patient_id, load_profile

    # --- medicines (recorded schedule) -----------------------------------
    def active_medications(self) -> list[dict]:
        return schedule.medicines(self.conn, self.patient_id)

    def discontinued_medications(self) -> list[dict]:
        return schedule.medicines(self.conn, self.patient_id, status="discontinued")

    def medication(self, medicine_id: str) -> Optional[dict]:
        return schedule.get(self.conn, self.patient_id, medicine_id)

    def medication_history(self, medicine_id: str) -> list[dict]:
        """Recorded schedule changes for one medicine, each linked to its source prescription when there is one."""
        out = []
        for h in schedule.history(self.conn, medicine_id):
            rx = self.prescription(h["prescriptionId"]) if h["prescriptionId"] else None
            out.append({**h, "prescription": rx})
        return out

    # --- prescriptions ----------------------------------------------------
    def prescription(self, rx_id: str) -> Optional[dict]:
        row = self.conn.execute("SELECT id, title, kind, prescribed_date, clinician_name, status, verification, activated_at "
                                "FROM prescriptions WHERE id=? AND patient_id=?", (rx_id, self.patient_id)).fetchone()
        if not row:
            return None
        keys = ("id", "title", "kind", "prescribedDate", "clinicianName", "status", "verification", "activatedAt")
        return dict(zip(keys, row))

    def prescriptions(self) -> list[dict]:
        ids = [r[0] for r in self.conn.execute("SELECT id FROM prescriptions WHERE patient_id=? ORDER BY created_at DESC",
                                               (self.patient_id,))]
        return [self.prescription(i) for i in ids]

    # --- patient-reported usage ------------------------------------------
    def confirmations(self, local_date: str) -> dict:
        return dict(self.conn.execute("SELECT medicine_id, confirmed_at FROM confirmations WHERE local_date=?", (local_date,)).fetchall())

    def symptom_journal(self, limit: int = 3) -> list[dict]:
        rows = self.conn.execute("SELECT conversation_id, summary, created_at FROM symptom_summaries WHERE patient_id=? "
                                 "ORDER BY created_at DESC LIMIT ?", (self.patient_id, limit)).fetchall()
        return [{"id": r[0], **json.loads(r[1]), "savedAt": r[2]} for r in rows]

    def concerns(self, limit: int = 5) -> list[dict]:
        rows = self.conn.execute("SELECT id, text, medicine_id, kind, created_at FROM patient_concerns WHERE patient_id=? "
                                 "ORDER BY id DESC LIMIT ?", (self.patient_id, limit)).fetchall()
        return [dict(zip(("id", "text", "medicineId", "kind", "createdAt"), r)) for r in rows]

    def record_concern(self, text: str, medicine_id: Optional[str], kind: str, now: datetime) -> int:
        cur = self.conn.execute("INSERT INTO patient_concerns (patient_id, text, medicine_id, kind, created_at) VALUES (?,?,?,?,?)",
                                (self.patient_id, text[:500], medicine_id, kind, now.isoformat()))
        return cur.lastrowid

    # --- health profile (only the requested sections) --------------------
    def profile(self, *sections: str) -> dict:
        profile, _ = self._load_profile(self.conn)
        return {s: profile.get(s) for s in sections} if sections else profile
