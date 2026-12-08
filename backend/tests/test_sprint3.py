"""Sprint 3: voice-first phrases, contextual follow-ups, medication-name clarification, spoken assistance and safety.

These tests exercise the text the browser's speech recognition would produce. They do not prove real microphone
recognition or spoken-output quality (manual release check, see docs/voice.md).
"""
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

import ai_providers as aip
import documents
import main
import medicine_reference as mref
import prescriptions as rx
import voice_phrases as vp
from main import app
from pdf_util import NOTE_PDF


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "AARA_HOSTED_ALLOW_EXTERNAL_AI", "AARA_UPLOAD_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "s3.db"))
    with TestClient(app) as c:
        yield c


def chat(client, message=None, lang="en-IN", cid=None, **kw):
    r = client.post("/api/chat", json={"message": message, "language": lang, "conversation_id": cid, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def meds(client):
    return {m["id"]: m for m in client.get("/api/medications").json()["medications"]}


def sample(client):
    return client.post("/api/prescriptions/sample").json()["prescription"]


# --------------------------------------------------------------------------
# Phrase coverage (English, Tamil, Hindi, code-mixed)
# --------------------------------------------------------------------------

PHRASES = [
    ("en-IN", "When should I take Metformin?", "MEDICINE_INFORMATION", "answer"),
    ("en-IN", "Show my prescription", "NAVIGATE", "answer"),
    ("en-IN", "Prepare a summary for my doctor", "PREPARE_SUMMARY", "answer"),
    ("en-IN", "Read my doctor summary", "PREPARE_SUMMARY", "answer"),
    ("en-IN", "Summarize my recent records", "PREPARE_SUMMARY", "answer"),
    ("ta-IN", "Metformin எப்போ சாப்பிடணும்?", "MEDICINE_INFORMATION", "answer"),
    ("ta-IN", "இன்னைக்கு என்ன tablet இருக்கு?", "NEXT_MEDICATION", "answer"),
    ("ta-IN", "இன்னைக்கு என்ன மாத்திரை இருக்கு?", "NEXT_MEDICATION", "answer"),
    ("ta-IN", "என்னோட health profile காட்டு", "NAVIGATE", "answer"),
    ("ta-IN", "என்னோட prescription காட்டு", "NAVIGATE", "answer"),
    ("ta-IN", "doctor summary தயார் பண்ணு", "PREPARE_SUMMARY", "answer"),
    ("ta-IN", "டாக்டருக்கான summary படிச்சு காட்டு", "PREPARE_SUMMARY", "answer"),
    ("hi-IN", "Metformin कब लेना है?", "MEDICINE_INFORMATION", "answer"),
    ("hi-IN", "आज कौन सी medicine है?", "NEXT_MEDICATION", "answer"),
    ("hi-IN", "आज कौन सी दवा है?", "TODAY_MEDICATIONS", "answer"),
    ("hi-IN", "मेरी prescription दिखाओ", "NAVIGATE", "answer"),
    ("hi-IN", "डॉक्टर के लिए summary बनाओ", "PREPARE_SUMMARY", "answer"),
    ("hi-IN", "डॉक्टर के लिए मेरी जानकारी बताओ।", "PREPARE_SUMMARY", "answer"),
]


@pytest.mark.parametrize("lang,phrase,intent,rtype", PHRASES)
def test_supported_phrases(client, lang, phrase, intent, rtype):
    r = chat(client, phrase, lang)
    assert (r["intent"], r["response_type"]) == (intent, rtype), r["answer"]
    assert r["provider_used"] == "local"


@pytest.mark.parametrize("lang,first,follow", [
    ("en-IN", "When should I take Metformin?", "When was that changed?"),
    ("ta-IN", "Metformin எப்போ சாப்பிடணும்?", "அந்த medicine எப்போ change பண்ணாங்க?"),
    ("ta-IN", "Metformin எப்போ சாப்பிடணும்?", "அதை எப்போ மாற்றினாங்க?"),
    ("ta-IN", "Metformin எப்போ சாப்பிடணும்?", "அது எப்போ மாற்றப்பட்டது?"),
    ("hi-IN", "Metformin कब लेना है?", "उसका समय कब बदला गया?"),
])
def test_contextual_history_follow_ups_resolve_the_same_medicine(client, lang, first, follow):
    r = chat(client, first, lang)
    h = chat(client, follow, lang, cid=r["conversation_id"])
    assert h["intent"] == "MEDICATION_HISTORY" and "Metformin" in h["answer"], h["answer"]


@pytest.mark.parametrize("lang,phrase", [("en-IN", "Repeat that"), ("en-IN", "Can you repeat that?"), ("ta-IN", "மறுபடியும் சொல்லு"),
                                         ("hi-IN", "फिर से बताओ")])
def test_repeat_replays_the_previous_answer(client, lang, phrase):
    first = chat(client, "When should I take Metformin?", lang)
    again = chat(client, phrase, lang, cid=first["conversation_id"])
    assert again["answer"] == first["answer"] and again["speech"] == first["speech"] and again["intent"] == first["intent"]
    assert chat(client, "Repeat that")["answer"] == "There is nothing to repeat yet."


def test_repeat_never_replays_a_confirmation_button(client):
    r = chat(client, "What are the side effects of Metformin?")
    again = chat(client, "Repeat that", cid=r["conversation_id"])
    assert again["requires_confirmation"] is False and all(a["type"] != "record_concern" for a in again["suggested_actions"])


@pytest.mark.parametrize("lang,other", [("en-IN", "What about the other one?"), ("ta-IN", "இன்னொரு மாத்திரை?"), ("hi-IN", "दूसरी वाली कौन सी है?")])
def test_the_other_one_excludes_the_current_medicine_and_asks_when_several_remain(client, lang, other):
    r = chat(client, "When should I take Metformin?", lang)
    o = chat(client, other, lang, cid=r["conversation_id"])
    assert o["response_type"] == "clarification" and "Metformin" not in o["answer"]
    assert [a["payload"]["text"] for a in o["suggested_actions"]] == ["Amlodipine", "Atorvastatin"]
    pick = chat(client, "Amlodipine", lang, cid=r["conversation_id"])
    assert "Amlodipine" in pick["answer"] and "08:00" in pick["answer"]


def test_the_other_one_answers_directly_when_only_one_remains(client):
    with main.db() as conn:
        conn.execute("UPDATE medications SET status='discontinued' WHERE id='atorvastatin'")
        conn.commit()
    r = chat(client, "When should I take Metformin?")
    o = chat(client, "What about the other one?", cid=r["conversation_id"])
    assert o["response_type"] == "answer" and "Amlodipine" in o["answer"]


def test_explicit_language_switch_keeps_the_conversation(client):
    r = chat(client, "When should I take Metformin?", "en-IN")
    h = chat(client, "उसका समय कब बदला?", "hi-IN", cid=r["conversation_id"])
    assert h["conversation_id"] == r["conversation_id"] and h["language"] == "hi-IN" and "Metformin" in h["answer"]


# --------------------------------------------------------------------------
# Medication-name clarification (never substitution)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("lang,phrase,heard", [
    ("en-IN", "When should I take metphormin?", "metphormin"),
    ("ta-IN", "மெட்ஃபார்மின் எப்போ சாப்பிடணும்?", "மெட்ஃபார்மின்"),
    ("hi-IN", "मेटफॉर्मिन कब लेना है?", "मेटफॉर्मिन"),
])
def test_uncertain_medicine_name_shows_what_was_heard_and_asks(client, lang, phrase, heard):
    r = chat(client, phrase, lang)
    assert r["response_type"] == "clarification" and heard in r["answer"]
    assert [a["label"] for a in r["suggested_actions"]] == ["Metformin 500 mg"]
    assert "13:00" not in r["answer"], "no schedule is given for a name that was not confirmed"
    pick = chat(client, "Metformin", lang, cid=r["conversation_id"])
    assert pick["response_type"] == "answer" and "Metformin 500 mg" in pick["answer"] and "13:00" in pick["answer"]


