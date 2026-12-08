"""Care Circle Lite (Sprint 4, P1): a SYNTHETIC preview of what a caregiver summary could contain.

This is a demonstration of a future collaboration model, not a multi-user system:
- one clearly fictional caregiver, with no contact details;
- no invitations, accounts, authentication, links, messages or notifications;
- nothing is sent or stored for anyone else; the preview is built on request from the patient's own records;
- default selection is empty (minimal access); only the categories and individual entries the patient ticks appear.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import chronology
import health_profile as hp
import schedule

CAREGIVER = {"id": "caregiver-arjun", "name": "Arjun R. (synthetic)", "relationship": "Son", "synthetic": True}
CATEGORIES = ("schedule", "doseHistory", "appointments", "symptoms", "prescriptions", "summary")
NOTICE = ("Synthetic preview only. Arjun is a fictional caregiver. Nothing is shared, sent or stored for anyone else: there are no "
          "invitations, accounts, links or messages, and no real consent is enforced across users.")


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include: list[Literal["schedule", "doseHistory", "appointments", "symptoms", "prescriptions", "summary"]] = Field(default_factory=list, max_length=6)
    symptomIds: list[int] = Field(default_factory=list, max_length=50)
    prescriptionIds: list[str] = Field(default_factory=list, max_length=50)


def options(conn, patient_id) -> dict:
    """What the patient can choose from (titles only; nothing is included until selected)."""
    symptoms = [{"id": e["id"], "label": e["symptom"], "createdAt": e["createdAt"]} for e in chronology.entries(conn, patient_id, limit=20)]
    rxs = [{"id": r[0], "label": r[1], "activatedAt": r[2]} for r in conn.execute(
        "SELECT id, title, activated_at FROM prescriptions WHERE patient_id=? AND status='activated' ORDER BY activated_at DESC", (patient_id,))]
    return {"caregiver": CAREGIVER, "categories": list(CATEGORIES), "default": [], "symptoms": symptoms, "prescriptions": rxs, "notice": NOTICE}


def preview(conn, patient_id, patient, profile, req: PreviewRequest, now: datetime) -> dict:
    include = [c for c in CATEGORIES if c in set(req.include)]
    sections: dict[str, list[dict]] = {}
    if "schedule" in include:
        sections["schedule"] = [{"text": f"{m['name']} {m['strength']} at {m['time']}" + (f"; {m['instruction']}" if m.get("instruction") else ""),
                                 "basis": "patient_confirmed_prescription" if m.get("verification") == schedule.PATIENT_CONFIRMED else "recorded_fact"}
                                for m in schedule.medicines(conn, patient_id)]
    if "doseHistory" in include:
        since = (now.date() - timedelta(days=6)).isoformat()
        names = {m["id"]: m["name"] for m in schedule.medicines(conn, patient_id) + schedule.medicines(conn, patient_id, "discontinued")}
        rows = conn.execute("SELECT medicine_id, local_date, confirmed_at FROM confirmations WHERE local_date>=? ORDER BY local_date DESC, confirmed_at DESC",
                            (since,)).fetchall()
        sections["doseHistory"] = [{"text": f"{r[1]}: {names.get(r[0], r[0])} confirmed by the patient at {r[2][11:16]}", "basis": "patient_reported"}
                                   for r in rows] or [{"text": "No doses confirmed in the last 7 days.", "basis": "recorded_fact"}]
    if "appointments" in include:
        appt = hp.next_appointment(profile, now.date())
        sections["appointments"] = [{"text": f"{appt['date']}" + (f" at {appt['time']}" if appt.get("time") else " (time not recorded)")
                                     + (f" with {appt['doctor']}" if appt.get("doctor") else "") + (f" — {appt['purpose']}" if appt.get("purpose") else "")
                                     + (f", {appt['location']}" if appt.get("location") else ""), "basis": "recorded_fact"}] if appt else \
            [{"text": "No upcoming appointment recorded.", "basis": "recorded_fact"}]
    if "symptoms" in include:
        chosen = set(req.symptomIds)
        sections["symptoms"] = [{"text": f"{e['symptom']} (recorded {e['createdAt'][:10]}" + (f"; onset {e['onsetDate'] or e['onsetText']}" if (e["onsetDate"] or e["onsetText"]) else "")
                                 + (f"; severity {e['severity']}" if e["severity"] != "not_stated" else "") + ")", "basis": "patient_reported"}
                                for e in chronology.entries(conn, patient_id, limit=50) if e["id"] in chosen]
    if "prescriptions" in include:
        chosen = set(req.prescriptionIds)
        changes = [c for c in chronology.medication_changes(conn, patient_id) if c["prescription"] and c["prescription"]["id"] in chosen]
        sections["prescriptions"] = [{"text": f"{c['changedAt'][:10]}: {c['medicine']} {c['change']} from “{c['prescription']['title']}”"
                                      + "".join(f"; {f} {v['before'] or 'not recorded'} → {v['after'] or 'not recorded'}" for f, v in c["fields"].items()),
                                      "basis": "patient_confirmed_prescription"} for c in changes]
    if "summary" in include:
        allergies = profile.get("allergies") or {"status": "unknown"}
        sections["summary"] = [{"text": "Conditions: " + (", ".join(c["name"] for c in profile.get("conditions") or []) or "none recorded"), "basis": "recorded_fact"},
                               {"text": "Allergy status: " + {"unknown": "not recorded", "none_known": "no known allergies"}.get(allergies.get("status"), "recorded"),
                                "basis": "recorded_fact" if allergies.get("status") != "unknown" else "awaiting_review"},
                               {"text": "Medicines recorded from a patient-confirmed prescription are not clinician-verified.", "basis": "awaiting_review"}]
    titles = {"schedule": "Medication schedule", "doseHistory": "Dose confirmations (last 7 days)", "appointments": "Upcoming appointment",
              "symptoms": "Selected symptom entries", "prescriptions": "Selected prescription updates", "summary": "Consultation summary (conditions, allergy status, unverified items)"}
    label = {"recorded_fact": "recorded", "patient_reported": "patient-reported", "patient_confirmed_prescription": "patient-confirmed, not clinician-verified",
             "awaiting_review": "awaiting review"}
    lines = [f"CARE CIRCLE PREVIEW — SYNTHETIC DEMO (for {CAREGIVER['name']}, {CAREGIVER['relationship']})",
             f"Patient: {patient['name']} (synthetic). Prepared {now.strftime('%d %b %Y %H:%M')} IST. Nothing has been sent.", ""]
    if not include:
        lines.append("Nothing selected. The caregiver would see no health information.")
    for key in include:
        lines.append(titles[key] + ":")
        items = sections.get(key) or [{"text": "Nothing selected in this category.", "basis": None}]
        lines += [f"   - {i['text']}" + (f" [{label[i['basis']]}]" if i.get("basis") else "") for i in items]
    return {"caregiver": CAREGIVER, "included": include, "sections": sections, "text": "\n".join(lines), "notice": NOTICE}
