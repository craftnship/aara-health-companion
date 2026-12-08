"""Phase 4: prescription -> review -> confirm -> activate -> voice guidance -> dose tracking."""
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import main
import prescriptions as rx
import schedule
from main import answer, app
from pdf_util import NOTE_PDF

IST = ZoneInfo("Asia/Kolkata")
PDF = NOTE_PDF  # valid PDF without medicine lines
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
TA_BASELINE_NOON = ("வணக்கம் மீனாட்சி அம்மா! இன்று சனிக்கிழமை, உங்கள் அடுத்த மருந்து Metformin 500 mg. அதை மதியம் 1 மணிக்கு (13:00) "
                    "எடுத்துக்கொள்ள வேண்டும். மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள். இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து "
                    "அட்டவணையிலிருந்து எடுக்கப்பட்டது. உங்களை கவனித்துக்கொள்ளுங்கள்!")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "rx.db"))
    monkeypatch.delenv("AARA_UPLOAD_DIR", raising=False)
    with TestClient(app) as c:
        yield c


def upload(client, data=PDF, filename="rx.pdf", ctype="application/pdf", **params):
    return client.post("/api/prescriptions/upload", params={"filename": filename, **params}, content=data, headers={"Content-Type": ctype})


def demo(client):
    return client.post("/api/prescriptions/demo").json()["prescription"]


def item(rxd, name):
    return next(i for i in rxd["items"] if i["name"] == name)