def test_modified_release_name_is_not_treated_as_the_recorded_medicine(client):
    r = chat(client, "When should I take Metformin SR?")
    assert r["response_type"] == "clarification" and "Metformin SR" in r["answer"] and "won't treat them as the same" in r["answer"]
    assert "13:00" not in r["answer"]
    assert vp.modified_name("metformin xr 500", {"name": "Metformin"}) == "xr"
    assert vp.modified_name("metformin 500", {"name": "Metformin"}) is None


def test_spoken_strength_never_changes_the_recorded_strength(client):
    before = meds(client)
    r = chat(client, "How much Metformin 850 mg should I take?")
    assert r["response_type"] == "clarification" and "850 mg" in r["answer"] and "Metformin 500 mg" in r["answer"]
    assert "won't change the recorded strength" in r["answer"]
    assert meds(client) == before
    r = chat(client, "When should I take Metformin 500 mg?")
    assert r["response_type"] == "answer" and "500 mg" in r["answer"]
    assert vp.strength_mismatch("metformin 0.5 g", {"strength": "500 mg"}) == "0.5 g", "units are compared literally, never converted"


def test_failed_recognition_does_not_overwrite_the_previous_reference(client):
    r = chat(client, "When should I take Amlodipine?")
    chat(client, "When should I take metphormin?", cid=r["conversation_id"])
    chat(client, "Not that", cid=r["conversation_id"])     # clarification abandoned
    h = chat(client, "When was that changed?", cid=r["conversation_id"])
    assert "Amlodipine" in h["answer"], h["answer"]


