"""AARA-UAT-004: an explicitly denied symptom must never be recorded as present, and Aara must never infer that the
patient is safe. The urgent-warning pathway is unchanged."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import conversation as conv
import main
from main import app

NOW = datetime(2026, 12, 11, 10, 0)


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "uat004.db"))
    with TestClient(app) as c:
        yield c


DENIED_ONLY = [
    ("en-IN", "No dizziness today, but I've had a mild stomach ache."),
    ("en-IN", "I don't have a headache."),
    ("en-IN", "No headache or dizziness."),
    ("en-IN", "Without any dizziness since morning."),
    ("ta-IN", "தலைவலி இல்லை"),
    ("ta-IN", "தலை சுத்தல் இல்லை, ஆனா உடம்பு வலிக்குது"),
    ("ta-IN", "தலைவலியோ தலைசுற்றலோ இல்லை"),
    ("hi-IN", "आज चक्कर नहीं आ रहे"),
    ("hi-IN", "सिरदर्द नहीं है, बस थकान है"),
    ("ta-IN", "thala vali illa"),                     # Tanglish
    ("ta-IN", "thala suthal illa amma"),
    ("hi-IN", "sar dard nahi hai"),                   # Hinglish
    ("hi-IN", "aaj chakkar nahi aa rahe"),
]

PRESENT = [
    ("I feel dizzy, but no headache.", ["dizziness"]),
    ("No, I have a headache.", ["headache"]),
    ("no I have a headache", ["headache"]),
    ("I don't know, my head hurts", ["headache"]),
    ("Maybe a headache, not sure", ["headache"]),
    ("The headache is not severe", ["headache"]),
    ("தலை சுத்துது, தலைவலி இல்லை", ["dizziness"]),
    ("தலை சுத்துது, நெஞ்சுவலி இல்லை", ["dizziness"]),
    ("தலைவலி இருக்கு", ["headache"]),
    ("चक्कर आ रहे हैं, सिरदर्द नहीं", ["dizziness"]),
    ("सिरदर्द है", ["headache"]),
    ("thala suthudhu, thala vali illa", ["dizziness"]),
    ("sar dard hai, chakkar nahi", ["headache"]),
]


@pytest.mark.parametrize("lang,text", DENIED_ONLY)
def test_denied_symptoms_are_not_detected(lang, text):
    assert conv.detect_symptoms(text) == []


@pytest.mark.parametrize("text,expected", PRESENT)
def test_reported_symptoms_are_still_detected(text, expected):
    assert conv.detect_symptoms(text) == expected


@pytest.mark.parametrize("lang,text", DENIED_ONLY)
def test_denial_does_not_start_or_record_a_symptom_check(client, lang, text):
    r = client.post("/api/chat", json={"message": text, "language": lang}).json()
    assert r.get("symptom") is None and r["response_type"] != "urgent"
    assert client.get("/api/conversations/active").json() in (None, {}, {"conversation": None})
    entries = client.get("/api/symptoms").json()
    assert not (entries.get("entries") if isinstance(entries, dict) else entries)
    # Aara never turns a denial into reassurance.
    lowered = r["answer"].lower()
    assert "you are safe" not in lowered and "you're safe" not in lowered and "no warning" not in lowered


@pytest.mark.parametrize("lang,text,symptom", [
    ("en-IN", "I feel dizzy, but no headache.", "dizziness"),
    ("ta-IN", "தலை சுத்துது, தலைவலி இல்லை", "dizziness"),
    ("hi-IN", "चक्कर आ रहे हैं, सिरदर्द नहीं", "dizziness"),
    ("hi-IN", "sar dard hai, chakkar nahi", "headache"),
])
def test_only_the_reported_symptom_is_recorded(client, lang, text, symptom):
    r = client.post("/api/ask", json={"text": text, "language": lang}).json()
    view = r["conversation"]
    assert view["symptom"] == symptom and view["additionalSymptoms"] == []


@pytest.mark.parametrize("lang,denial", [("en-IN", "No headache."), ("ta-IN", "தலைவலி இல்லை"), ("hi-IN", "सिरदर्द नहीं है")])
def test_denial_at_the_symptom_question_is_not_recorded(lang, denial):
    state, _ = conv.start(main.PATIENT, lang, NOW)
    reply = conv.step(state, denial, lang, main.PATIENT, NOW)
    assert state["symptom"] is None and state["stage"] == "ask_symptom" and reply.event == "clarify"


@pytest.mark.parametrize("lang,text", [
    ("en-IN", "No headache, but I have chest pain."),
    ("ta-IN", "தலைவலி இல்லை, நெஞ்சு வலிக்குது"),
    ("hi-IN", "सिरदर्द नहीं है, सीने में दर्द है"),
    ("ta-IN", "thala vali illa, nenju vali irukku"),
])
def test_urgent_pathway_is_unchanged_when_a_symptom_is_denied(client, lang, text):
    r = client.post("/api/ask", json={"text": text, "language": lang}).json()
    assert r["safetyLevel"] == "urgent" and "108" in r["reply"]


def test_denied_warning_sign_still_handled_as_before(client):
    r = client.post("/api/ask", json={"text": "No chest pain, but I feel dizzy.", "language": "en-IN"}).json()
    assert r["safetyLevel"] != "urgent" and r["conversation"]["symptom"] == "dizziness"