def decide(client, rid, item_id, **body):
    r = client.put(f"/api/prescriptions/{rid}/items/{item_id}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def ready_demo(client):
    """Accept Metformin update, Vitamin D3 add, Atorvastatin stop; reject Pantoprazole (time missing)."""
    d = demo(client)
    for name in ("Metformin", "Vitamin D3", "Atorvastatin"):
        decide(client, d["id"], item(d, name)["id"], decision="accepted")
    return decide(client, d["id"], item(d, "Pantoprazole")["id"], decision="rejected")


def activate(client, d, token=None, confirm=True, ack=True):
    return client.post(f"/api/prescriptions/{d['id']}/activate",
                       json={"confirm": confirm, "planToken": token or d["plan"]["planToken"], "acknowledgeClinicianConfirmation": ack})


def ask(client, text, language="en-IN"):
    return client.post("/api/ask", json={"text": text, "language": language}).json()


def active(client):
    return {m["id"]: m for m in client.get("/api/medications").json()["medications"]}


# --------------------------------------------------------------------------
# Upload and validation
# --------------------------------------------------------------------------

@pytest.mark.parametrize("data,filename,ctype", [(PDF, "rx.pdf", "application/pdf"), (PNG, "scan.png", "image/png"),
                                                 (JPG, "photo.jpg", "image/jpeg"), (JPG, "photo.JPEG", "image/jpeg")])
def test_upload_accepted_types(client, data, filename, ctype):
    r = upload(client, data, filename, ctype, prescribedDate="2026-11-20", clinicianName="Dr. Test (synthetic)")
    assert r.status_code == 200, r.text
    p = r.json()["prescription"]
    assert p["status"] == "draft" and p["verification"] == "unverified" and p["kind"] == "upload" and not p["synthetic"]
    assert p["items"] == [], "no OCR: an upload never produces candidate medicines by itself"
    assert p["prescribedDate"] == "2026-11-20" and p["clinicianName"] == "Dr. Test (synthetic)"
    assert p["file"] == {"name": filename, "contentType": ctype, "sizeBytes": len(data)}
    assert p["plan"]["canActivate"] is False


def test_uploaded_file_stored_safely_and_served_with_safe_headers(client):
    p = upload(client, PDF, "../../etc/passwd.pdf").json()["prescription"]
    assert p["file"]["name"] == "passwd.pdf", "display name is a bare basename"
    upload_dir = Path(main.DB_PATH).parent / "prescriptions"
    stored = list(upload_dir.iterdir())
    assert len(stored) == 1 and re.fullmatch(r"[0-9a-f]{32}\.pdf", stored[0].name), "random server-side name"
    assert stored[0].read_bytes() == PDF
    r = client.get(f"/api/prescriptions/{p['id']}/file")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert client.get(f"/api/prescriptions/{demo(client)['id']}/file").status_code == 404, "the demo has no document"


@pytest.mark.parametrize("data,filename,ctype,status", [
    (PDF, "rx.exe", "application/pdf", 415), (PDF, "rx.gif", "image/gif", 415), (PDF, "noextension", "application/pdf", 415),
    (PDF, "rx.pdf", "image/png", 415), (b"hello, not a pdf", "rx.pdf", "application/pdf", 415), (PNG, "rx.jpg", "image/jpeg", 415),
    (b"", "rx.pdf", "application/pdf", 422), (b"%PDF-" + b"0" * (10 * 1024 * 1024), "big.pdf", "application/pdf", 413),
])
def test_upload_rejections_store_nothing(client, data, filename, ctype, status):
    r = upload(client, data, filename, ctype)
    assert r.status_code == status, r.text
    assert client.get("/api/prescriptions").json()["prescriptions"] == []
    upload_dir = Path(main.DB_PATH).parent / "prescriptions"
    assert not upload_dir.exists() or not any(upload_dir.iterdir())


def test_upload_metadata_validated(client):
    assert upload(client, prescribedDate="27-11-2026").status_code == 422
    assert upload(client, clinicianName="x" * 200).status_code == 422


def test_file_path_guard():
    base = Path("/tmp/does-not-matter")
    for bad in ("../secret.pdf", "/etc/passwd", "abc.pdf", "0" * 32 + ".exe", ""):
        assert rx.file_path(base, bad) is None


# --------------------------------------------------------------------------
# Demo prescription and review
# --------------------------------------------------------------------------

def test_demo_prescription_is_synthetic_draft_with_fixed_candidates(client):
    d = demo(client)
    assert d["synthetic"] and d["kind"] == "demo" and d["status"] == "draft" and d["verification"] == "unverified"
    assert d["clinicianName"] == "Dr. Anitha Krishnan (synthetic)" and d["file"] is None
    assert [(i["action"], i["name"], i["targetMedicineId"]) for i in d["items"]] == [
        ("update", "Metformin", "metformin"), ("add", "Vitamin D3", None), ("add", "Pantoprazole", None), ("discontinue", "Atorvastatin", "atorvastatin")]
    assert all(i["decision"] == "pending" and i["origin"] == "demo_candidate" and "Synthetic demo prescription" in i["source"] for i in d["items"])
    panto = item(d, "Pantoprazole")
    assert panto["time"] is None and panto["instruction"] is None and panto["missing"] == ["time"], "missing data is not invented"
    assert client.post("/api/prescriptions/demo").json()["created"] is False, "an open demo is reused, not duplicated"
    assert len(client.get("/api/prescriptions").json()["prescriptions"]) == 1


def test_nothing_changes_before_activation(client):
    before = active(client)
    d = demo(client)
    for i in d["items"]:
        decide(client, d["id"], i["id"], decision="accepted")
    assert active(client) == before
    assert answer("என் அடுத்த மாத்திரை எப்போ?", "ta-IN", datetime(2026, 11, 28, 12, 0, tzinfo=IST),
                  medications=list(before.values())).get("reply") == TA_BASELINE_NOON


def test_patient_correction_requires_reacceptance_and_drops_translation(client):
    d = demo(client)
    vit = item(d, "Vitamin D3")
    decide(client, d["id"], vit["id"], decision="accepted")
    d = decide(client, d["id"], vit["id"], instruction="After lunch", time="13:30")
    vit = item(d, "Vitamin D3")
    assert vit["corrected"] and vit["decision"] == "pending", "a corrected line must be accepted again"
    assert vit["instruction"] == "After lunch" and vit["instruction_ta"] is None and vit["instruction_hi"] is None
    assert vit["name_ta"] == "வைட்டமின் டி3", "untouched fields keep their recorded translation"


def test_patient_fills_missing_time_explicitly(client):
    d = demo(client)
    panto = item(d, "Pantoprazole")
    d = decide(client, d["id"], panto["id"], decision="accepted")
    assert any(b["code"] == "missing" and b["itemId"] == panto["id"] for b in d["plan"]["blockers"])
    d = decide(client, d["id"], panto["id"], time="07:30")
    assert item(d, "Pantoprazole")["missing"] == []


def test_upload_lines_entered_by_patient(client):
    p = upload(client).json()["prescription"]
    r = client.post(f"/api/prescriptions/{p['id']}/items", json={"name": "Thyroxine (synthetic)", "strength": "50 mcg", "time": "07:00"})
    entered = r.json()["items"][0]
    assert entered["origin"] == "patient_entered" and entered["source"].startswith("Entered by the patient")
    assert entered["instruction"] is None and entered["decision"] == "pending"
    assert client.post(f"/api/prescriptions/{p['id']}/items", json={"name": "X", "time": "7am"}).status_code == 422


# --------------------------------------------------------------------------
# Plan blockers: undecided, missing, duplicates, conflicts
# --------------------------------------------------------------------------

def test_plan_blocks_until_every_line_is_decided(client):
    d = demo(client)
    assert {b["code"] for b in d["plan"]["blockers"]} == {"needs_decision"} and len(d["plan"]["blockers"]) == 4
    assert activate(client, d).status_code == 409


def test_duplicate_active_medicine_is_blocked(client):
    p = upload(client).json()["prescription"]
    r = client.post(f"/api/prescriptions/{p['id']}/items", json={"name": " amlodipine ", "strength": "5 mg", "time": "08:00"}).json()
    r = decide(client, p["id"], r["items"][0]["id"], decision="accepted")
    assert [b["code"] for b in r["plan"]["blockers"]] == ["duplicate"]
    # Turning it into an explicit update of the active medicine with a real change resolves it.
    r = decide(client, p["id"], r["items"][0]["id"], action="update", targetMedicineId="amlodipine", time="09:00",
               instruction="As prescribed; check your verified instructions", decision="accepted")
    assert r["plan"]["canActivate"] and r["plan"]["updates"][0]["changed"] == ["time"], "case-only name difference is not a change"


def test_conflicting_and_unknown_targets_blocked(client):
    p = upload(client).json()["prescription"]
    for body in ({"action": "discontinue", "targetMedicineId": "metformin", "name": "Metformin"},
                 {"action": "update", "targetMedicineId": "metformin", "name": "Metformin", "strength": "500 mg", "time": "21:00"},
                 {"action": "discontinue", "targetMedicineId": "does-not-exist", "name": "Ghost"}):
        client.post(f"/api/prescriptions/{p['id']}/items", json=body)
    d = client.get(f"/api/prescriptions/{p['id']}").json()
    for i in d["items"]:
        d = decide(client, p["id"], i["id"], decision="accepted")
    assert sorted(b["code"] for b in d["plan"]["blockers"]) == ["conflict", "no_target"]


def test_no_change_update_is_classified_unchanged_and_nothing_to_activate_blocked(client):
    p = upload(client).json()["prescription"]
    r = client.post(f"/api/prescriptions/{p['id']}/items", json={"action": "update", "targetMedicineId": "metformin", "name": "Metformin",
                                                                  "strength": "500 mg", "time": "13:00", "instruction": "After lunch"}).json()
    r = decide(client, p["id"], r["items"][0]["id"], decision="accepted")
    # Sprint 2: a line identical to the schedule is an "unchanged medication", not an error; it is never applied.
    assert r["plan"]["classifications"] == [{"itemId": r["items"][0]["id"], "name": "Metformin", "kinds": ["unchanged"]}]
    assert [u["medicineId"] for u in r["plan"]["confirmedUnchanged"]] == ["metformin"]
    assert [b["code"] for b in r["plan"]["blockers"]] == ["nothing_to_activate"]
    r = decide(client, p["id"], r["items"][0]["id"], decision="rejected")
    assert [b["code"] for b in r["plan"]["blockers"]] == ["nothing_to_activate"]


def test_unmentioned_medicines_are_never_discontinued(client):
    d = ready_demo(client)
    assert [u["id"] for u in d["plan"]["unchanged"]] == ["amlodipine"]
    activate(client, d)
    assert active(client)["amlodipine"]["verification"] == "synthetic_verified"


# --------------------------------------------------------------------------
# Activation: explicit, idempotent, history-preserving
# --------------------------------------------------------------------------

def test_activation_requires_confirmation_and_current_plan(client):
    d = ready_demo(client)
    assert activate(client, d, confirm=False).status_code == 400
    assert activate(client, d, token="stale").status_code == 409
    assert set(active(client)) == {"amlodipine", "metformin", "atorvastatin"}, "nothing applied"


def test_activation_applies_reviewed_plan(client):
    d = ready_demo(client)
    plan = d["plan"]
    assert [a["after"]["name"] for a in plan["additions"]] == ["Vitamin D3"]
    assert [(u["medicineId"], u["changed"]) for u in plan["updates"]] == [("metformin", ["time", "instruction"])]
    assert plan["updates"][0]["before"]["time"] == "13:00" and plan["updates"][0]["after"]["time"] == "20:30"
    assert [x["medicineId"] for x in plan["discontinuations"]] == ["atorvastatin"]
    assert [x["name"] for x in plan["rejected"]] == ["Pantoprazole"]
    r = activate(client, d).json()
    res = r["result"]
    assert res["updated"] == ["metformin"] and res["discontinued"] == ["atorvastatin"] and res["unchanged"] == ["amlodipine"]
    assert len(res["added"]) == 1 and res["added"][0].startswith("rx-vitamin-d3-") and res["alreadyActivated"] is False
    assert r["prescription"]["status"] == "activated" and r["prescription"]["verification"] == "patient_confirmed"
    meds = active(client)
    assert set(meds) == {"amlodipine", "metformin", res["added"][0]}
    assert meds["metformin"]["time"] == "20:30" and meds["metformin"]["prescription_id"] == d["id"]
    assert meds[res["added"][0]]["verification"] == "patient_confirmed" and meds[res["added"][0]]["verified"] is False
    stopped = client.get("/api/medications").json()["discontinuedMedications"]
    assert [m["id"] for m in stopped] == ["atorvastatin"] and stopped[0]["discontinued_at"]


def test_repeated_activation_is_idempotent(client):
    d = ready_demo(client)
    first = activate(client, d).json()["result"]
    for _ in range(3):
        again = activate(client, d)
        assert again.status_code == 200 and again.json()["result"]["alreadyActivated"] is True
        assert again.json()["result"]["added"] == first["added"]
    assert len(active(client)) == 3
    with main.db() as conn:
        assert len(schedule.history(conn)) == 3, "each change recorded exactly once"
    assert client.put(f"/api/prescriptions/{d['id']}/items/{d['items'][0]['id']}", json={"decision": "rejected"}).status_code == 409


def test_patient_confirmation_is_never_clinical_verification(client):
    activate(client, ready_demo(client))
    statuses = {p["verification"] for p in client.get("/api/prescriptions").json()["prescriptions"]}
    meds = client.get("/api/medications").json()["medications"]
    assert "clinician_verified" not in statuses | {m["verification"] for m in meds}
    for src in (Path(main.__file__).parent / "prescriptions.py", Path(main.__file__).parent / "schedule.py", Path(main.__file__)):
        assert "clinician_verified" not in src.read_text().replace("never 'clinician_verified'", ""), src.name


def test_dose_history_preserved_through_update_and_discontinuation(client):
    for med in ("metformin", "atorvastatin"):
        assert client.post("/api/confirm", json={"medicine_id": med, "explicitly_confirmed": True}).status_code == 200
    activate(client, ready_demo(client))
    meds = client.get("/api/medications").json()
    assert active(client)["metformin"]["confirmed_at"], "updated medicine keeps today's confirmation (same id)"
    assert meds["discontinuedMedications"][0]["confirmed_at"], "discontinued medicine keeps its confirmation history"
    with main.db() as conn:
        rows = conn.execute("SELECT medicine_id FROM confirmations ORDER BY medicine_id").fetchall()
        assert [r[0] for r in rows] == ["atorvastatin", "metformin"]
        before = schedule.history(conn, "metformin")[0]["before"]
        assert before["time"] == "13:00" and before["verification"] == "synthetic_verified"
    assert client.post("/api/confirm", json={"medicine_id": "atorvastatin", "explicitly_confirmed": True}).status_code == 409


def test_second_prescription_plan_goes_stale_after_first_activation(client):
    d1 = ready_demo(client)
    p2 = upload(client).json()["prescription"]
    r = client.post(f"/api/prescriptions/{p2['id']}/items", json={"action": "discontinue", "targetMedicineId": "amlodipine", "name": "Amlodipine"}).json()
    r = decide(client, p2["id"], r["items"][0]["id"], decision="accepted")
    activate(client, d1)
    assert activate(client, r).status_code == 409, "the reviewed plan no longer matches the schedule"
    fresh = client.get(f"/api/prescriptions/{p2['id']}").json()
    assert activate(client, fresh).status_code == 200
    assert "amlodipine" not in active(client)


def test_repeating_demo_after_activation_flags_duplicate(client):
    activate(client, ready_demo(client))
    d2 = demo(client)
    assert d2["status"] == "draft" and d2["id"] != client.get("/api/prescriptions").json()["prescriptions"][-1]["id"], "a new demo draft"
    d2 = decide(client, d2["id"], item(d2, "Vitamin D3")["id"], decision="accepted")
    assert any(b["code"] == "duplicate" for b in d2["plan"]["blockers"]), "Vitamin D3 is already active"


def test_reject_prescription(client):
    d = demo(client)
    assert client.post(f"/api/prescriptions/{d['id']}/reject", json={}).status_code == 400
    r = client.post(f"/api/prescriptions/{d['id']}/reject", json={"confirm": True}).json()
    assert r["status"] == "rejected" and r["plan"] is None
    assert activate(client, d).status_code == 409
    assert set(active(client)) == {"amlodipine", "metformin", "atorvastatin"}


def test_schedule_persists_across_restart(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "persist.db"))
    with TestClient(app) as c:
        activate(c, ready_demo(c))
    with TestClient(app) as c:
        meds = active(c)
        assert meds["metformin"]["time"] == "20:30" and "atorvastatin" not in meds and len(meds) == 3
        assert c.get("/api/prescriptions").json()["prescriptions"][0]["status"] == "activated"