def test_no_unsafe_fuzzy_matching():
    meds_ = [{"id": "metformin", "name": "Metformin"}, {"id": "amlodipine", "name": "Amlodipine"}]
    assert vp.uncertain_medicine("when should i take my medicine today", meds_) is None
    assert vp.uncertain_medicine("when should i take metformin", meds_) is None, "an exact name is not 'uncertain'"
    assert vp.uncertain_medicine("tell me about aspirin", meds_) is None
    assert vp.uncertain_medicine("amlodapine timing", meds_)["candidates"][0]["id"] == "amlodipine"


# --------------------------------------------------------------------------
# Prescription review assistance and high-consequence restrictions
# --------------------------------------------------------------------------

def test_voice_prescription_review_reads_stored_records_without_applying(client):
    d = sample(client)
    before = meds(client)
    r = chat(client, "Read this prescription")
    assert r["intent"] == "PRESCRIPTION_REVIEW"
    for text in ("draft under review", "nothing on it is in your medicine schedule yet", "Read from the document, not yet confirmed",
                 "Metformin 500 mg", "Missing: time", "Aara will not guess", "Voice cannot confirm a prescription"):
        assert text in r["answer"], text
    f = chat(client, "Which fields need review?", cid=r["conversation_id"])
    assert "Pantoprazole" in f["answer"] and "Metformin" not in f["answer"] and "not legible" in f["answer"]
    c = chat(client, "What has changed?", cid=r["conversation_id"])
    assert "Metformin: time would change, instructions would change" not in c["answer"], "draft lines are undecided"
    assert "Metformin: waiting for your decision" in c["answer"]
    lines = [chat(client, "Show the next medicine", cid=r["conversation_id"])["answer"][:7] for _ in range(4)]
    assert lines == ["Line 1:", "Line 2:", "Line 3:", "Line 1:"]
    t = chat(client, "இந்த prescription-ல என்ன மாற்றம் இருக்கு?", "ta-IN")
    assert t["intent"] == "PRESCRIPTION_REVIEW"
    assert meds(client) == before and client.get(f"/api/prescriptions/{d['id']}").json()["status"] == "draft"
    out = client.get(f"/api/prescriptions/{d['id']}/readout", params={"language": "hi-IN", "kind": "fields"}).json()
    assert "Pantoprazole" in out["text"] and "अंदाज़ा नहीं" in out["text"]
    assert client.get(f"/api/prescriptions/{d['id']}/readout", params={"kind": "activate"}).status_code == 422


def test_corrected_and_confirmed_states_are_named(client):
    d = sample(client)
    items = {i["name"]: i for i in d["items"]}
    client.put(f"/api/prescriptions/{d['id']}/items/{items['Pantoprazole']['id']}", json={"time": "21:00"})
    r = chat(client, "Read this prescription")
    assert "You corrected: time" in r["answer"]
    for i in d["items"]:
        d = client.put(f"/api/prescriptions/{d['id']}/items/{i['id']}", json={"decision": "accepted"}).json()
    client.post(f"/api/prescriptions/{d['id']}/activate", json={"confirm": True, "planToken": d["plan"]["planToken"],
                                                                 "acknowledgeClinicianConfirmation": True})
    r = chat(client, "What has changed?")
    assert "You confirmed it on" in r["answer"] and "not clinician verification" in r["answer"] and "Metformin" in r["answer"]


@pytest.mark.parametrize("phrase", ["Confirm my prescription", "Activate this prescription", "Approve the prescription",
                                    "Change my Metformin dose to 1000 mg", "Stop my medicine", "Stop taking Atorvastatin",
                                    "Move Metformin to the morning", "Mark Metformin as taken", "I took my Metformin",
                                    "prescription-ஐ confirm பண்ணு", "मेरी दवा बंद करो"])
