"""AARA-UAT-005: a negation of something else must never suppress an urgent warning sign. English negation scope ends at
a list join ("and") and at a later affirmative ("I have ..."); genuine denials of the sign itself are unchanged."""
import pytest
from fastapi.testclient import TestClient

import conversation as conv
from main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "uat005.db"))
    with TestClient(app) as c:
        yield c


URGENT = [
    ("I don't have a headache or dizziness and I have chest pain", "chest_pain"),
    ("I don't feel well and I have chest pain", "chest_pain"),
    ("I did not sleep and now I have chest pain", "chest_pain"),
    ("No fever and I cannot breathe", "breathing"),
    ("No headache and chest pain", "chest_pain"),          # ambiguous scope: never resolved as reassurance
    ("I don't feel well, I have chest pain", "chest_pain"),
]
DENIED = [
    ("No chest pain", ["chest_pain"]),
    ("I don't have chest pain", ["chest_pain"]),
    ("No chest pain and no breathlessness", ["chest_pain", "breathing"]),
    ("no chest pain or breathlessness", ["chest_pain", "breathing"]),
    ("neither chest pain nor breathlessness", ["chest_pain", "breathing"]),
    ("I have not had any chest pain", ["chest_pain"]),
    ("There is no chest pain", ["chest_pain"]),
    ("I am not having chest pain", ["chest_pain"]),
    ("I don't have any chest pain now", ["chest_pain"]),
]


@pytest.mark.parametrize("text,flag", URGENT)
def test_negation_of_something_else_does_not_suppress_a_warning_sign(text, flag):
    present, _ = conv.find_warning_signs(text)
    assert flag in present


@pytest.mark.parametrize("text,flags", DENIED)
def test_genuine_denials_of_the_sign_are_unchanged(text, flags):
    present, negated = conv.find_warning_signs(text)
    assert present == [] and sorted(negated) == sorted(flags)


@pytest.mark.parametrize("text,_flag", URGENT)
def test_urgent_guidance_is_given(client, text, _flag):
    r = client.post("/api/ask", json={"text": text, "language": "en-IN"}).json()
    assert r["safetyLevel"] == "urgent" and "108" in r["reply"]


@pytest.mark.parametrize("lang,text", [
    ("hi-IN", "सिरदर्द नहीं है और सीने में दर्द है"),
    ("hi-IN", "sar dard nahi aur seene mein dard hai"),
    ("ta-IN", "தலைவலி இல்லை, நெஞ்சு வலிக்குது"),
])
def test_other_languages_still_urgent(client, lang, text):
    r = client.post("/api/ask", json={"text": text, "language": lang}).json()
    assert r["safetyLevel"] == "urgent" and "108" in r["reply"]