# --------------------------------------------------------------------------
# Voice responses use the active schedule (no hard-coded demo answers)
# --------------------------------------------------------------------------

def test_voice_uses_active_schedule_in_all_languages(client, monkeypatch):
    activate(client, ready_demo(client))
    monkeypatch.setattr(main, "datetime", _FixedDatetime)  # 12:00 on Saturday
    en = ask(client, "When is my next medicine?")
    assert en["medicine_id"] == "metformin" and "Metformin 500 mg at 20:30 today" in en["reply"] and "After dinner." in en["reply"]
    assert "not been verified by a clinician" in en["reply"] and "verified synthetic demo schedule" not in en["reply"]
    hi = ask(client, "मेरी अगली दवाई कब है?", "hi-IN")
    assert "रात 8:30 बजे (20:30)" in hi["reply"] and "रात साढ़े आठ बजे" in hi["speech"] and "डॉक्टर ने इसे सत्यापित नहीं किया है" in hi["reply"]
    ta = ask(client, "என் அடுத்த மாத்திரை எப்போ?", "ta-IN")
    assert "இரவு 8:30 மணிக்கு (20:30)" in ta["reply"] and "இரவு எட்டு மணி முப்பது நிமிடத்துக்கு" in ta["speech"]
    assert "மருத்துவர் இதைச் சரிபார்க்கவில்லை" in ta["reply"]


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 11, 28, 12, 0, tzinfo=tz or IST)


