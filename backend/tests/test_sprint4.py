"""Sprint 4: Home dashboard data, in-app reminders, patient-reviewed summary and Care Circle Lite (synthetic preview)."""
import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import ai_providers as aip
import chronology
import home
import main
from main import TZ, app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "AARA_HOSTED_ALLOW_EXTERNAL_AI", "AARA_UPLOAD_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "s4.db"))
    with TestClient(app) as c:
        yield c


def at(clock):
    """Freeze 'now' at a given IST clock time today."""
    h, m = map(int, clock.split(":"))
    return datetime.now(TZ).replace(hour=h, minute=m, second=0, microsecond=0)


def home_at(clock):
    with main.db() as conn:
        profile, _ = main._load_profile(conn)
        return home.summary(conn, main.PATIENT["id"], profile, at(clock))


def confirm(client, mid):
    assert client.post("/api/confirm", json={"medicine_id": mid, "explicitly_confirmed": True}).status_code == 200


def activate_sample(client, reject_pantoprazole=True):
    d = client.post("/api/prescriptions/sample").json()["prescription"]
    for i in d["items"]:
        d = client.put(f"/api/prescriptions/{d['id']}/items/{i['id']}",
                       json={"decision": "rejected" if i["name"] == "Pantoprazole" and reject_pantoprazole else "accepted"}).json()
    client.post(f"/api/prescriptions/{d['id']}/activate", json={"confirm": True, "planToken": d["plan"]["planToken"],
                                                                 "acknowledgeClinicianConfirmation": True})
    return d


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------

def test_counts_come_from_records_and_distinguish_medicines_from_doses(client):
    h = client.get("/api/home").json()
    assert h["counts"] == {"medicines": 3, "scheduledDoses": 3, "confirmedDoses": 0, "notYetConfirmed": 3, "incomplete": 0}
    assert [d["time"] for d in h["doses"]] == sorted(d["time"] for d in h["doses"]), "chronological"
    confirm(client, "amlodipine")
    h = client.get("/api/home").json()
    assert (h["counts"]["confirmedDoses"], h["counts"]["notYetConfirmed"]) == (1, 2)
    assert next(d for d in h["doses"] if d["medicineId"] == "amlodipine")["status"] == "confirmed"
    with main.db() as conn:
        conn.execute("UPDATE medications SET status='discontinued' WHERE id='atorvastatin'")
        conn.commit()
    assert client.get("/api/home").json()["counts"]["medicines"] == 2


def test_unconfirmed_doses_are_never_called_missed(client):
    late = home_at("23:59")
    assert {d["timeState"] for d in late["doses"]} == {"time_passed"}
    assert {d["status"] for d in late["doses"]} == {"not_yet_confirmed"}
    assert not re.search(r"\bmiss(?:ed)?\b|untaken|skipp|adheren|score", repr(late), re.I)
    early = home_at("00:01")
    assert {d["timeState"] for d in early["doses"]} == {"upcoming"}
    assert early["nextTask"] == {"kind": "dose", "medicineId": "amlodipine", "name": "Amlodipine", "strength": "5 mg", "time": "08:00"}
    assert late["nextTask"] == {"kind": "confirm_earlier", "count": 3}


def test_dashboard_reflects_prescription_confirmation(client):
    activate_sample(client)
    h = client.get("/api/home").json()
    met = next(d for d in h["doses"] if d["medicineId"] == "metformin")
    assert (met["time"], met["instruction"], met["verification"]) == ("20:30", "After dinner", "patient_confirmed")
    assert h["counts"]["medicines"] == 3, "Pantoprazole was rejected; Atorvastatin stays"
    assert h["pendingReviews"] == []
    kinds = [a["kind"] for a in h["activity"]]
    assert "prescription_confirmed" in kinds and "medication_updated" in kinds


def test_pending_review_and_missing_information(client):
    client.post("/api/prescriptions/sample")
    h = client.get("/api/home").json()
    assert len(h["pendingReviews"]) == 1 and h["pendingReviews"][0]["synthetic"]
    assert any(r["kind"] == "review" for r in h["reminders"])
    with main.db() as conn:
        conn.execute("UPDATE medications SET instruction=NULL WHERE id='amlodipine'")
        conn.commit()
    d = next(x for x in client.get("/api/home").json()["doses"] if x["medicineId"] == "amlodipine")
    assert d["missing"] == ["instruction"] and d["complete"], "missing instructions are shown, not guessed"