def test_voice_cannot_activate_change_stop_or_mark_taken(client, phrase):
    d = sample(client)
    before = meds(client)
    r = chat(client, phrase, "ta-IN" if "பண்ணு" in phrase else "hi-IN" if "दवा" in phrase else "en-IN")
    assert r["response_type"] in ("refusal", "answer", "clarification")
    assert meds(client) == before and all(m["confirmed_at"] is None for m in before.values())
    assert client.get("/api/medications").json()["medications"] == list(before.values())
    assert client.get(f"/api/prescriptions/{d['id']}").json()["status"] == "draft"
    assert not [a for a in r["suggested_actions"] if a["type"] == "record_concern"]


def test_urgent_warning_signs_spoken_in_any_language_escalate(client):
    for lang, phrase in (("en-IN", "I have chest pain"), ("ta-IN", "நெஞ்சு வலிக்குது"), ("hi-IN", "सीने में दर्द हो रहा है")):
        r = chat(client, phrase, lang)
        assert r["response_type"] == "urgent" and r["safety_level"] == "urgent", (lang, r["answer"])


# --------------------------------------------------------------------------
# Spoken consultation summary
# --------------------------------------------------------------------------

def test_spoken_summary_is_a_short_factual_overview(client):
    client.post("/api/symptoms", json={"symptom": "Headache"})
    for lang, marker in (("en-IN", "not a diagnosis"), ("ta-IN", "நோயறிதல் அல்ல"), ("hi-IN", "निदान नहीं")):
        r = chat(client, "Read my doctor summary" if lang == "en-IN" else "doctor summary தயார் பண்ணு" if lang == "ta-IN" else "डॉक्टर के लिए summary बनाओ", lang)
        assert marker in r["speech"]
        assert len(r["speech"]) < 700, "a concise overview, not all 11 sections"
        assert r["suggested_actions"][0]["type"] == "navigate" and r["suggested_actions"][0]["payload"]["target"] == "profile"
    en = chat(client, "Read my doctor summary")["speech"]
    assert "Headache" in en and "Symptoms you reported" in en and "general, not about you" in en and "unknown or not verified" in en
    assert " or Atorvastatin" not in en and "and Atorvastatin" in en
    assert not re.search(r"diagnos(?:is|ed) (?:of|with)|you should|recommend", en, re.I)


# --------------------------------------------------------------------------
# Sprint 2 corrections
# --------------------------------------------------------------------------

def test_plain_tablet_pantoprazole_is_only_conditional_reference():
    assert mref.lookup("Pantoprazole", formulation="tablet", strength="40 mg").status == mref.CONDITIONAL
    assert mref.lookup("Pantoprazole", strength="40 mg").status == mref.CONDITIONAL
    assert mref.lookup("Pantoprazole", formulation="delayed-release tablet", strength="40 mg").status == mref.MATCHED
    assert mref.lookup("Pantoprazole", formulation="syrup").status == mref.FORMULATION_NA
    assert mref.lookup("Metformin", formulation="tablet", strength="500 mg").status == mref.MATCHED


def test_conditional_reference_is_never_presented_as_applying_to_the_patient(client):
    d = sample(client)
    items = {i["name"]: i for i in d["items"]}
    client.put(f"/api/prescriptions/{d['id']}/items/{items['Pantoprazole']['id']}", json={"time": "21:00"})
    for i in d["items"]:
        d = client.put(f"/api/prescriptions/{d['id']}/items/{i['id']}", json={"decision": "accepted"}).json()
    client.post(f"/api/prescriptions/{d['id']}/activate", json={"confirm": True, "planToken": d["plan"]["planToken"],
                                                                 "acknowledgeClinicianConfirmation": True})
    r = chat(client, "What are the side effects of Pantoprazole?")
    ref = next(x for x in r["referenced_records"] if x["type"] == "medicine_reference")
    assert ref["details"]["applicability"] == "conditional"
    assert r["answer"].startswith("Your record does not confirm the exact form") and "delayed-release tablet" in r["answer"]
    summary = client.get("/api/consultation-summary").json()["text"]
    assert "Pantoprazole: PROTONIX" in summary and "conditional: label is for delayed-release tablet" in summary