@pytest.mark.parametrize("lang,q,tag", [
    ("en-IN", "Which medicines am I taking today?", "(patient-confirmed, not clinician-verified)"),
    ("en-IN", "What are today's medicines?", "(patient-confirmed, not clinician-verified)"),
    ("hi-IN", "मैं कौन-कौन सी दवाइयाँ ले रही हूँ?", "(आपके द्वारा पुष्टि; डॉक्टर द्वारा सत्यापित नहीं)"),
    ("hi-IN", "आज की दवाइयाँ बताइए", "(आपके द्वारा पुष्टि; डॉक्टर द्वारा सत्यापित नहीं)"),
    ("ta-IN", "இன்றைய மருந்துகள் என்ன?", "(நீங்கள் உறுதிப்படுத்தியது; மருத்துவர் சரிபார்க்கவில்லை)"),
])
def test_medicine_list_reflects_activation(client, lang, q, tag):
    activate(client, ready_demo(client))
    r = ask(client, q, lang)
    assert r["intent"] == "medication_list"
    assert [m["name"] for m in r["medications"]] == ["Amlodipine", "Vitamin D3", "Metformin"]
    assert "Atorvastatin" not in r["reply"] and "Pantoprazole" not in r["reply"]
    assert f"Vitamin D3 1000 IU" in r["reply"] and tag in r["reply"]
    assert r["reply"].count(tag) == 2, "only the two prescription medicines are tagged"


