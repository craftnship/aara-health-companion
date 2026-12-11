"""Symptom journal, factual symptom/medication chronology and the clinician consultation summary (S2-09, S2-10).

Everything here is a read-out of stored records, labelled by where it came from:
  recorded_fact                  - synthetic baseline record / health profile
  patient_confirmed_prescription - schedule changes from a prescription the patient reviewed (not clinician-verified)
  patient_reported               - symptoms, onsets, severity and concerns in the patient's own words
  published_reference            - general medicine information from a cited label (not about this patient)
  awaiting_review                - unknown or unverified items for the clinician to check
No diagnosis, no causal link between a medicine and a symptom, and no treatment recommendation is produced.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

import medicine_reference as mref
import schedule

CHRONOLOGY_NOTE = ("This timeline is a communication aid listing recorded dates in order. Events appearing close together "
                   "does not mean one caused the other.")
SUMMARY_DISCLAIMER = ("Prepared by Aara from a synthetic demo record for discussion with a healthcare professional. Not a diagnosis, "
                      "not clinician-verified and not a treatment recommendation. Aara is not clinically validated and cannot rule "
                      "out urgent illness.")
SEVERITIES = ("mild", "moderate", "severe", "not_stated")


def create_table(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS symptom_journal (id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id TEXT NOT NULL, "
                 "symptom TEXT NOT NULL, onset_date TEXT, onset_text TEXT, duration TEXT, severity TEXT NOT NULL DEFAULT 'not_stated', "
                 "notes TEXT, conversation_id TEXT UNIQUE, source TEXT NOT NULL, created_at TEXT NOT NULL)")


class SymptomEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symptom: str = Field(min_length=1, max_length=80)
    onsetDate: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    onsetText: Optional[str] = Field(default=None, max_length=120)
    duration: Optional[str] = Field(default=None, max_length=60)
    severity: Literal["mild", "moderate", "severe", "not_stated"] = "not_stated"
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("symptom", "onsetText", "duration", "notes", "onsetDate", mode="before")
    @classmethod
    def _blank(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v


def add_entry(conn, patient_id, entry: SymptomEntry, now: datetime, *, source="journal", conversation_id=None) -> int:
    cur = conn.execute("INSERT INTO symptom_journal (patient_id, symptom, onset_date, onset_text, duration, severity, notes, "
                       "conversation_id, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(conversation_id) DO UPDATE SET "
                       "symptom=excluded.symptom, onset_text=excluded.onset_text, created_at=excluded.created_at",
                       (patient_id, entry.symptom, entry.onsetDate, entry.onsetText, entry.duration, entry.severity, entry.notes,
                        conversation_id, source, now.isoformat()))
    return cur.lastrowid


def record_from_conversation(conn, patient_id, summary: dict, now: datetime) -> None:
    """A saved symptom-conversation summary also becomes a journal entry (patient's own onset wording kept as text)."""
    if not summary.get("symptom"):
        return
    onset = summary.get("onsetReported")
    doc = summary.get("documentation") or {}
    severity = doc.get("severity") or {}
    # Only a severity the patient clearly gave for THIS symptom is recorded; nausea's "mild" is never the headache's.
    level = severity.get("level") if severity.get("category") == summary.get("symptom") else None
    entry = SymptomEntry(symptom=summary.get("symptomLabel") or summary["symptom"], onsetText=onset if onset else None,
                         duration=(doc.get("duration") or "")[:60] or None,
                         severity=level if level in ("mild", "moderate", "severe") else "not_stated",
                         notes="; ".join(summary.get("additionalSymptoms") or []) or None)
    add_entry(conn, patient_id, entry, now, source="conversation", conversation_id=summary.get("conversationId"))


def entries(conn, patient_id, limit=50) -> list[dict]:
    rows = conn.execute("SELECT id, symptom, onset_date, onset_text, duration, severity, notes, conversation_id, source, created_at "
                        "FROM symptom_journal WHERE patient_id=? ORDER BY created_at DESC, id DESC LIMIT ?", (patient_id, limit)).fetchall()
    keys = ("id", "symptom", "onsetDate", "onsetText", "duration", "severity", "notes", "conversationId", "source", "createdAt")
    return [{**dict(zip(keys, r)), "basis": "patient_reported"} for r in rows]


def _prescriptions(conn, patient_id) -> dict:
    rows = conn.execute("SELECT id, title, kind, prescribed_date, clinician_name, verification, activated_at FROM prescriptions "
                        "WHERE patient_id=?", (patient_id,)).fetchall()
    keys = ("id", "title", "kind", "prescribedDate", "clinicianName", "verification", "activatedAt")
    return {r[0]: dict(zip(keys, r)) for r in rows}


def medication_changes(conn, patient_id) -> list[dict]:
    rx = _prescriptions(conn, patient_id)
    names = {m["id"]: m["name"] for m in schedule.medicines(conn, patient_id) + schedule.medicines(conn, patient_id, "discontinued")}
    out = []
    for h in schedule.history(conn):
        if h["medicineId"] not in names:
            continue
        before, after = h["before"] or {}, h["after"] or {}
        diffs = {f: {"before": before.get(f), "after": after.get(f)} for f in ("strength", "time", "instruction", "dose", "frequency", "name")
                 if h["change"] == "updated" and (before.get(f) or None) != (after.get(f) or None)}
        out.append({"medicineId": h["medicineId"], "medicine": names[h["medicineId"]], "change": h["change"], "changedAt": h["changedAt"],
                    "fields": diffs, "after": {k: after.get(k) for k in ("strength", "time", "instruction", "dose", "frequency", "duration")},
                    "prescription": rx.get(h["prescriptionId"]), "basis": "patient_confirmed_prescription"})
    return out


def timeline(conn, patient_id) -> dict:
    """Chronological, factual list. Each event keeps its own date type so reported onsets are not mistaken for recorded dates."""
    events = []
    for c in medication_changes(conn, patient_id):
        kind = {"added": "medication_started", "discontinued": "medication_stopped"}.get(c["change"], "medication_changed")
        what = ", ".join(f"{f} {v['before'] or 'not recorded'} → {v['after'] or 'not recorded'}" for f, v in c["fields"].items())
        rx = c["prescription"]
        source = f"{rx['title']}" + (f" dated {rx['prescribedDate']}" if rx and rx.get("prescribedDate") else "") if rx else None
        text = {"medication_started": f"{c['medicine']} recorded as started", "medication_stopped": f"{c['medicine']} recorded as stopped",
                "medication_changed": f"{c['medicine']} recorded instructions changed" + (f": {what}" if what else "")}[kind]
        events.append({"date": c["changedAt"][:10], "at": c["changedAt"], "dateType": "recorded_change_date", "kind": kind, "text": text,
                       "source": source, "prescriptionDate": rx.get("prescribedDate") if rx else None, "basis": c["basis"]})
    for e in entries(conn, patient_id):
        if e["onsetDate"]:
            events.append({"date": e["onsetDate"], "at": e["onsetDate"], "dateType": "patient_reported_onset", "kind": "symptom_onset",
                           "text": f"{e['symptom']} — onset reported by the patient", "source": "Symptom journal", "basis": "patient_reported"})
        detail = "; ".join(x for x in (f"onset in patient's words: {e['onsetText']}" if e["onsetText"] else None,
                                       f"duration: {e['duration']}" if e["duration"] else None,
                                       f"severity (patient-reported): {e['severity']}" if e["severity"] != "not_stated" else None,
                                       e["notes"]) if x)
        events.append({"date": e["createdAt"][:10], "at": e["createdAt"], "dateType": "recorded_date", "kind": "symptom_reported",
                       "text": f"{e['symptom']} reported" + (f" ({detail})" if detail else ""),
                       "source": "Symptom conversation" if e["source"] == "conversation" else "Symptom journal", "basis": "patient_reported"})
    events.sort(key=lambda ev: (ev["at"], ev["kind"]))
    baseline = [{"medicine": m["name"], "strength": m["strength"], "note": "in the schedule since setup; start date not recorded"}
                for m in schedule.medicines(conn, patient_id) if m.get("source") == "baseline"]
    return {"events": events, "undatedMedicines": baseline, "note": CHRONOLOGY_NOTE}


def _reference_for(med: dict) -> Optional[dict]:
    res = mref.lookup(med["name"], formulation=med.get("formulation"), strength=med.get("strength"))
    if res.status not in mref.USABLE:
        return None
    e = res.entry
    return {"medicine": med["name"], "referenceId": e["reference_id"], "label": e["source_label_title"], "url": e["source_url"],
            "applicability": "conditional: label is for " + e["formulation"] + "; recorded form not confirmed" if res.status == mref.CONDITIONAL else "formulation matched",
            "section": e["source_section"], "revised": e.get("source_revision_date"), "market": e["source_market"],
            "commonAdverseReactions": e["documented_adverse_reactions"], "basis": "published_reference"}


def consultation_summary(conn, patient_id, patient: dict, profile: dict, concerns: list[dict], now: datetime) -> dict:
    active = schedule.medicines(conn, patient_id)
    changes = medication_changes(conn, patient_id)
    allergies = profile.get("allergies") or {"status": "unknown", "items": []}
    journal = entries(conn, patient_id, limit=20)
    tl = timeline(conn, patient_id)
    rx_refs = {}
    for c in changes:
        if c["prescription"]:
            rx_refs[c["prescription"]["id"]] = c["prescription"]
    awaiting = []
    if allergies.get("status") == "unknown":
        awaiting.append("Allergy status not recorded.")
    for m in active:
        if m.get("verification") == schedule.PATIENT_CONFIRMED:
            awaiting.append(f"{m['name']} {m['strength']}: recorded from a patient-confirmed prescription; not clinician-verified.")
        if not m.get("dose"):
            awaiting.append(f"{m['name']}: dose per administration not recorded.")
    for m in schedule.medicines(conn, patient_id):
        if m.get("source") == "baseline":
            awaiting.append(f"{m['name']}: start date not recorded.")
    sections = {
        "patient": {"name": patient["name"], "age": (profile.get("about") or {}).get("age"), "sex": (profile.get("about") or {}).get("sex"),
                    "synthetic": True, "basis": "recorded_fact"},
        "conditions": [{"name": c["name"], "basis": "recorded_fact"} for c in profile.get("conditions") or []],
        "allergies": {"status": allergies.get("status"), "items": [i.get("substance") for i in allergies.get("items") or []],
                      "basis": "recorded_fact" if allergies.get("status") != "unknown" else "awaiting_review"},
        "activeMedications": [{"name": m["name"], "strength": m["strength"], "time": m["time"], "instruction": m.get("instruction"),
                               "dose": m.get("dose"), "frequency": m.get("frequency"), "duration": m.get("duration"),
                               "basis": "patient_confirmed_prescription" if m.get("verification") == schedule.PATIENT_CONFIRMED else "recorded_fact"}
                              for m in active],
        "recentMedicationChanges": changes[-10:],
        "sourcePrescriptions": [{**r, "basis": "patient_confirmed_prescription"} for r in rx_refs.values()],
        "patientReportedSymptoms": journal,
        "chronology": tl["events"],
        "concerns": [{"text": c["text"], "createdAt": c["createdAt"], "basis": "patient_reported"} for c in concerns],
        "publishedReferences": [r for r in (_reference_for(m) for m in active) if r],
        "awaitingReview": [{"text": t, "basis": "awaiting_review"} for t in awaiting],
    }
    return {"generatedAt": now.isoformat(), "sections": sections, "chronologyNote": CHRONOLOGY_NOTE, "disclaimer": SUMMARY_DISCLAIMER,
            "referenceNotice": mref.catalog()["notice"], "text": summary_text(sections, now)}


def selected_summary(conn, patient_id, patient, profile, concerns, now, include) -> dict:
    """Patient-reviewed preview (S4-12): exactly the chosen sections, with their source labels kept."""
    full = consultation_summary(conn, patient_id, patient, profile, concerns, now)
    chosen = [k for k in SUMMARY_SECTIONS if k in include]
    return {"generatedAt": full["generatedAt"], "included": chosen, "omitted": [k for k in SUMMARY_SECTIONS if k not in chosen],
            "disclaimer": full["disclaimer"], "text": summary_text(full["sections"], now, include=set(chosen))}


SUMMARY_SECTIONS = ("patient", "conditions", "allergies", "activeMedications", "recentMedicationChanges", "sourcePrescriptions",
                    "patientReportedSymptoms", "chronology", "concerns", "publishedReferences", "awaitingReview")
SECTION_TITLES = {"patient": "Patient", "conditions": "Conditions", "allergies": "Allergies", "activeMedications": "Active medications",
                  "recentMedicationChanges": "Recent medication changes", "sourcePrescriptions": "Source prescriptions",
                  "patientReportedSymptoms": "Patient-reported symptoms", "chronology": "Chronology", "concerns": "Questions and concerns",
                  "publishedReferences": "Published general medicine information", "awaitingReview": "Unknown or unverified information"}


def summary_text(s: dict, now: datetime, include=None) -> str:
    """Plain-text version for copying or printing (English: clinical facts are kept exactly as recorded).
    `include` (Sprint 4 patient-reviewed preview) limits the output to the chosen sections; omitted ones are named."""
    chosen = [k for k in SUMMARY_SECTIONS if include is None or k in include]
    none = "none recorded"
    blocks: dict[str, list[str]] = {}
    blocks["patient"] = ["Patient [recorded]: " + ", ".join(x for x in (s["patient"]["name"], f"age {s['patient']['age']}" if s["patient"]["age"] else None,
                                                                         s["patient"]["sex"]) if x)]
    blocks["conditions"] = ["Conditions [recorded]: " + (", ".join(c["name"] for c in s["conditions"]) or none)]
    blocks["allergies"] = ["Allergies: " + ({"unknown": "NOT RECORDED [awaiting review]", "none_known": "no known allergies [recorded]"}.get(
        s["allergies"]["status"]) or ", ".join(s["allergies"]["items"]) + " [recorded]")]
    L = ["Active medications:"]
    for m in s["activeMedications"]:
        tag = "patient-confirmed prescription, not clinician-verified" if m["basis"] == "patient_confirmed_prescription" else "recorded"
        extra = ", ".join(x for x in (m["dose"], m["frequency"], m["duration"]) if x)
        L.append(f"   - {m['name']} {m['strength']} at {m['time']}" + (f"; {m['instruction']}" if m["instruction"] else "")
                 + (f" ({extra})" if extra else "") + f" [{tag}]")
    blocks["activeMedications"] = L
    L = ["Recent medication changes [patient-confirmed prescription]:" + ("" if s["recentMedicationChanges"] else f" {none}")]
    for c in s["recentMedicationChanges"]:
        what = "; ".join(f"{f} {v['before'] or 'not recorded'} -> {v['after'] or 'not recorded'}" for f, v in c["fields"].items())
        L.append(f"   - {c['changedAt'][:10]}: {c['medicine']} {c['change']}" + (f" ({what})" if what else ""))
    blocks["recentMedicationChanges"] = L
    L = ["Source prescriptions:" + ("" if s["sourcePrescriptions"] else f" {none}")]
    for r in s["sourcePrescriptions"]:
        L.append(f"   - {r['title']}" + (f", dated {r['prescribedDate']}" if r.get("prescribedDate") else "")
                 + (f", {r['clinicianName']}" if r.get("clinicianName") else "") + f", confirmed by patient {(r.get('activatedAt') or '')[:10]}")
    blocks["sourcePrescriptions"] = L
    L = ["Patient-reported symptoms [patient-reported]:" + ("" if s["patientReportedSymptoms"] else f" {none}")]
    for e in s["patientReportedSymptoms"]:
        bits = [f"onset: {e['onsetDate'] or e['onsetText'] or 'not stated'}", f"duration: {e['duration'] or 'not stated'}",
                f"severity: {e['severity'].replace('_', ' ')}"] + ([e["notes"]] if e["notes"] else [])
        L.append(f"   - {e['symptom']} (recorded {e['createdAt'][:10]}; " + "; ".join(bits) + ")")
    blocks["patientReportedSymptoms"] = L
    L = ["Chronology (order only; not evidence of cause):" + ("" if s["chronology"] else f" {none}")]
    for ev in s["chronology"]:
        L.append(f"   - {ev['date']} [{ev['dateType'].replace('_', ' ')}] {ev['text']}")
    blocks["chronology"] = L
    L = ["Questions and concerns [patient-reported]:" + ("" if s["concerns"] else f" {none}")]
    for c in s["concerns"]:
        L.append(f"   - {c['text']} ({c['createdAt'][:10]})")
    blocks["concerns"] = L
    L = ["Published general medicine information [published reference; not about this patient]:" + ("" if s["publishedReferences"] else f" {none}")]
    for r in s["publishedReferences"]:
        L.append(f"   - {r['medicine']}: {r['label']}, {r['section']}" + (f", label revised {r['revised']}" if r["revised"] else "")
                 + f" ({r['applicability']}) — {r['url']}")
    blocks["publishedReferences"] = L
    L = ["Unknown or unverified information [awaiting clinician review]:" + ("" if s["awaitingReview"] else f" {none}")]
    for a in s["awaitingReview"]:
        L.append(f"   - {a['text']}")
    blocks["awaitingReview"] = L
    out = [f"CONSULTATION SUMMARY — {s['patient']['name']} (SYNTHETIC DEMO PATIENT)", f"Prepared {now.strftime('%d %b %Y %H:%M')} IST by Aara",
           SUMMARY_DISCLAIMER, ""]
    for n, key in enumerate(chosen, start=1):
        first, *rest = blocks[key]
        out.append(f"{n}. {first}")
        out.extend(rest)
    omitted = [SECTION_TITLES[k] for k in SUMMARY_SECTIONS if k not in chosen]
    if omitted:
        out += ["", "Not included in this copy (the patient chose to leave out): " + ", ".join(omitted) + "."]
    return "\n".join(out)
