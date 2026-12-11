"""Phase 3: persistent personal health memory and profile-aware voice answers."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import conversation as conv
import health_profile as hp
import main
from main import answer, app

IST = ZoneInfo("Asia/Kolkata")
SAT_NOON = datetime(2026, 11, 28, 12, 0, tzinfo=IST)
TODAY = SAT_NOON.date()

Q = {
    "conditions": {"ta-IN": "ஆரா, எனக்கு என்னென்ன உடல்நல பிரச்சனைகள் இருக்கு?", "hi-IN": "आरा, मुझे कौन-कौन सी बीमारियाँ हैं?",
                   "en-IN": "Aara, what health conditions do I have?"},
    "appointments": {"ta-IN": "என்னோட அடுத்த டாக்டர் அப்பாயின்ட்மென்ட் எப்போ?", "hi-IN": "मेरी अगली डॉक्टर अपॉइंटमेंट कब है?",
                     "en-IN": "When is my next doctor appointment?"},
    "allergies": {"ta-IN": "எனக்கு ஏதாவது ஒவ்வாமை இருக்கா?", "hi-IN": "क्या मुझे कोई एलर्जी है?", "en-IN": "Do I have any allergies?"},
    "doctors": {"ta-IN": "என் டாக்டர் யார்?", "hi-IN": "मेरे डॉक्टर कौन हैं?", "en-IN": "Who are my doctors?"},
    "treatments": {"ta-IN": "எனக்கு முன்பு என்ன சிகிச்சை நடந்தது?", "hi-IN": "मेरा पहले क्या इलाज हुआ है?", "en-IN": "Have I been hospitalised before?"},
}
ALL = [(kind, lang) for kind in Q for lang in ("ta-IN", "hi-IN", "en-IN")]
# The synthetic appointment is seeded one week after the day the profile is created.
# A test appointment that is always in the future (a fixed date eventually becomes "past" and is no longer "next").
FUTURE_APPT = (date.today() + __import__("datetime").timedelta(days=30)).isoformat()
SEED_APPT = hp.seed_today() + __import__("datetime").timedelta(days=hp.SEED_APPOINTMENT_OFFSET_DAYS)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "profile.db"))
    with TestClient(app) as c:
        yield c


def ask(client, text, language="en-IN", cid=None):
    r = client.post("/api/ask", json={"text": text, "language": language, "conversationId": cid})
    assert r.status_code == 200, r.text
    return r.json()


def put(client, section, body, status=200):
    r = client.put(f"/api/profile/{section}", json=body)
    assert r.status_code == status, r.text
    return r.json()


# --------------------------------------------------------------------------
# Profile creation, synthetic seed and updates
# --------------------------------------------------------------------------

def test_profile_seeded_with_synthetic_data(client):
    data = client.get("/api/profile").json()
    assert data["synthetic"] is True and data["patientId"] == "meenakshi" and data["fullName"] == "Meenakshi R."
    assert "synthetic" in data["notice"].lower() and "not medical advice" in data["notice"].lower()
    p = data["profile"]
    assert [c["name"] for c in p["conditions"]] == ["Type 2 diabetes", "Hypertension"]
    assert p["allergies"] == {"status": "unknown", "items": []}
    assert all(d["phone"] is None and d["email"] is None for d in p["doctors"]), "no invented doctor contact details"
    assert all("synthetic" in d["name"].lower() for d in p["doctors"])
    assert data["nextAppointment"]["date"] == SEED_APPT.isoformat() and data["nextAppointment"]["time"] is None
    assert set(data["sections"]) == {"about", "conditions", "allergies", "treatments", "doctors", "appointments", "notes"}


def test_single_patient_identity(client):
    put(client, "conditions", {"items": [{"name": "Asthma"}]})
    put(client, "about", {"age": 68})
    patient = client.get("/api/patient").json()
    assert patient["id"] == "meenakshi" and patient["conditions"] == ["Asthma"] and patient["age"] == 68
    assert client.get("/api/medications").json()["patient"]["conditions"] == ["Asthma"]


def test_update_every_section(client):
    put(client, "about", {"age": 67, "dateOfBirth": "1959-04-12", "sex": "female", "phone": "",
                          "emergencyContactName": "Lakshmi R. (synthetic)", "emergencyContactRelation": "Daughter"})
    put(client, "conditions", {"items": [{"id": "cond-diabetes", "name": "Type 2 diabetes", "diagnosedYear": 2015}, {"name": "Osteoarthritis"}]})
    put(client, "allergies", {"status": "known", "items": [{"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"}]})
    put(client, "treatments", {"items": [{"kind": "hospitalization", "description": "Observation for high blood sugar", "date": "2023-06",
                                          "facility": "Synthetic Demo Hospital"}]})
    put(client, "doctors", {"items": [{"name": "Dr. Test (synthetic)", "specialty": "General physician", "email": "clinic@example.org"}]})
    put(client, "appointments", {"items": [{"date": FUTURE_APPT, "time": "10:30", "doctor": "Dr. Test (synthetic)", "purpose": "Review"}]})
    data = put(client, "notes", {"items": [{"date": "2026-11-28", "text": "Prefers morning appointments."}]})
    p = data["profile"]
    assert p["about"]["dateOfBirth"] == "1959-04-12" and p["about"]["phone"] is None  # blank -> not recorded
    assert p["conditions"][0]["diagnosedYear"] == 2015 and p["conditions"][1]["id"].startswith("cond-")
    assert p["allergies"]["items"][0]["substance"] == "Penicillin" and p["allergies"]["items"][0]["id"]
    assert p["treatments"][0]["kind"] == "hospitalization"
    assert data["nextAppointment"]["date"] == FUTURE_APPT
    assert p["notes"][0]["text"] == "Prefers morning appointments."
    assert p["synthetic"] is True


@pytest.mark.parametrize("section,body", [
    ("about", {"age": 200}), ("about", {"dateOfBirth": "1959-02-31"}), ("about", {"favouriteColour": "blue"}),
    ("conditions", {"items": [{"name": ""}]}), ("conditions", [{"name": "x"}]), ("conditions", {"items": [{"name": "a", "id": "x"}, {"name": "b", "id": "x"}]}),
    ("allergies", {"status": "known", "items": []}), ("allergies", {"status": "none_known", "items": [{"substance": "Dust"}]}),
    ("allergies", {"status": "maybe"}), ("treatments", {"items": [{"kind": "surgery", "description": "x"}]}),
    ("treatments", {"items": [{"kind": "treatment", "description": "x", "date": "last year"}]}),
    ("doctors", {"items": [{"name": "Dr X", "email": "not-an-email"}]}),
    ("appointments", {"items": [{"date": "2026-13-01"}]}), ("appointments", {"items": [{"date": "2026-12-01", "time": "25:00"}]}),
    ("notes", {"items": [{"text": "x" * 1001}]}),
])
def test_invalid_updates_rejected_and_nothing_saved(client, section, body):
    before = client.get("/api/profile").json()["profile"]
    put(client, section, body, status=422)
    assert client.get("/api/profile").json()["profile"] == before


def test_unknown_section_404(client):
    put(client, "medications", {"items": []}, status=404)


def test_edited_value_drops_stale_translation(client):
    p = client.get("/api/profile").json()["profile"]
    items = p["conditions"]
    items[0]["name"] = "Type 2 diabetes (diet controlled)"  # edited
    items[1]["name_ta"] = "தவறான மொழிபெயர்ப்பு"              # client-sent translation is ignored
    put(client, "conditions", {"items": items})
    saved = client.get("/api/profile").json()["profile"]["conditions"]
    assert saved[0]["name_ta"] is None and saved[0]["name_hi"] is None
    assert saved[1]["name_ta"] == "உயர் இரத்த அழுத்தம்"
    ta = ask(client, Q["conditions"]["ta-IN"], "ta-IN")["reply"]
    assert "Type 2 diabetes (diet controlled)" in ta and "உயர் இரத்த அழுத்தம்" in ta and "டைப் 2" not in ta


def test_reset_profile_restores_synthetic_seed(client):
    put(client, "conditions", {"items": []})
    data = client.post("/api/profile/reset", json={"confirm": True}).json()
    assert [c["name"] for c in data["profile"]["conditions"]] == ["Type 2 diabetes", "Hypertension"]


# --------------------------------------------------------------------------
# SQLite persistence across restarts
# --------------------------------------------------------------------------

def test_profile_persists_across_restart(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "restart.db"))
    with TestClient(app) as c:
        put(c, "allergies", {"status": "known", "items": [{"substance": "Sulfa drugs"}]})
        put(c, "conditions", {"items": [{"name": "Hypothyroidism"}]})
    with TestClient(app) as c:  # new app lifecycle, same SQLite file: no re-seed over saved data
        p = c.get("/api/profile").json()["profile"]
        assert p["allergies"]["items"][0]["substance"] == "Sulfa drugs"
        assert [x["name"] for x in p["conditions"]] == ["Hypothyroidism"]
        assert "Hypothyroidism" in ask(c, Q["conditions"]["en-IN"])["reply"]


# --------------------------------------------------------------------------
# Voice queries in Tamil, Hindi and English
# --------------------------------------------------------------------------

@pytest.mark.parametrize("kind,lang", ALL)
def test_profile_intents_in_all_languages(client, kind, lang):
    r = ask(client, Q[kind][lang], lang)
    assert r["intent"] == f"profile_{kind}", (kind, lang, r["reply"])
    assert r["conversationId"] is None and r["requiresUserResponse"] is False and r["source"] == "saved health profile"
    assert hp.RECORDED_NOTE[lang[:2]] in r["reply"], "answers are marked as recorded history, not advice"


def test_condition_answers_use_saved_names(client):
    assert "டைப் 2 நீரிழிவு நோய் மற்றும் உயர் இரத்த அழுத்தம்" in ask(client, Q["conditions"]["ta-IN"], "ta-IN")["reply"]
    assert "टाइप 2 डायबिटीज़ और हाई ब्लड प्रेशर (उच्च रक्तचाप)" in ask(client, Q["conditions"]["hi-IN"], "hi-IN")["reply"]
    assert "Type 2 diabetes and Hypertension" in ask(client, Q["conditions"]["en-IN"])["reply"]


def test_appointment_answers(client):
    ta = ask(client, Q["appointments"]["ta-IN"], "ta-IN")["reply"]
    hi = ask(client, Q["appointments"]["hi-IN"], "hi-IN")["reply"]
    en = ask(client, Q["appointments"]["en-IN"])["reply"]
    assert hp.format_date(SEED_APPT.isoformat(), "ta") in ta and "நேரம் பதிவு செய்யப்படவில்லை" in ta
    assert hp.format_date(SEED_APPT.isoformat(), "hi") in hi and "समय दर्ज नहीं है" in hi
    assert hp.format_date(SEED_APPT.isoformat(), "en") in en and "The time has not been recorded." in en
    for text in (ta, hi, en):
        assert "Dr. Anitha Krishnan (synthetic)" in text


def test_appointment_time_spoken_naturally(client):
    put(client, "appointments", {"items": [{"date": FUTURE_APPT, "time": "10:30", "doctor": "Dr. Test", "location": "Clinic"}]})
    hi = ask(client, Q["appointments"]["hi-IN"], "hi-IN")
    assert "सुबह 10:30 बजे (10:30)" in hi["reply"] and "सुबह साढ़े दस बजे" in hi["speech"]
    ta = ask(client, Q["appointments"]["ta-IN"], "ta-IN")
    assert "காலை பத்து மணி முப்பது நிமிடத்துக்கு" in ta["speech"]
    assert "at 10:30 AM" in ask(client, Q["appointments"]["en-IN"])["speech"]


def test_next_appointment_skips_past_and_cancelled():
    profile = hp.default_profile()
    profile["appointments"] = [{"id": "a", "date": "2026-11-01", "status": "scheduled"}, {"id": "b", "date": "2026-12-05", "status": "cancelled"},
                               {"id": "c", "date": "2026-12-20", "time": "09:00", "status": "scheduled"},
                               {"id": "d", "date": "2026-12-20", "time": "08:00", "status": "scheduled"}]
    assert hp.next_appointment(profile, TODAY)["id"] == "d"
    assert hp.next_appointment(profile, date(2026, 12, 21)) is None


# --------------------------------------------------------------------------
# Missing and unknown values: say "not recorded", never invent
# --------------------------------------------------------------------------

@pytest.mark.parametrize("lang,phrase", [("ta-IN", "பதிவு செய்யப்படவில்லை"), ("hi-IN", "दर्ज नहीं है"), ("en-IN", "been recorded")])
def test_empty_sections_say_not_recorded(client, lang, phrase):
    for section in ("conditions", "treatments", "doctors", "appointments"):
        put(client, section, {"items": []})
    for kind in ("conditions", "treatments", "doctors", "appointments"):
        reply = ask(client, Q[kind][lang], lang)["reply"]
        assert phrase in reply, (kind, reply)
        assert "Dr." not in reply and "2026" not in reply and "Type 2" not in reply, "nothing invented"


@pytest.mark.parametrize("status,expected", [
    ("unknown", {"ta-IN": "தெரியவில்லை", "hi-IN": "अज्ञात", "en-IN": "unknown"}),
    ("none_known", {"ta-IN": "தெரிந்த ஒவ்வாமைகள் எதுவும் இல்லை", "hi-IN": "कोई ज्ञात एलर्जी नहीं", "en-IN": "no known allergies"}),
])
def test_allergy_status_unknown_vs_none_known(client, status, expected):
    put(client, "allergies", {"status": status, "items": []})
    for lang, phrase in expected.items():
        assert phrase in ask(client, Q["allergies"][lang], lang)["reply"]


def test_known_allergies_listed_in_every_language(client):
    put(client, "allergies", {"status": "known", "items": [{"substance": "Penicillin", "reaction": "Rash"}]})
    for lang in ("ta-IN", "hi-IN", "en-IN"):
        assert "Penicillin (Rash)" in ask(client, Q["allergies"][lang], lang)["reply"]


def test_doctor_contact_not_invented(client):
    reply = ask(client, Q["doctors"]["en-IN"])["reply"]
    assert "Contact details have not been recorded." in reply and not re.search(r"\d{5,}|@", reply)
    put(client, "doctors", {"items": [{"name": "Dr. Test (synthetic)", "phone": "000-DEMO"}]})
    assert "Contact: 000-DEMO." in ask(client, Q["doctors"]["en-IN"])["reply"]


def test_missing_appointment_fields_named(client):
    put(client, "appointments", {"items": [{"date": FUTURE_APPT}]})
    en = ask(client, Q["appointments"]["en-IN"])["reply"]
    assert "The time, the doctor's name and the place have not been recorded." in en


# --------------------------------------------------------------------------
# Isolation: profile questions never change medicines or conversations
# --------------------------------------------------------------------------

def test_profile_questions_do_not_touch_medications_or_conversations(client):
    before_meds = client.get("/api/medications").json()["medications"]
    for kind, lang in ALL:
        ask(client, Q[kind][lang], lang)
    assert client.get("/api/medications").json()["medications"] == before_meds
    assert client.get("/api/conversations/active").json()["conversation"] is None


def test_hindi_disease_question_is_not_a_symptom_report(client):
    r = ask(client, "आरा, मुझे कौन-कौन सी बीमारियाँ हैं?", "hi-IN")
    assert r["intent"] == "profile_conditions" and r["conversationId"] is None
    assert ask(client, "मैं बीमार महसूस कर रही हूँ", "hi-IN")["conversationStatus"] == "active"  # feeling ill still starts a check
    assert ask(client, "मैं कौन-कौन सी दवाइयाँ ले रही हूँ?", "hi-IN")["intent"] == "medication_list"


def test_profile_question_mid_conversation_keeps_stage(client):
    r = ask(client, "मुझे चक्कर आ रहे हैं", "hi-IN")
    cid = r["conversationId"]
    ask(client, "आधे घंटे से", "hi-IN", cid)
    r = ask(client, Q["appointments"]["hi-IN"], "hi-IN", cid)
    assert r["intent"] == "profile_appointments" and r["conversationStatus"] == "active"
    assert r["conversation"]["stage"] == "ask_red_flags" and r["questionType"] == "red_flags"
    assert hp.format_date(SEED_APPT.isoformat(), "hi") in r["reply"] and r["reply"].endswith(conv.msg("red_flags_dizziness", "hi", main.PATIENT))
    assert ask(client, "नहीं", "hi-IN", cid)["questionType"] == "save_summary"


def test_symptoms_never_change_recorded_conditions_or_allergies(client):
    before = client.get("/api/profile").json()["profile"]
    cid = ask(client, "I feel dizzy")["conversationId"]
    for text in ("since morning", "chest pain"):
        ask(client, text, cid=cid)
    ask(client, "I have a headache")
    after = client.get("/api/profile").json()["profile"]
    assert after == before, "no diagnoses or allergies inferred from symptoms"


def test_profile_update_leaves_active_conversation_intact(client):
    cid = ask(client, "I feel dizzy")["conversationId"]
    put(client, "conditions", {"items": [{"name": "Asthma"}]})
    put(client, "appointments", {"items": []})
    conversation = client.get("/api/conversations/active").json()["conversation"]
    assert conversation["id"] == cid and conversation["stage"] == "ask_onset"
    client.post("/api/demo/reset-conversations")
    assert [c["name"] for c in client.get("/api/profile").json()["profile"]["conditions"]] == ["Asthma"], "demo reset keeps the profile"


# --------------------------------------------------------------------------
# Language switching: one profile, three languages
# --------------------------------------------------------------------------

def test_same_profile_across_languages_and_preference(client):
    put(client, "conditions", {"items": [{"name": "Glaucoma"}]})
    for lang in ("ta-IN", "hi-IN", "en-IN"):
        client.put("/api/patient/preferences", json={"language": lang})
        data = client.get("/api/profile").json()
        assert data["preferredLanguage"] == lang
        assert "Glaucoma" in ask(client, Q["conditions"][lang], lang)["reply"]  # untranslated names are read as recorded


def test_medication_and_symptom_regressions():
    assert answer("When is my next medicine?", "en-IN", SAT_NOON)["intent"] == "next_medication"
    assert answer("मेरी अगली दवाई कब है?", "hi-IN", SAT_NOON)["intent"] == "next_medication"
    assert answer("என் அடுத்த மாத்திரை எப்போ?", "ta-IN", SAT_NOON)["intent"] == "next_medication"
    assert answer("எனக்கு தலைவலிக்குது", "ta-IN", SAT_NOON)["intent"] == "symptom"
    assert answer("I have chest pain", "en-IN", SAT_NOON)["intent"] == "urgent"


def test_profile_patterns_are_single_script_and_folded():
    for _, patterns in hp.PROFILE_INTENTS:
        for p in patterns:
            assert not (re.search("[஀-௿]", p) and re.search("[ऀ-ॿ]", p)), f"mixed Tamil/Devanagari: {p}"
            assert not re.search("[़ँक़-य़]", p), f"unfolded Devanagari: {p}"


# --------------------------------------------------------------------------
# Demo-only reset and data-safety regressions
# --------------------------------------------------------------------------

@pytest.mark.parametrize("body", [None, {}, {"confirm": False}])
def test_reset_requires_explicit_confirmation(client, body):
    put(client, "conditions", {"items": [{"name": "Asthma"}]})
    r = client.post("/api/profile/reset", json=body) if body is not None else client.post("/api/profile/reset")
    assert r.status_code == 400 and "replaces all edited profile data" in r.json()["detail"]
    assert [c["name"] for c in client.get("/api/profile").json()["profile"]["conditions"]] == ["Asthma"], "nothing replaced"


def test_reset_replaces_only_the_profile(client):
    # Edited profile + other patient data that must survive the reset.
    put(client, "allergies", {"status": "known", "items": [{"substance": "Penicillin"}]})
    put(client, "about", {"age": 70})
    client.put("/api/patient/preferences", json={"language": "hi-IN"})
    assert client.post("/api/confirm", json={"medicine_id": "metformin", "explicitly_confirmed": True}).status_code == 200
    cid = ask(client, "I feel dizzy")["conversationId"]
    ask(client, "since morning", cid=cid)
    client.post(f"/api/conversations/{cid}/summary", json={"language": "en-IN"})
    before = {"meds": client.get("/api/medications").json()["medications"], "conv": client.get(f"/api/conversations/{cid}").json(),
              "summaries": client.get("/api/symptom-summaries").json()}

    data = client.post("/api/profile/reset", json={"confirm": True}).json()
    assert data["profile"] == hp.default_profile()
    assert data["profile"]["allergies"] == {"status": "unknown", "items": []}, "restored allergy status stays Unknown"
    assert data["profile"]["about"]["age"] == 67
    assert client.get("/api/medications").json()["medications"] == before["meds"], "confirmations untouched"
    assert client.get(f"/api/conversations/{cid}").json() == before["conv"], "symptom conversation untouched"
    assert client.get("/api/symptom-summaries").json() == before["summaries"], "symptom history untouched"
    assert client.get("/api/patient").json()["language"] == "hi-IN", "language preference untouched"
    assert client.get("/api/conversations/active").json()["conversation"]["id"] == cid


@pytest.mark.parametrize("lang,phrase", [("ta-IN", "நோயாளி பதிவு செய்த"), ("hi-IN", "मरीज़ द्वारा दर्ज"), ("en-IN", "patient-recorded")])
def test_answers_say_patient_recorded_not_clinician_verified(client, lang, phrase):
    not_verified = {"ta-IN": "மருத்துவரால் சரிபார்க்கப்பட்ட தகவலோ", "hi-IN": "डॉक्टर द्वारा सत्यापित जानकारी", "en-IN": "not clinician-verified"}[lang]
    for kind in Q:
        reply = ask(client, Q[kind][lang], lang)
        for text in (reply["reply"], reply["speech"]):
            assert phrase in text and not_verified in text, (kind, lang, text)
    notice = client.get("/api/profile").json()["notice"]
    assert "Patient-recorded" in notice and "Not clinician-verified" in notice


def test_seed_contains_no_real_patient_data_or_contact_numbers():
    import json as _json
    seed = hp.default_profile()
    assert seed["synthetic"] is True
    text = _json.dumps(seed, ensure_ascii=False)
    assert not re.search(r"\d{6,}|\+\d", text), "no phone-number-like digit runs"
    assert "@" not in text, "no email addresses"
    assert seed["about"]["phone"] is None and seed["about"]["emergencyContactPhone"] is None and seed["about"]["dateOfBirth"] is None
    for doctor in seed["doctors"]:
        assert doctor["phone"] is None and doctor["email"] is None and "(synthetic)" in doctor["name"]
    people = [seed["about"]["emergencyContactName"]] + [d["name"] for d in seed["doctors"]] + [a["doctor"] for a in seed["appointments"]]
    assert all("(synthetic)" in name for name in people), "every named person is marked synthetic"
    assert all("synthetic" in (place or "").lower() for place in [d["clinic"] for d in seed["doctors"]] + [a["location"] for a in seed["appointments"]])


def test_seed_appointment_never_goes_stale():
    """Regression: a fixed seed date (3 Dec 2026) silently left the demo with no upcoming appointment."""
    for today in (date(2026, 12, 8), date(2027, 6, 1), date(2030, 1, 1)):
        profile = hp.default_profile(today)
        assert profile["appointments"][0]["date"] == (today + __import__("datetime").timedelta(days=7)).isoformat()
        assert hp.next_appointment(profile, today)["id"] == "appt-diabetes"