@pytest.mark.parametrize("lang,q,expect", [
    ("en-IN", "When should I take Vitamin D3?", "Take Vitamin D3 1000 IU daily at 09:00. After breakfast."),
    ("hi-IN", "विटामिन डी3 कब लेनी है?", "Vitamin D3 1000 IU रोज़ सुबह 9 बजे (09:00) लेनी है। सुबह के नाश्ते के बाद लीजिए।"),
    ("ta-IN", "வைட்டமின் டி3 எப்போ?", "Vitamin D3 1000 IU மருந்தை தினமும் காலை 9 மணிக்கு (09:00) எடுத்துக்கொள்ள வேண்டும். காலை உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்."),
])
def test_timing_and_instruction_for_named_medicine(client, lang, q, expect):
    activate(client, ready_demo(client))
    r = ask(client, q, lang)
    assert r["intent"] == "medication_detail" and expect in r["reply"]
    assert "1000 यूनिट" in r["speech"] if lang == "hi-IN" else True


def test_discontinued_medicine_question_is_not_advice(client):
    activate(client, ready_demo(client))
    r = ask(client, "When should I take Atorvastatin?")
    assert r["intent"] == "medication_detail" and "no longer in your active schedule" in r["reply"] and "ask your doctor" in r["reply"]
    assert ask(client, "Should I stop Metformin?")["intent"] == "medication_safety"


