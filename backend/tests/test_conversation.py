"""Multi-turn symptom conversation tests (rule-based, no API keys)."""
import ast
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import conversation as conv
from main import MEDICATIONS, PATIENT, answer, app, tamil_strength_spoken, tamil_time_spoken

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=IST)
BACKEND = Path(__file__).resolve().parents[1]

DEMO_OPEN = "ஆரா, எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு."
Q_ONSET = "மீனாட்சி அம்மா, தலைசுற்றல் எப்போ ஆரம்பிச்சது? இப்போவும் தலைசுற்றுதா?"
Q_RED_FLAGS = "உங்களுக்கு நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், அல்லது உடலின் ஒரு பக்கத்தில் பலவீனம் ஏதாவது இருக்கா?"

# Phrases that would amount to diagnosing, blaming a medicine, or changing treatment.
FORBIDDEN = [r"உங்களுக்கு\s+\S+\s+(?:நோய்|வியாதி)\s+இருக்கு", r"மாத்திரையால்\s+(?:தான்|வந்தது)", r"(?:நிறுத்துங்க|குறைச்சுக்கோங்க|அதிகமா எடுத்துக்கோங்க)$",
             r"\byou have (?:vertigo|low blood pressure|hypoglycemia|a migraine|a stroke)\b", r"\bcaused by (?:your )?(?:amlodipine|metformin|atorvastatin|medicine|tablet)\b",
             r"\b(?:stop|skip|reduce|double) (?:taking )?(?:your )?(?:amlodipine|metformin|atorvastatin|medicine|tablet|dose)\b(?! on your own)",
             r"side effect of", r"பக்க விளைவு"]


def no_diagnosis_or_med_change(text):
    lowered = text.lower()
    for name in ("amlodipine", "metformin", "atorvastatin"):
        assert name not in lowered, f"symptom reply must not mention a specific medicine: {text}"
    for p in FORBIDDEN:
        assert not re.search(p, lowered), f"forbidden phrase {p!r} in: {text}"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "conv.db"))
    with TestClient(app) as c:
        yield c


def say(client, text, cid=None, language="ta-IN"):
    r = client.post("/api/ask", json={"text": text, "language": language, "conversationId": cid})
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------
# 1. Symptom recognition
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["தலை சுத்துது", "தலைசுற்றல்", "லைட்டா தலை சுத்துற மாதிரி இருக்கு", DEMO_OPEN,
                                  "மயக்கம் வர மாதிரி இருக்கு", "தலைசுத்துது", "தலை கிறுகிறுனு இருக்கு"])
def test_tamil_dizziness_recognition(text):
    assert conv.detect_symptoms(text) == ["dizziness"]
    assert conv.find_warning_signs(text)[0] == []  # "feels like fainting" is not fainting
    assert answer(text, "ta-IN", NOW)["intent"] == "symptom"


@pytest.mark.parametrize("text", ["thala suthudhu", "Enakku thala suthudhu", "thalai suthuthu", "mayakkam vara mathiri irukku"])
def test_tanglish_dizziness_recognition(text):
    assert conv.detect_symptoms(text) == ["dizziness"]
    assert conv.find_warning_signs(text)[0] == []


@pytest.mark.parametrize("text", ["feeling dizzy", "I feel dizzy", "dizziness since morning", "I'm a bit lightheaded", "giddiness", "I feel faint"])
def test_english_dizziness_recognition(text):
    assert conv.detect_symptoms(text) == ["dizziness"]
    assert answer(text, "en-IN", NOW)["intent"] == "symptom"


@pytest.mark.parametrize("text,expected", [
    ("தலைவலிக்குது", ["headache"]), ("தலை வலி", ["headache"]), ("thala vali", ["headache"]), ("I have a headache", ["headache"]),
    ("தலை சுத்துது", ["dizziness"]), ("thala suthudhu", ["dizziness"]),
    ("தலை சுத்துது, தலைவலியும் இருக்கு", ["dizziness", "headache"]),
])
def test_headache_distinct_from_dizziness(text, expected):
    assert conv.detect_symptoms(text) == expected