def test_upcoming_and_absent_appointment(client):
    h = client.get("/api/home").json()
    assert h["appointment"]["doctor"] == "Dr. Anitha Krishnan (synthetic)" and h["appointment"]["time"] is None
    assert any(r["kind"] == "appointment" and r["time"] is None for r in h["reminders"])
    profile = client.get("/api/profile").json()["profile"]
    appts = [{**a, "status": "cancelled"} for a in profile["appointments"]]
    assert client.put("/api/profile/appointments", json={"items": appts}).status_code == 200
    h = client.get("/api/home").json()
    assert h["appointment"] is None and not any(r["kind"] == "appointment" for r in h["reminders"])


def test_recent_activity_labels_source_and_date_type(client):
    activate_sample(client)
    client.post("/api/symptoms", json={"symptom": "Headache", "severity": "mild"})
    r = client.post("/api/chat", json={"message": "What are the side effects of Metformin?", "language": "en-IN"}).json()
    client.post("/api/chat", json={"conversation_id": r["conversation_id"], "action": "confirm", "action_id": r["suggested_actions"][0]["id"],
                                   "language": "en-IN"})
    act = client.get("/api/home").json()["activity"]
    assert len(act) <= 6 and [a["at"] for a in act] == sorted((a["at"] for a in act), reverse=True)
    kinds = {a["kind"]: a for a in act}
    assert {"symptom_recorded", "concern_recorded", "prescription_confirmed", "medication_updated"} <= set(kinds)
    assert kinds["symptom_recorded"]["basis"] == "patient_reported" and kinds["symptom_recorded"]["source"] == "Symptom journal"
    assert kinds["medication_updated"]["dateType"] == "recorded_change_date"
    assert not re.search(r"caus|because|due to", repr(act), re.I)


def test_clean_demo_reset_restores_the_dashboard(client):
    activate_sample(client)
    confirm(client, "amlodipine")
    client.post("/api/reminders/dose:atorvastatin/dismiss")
    client.post("/api/symptoms", json={"symptom": "Headache"})
    assert client.post("/api/demo/reset-all", json={"confirm": True}).status_code == 200
    h = client.get("/api/home").json()
    assert h["counts"] == {"medicines": 3, "scheduledDoses": 3, "confirmedDoses": 0, "notYetConfirmed": 3, "incomplete": 0}
    assert h["activity"] == [] and h["pendingReviews"] == [] and h["dismissedToday"] == 0
    assert next(d for d in h["doses"] if d["medicineId"] == "metformin")["time"] == "13:00"


# --------------------------------------------------------------------------
# Reminders
# --------------------------------------------------------------------------

def test_reminders_come_from_recorded_items_without_duplicates(client):
    h = home_at("12:00")
    ids = [r["id"] for r in h["reminders"]]
    assert len(ids) == len(set(ids))
    assert {r["id"] for r in h["reminders"] if r["kind"] == "dose"} == {"dose:amlodipine", "dose:metformin", "dose:atorvastatin"}
    states = {r["medicineId"]: r["state"] for r in h["reminders"] if r["kind"] == "dose"}
    assert states == {"amlodipine": "time_passed", "metformin": "upcoming", "atorvastatin": "upcoming"}
    assert "push notifications" in h["remindersNotice"] and "does not monitor" in h["remindersNotice"]


def test_dismissing_a_reminder_never_confirms_a_dose(client):
    r = client.post("/api/reminders/dose:metformin/dismiss").json()
    assert "dose:metformin" not in [x["id"] for x in r["reminders"]]
    met = next(d for d in r["doses"] if d["medicineId"] == "metformin")
    assert met["status"] == "not_yet_confirmed" and met["confirmedAt"] is None
    assert client.get("/api/medications").json()["medications"][1]["confirmed_at"] is None
    assert client.post("/api/reminders/dose:metformin/dismiss").status_code == 200, "idempotent"
    for bad in ("../../etc", "dose:x;drop table", "javascript:alert(1)", "other:1"):
        assert client.post(f"/api/reminders/{bad}/dismiss").status_code in (404, 422), bad


def test_confirmed_dose_has_no_reminder(client):
    confirm(client, "metformin")
    assert "dose:metformin" not in [r["id"] for r in client.get("/api/home").json()["reminders"]]


# --------------------------------------------------------------------------
# Patient-reviewed summary
# --------------------------------------------------------------------------

def test_selected_summary_contains_exactly_the_chosen_sections(client):
    activate_sample(client)
    client.post("/api/symptoms", json={"symptom": "Headache"})
    full = client.get("/api/consultation-summary").json()["text"]
    assert "11. Unknown or unverified information" in full and "Not included in this copy" not in full
    part = client.post("/api/consultation-summary/preview", json={"include": ["activeMedications", "awaitingReview"]}).json()
    assert part["included"] == ["activeMedications", "awaitingReview"]
    t = part["text"]
    assert "1. Active medications:" in t and "Metformin 500 mg at 20:30" in t and "[patient-confirmed prescription, not clinician-verified]" in t
    assert "2. Unknown or unverified information" in t and "Allergy status not recorded" in t
    assert "Headache" not in t and "Conditions [recorded]" not in t and "dailymed" not in t
    assert "Not included in this copy" in t and "Patient-reported symptoms" in t.split("Not included in this copy")[1]
    assert "Not a diagnosis" in t
    assert client.post("/api/consultation-summary/preview", json={"include": ["secretNotes"]}).status_code == 422
    nothing = client.post("/api/consultation-summary/preview", json={"include": []}).json()["text"]
    assert "1." not in nothing and "Not included in this copy" in nothing


