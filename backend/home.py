"""Home dashboard data (Sprint 4): today's care snapshot, routine, appointment, pending reviews, recent activity and
in-app reminders — all read from stored records, never inferred.

Rules:
- Counts come from the active schedule and today's explicit dose confirmations (one recorded time = one scheduled dose).
- A dose that is not confirmed is "not yet confirmed"; once its time has passed it is "time passed", never "missed".
- No health score, adherence score or wellness rating.
- Reminders exist only for recorded items; dismissing one hides it for today and NEVER confirms a dose.
- Reminders are in-app only: no push, SMS, e-mail or background delivery.
"""
from __future__ import annotations

import re
from datetime import datetime

import chronology
import health_profile as hp
import schedule

IN_APP_NOTICE = ("Reminders appear only inside Aara while it is open. Aara does not send push notifications, SMS or e-mail, "
                 "and it does not monitor you when the app is closed.")
APPOINTMENT_REMINDER_DAYS = 7
REMINDER_ID = re.compile(r"^(?:dose|appt|review):[A-Za-z0-9_.\-]{1,64}$")


def create_table(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS reminder_dismissals (reminder_id TEXT NOT NULL, local_date TEXT NOT NULL, "
                 "dismissed_at TEXT NOT NULL, PRIMARY KEY (reminder_id, local_date))")


def dismiss(conn, reminder_id: str, now: datetime) -> bool:
    if not REMINDER_ID.fullmatch(reminder_id or ""):
        return False
    conn.execute("INSERT OR IGNORE INTO reminder_dismissals (reminder_id, local_date, dismissed_at) VALUES (?,?,?)",
                 (reminder_id, now.date().isoformat(), now.isoformat()))
    return True


def _dismissed(conn, today: str) -> set[str]:
    return {r[0] for r in conn.execute("SELECT reminder_id FROM reminder_dismissals WHERE local_date=?", (today,))}


def _doses(conn, patient_id, now):
    today = now.date().isoformat()
    confirmed = dict(conn.execute("SELECT medicine_id, confirmed_at FROM confirmations WHERE local_date=?", (today,)).fetchall())
    clock = now.strftime("%H:%M")
    out = []
    for m in schedule.medicines(conn, patient_id):            # already ordered by recorded time
        missing = [f for f in ("strength", "time") if not m.get(f)] + ([] if m.get("instruction") else ["instruction"])
        time_state = "unknown" if not m.get("time") else "upcoming" if m["time"] >= clock else "time_passed"
        out.append({"medicineId": m["id"], "name": m["name"], "name_ta": m.get("name_ta"), "name_hi": m.get("name_hi"),
                    "strength": m.get("strength"), "time": m.get("time"), "instruction": m.get("instruction"),
                    "instruction_ta": m.get("instruction_ta"), "instruction_hi": m.get("instruction_hi"),
                    "dose": m.get("dose"), "verification": m.get("verification"), "source": m.get("source"),
                    "prescriptionId": m.get("prescription_id"),
                    "status": "confirmed" if confirmed.get(m["id"]) else "not_yet_confirmed",
                    "confirmedAt": confirmed.get(m["id"]), "timeState": time_state,
                    "complete": not [f for f in missing if f != "instruction"], "missing": missing})
    return out


def _pending_reviews(conn, patient_id):
    rows = conn.execute("SELECT id, title, kind, created_at FROM prescriptions WHERE patient_id=? AND status='draft' ORDER BY created_at DESC",
                        (patient_id,)).fetchall()
    return [{"id": r[0], "title": r[1], "synthetic": r[2] in ("demo", "sample"), "createdAt": r[3]} for r in rows]


def _activity(conn, patient_id, limit=6):
    """Recent recorded events, newest first, each with its source and the kind of date it carries."""
    items = []
    for r in conn.execute("SELECT p.id, p.title, p.prescribed_date, e.at FROM prescription_events e JOIN prescriptions p ON p.id=e.prescription_id "
                          "WHERE p.patient_id=? AND e.kind='activated'", (patient_id,)):
        items.append({"kind": "prescription_confirmed", "at": r[3], "dateType": "recorded_date", "title": r[1],
                      "detail": f"dated {r[2]}" if r[2] else None, "source": "Prescriptions", "basis": "patient_confirmed_prescription"})
    for c in chronology.medication_changes(conn, patient_id):
        items.append({"kind": {"added": "medication_added", "discontinued": "medication_stopped"}.get(c["change"], "medication_updated"),
                      "at": c["changedAt"], "dateType": "recorded_change_date", "title": c["medicine"],
                      "detail": ", ".join(f"{f} {v['before'] or 'not recorded'} → {v['after'] or 'not recorded'}" for f, v in c["fields"].items()) or None,
                      "source": c["prescription"]["title"] if c["prescription"] else "Schedule", "basis": c["basis"]})
    for e in chronology.entries(conn, patient_id, limit=limit):
        items.append({"kind": "symptom_recorded", "at": e["createdAt"], "dateType": "recorded_date", "title": e["symptom"],
                      "detail": None, "source": "Symptom conversation" if e["source"] == "conversation" else "Symptom journal",
                      "basis": "patient_reported"})
    for r in conn.execute("SELECT text, created_at FROM patient_concerns WHERE patient_id=? ORDER BY id DESC LIMIT ?", (patient_id, limit)):
        items.append({"kind": "concern_recorded", "at": r[1], "dateType": "recorded_date", "title": r[0][:120], "detail": None,
                      "source": "Ask Aara", "basis": "patient_reported"})
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:limit]