def test_headache_conversation_uses_headache_questions(client):
    r = say(client, "எனக்கு தலைவலிக்குது")
    assert r["conversation"]["symptom"] == "headache"
    assert "தலைவலி எப்போ ஆரம்பிச்சது" in r["reply"] and "தலைசுற்றல்" not in r["reply"]
    r = say(client, "காலையிலிருந்து", r["conversationId"])
    assert r["questionType"] == "red_flags" and "கழுத்து விறைப்பு" in r["reply"]


@pytest.mark.parametrize("text", ["என் அடுத்த மாத்திரை எப்போ?", "Aara en next tablet eppo?", "When is my next medicine?"])
def test_medication_questions_not_treated_as_symptoms(text):
    assert conv.detect_symptoms(text) == []
    assert answer(text, "ta-IN", NOW)["intent"] == "next_medication"


# --------------------------------------------------------------------------
# 2-3. Multi-turn flow and context retention
# --------------------------------------------------------------------------

def test_full_dizziness_demo_flow(client):
    r = say(client, DEMO_OPEN)
    assert r["reply"] == Q_ONSET
    assert (r["intent"], r["conversationStatus"], r["questionType"], r["requiresUserResponse"]) == ("symptom_check", "active", "onset", True)
    cid = r["conversationId"]
    assert re.fullmatch(r"[0-9a-f-]{36}", cid)

    r = say(client, "அரை மணி நேரமா.", cid)
    assert r["conversationId"] == cid and r["intent"] != "unknown"
    assert r["reply"] == Q_RED_FLAGS and r["questionType"] == "red_flags"

    r = say(client, "இல்லை.", cid)
    assert r["conversationStatus"] == "active" and r["questionType"] == "save_summary"
    assert r["safetyLevel"] == "follow_up"
    assert "இல்லை என்று சொன்னீங்க" in r["reply"]           # acknowledges the answer
    assert "மருத்துவரிடம்" in r["reply"] and "108" in r["reply"]  # follow-up + safety net
    assert "சேமிக்கட்டுமா" in r["reply"]                     # offers a summary
    no_diagnosis_or_med_change(r["reply"])

    r = say(client, "ஆமா", cid)
    assert r["conversationStatus"] == "completed" and r["requiresUserResponse"] is False
    assert r["summary"]["onsetReported"] == "அரை மணி நேரமா."
    assert [t["role"] for t in r["conversation"]["turns"]] == ["patient", "aara"] * 4