# --------------------------------------------------------------------------
# Care Circle Lite (synthetic preview)
# --------------------------------------------------------------------------

def test_care_circle_is_synthetic_and_defaults_to_nothing(client):
    o = client.get("/api/care-circle").json()
    assert o["caregiver"]["synthetic"] and "(synthetic)" in o["caregiver"]["name"] and o["default"] == []
    assert not {"phone", "email", "contact", "inviteUrl", "link"} & set(o["caregiver"])
    assert "Nothing is shared, sent or stored" in o["notice"]
    p = client.post("/api/care-circle/preview", json={}).json()
    assert p["included"] == [] and "would see no health information" in p["text"]
    assert "Metformin" not in p["text"] and "Headache" not in p["text"]


def test_care_circle_shows_only_selected_categories_and_entries(client):
    activate_sample(client)
    a = client.post("/api/symptoms", json={"symptom": "Headache"}).json()["entry"]["id"]
    client.post("/api/symptoms", json={"symptom": "Back pain"})
    confirm(client, "amlodipine")
    rx_id = client.get("/api/care-circle").json()["prescriptions"][0]["id"]
    p = client.post("/api/care-circle/preview", json={"include": ["appointments", "symptoms"], "symptomIds": [a]}).json()["text"]
    assert "Upcoming appointment" in p and "Headache" in p and "[patient-reported]" in p
    assert "Back pain" not in p, "only the chosen entry"
    assert "Medication schedule" not in p and "Metformin" not in p and "Dose confirmations" not in p
    p = client.post("/api/care-circle/preview", json={"include": ["schedule", "doseHistory", "prescriptions"], "prescriptionIds": [rx_id]}).json()["text"]
    assert "Metformin 500 mg at 20:30" in p and "[patient-confirmed, not clinician-verified]" in p
    assert "Amlodipine confirmed by the patient" in p and "Headache" not in p and "Upcoming appointment" not in p
    assert "Metformin updated from “Synthetic sample prescription (PDF)”" in p
    p = client.post("/api/care-circle/preview", json={"include": ["symptoms"]}).json()["text"]
    assert "Nothing selected in this category" in p and "Headache" not in p
    assert client.post("/api/care-circle/preview", json={"include": ["everything"]}).status_code == 422
    assert client.post("/api/care-circle/preview", json={"include": [], "shareWith": "x@example.com"}).status_code == 422


def test_care_circle_has_no_sharing_or_sending_routes():
    paths = {r.path for r in app.routes}
    assert {p for p in paths if "care-circle" in p} == {"/api/care-circle", "/api/care-circle/preview"}
    assert not [p for p in paths if re.search(r"invite|share|send|notify|sms|email", p)]


def test_new_screens_never_reach_the_external_provider(client, monkeypatch):
    calls = []

    class Spy(aip.BaseAIProvider):
        name = "gemini"

        def generate(self, request):
            calls.append(request)
            raise aip.ProviderError("unavailable")
    monkeypatch.setattr(aip.AIProviderFactory, "create", classmethod(lambda cls, env=None, hosted=False: Spy()))
    client.get("/api/home")
    client.post("/api/consultation-summary/preview", json={"include": list(chronology.SUMMARY_SECTIONS)})
    client.post("/api/care-circle/preview", json={"include": ["schedule", "summary"]})
    assert calls == []


def test_hosted_visitors_have_separate_dashboards_and_dismissals(tmp_path, monkeypatch):
    monkeypatch.setenv("AARA_HOSTED_DEMO", "1")
    monkeypatch.setenv("AARA_DEMO_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "shared.db"))
    with TestClient(app, base_url="https://testserver") as a, TestClient(app, base_url="https://testserver") as b:
        a.post("/api/confirm", json={"medicine_id": "amlodipine", "explicitly_confirmed": True})
        a.post("/api/reminders/dose:metformin/dismiss")
        assert a.get("/api/home").json()["counts"]["confirmedDoses"] == 1
        hb = b.get("/api/home").json()
        assert hb["counts"]["confirmedDoses"] == 0 and "dose:metformin" in [r["id"] for r in hb["reminders"]]