def test_patient_entered_medicine_answered_from_database(client):
    p = upload(client).json()["prescription"]
    r = client.post(f"/api/prescriptions/{p['id']}/items", json={"name": "Thyroxine (synthetic)", "strength": "50 mcg", "time": "07:00"}).json()
    r = decide(client, p["id"], r["items"][0]["id"], decision="accepted")
    activate(client, r)
    en = ask(client, "When should I take Thyroxine?")
    assert "Take Thyroxine (synthetic) 50 mcg daily at 07:00. Instructions not recorded." in en["reply"]
    hi = ask(client, "Thyroxine कब लेनी है?", "hi-IN")
    assert "50 माइक्रोग्राम" in hi["speech"] and "निर्देश दर्ज नहीं हैं।" in hi["reply"]


def test_voice_dose_claim_still_needs_the_button(client):
    activate(client, ready_demo(client))
    assert ask(client, "मैंने Vitamin D3 ले ली", "hi-IN")["intent"] == "confirm_request"
    assert all(m["confirmed_at"] is None for m in active(client).values())


def test_answers_never_advise_starting_stopping_or_changing(client):
    activate(client, ready_demo(client))
    for lang, q in [("en-IN", "Which medicines am I taking?"), ("en-IN", "When should I take Vitamin D3?"), ("en-IN", "When is my next medicine?"),
                    ("en-IN", "When should I take Atorvastatin?")]:
        reply = ask(client, q, lang)["reply"].lower()
        assert not re.search(r"\b(?:start|stop|increase|reduce|double|skip) (?:taking|your|the)\b", reply), reply