def summary(conn, patient_id, profile: dict, now: datetime) -> dict:
    today = now.date()
    doses = _doses(conn, patient_id, now)
    scheduled = [d for d in doses if d["time"]]
    confirmed = [d for d in scheduled if d["status"] == "confirmed"]
    open_doses = [d for d in scheduled if d["status"] != "confirmed"]
    appointment = hp.next_appointment(profile, today)
    reviews = _pending_reviews(conn, patient_id)
    upcoming = [d for d in open_doses if d["timeState"] == "upcoming"]
    if upcoming:
        next_task = {"kind": "dose", "medicineId": upcoming[0]["medicineId"], "name": upcoming[0]["name"], "strength": upcoming[0]["strength"],
                     "time": upcoming[0]["time"]}
    elif open_doses:
        next_task = {"kind": "confirm_earlier", "count": len(open_doses)}
    elif reviews:
        next_task = {"kind": "review", "prescriptionId": reviews[0]["id"], "title": reviews[0]["title"]}
    elif appointment:
        next_task = {"kind": "appointment", "date": appointment["date"], "time": appointment.get("time")}
    else:
        next_task = None
    dismissed = _dismissed(conn, today.isoformat())
    reminders, seen = [], set()

    def remind(item):
        if item["id"] in seen or item["id"] in dismissed:
            return
        seen.add(item["id"])
        reminders.append(item)
    for d in open_doses:
        remind({"id": f"dose:{d['medicineId']}", "kind": "dose", "medicineId": d["medicineId"], "name": d["name"], "strength": d["strength"],
                "time": d["time"], "state": d["timeState"]})
    if appointment and appointment.get("date"):
        days = (datetime.fromisoformat(appointment["date"]).date() - today).days
        if 0 <= days <= APPOINTMENT_REMINDER_DAYS:
            remind({"id": f"appt:{appointment['id']}", "kind": "appointment", "date": appointment["date"], "time": appointment.get("time"),
                    "daysAway": days, "doctor": appointment.get("doctor")})
    for r in reviews:
        remind({"id": f"review:{r['id']}", "kind": "review", "prescriptionId": r["id"], "title": r["title"]})
    return {
        "date": today.isoformat(), "time": now.strftime("%H:%M"), "timezone": "Asia/Kolkata",
        "counts": {"medicines": len(doses), "scheduledDoses": len(scheduled), "confirmedDoses": len(confirmed),
                   "notYetConfirmed": len(open_doses), "incomplete": sum(1 for d in doses if not d["complete"])},
        "doses": doses, "nextTask": next_task, "appointment": appointment, "pendingReviews": reviews,
        "activity": _activity(conn, patient_id), "reminders": reminders, "dismissedToday": len(dismissed),
        "remindersNotice": IN_APP_NOTICE,
    }