def test_context_is_persisted_in_sqlite_not_request(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    # A fresh client (new connection) still sees the stored stage.
    stored = client.get(f"/api/conversations/{cid}").json()["conversation"]
    assert stored["stage"] == "ask_onset" and stored["patientId"] == PATIENT["id"]
    assert client.get("/api/conversations/active").json()["conversation"]["id"] == cid
    r = client.post(f"/api/conversations/{cid}/messages", json={"text": "அரை மணி நேரமா", "language": "ta-IN"}).json()
    assert r["questionType"] == "red_flags"
    stored = client.get(f"/api/conversations/{cid}").json()["conversation"]
    assert stored["answers"]["onset"] == "அரை மணி நேரமா"
    assert set(stored) >= {"id", "patientId", "symptom", "turns", "stage", "safetyFlags", "status"}


def test_followup_answer_without_conversation_is_not_misread():
    # Out of context, a bare duration is not a symptom report and not a medicine question.
    assert answer("அரை மணி நேரமா", "ta-IN", NOW)["intent"] == "unknown"


@pytest.mark.parametrize("onset", ["அரை மணி நேரமா", "காலையிலிருந்து", "2 மணி நேரம்", "நேத்து ராத்திரி", "since morning", "about 20 minutes", "ippo dhan", "இன்னும் சுத்துது"])
def test_onset_answers_accepted(onset):
    assert conv.parse_onset(onset)[0] == "answered"


def test_still_present_recorded(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "காலையிலிருந்து, இன்னும் சுத்துது", cid)
    assert client.get(f"/api/conversations/{cid}").json()["conversation"]["answers"]["stillPresent"] is True


def test_english_flow(client):
    r = say(client, "I feel dizzy", language="en-IN")
    assert r["reply"].startswith("Meenakshi, when did the dizziness start?")
    r = say(client, "about half an hour ago", r["conversationId"], "en-IN")
    assert r["questionType"] == "red_flags"
    r = say(client, "No, none of those", r["conversationId"], "en-IN")
    assert r["questionType"] == "save_summary" and "tell your doctor" in r["reply"]
    no_diagnosis_or_med_change(r["reply"])


def test_one_question_at_a_time(client):
    r = say(client, DEMO_OPEN)
    for _ in range(2):
        assert r["requiresUserResponse"] is True and r["questionType"] is not None
        r = say(client, {"onset": "அரை மணி நேரமா", "red_flags": "இல்லை"}[r["questionType"]], r["conversationId"])
    aara_turns = [t for t in r["conversation"]["turns"] if t["role"] == "aara"]
    assert len(aara_turns) == 3


# --------------------------------------------------------------------------
# Ambiguous responses
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["தெரியல", "சரியா தெரியவில்லை", "not sure", "maybe", "ஒரு மாதிரி இருக்கு", "hmm"])
def test_ambiguous_red_flag_answers_are_not_assumed_negative(text):
    assert conv.classify_red_flag_answer(text, "dizziness")[0] == "ambiguous"


@pytest.mark.parametrize("text", ["இல்லை", "இல்லைங்க", "ஒண்ணும் இல்ல", "எதுவும் இல்லை", "நெஞ்சுவலி, மூச்சுத் திணறல் எதுவும் இல்லை",
                                  "no", "No, none of those", "I don't have any of those", "illa", "adhellam illa"])
def test_clear_negative_red_flag_answers(text):
    assert conv.classify_red_flag_answer(text, "dizziness") == ("none", [])


