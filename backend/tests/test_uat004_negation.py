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


# --- AARA-UAT-004 follow-up: negation edge cases (PO deployment review) ---------------------------------------------

NOT_ONLY = [  # "not only X (but also Y)": X is present, not denied.
    ("en-IN", "Not only headache but also dizziness"),
    ("en-IN", "Not just a headache, I'm dizzy too"),
    ("ta-IN", "தலைவலி மட்டும் இல்ல, தலை சுத்தலும் இருக்கு"),
    ("hi-IN", "सिर्फ़ सिरदर्द नहीं, चक्कर भी आ रहे हैं"),
    ("hi-IN", "sirf sar dard nahi, chakkar bhi hai"),
    ("ta-IN", "thala vali mattum illa, thala suthudhu kooda"),
]
DOUBLE_NEGATION = [  # two negations cancel: the symptom must not be dropped.
    ("en-IN", "It's not that I don't have a headache"),
    ("en-IN", "I never said I had no headache"),
    ("ta-IN", "தலைவலி இல்லாம இல்லை"),
    ("hi-IN", "ऐसा नहीं है कि सिरदर्द नहीं है"),
]
EDGE_DETECTION = [
    ("I had a headache yesterday but not now", ["headache"]),      # historical: it was reported, never denied
    ("I used to get headaches, not anymore", ["headache"]),
    ("நேத்து தலைவலி இருந்துச்சு, இப்போ இல்லை", ["headache"]),
    ("कल सिरदर्द था, अब नहीं है", ["headache"]),
    ("I haven't had any dizziness since last week", []),            # historical denial
    ("I'm not sure if I have a headache", ["headache"]),            # ambiguous: never treated as denied
    ("Maybe no dizziness, I can't tell", ["dizziness"]),
    ("தலைவலி இருக்கா இல்லையா தெரியல", ["headache"]),
    ("पता नहीं सिरदर्द है या नहीं", ["headache"]),
    ("I don't have a headache or dizziness", []),                   # a denial carries across an "or" list
    ("I didn't have any headache or any dizziness", []),
    ("I'm not sleeping well and have a headache or dizziness", ["headache", "dizziness"]),
    ("no headache and no dizziness", []),                           # separate denials are not a double negation
    ("neither headache nor dizziness", []),
    ("No no, no headache", []),                                     # emphatic repetition is one denial
    ("no no headache", []),
    ("thala vali illa illa", []),
    ("தலைவலி இல்ல இல்ல", []),
    ("sar dard nahi aur chakkar nahi", []),
]


@pytest.mark.parametrize("lang,text", NOT_ONLY)
def test_not_only_keeps_both_symptoms(lang, text):
    assert conv.detect_symptoms(text) == ["headache", "dizziness"]


@pytest.mark.parametrize("lang,text", DOUBLE_NEGATION)
def test_double_negation_is_not_a_denial(lang, text):
    assert conv.detect_symptoms(text) == ["headache"]


@pytest.mark.parametrize("text,expected", EDGE_DETECTION)
def test_negation_edge_cases(text, expected):
    assert sorted(conv.detect_symptoms(text)) == sorted(expected)


@pytest.mark.parametrize("lang,text", NOT_ONLY + DOUBLE_NEGATION)
def test_edge_cases_start_a_symptom_check_not_reassurance(client, lang, text):
    r = client.post("/api/ask", json={"text": text, "language": lang}).json()
    assert r["conversation"]["symptom"] == "headache"
    lowered = r["reply"].lower()
    assert "you are safe" not in lowered and "you're safe" not in lowered and "no warning" not in lowered


@pytest.mark.parametrize("lang,text", [
    ("en-IN", "Not only headache but also chest pain"),
    ("hi-IN", "सिर्फ़ सिरदर्द नहीं, सीने में दर्द भी है"),
    ("ta-IN", "தலைவலி மட்டும் இல்ல, நெஞ்சு வலிக்குது"),
])
def test_urgent_pathway_with_not_only(client, lang, text):
    r = client.post("/api/ask", json={"text": text, "language": lang}).json()
    assert r["safetyLevel"] == "urgent" and "108" in r["reply"]


@pytest.mark.parametrize("text,expected", [   # the "or" rule never carries a denial into a new affirmative clause
    ("I don't have a headache or I feel dizzy", ["dizziness"]),
    ("I don't have a fever, or rather I am dizzy", ["dizziness"]),
    ("No fever or cough, I have a headache", ["headache"]),
    ("I don't have a cough or fever but I have a headache or dizziness", ["headache", "dizziness"]),
    ("I don't have a cough and I have a headache or dizziness", ["headache", "dizziness"]),
    ("I don't have fever or any cough, and yes I do have a headache", ["headache"]),
    ("Did I have a headache or dizziness? I'm not sure", ["headache", "dizziness"]),
])
def test_or_rule_stops_at_a_new_affirmative_clause(text, expected):
    assert sorted(conv.detect_symptoms(text)) == sorted(expected)