# --------------------------------------------------------------------------
# Demo reset and isolation from profile / conversations
# --------------------------------------------------------------------------

def test_demo_reset_requires_confirmation_and_restores_baseline(client):
    client.post("/api/confirm", json={"medicine_id": "metformin", "explicitly_confirmed": True})
    upload(client)
    activate(client, ready_demo(client))
    assert client.post("/api/demo/reset-medications", json={}).status_code == 400
    r = client.post("/api/demo/reset-medications", json={"confirm": True}).json()
    assert r == {"status": "reset", "prescriptionsRemoved": 2}
    meds = active(client)
    assert set(meds) == {"amlodipine", "metformin", "atorvastatin"} and meds["metformin"]["time"] == "13:00"
    assert meds["metformin"]["confirmed_at"], "dose confirmations are kept"
    assert client.get("/api/prescriptions").json()["prescriptions"] == []
    assert not any((Path(main.DB_PATH).parent / "prescriptions").iterdir()), "uploaded files removed"


def test_activation_leaves_profile_and_conversations_untouched(client):
    client.put("/api/profile/conditions", json={"items": [{"name": "Asthma"}]})
    cid = ask(client, "I feel dizzy")["conversationId"]
    profile = client.get("/api/profile").json()["profile"]
    activate(client, ready_demo(client))
    assert client.get("/api/profile").json()["profile"] == profile
    conv = client.get("/api/conversations/active").json()["conversation"]
    assert conv["id"] == cid and conv["stage"] == "ask_onset"
    r = client.post("/api/ask", json={"text": "When should I take Vitamin D3?", "language": "en-IN", "conversationId": cid}).json()
    assert r["intent"] == "medication_detail" and r["conversationStatus"] == "active" and r["questionType"] == "onset"


def test_upload_dir_is_next_to_database(client):
    assert main._upload_dir() == Path(main.DB_PATH).parent / "prescriptions"


def test_baseline_regression_without_prescriptions(client):
    assert set(active(client)) == {"amlodipine", "metformin", "atorvastatin"}
    assert client.get("/api/health").json()["demoData"]["activeMedications"] == 3
    r = ask(client, "என் அடுத்த மாத்திரை எப்போ?", "ta-IN")
    assert r["intent"] == "next_medication" and "இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணையிலிருந்து எடுக்கப்பட்டது." in r["reply"]


def test_mid_conversation_safety_and_onset_answers_unaffected(client):
    cid = ask(client, "I feel dizzy")["conversationId"]
    r = client.post("/api/ask", json={"text": "Should I stop Metformin?", "language": "en-IN", "conversationId": cid}).json()
    assert "can't tell you what is causing" in r["reply"] and r["questionType"] == "onset", "safety reply, not a timing answer"
    ta = ask(client, "எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு", "ta-IN")
    r = client.post("/api/ask", json={"text": "எப்போ ஆரம்பிச்சது தெரியல, ஒரு மணி நேரம் இருக்கும்", "language": "ta-IN",
                                      "conversationId": ta["conversationId"]}).json()
    assert r["questionType"] == "red_flags", "an onset answer containing எப்போ is still an answer"


def test_activation_requires_clinician_confirmation_acknowledgement(client):
    d = ready_demo(client)
    r = activate(client, d, ack=False)
    assert r.status_code == 400 and "prescribing clinician" in r.json()["detail"]
    assert set(active(client)) == {"amlodipine", "metformin", "atorvastatin"}, "nothing applied without the acknowledgement"
    res = activate(client, d).json()["result"]
    assert res["clinicianConfirmationAcknowledged"] is True and res["synthetic"] is True
    assert res["verification"] == "patient_confirmed", "acknowledgement does not turn into clinician verification"