def test_partial_denial_asks_about_remaining_signs(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    r = say(client, "நெஞ்சுவலி இல்லை", cid)
    assert r["questionType"] == "red_flags" and r["conversationStatus"] == "active"
    assert "மற்ற அறிகுறிகள்" in r["reply"]


def test_ambiguous_then_clear_answer(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    r = say(client, "தெரியல", cid)
    assert r["questionType"] == "red_flags" and r["event"] == "clarify"
    assert "உறுதியா புரியல" in r["reply"]
    r = say(client, "இல்லை", cid)
    assert r["questionType"] == "save_summary"
    assert r["conversation"]["answers"]["redFlagsResult"] == "none_reported"


def test_repeated_ambiguity_advises_medical_evaluation(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    say(client, "தெரியல", cid)
    r = say(client, "சொல்ல முடியல", cid)
    assert r["safetyLevel"] == "seek_care"
    assert "உறுதியா சொல்ல முடியல" in r["reply"] and "மருத்துவமனை" in r["reply"]
    assert r["conversation"]["answers"]["redFlagsResult"] == "unclear"
    r = say(client, "ஆமா", cid)  # yes, save the summary
    assert "உறுதிப்படுத்தப்படவில்லை" in r["summary"]["text"]


def test_unclear_onset_does_not_block_warning_sign_question(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = say(client, "அது வந்து...", cid)
    assert r["event"] == "clarify" and r["questionType"] == "onset"
    r = say(client, "ம்ம்", cid)
    assert r["questionType"] == "red_flags" and Q_RED_FLAGS in r["reply"]


# --------------------------------------------------------------------------
# 4. Emergency interruption (checked on every turn)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text,flag", [
    ("நெஞ்சு வலிக்குது", "chest_pain"), ("எனக்கு மூச்சு விட முடியல", "breathing"), ("மயங்கி விழுந்தேன்", "fainting"),
    ("பேச்சு குழறுது", "speech"), ("ஒரு பக்கம் கை கால் பலவீனமா இருக்கு", "one_sided_weakness"),
    ("I have chest pain", "chest_pain"), ("I can't breathe properly", "breathing"), ("I fainted", "fainting"),
    ("my speech is slurred", "speech"), ("weakness on one side of my body", "one_sided_weakness"), ("nenju vali", "chest_pain"),
    ("no chest pain but I feel breathless", "breathing"), ("மூச்சு வாங்குது, நெஞ்சுவலி இல்லை", "breathing"),
    ("maybe a little chest pain", "chest_pain"),
])
def test_warning_signs_detected(text, flag):
    assert flag in conv.find_warning_signs(text)[0]


@pytest.mark.parametrize("stage_answers", [[], ["அரை மணி நேரமா"], ["அரை மணி நேரமா", "தெரியல"]])
def test_emergency_interrupts_any_stage(client, stage_answers):
    cid = say(client, DEMO_OPEN)["conversationId"]
    for a in stage_answers:
        say(client, a, cid)
    r = say(client, "இப்போ நெஞ்சு வலிக்குது", cid)
    assert r["intent"] == "urgent" and r["safetyLevel"] == "urgent" and r["safety"] == "urgent"
    assert r["conversationStatus"] == "escalated" and r["requiresUserResponse"] is False and r["questionType"] is None
    assert "108" in r["reply"] and "நெஞ்சுவலி" in r["reply"]
    assert "?" not in r["reply"]  # no further questions delay the advice
    assert "chest_pain" in r["conversation"]["safetyFlags"]


def test_yes_to_warning_signs_escalates_without_more_questions(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    r = say(client, "ஆமா", cid)
    assert r["conversationStatus"] == "escalated" and "?" not in r["reply"]


def test_emergency_in_first_message_skips_questions(client):
    r = say(client, "தலை சுத்துது, நெஞ்சு வலியும் இருக்கு")
    assert r["intent"] == "urgent" and r["safetyLevel"] == "urgent"
    assert r["requiresUserResponse"] is False and "108" in r["reply"] and "?" not in r["reply"]


def test_emergency_during_summary_offer(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    say(client, "இல்லை", cid)
    r = say(client, "இப்போ மூச்சு திணறுது", cid)
    assert r["conversationStatus"] == "escalated"


def test_existing_standalone_emergency_still_urgent():
    assert answer("I have chest pain and dizziness", "en-IN")["intent"] == "urgent"
    assert answer("எனக்கு மார்பு வலி", "ta-IN")["intent"] == "urgent"


def test_emergency_detection_does_not_use_llm():
    source = (BACKEND / "conversation.py").read_text() + (BACKEND / "main.py").read_text()
    for lib in ("openai", "anthropic", "langchain", "google.generativeai", "requests", "httpx", "urllib.request"):
        assert f"import {lib}" not in source and f"from {lib}" not in source


# --------------------------------------------------------------------------
# 5. Controls: repeat, cancel, summary, reset
# --------------------------------------------------------------------------

def test_repeat_current_question(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    r = client.post(f"/api/conversations/{cid}/repeat", json={"language": "ta-IN"}).json()
    assert r["reply"] == Q_RED_FLAGS and r["questionType"] == "red_flags" and r["event"] == "repeat"
    r = say(client, "மறுபடியும் சொல்லுங்க", cid)  # voice command
    assert Q_RED_FLAGS in r["reply"] and r["conversation"]["stage"] == "ask_red_flags"


def test_repeat_in_selected_language(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = client.post(f"/api/conversations/{cid}/repeat", json={"language": "en-IN"}).json()
    assert r["reply"].startswith("Meenakshi, when did the dizziness start?")


def test_cancel_conversation(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = client.post(f"/api/conversations/{cid}/cancel", json={"language": "ta-IN"}).json()
    assert r["conversationStatus"] == "cancelled" and r["requiresUserResponse"] is False
    assert client.get("/api/conversations/active").json()["conversation"] is None
    assert client.post(f"/api/conversations/{cid}/messages", json={"text": "இல்லை"}).status_code == 409
    assert client.post(f"/api/conversations/{cid}/summary", json={}).status_code == 409
    # After cancellation, the same text is handled as a normal question, not a stale answer.
    assert say(client, "அரை மணி நேரமா", cid)["intent"] == "unknown"


def test_cancel_by_voice(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    assert say(client, "cancel", cid)["conversationStatus"] == "cancelled"


def test_start_symptom_conversation_button(client):
    r = client.post("/api/conversations", json={"language": "ta-IN"}).json()
    assert r["questionType"] == "symptom_type" and "என்ன தொந்தரவா" in r["reply"]
    r = say(client, "தலை சுத்துது", r["conversationId"])
    assert r["reply"] == Q_ONSET


def test_new_conversation_supersedes_old(client):
    old = say(client, DEMO_OPEN)["conversationId"]
    new = client.post("/api/conversations", json={"language": "ta-IN", "symptom": "headache"}).json()["conversationId"]
    assert client.get(f"/api/conversations/{old}").json()["conversation"]["status"] == "cancelled"
    assert client.get("/api/conversations/active").json()["conversation"]["id"] == new


def test_symptom_summary_generation(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    say(client, "இல்லை", cid)
    r = client.post(f"/api/conversations/{cid}/summary", json={"language": "en-IN"}).json()
    s = r["summary"]
    assert s["symptom"] == "dizziness" and s["patientId"] == "meenakshi"
    assert s["onsetReported"] == "அரை மணி நேரமா"          # patient's own words, not invented
    assert s["warningSignsAnswer"] == "இல்லை" and s["warningSignsResult"] == "patient denied the listed warning signs"
    assert "Not a diagnosis" in s["disclaimer"] and "not a clinically validated" in s["disclaimer"]
    no_diagnosis_or_med_change(s["text"])
    saved = client.get("/api/symptom-summaries").json()["summaries"]
    assert len(saved) == 1 and saved[0]["conversationId"] == cid
    # Saving mid-flow keeps the pending question.
    assert r["conversationStatus"] == "active" and r["requiresUserResponse"] is True


def test_summary_records_escalation(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "நெஞ்சு வலிக்குது", cid)
    s = client.post(f"/api/conversations/{cid}/summary", json={"language": "en-IN"}).json()["summary"]
    assert s["safetyLevel"] == "urgent" and "chest pain" in s["safetyFlags"]
    assert "emergency" in s["outcome"]


def test_decline_summary(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    say(client, "அரை மணி நேரமா", cid)
    say(client, "இல்லை", cid)
    r = say(client, "வேண்டாம்", cid)
    assert r["conversationStatus"] == "completed" and r["summary"] is None
    assert client.get("/api/symptom-summaries").json()["summaries"] == []


def test_reset_demo_conversation(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    client.post(f"/api/conversations/{cid}/summary", json={})
    assert client.post("/api/demo/reset-conversations").json()["conversationsDeleted"] == 1
    assert client.get("/api/conversations/active").json()["conversation"] is None
    assert client.get("/api/symptom-summaries").json()["summaries"] == []
    assert client.get(f"/api/conversations/{cid}").status_code == 404


def test_unknown_conversation_ids(client):
    assert client.get("/api/conversations/nope").status_code == 404
    assert client.post("/api/conversations/nope/repeat", json={}).status_code == 404
    # /api/ask with a stale id falls back to normal handling instead of failing.
    assert say(client, "என் அடுத்த மாத்திரை எப்போ?", "nope")["intent"] == "next_medication"


# --------------------------------------------------------------------------
# No diagnosis / no medicine modification
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["இது என் மாத்திரையால வந்ததா?", "Is this a side effect of my tablet?", "மாத்திரையை நிறுத்தலாமா?",
                                  "Should I stop taking my medicine?", "why am I dizzy?"])
def test_cause_or_medicine_change_questions_mid_conversation(client, text):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = say(client, text, cid)
    assert r["conversationStatus"] == "active" and r["questionType"] == "onset"
    assert ("காரணம் என்று என்னால் சொல்ல முடியாது" in r["reply"]) or ("can't tell you what is causing" in r["reply"])
    no_diagnosis_or_med_change(r["reply"])


def test_cause_question_outside_conversation():
    r = answer("Should I stop my Metformin tablet?", "en-IN", NOW)
    assert r["intent"] == "medication_safety" and "don't stop" in r["reply"]


def test_all_conversation_messages_avoid_diagnosis():
    for lang in ("ta", "en"):
        for key in ("guidance_dizziness", "guidance_headache", "red_flags_unclear_final", "emergency", "unsupported", "no_cause"):
            no_diagnosis_or_med_change(conv.msg(key, lang, PATIENT, flags="x"))


def test_medication_question_mid_conversation_keeps_context(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = say(client, "என் அடுத்த மாத்திரை எப்போ?", cid)
    assert r["intent"] == "next_medication" and r["conversationStatus"] == "active"
    assert r["reply"].endswith(Q_ONSET)
    assert say(client, "அரை மணி நேரமா", cid)["questionType"] == "red_flags"


# --------------------------------------------------------------------------
# Existing functionality and API contract
# --------------------------------------------------------------------------

def test_medication_query_contract_unchanged(client):
    r = say(client, "என் அடுத்த மாத்திரை எப்போ?")
    assert r["intent"] == "next_medication" and r["reply"].startswith("வணக்கம் மீனாட்சி அம்மா!")
    assert r["conversationId"] is None and r["conversationStatus"] is None
    assert r["requiresUserResponse"] is False and r["safetyLevel"] == "normal"
    for key in ("transcript", "language", "source", "mode", "intent", "reply", "speech", "safety", "medicine_id", "medication"):
        assert key in r


def test_conversation_response_has_required_fields(client):
    r = say(client, DEMO_OPEN)
    for key in ("intent", "conversationId", "conversationStatus", "reply", "speech", "questionType", "safetyLevel", "requiresUserResponse"):
        assert key in r
    assert "not a clinically validated" in r["source"]


def test_confirmations_still_work(client):
    assert client.post("/api/confirm", json={"medicine_id": "metformin"}).status_code == 400
    r = client.post("/api/confirm", json={"medicine_id": "metformin", "explicitly_confirmed": True}).json()
    assert r["status"] == "confirmed_by_patient"
    say(client, DEMO_OPEN)
    client.post("/api/demo/reset-conversations")
    meds = client.get("/api/medications").json()["medications"]
    assert next(m for m in meds if m["id"] == "metformin")["confirmed_at"]  # reset leaves confirmations alone


def test_voice_still_cannot_confirm_dose():
    assert answer("I took my tablet", "en-IN", NOW)["intent"] == "confirm_request"


# --------------------------------------------------------------------------
# No-key Docker compatibility
# --------------------------------------------------------------------------

def test_no_key_docker_compatibility(client):
    reqs = {line.split("==")[0].strip().lower() for line in (BACKEND / "requirements.txt").read_text().splitlines() if line.strip()}
    # google-genai is optional at runtime: imported lazily, only when Gemini is explicitly enabled.
    # pypdf (Sprint 2): pure-Python, offline PDF text extraction; no network access.
    assert reqs == {"fastapi", "uvicorn", "pydantic", "google-genai", "pypdf"}
    assert client.get("/api/health").json()["api_key_required"] is False
    tree = ast.parse((BACKEND / "conversation.py").read_text())
    imported = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)} | \
               {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {"__future__", "re", "unicodedata", "uuid", "dataclasses", "datetime", "typing"}
    compose = BACKEND.parent / "docker-compose.yml"
    if compose.exists():  # not present inside the backend image
        text = compose.read_text()
        # Optional keys may be passed through, but only with an empty default: none is ever required.
        for key in re.findall(r"([A-Z_]*API_KEY)=", text):
            assert f"{key}=${{{key}:-}}" in text
        assert "AARA_DB_PATH=/data/aara.db" in text


# --------------------------------------------------------------------------
# Regression: browser voice transcription (Chrome ta-IN writes spoken "தல")
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு", "ஆரா எனக்கு லைட்டா தல சுத்துது", "எனக்கு தல சுத்துது",
                                  "தலையை சுத்துது", "தலைய சுத்துது", "தல கிறுகிறுன்னு இருக்கு"])
def test_spoken_tamil_dizziness_spellings(client, text):
    assert conv.detect_symptoms(text) == ["dizziness"]
    r = say(client, text)
    assert r["conversationStatus"] == "active" and r["reply"] == Q_ONSET and r["intent"] != "unknown"


@pytest.mark.parametrize("text", ["எனக்கு தல வலிக்குது", "தலைக்கு வலிக்குது", "தலைய வலிக்குது"])
def test_spoken_tamil_headache_spellings(text):
    assert conv.detect_symptoms(text) == ["headache"]


def test_answer_without_id_continues_recent_active_conversation(client):
    cid = say(client, "எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு")["conversationId"]
    r = say(client, "அரை மணி நேரமா")  # client forgot the id
    assert r["conversationId"] == cid and r["questionType"] == "red_flags" and r["intent"] != "unknown"
    r = say(client, "இல்லை")
    assert r["conversationId"] == cid and r["questionType"] == "save_summary"


def test_fallback_does_not_hijack_medication_questions(client):
    say(client, DEMO_OPEN)
    r = say(client, "என் அடுத்த மாத்திரை எப்போ?")
    assert r["intent"] == "next_medication" and r["conversationId"] is None


def test_fallback_ignores_stale_conversations(client, monkeypatch):
    import main
    cid = say(client, DEMO_OPEN)["conversationId"]
    monkeypatch.setattr(main, "ACTIVE_CONVERSATION_WINDOW", main.timedelta(seconds=-1))
    assert say(client, "அரை மணி நேரமா")["intent"] == "unknown"
    assert client.get(f"/api/conversations/{cid}").json()["conversation"]["stage"] == "ask_onset"


def test_turn_replay_uses_speech_optimised_medication_text(client):
    cid = say(client, DEMO_OPEN)["conversationId"]
    r = say(client, "என் அடுத்த மாத்திரை எப்போ?", cid)
    turn = r["conversation"]["turns"][-1]
    assert turn["text"] == r["reply"] and turn["speech"] == r["speech"]
    # Independent of the wall clock: whichever medicine is next, display keeps exact data, speech uses words.
    med = next(m for m in MEDICATIONS if m["name"] in turn["text"])
    assert f"({med['time']})" in turn["text"] and f"{med['name']} {med['strength']}" in turn["text"]
    assert tamil_time_spoken(med["time"]) in turn["speech"] and not re.search(r"\d{1,2}:\d{2}", turn["speech"])
    assert tamil_strength_spoken(med["strength"]) in turn["speech"]    # same name and dose, spoken unit
    assert turn["speech"].endswith(Q_ONSET)
    # Stored turns survive reload with their speech text.
    stored = client.get(f"/api/conversations/{cid}").json()["conversation"]["turns"][-1]
    assert stored["speech"] == turn["speech"]
    # Turns whose speech equals the text don't duplicate it.
    assert "speech" not in r["conversation"]["turns"][1]