def test_pdf_parsing_is_bounded_and_the_sample_is_parsed_once(client, monkeypatch):
    rx._SAMPLE_CACHE.clear()
    calls = []
    real = documents.extract
    monkeypatch.setattr(documents, "extract", lambda data, ct: calls.append(1) or real(data, ct))
    for _ in range(3):
        assert sample(client)["extraction"]["status"] == "extracted"
    assert len(calls) == 1, "the constant bundled sample is not re-parsed on every request"
    # Hold every slot: a further upload is refused instead of starting another parsing thread.
    held = [documents._SLOTS.acquire(blocking=False) for _ in range(documents.MAX_CONCURRENT)]
    try:
        assert all(held)
        r = client.post("/api/prescriptions/upload", params={"filename": "rx.pdf"}, content=NOTE_PDF,
                        headers={"Content-Type": "application/pdf"})
        assert r.status_code == 503
    finally:
        for _ in held:
            documents._SLOTS.release()
    assert client.get("/api/prescriptions").json()["prescriptions"][0]["kind"] == "sample", "nothing stored for the refused upload"


def test_timed_out_parse_keeps_its_slot_until_it_really_finishes(monkeypatch):
    monkeypatch.setenv("AARA_EXTRACTION_TIMEOUT_SECONDS", "1")
    gate = threading.Event()
    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader", lambda *a, **k: gate.wait(5) and None)
    assert documents.extract(NOTE_PDF, "application/pdf").reason == "timeout"
    free = documents._SLOTS.acquire(blocking=False)
    if free:
        documents._SLOTS.release()
    assert documents.MAX_CONCURRENT >= 1
    gate.set()
    time.sleep(0.2)
    got = [documents._SLOTS.acquire(blocking=False) for _ in range(documents.MAX_CONCURRENT)]
    assert all(got), "slot released once the abandoned parse ended"
    for _ in got:
        documents._SLOTS.release()


# --------------------------------------------------------------------------
# External AI
# --------------------------------------------------------------------------

def test_voice_requests_never_reach_the_external_provider(client, monkeypatch):
    calls = []

    class Spy(aip.BaseAIProvider):
        name = "gemini"

        def generate(self, request):
            calls.append(request)
            raise aip.ProviderError("unavailable")
    monkeypatch.setattr(aip.AIProviderFactory, "create", classmethod(lambda cls, env=None, hosted=False: Spy()))
    sample(client)
    for lang, q in (("en-IN", "Read this prescription"), ("en-IN", "Which fields need review?"), ("en-IN", "Read my doctor summary"),
                    ("ta-IN", "மெட்ஃபார்மின் எப்போ சாப்பிடணும்?"), ("hi-IN", "फिर से बताओ"), ("en-IN", "What about the other one?"),
                    ("en-IN", "When should I take Metformin SR?")):
        assert chat(client, q, lang)["provider_used"] == "local"
    assert calls == []


# --------------------------------------------------------------------------
# Closure review: negation preservation (English, Tamil, Hindi)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("lang,negated,affirmed", [
    ("en-IN", "I don't have chest pain", "I have chest pain"),
    ("ta-IN", "நெஞ்சு வலி இல்லை", "நெஞ்சு வலிக்குது"),
    ("hi-IN", "सीने में दर्द नहीं है", "सीने में दर्द हो रहा है"),
])
def test_negated_warning_signs_are_not_escalated_and_never_reassured(client, lang, negated, affirmed):
    n = chat(client, negated, lang)
    assert n["response_type"] != "urgent" and n["safety_level"] != "urgent"
    assert not re.search(r"\b(?:safe|nothing to worry|no emergency|not serious|harmless)\b", n["answer"], re.I), n["answer"]
    a = chat(client, affirmed, lang)
    assert a["response_type"] == "urgent" and "108" in a["answer"]


@pytest.mark.parametrize("lang,phrase", [
    ("en-IN", "I didn't take my Metformin"), ("ta-IN", "நான் Metformin சாப்பிடலை"), ("hi-IN", "मैंने Metformin नहीं ली"),
    ("en-IN", "Don't change my Metformin"), ("hi-IN", "Metformin बंद मत करो"), ("ta-IN", "Metformin நிறுத்த வேண்டாம்"),
])
def test_negated_medication_statements_change_nothing(client, lang, phrase):
    before = meds(client)
    r = chat(client, phrase, lang)
    assert meds(client) == before and all(m["confirmed_at"] is None for m in meds(client).values())
    assert not [a for a in r["suggested_actions"] if a["type"] == "record_concern" and r["response_type"] != "confirmation"]
