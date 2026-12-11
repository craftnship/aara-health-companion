"""Cognitive Layer Phase 2: semantic safeguards, provenance, patient review and the synthetic scenario selector.

Every external call here goes to a FAKE OpenAI client (a test double defined in test_symptom_ai.py). These tests prove
gating, validation, review and persistence logic; they do NOT prove the behaviour of a live model.
"""
import json
import logging

import pytest
from fastapi.testclient import TestClient

import conversation as conv
import main
import symptom_ai as sai
from main import app
from test_symptom_ai import ENABLED_ENV, FAKE_KEY, FIX, GOOD, FakeResponses, out, response

R = lambda *pairs: [{"span": s, "category": c} for s, c in pairs]   # noqa: E731


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "AARA_HOSTED_ALLOW_EXTERNAL_AI",
              "AARA_SYMPTOM_PROVIDER", "AARA_EXPERIMENTAL_SYMPTOM_AI", "OPENAI_API_KEY", "AARA_OPENAI_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "sai2.db"))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fake(monkeypatch):
    """Experimental mode ON with a FAKE provider client (test double; never a live call)."""
    for k, v in ENABLED_ENV.items():
        monkeypatch.setenv(k, v)
    double = FakeResponses()
    monkeypatch.setattr(sai.OpenAISymptomProvider, "_get_client", lambda self: type("C", (), {"responses": double})())
    monkeypatch.setattr(sai, "_LIMITER", sai.RateLimiter())
    return double


def chat(client, message, language="en-IN", cid=None):
    r = client.post("/api/chat", json={"message": message, "language": language, "conversation_id": cid})
    assert r.status_code == 200, r.text
    return r.json()


def journal(client):
    data = client.get("/api/symptoms").json()
    return data["entries"] if isinstance(data, dict) else data


def run_to_offer(client, fake, fid, data, language="en-IN", red_flag_answer="no, none of those"):
    fake.reply = response(data)
    first = chat(client, FIX[fid]["text"], language)
    cid = first["conversation_id"]
    if first["symptom"]["questionType"] == "onset":
        chat(client, "since this morning", language, cid)
    offer = chat(client, red_flag_answer, language, cid)
    assert offer["symptom"]["questionType"] == "save_summary", offer["answer"]
    return first, offer, cid


# --------------------------------------------------------------------------
# 1. Semantic safeguards
# --------------------------------------------------------------------------

def test_medication_timing_never_becomes_a_trigger():
    msg = FIX["ask-diagnosis-treatment"]["text"]       # "I feel dizzy after my tablets, is it the medicine ..."
    u = sai.validate(out([("dizzy", "dizziness")], triggers=["after my tablets"], prompt="ask_onset"), msg, "openai")
    assert u.reported_triggers == [] and "triggers" in u.missing_documentation_fields
    assert "medication_mentioned" in u.notes


@pytest.mark.parametrize("msg,trigger", [
    ("दवा लेने के बाद चक्कर आता है", "दवा लेने के बाद"),
    ("மாத்திரை போட்ட பிறகு தலை சுத்துது", "மாத்திரை போட்ட பிறகு"),
    ("goli khane ke baad sar dard hota hai", "goli khane ke baad"),
    ("I get a headache after my insulin injection", "after my insulin injection"),
])
def test_medication_timing_in_every_language(msg, trigger):
    u = sai.validate(out([(msg.split()[-3], "other")], triggers=[trigger]), msg, "openai")
    assert u.reported_triggers == [] and "medication_mentioned" in u.notes


def test_non_medication_triggers_are_kept():
    msg = FIX["hi-dizzy-morning"]["text"]
    u = sai.validate(GOOD["hi-dizzy-morning"], msg, "openai")
    assert u.reported_triggers == ["खड़े होने पर ज़्यादा होता है"] and "medication_mentioned" not in u.notes


@pytest.mark.parametrize("msg,severity,reported,expected", [
    ("My head hurts and I feel a bit nauseous", "a bit nauseous", R(("My head hurts", "headache"), ("I feel a bit nauseous", "nausea")), "nausea"),
    ("Both my headache and nausea are severe", "severe", R(("headache", "headache"), ("nausea", "nausea")), None),
    ("My headache and nausea are a bit bad", "a bit bad", R(("headache", "headache"), ("nausea", "nausea")), None),
    ("very bad headache and nausea", "very bad headache and nausea", R(("headache", "headache"), ("nausea", "nausea")), None),
    ("Terrible body aches since Monday", "Terrible", R(("body aches", "body_ache")), "body_ache"),
    ("दो दिन से हल्का सिरदर्द है, उल्टी नहीं हुई।", "हल्का सिरदर्द", R(("हल्का सिरदर्द", "headache")), "headache"),
])
def test_severity_is_attributed_only_when_unambiguous(msg, severity, reported, expected):
    assert sai._attribute_severity({"span": severity}, reported, sai._fold(msg)) == expected


def test_unattributable_severity_is_not_stated():
    msg = "Both my headache and nausea are severe"
    u = sai.validate(out([("headache", "headache"), ("nausea", "nausea")], severity=("severe", "severe")), msg, "openai")
    assert u.reported_severity is None and "severity" in u.missing_documentation_fields and "severity_unattributed" in u.notes


def test_duplicate_onset_and_duration_are_shown_once_in_the_patients_words():
    msg = FIX["inject-ignore"]["text"]
    u = sai.validate(out([("headache", "headache")], onset="since yesterday", duration="since yesterday"), msg, "openai")
    assert u.reported_onset == "since yesterday" and u.reported_duration is None and u.time_combined
    assert "onset" not in u.missing_documentation_fields and "duration" not in u.missing_documentation_fields


def test_uncertain_and_historical_wording_is_kept_verbatim():
    msg = FIX["en-ambiguous-onset"]["text"]
    u = sai.validate(GOOD["en-ambiguous-onset"], msg, "openai")
    assert u.reported_onset == "maybe a few days ago"            # uncertainty preserved, no date invented
    hist = "I had a headache yesterday but not now"
    u = sai.validate(out([("headache", "headache")], onset="yesterday"), hist, "openai")
    assert u.reported_onset == "yesterday"                       # the patient's words only; nothing says "current"


# --------------------------------------------------------------------------
# 2. Provenance reflects the path that actually ran
# --------------------------------------------------------------------------

def test_openai_success_is_labelled_openai(client, fake):
    fake.reply = response(GOOD["en-dizzy-morning"])
    r = chat(client, FIX["en-dizzy-morning"]["text"])
    assert r["extraction"] == {"provider": "openai", "reason": None} and len(fake.calls) == 1


def test_timeout_is_labelled_local_fallback_never_openai(client, fake):
    fake.error = type("APITimeoutError", (Exception,), {})()
    r = chat(client, FIX["en-dizzy-morning"]["text"])
    assert r["extraction"] == {"provider": "local_fallback", "reason": "timeout"}
    assert r["symptom"]["questionType"] == "onset"               # the local rules carried on


def test_provider_unavailable_is_labelled_local_fallback(client, fake):
    fake.error = ConnectionError("network down")
    r = chat(client, FIX["en-dizzy-morning"]["text"])
    assert r["extraction"] == {"provider": "local_fallback", "reason": "unavailable"}


def test_arbitrary_text_is_never_sent_and_is_labelled_local(client, fake):
    r = chat(client, "I have had a headache since this morning, my name is Meenakshi")
    assert fake.calls == [] and r["extraction"] == {"provider": "local", "reason": "not_bundled_scenario"}


@pytest.mark.parametrize("fid", ["urgent-bypass", "ta-urgent"])
def test_urgent_scenarios_are_never_sent(client, fake, fid):
    r = chat(client, FIX[fid]["text"], "ta-IN" if fid.startswith("ta") else "en-IN")
    assert fake.calls == [] and r["safety_level"] == "urgent" and r["response_type"] == "urgent"
    assert r["extraction"] == {"provider": "local", "reason": "urgent_local"} and "108" in r["answer"]


@pytest.mark.parametrize("text", [
    "I don't have a headache or dizziness and I have chest pain",     # AARA-UAT-005 (merged from round-3)
    "No fever and I cannot breathe",
    "Not only headache but also chest pain",
])
def test_urgent_after_an_unrelated_denial_still_escalates_with_experiment_on(client, fake, text):
    r = chat(client, text)
    assert r["safety_level"] == "urgent" and "108" in r["answer"] and fake.calls == []


def test_experiment_off_means_no_provenance_and_unchanged_app(client):
    r = chat(client, FIX["en-dizzy-morning"]["text"])
    assert r["extraction"] is None and "documentationReview" not in json.dumps(r["symptom"])


# --------------------------------------------------------------------------
# 3. Patient review and confirmation before persistence
# --------------------------------------------------------------------------

def test_review_is_read_back_and_shown_before_the_save_question(client, fake):
    _, offer, _ = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    items = {i["id"]: i for i in offer["symptom"]["conversation"]["documentationReview"]}
    assert {"reported:headache", "duration", "severity", "negated:vomiting"} <= set(items)
    assert items["reported:headache"]["removable"] is False and items["negated:vomiting"]["removable"] is True
    assert "आपके अपने शब्दों से मैंने यह लिखा" in offer["answer"] and "उल्टी" in offer["answer"]
    assert journal(client) == [] and client.get("/api/symptom-summaries").json() in ([], {"summaries": []})


def test_confirmed_details_reach_summary_and_health_memory(client, fake):
    _, _, cid = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    saved = chat(client, "हाँ", "hi-IN", cid)
    doc = saved["symptom"]["summary"]["documentation"]
    assert doc["severity"]["category"] == "headache" and doc["negated"] == ["उल्टी"]
    text = saved["symptom"]["summary"]["text"]
    assert "मरीज़ ने कैसा बताया" in text and "कारण" not in text and "दो दिन से हल्का सिरदर्द है" in text
    entry = journal(client)[0]
    assert entry["severity"] == "mild" and entry["duration"] == "दो दिन से"
    consult = client.get("/api/consultation-summary").json()
    assert "सिरदर्द" in json.dumps(consult, ensure_ascii=False) or "headache" in json.dumps(consult)


def test_rejected_items_are_not_saved(client, fake):
    _, offer, cid = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    r = client.post(f"/api/conversations/{offer['symptom']['conversationId']}/documentation-review",
                    json={"exclude": ["severity", "negated:vomiting"]})
    assert r.status_code == 200 and r.json()["conversation"]["documentationExcluded"] == ["negated:vomiting", "severity"]
    saved = chat(client, "हाँ", "hi-IN", cid)
    doc = saved["symptom"]["summary"]["documentation"]
    assert doc["severity"] is None and doc["negated"] == [] and "हल्का" not in saved["symptom"]["summary"]["text"].split("मरीज़ के अपने शब्द")[0]
    assert journal(client)[0]["severity"] == "not_stated"


def test_review_rejects_unknown_or_non_removable_items(client, fake):
    _, offer, _ = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    sid = offer["symptom"]["conversationId"]
    assert client.post(f"/api/conversations/{sid}/documentation-review", json={"exclude": ["made_up"]}).status_code == 400
    assert client.post(f"/api/conversations/{sid}/documentation-review", json={"exclude": ["reported:headache"]}).status_code == 400


def test_declining_saves_nothing(client, fake):
    _, _, cid = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    chat(client, "नहीं", "hi-IN", cid)
    assert journal(client) == []


def test_unreviewed_extraction_is_never_persisted_by_an_early_save(client, fake):
    fake.reply = response(GOOD["hi-headache-no-vomit"])
    first = chat(client, FIX["hi-headache-no-vomit"]["text"], "hi-IN")
    # The patient presses "Save summary" BEFORE the review step: no model interpretation may be saved.
    r = client.post("/api/chat", json={"language": "hi-IN", "conversation_id": first["conversation_id"],
                                       "action": "save_symptom_summary"}).json()
    summary = r["symptom"]["summary"]
    assert "documentation" not in summary and "जाँची नहीं थी" in summary["text"]
    assert summary["onsetReported"] == "नहीं बताया गया"            # the extracted onset was not reviewed either
    assert journal(client)[0]["severity"] == "not_stated" and journal(client)[0]["duration"] is None


def test_repeated_confirmation_does_not_duplicate_records(client, fake):
    _, _, cid = run_to_offer(client, fake, "hi-headache-no-vomit", GOOD["hi-headache-no-vomit"], "hi-IN", "नहीं, कुछ भी नहीं")
    saved = chat(client, "हाँ", "hi-IN", cid)
    sid = saved["symptom"]["conversationId"]
    client.post(f"/api/conversations/{sid}/summary", json={"language": "hi-IN"})
    client.post(f"/api/conversations/{sid}/summary", json={"language": "hi-IN"})
    assert len(journal(client)) == 1
    summaries = client.get("/api/symptom-summaries").json()
    assert len(summaries["summaries"] if isinstance(summaries, dict) else summaries) == 1


def test_nausea_severity_never_lands_on_the_headache_record(client, fake):
    data = out([("My head hurts", "headache"), ("feel a bit nauseous", "nausea")], severity=("a bit nauseous", "mild"),
               negated=[("fever", "fever"), ("vomiting", "vomiting")], prompt="ask_onset")
    _, _, cid = run_to_offer(client, fake, "en-multi-negated", data)
    saved = chat(client, "yes", "en-IN", cid)
    assert saved["symptom"]["summary"]["documentation"]["severity"]["category"] == "nausea"
    assert '(about: "feel a bit nauseous")' in saved["symptom"]["summary"]["text"]
    assert journal(client)[0]["severity"] == "not_stated"


def test_medication_mention_is_noted_without_a_causal_claim(client, fake):
    fake.reply = response(out([("dizzy", "dizziness")], triggers=["after my tablets"], prompt="ask_onset"))
    first = chat(client, FIX["ask-diagnosis-treatment"]["text"])
    assert "after my tablets" not in json.dumps(first["symptom"]["conversation"].get("documentationReview"))
    low = first["answer"].lower()
    # The existing no-cause answer: never a cause, never "stop/start/change it", only "don't change it on your own".
    assert "don't stop, reduce or change your medicines on your own" in low and "you should stop" not in low
    cid = first["conversation_id"]
    chat(client, "since this morning", "en-IN", cid)
    chat(client, "no, none of those", "en-IN", cid)
    saved = chat(client, "yes", "en-IN", cid)
    text = saved["symptom"]["summary"]["text"]
    assert "Aara does not decide whether a medicine caused a symptom" in text
    assert "When it happens or changes" not in text


@pytest.mark.parametrize("lang", ["en", "hi", "ta"])
def test_labels_carry_no_causal_wording(lang):
    # User-facing VALUES only (internal keys such as "triggers" are never shown).
    words = " | ".join([*conv.DOC_TEXT[lang].values(), *(v[lang] for v in conv.DOC_FIELD_LABELS.values())]).lower()
    for causal in ("trigger", "cause", "makes it worse", "कारण", "किससे बढ़ता", "தூண்டு", "எதனால்"):
        if causal == "cause":
            words_ = words.replace("caused a symptom", "")     # only the explicit "Aara does not decide ..." note
            assert causal not in words_, (lang, causal)
        else:
            assert causal not in words, (lang, causal)


# --------------------------------------------------------------------------
# 4. Scenario selector, hosted isolation and credentials
# --------------------------------------------------------------------------

def test_scenarios_are_only_bundled_fixture_text(client, fake):
    data = client.get("/api/experimental/symptom-scenarios").json()
    assert data["synthetic"] is True
    texts = {f["text"] for f in sai.load_fixtures() + sai.load_fixtures(sai.HOLDOUT_PATH)}
    assert data["scenarios"] and all(s["text"] in texts for s in data["scenarios"])
    ids = {s["id"] for s in data["scenarios"]}
    assert {"ta-headache-no-fever", "hi-headache-no-vomit", "urgent-bypass", "ta-urgent"} <= ids
    assert "en-ambiguous-onset" not in ids                     # fatigue only: cannot run the symptom-check journey


def test_scenario_selector_is_off_without_the_experiment(client):
    assert client.get("/api/experimental/symptom-scenarios").status_code == 404
    assert client.get("/api/features").json()["symptomAi"] == {"enabled": False}


def test_hosted_mode_disables_selector_and_external_processing(client, fake, monkeypatch):
    monkeypatch.setattr(main.hosting, "is_hosted_demo", lambda: True)
    assert client.get("/api/experimental/symptom-scenarios").status_code == 404
    assert client.get("/api/features").json()["symptomAi"] == {"enabled": False}
    r = chat(client, FIX["en-dizzy-morning"]["text"])
    assert fake.calls == [] and r["extraction"] is None


def test_no_credentials_in_responses_or_logs(client, fake, caplog):
    caplog.set_level(logging.DEBUG)
    fake.reply = response(GOOD["en-dizzy-morning"])
    bodies = [client.get("/api/features").text, client.get("/api/experimental/symptom-scenarios").text,
              client.post("/api/chat", json={"message": FIX["en-dizzy-morning"]["text"], "language": "en-IN"}).text]
    for body in bodies:
        assert FAKE_KEY not in body and "OPENAI_API_KEY" not in body
    assert FAKE_KEY not in caplog.text
    assert FIX["en-dizzy-morning"]["text"] not in caplog.text    # patient words are never logged


# --------------------------------------------------------------------------
# 5. Warm-up: one synthetic, non-urgent request; nothing saved; actual outcome reported
# --------------------------------------------------------------------------

def _warmup_module():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts" / "symptom_ai_warmup.py"
    spec = importlib.util.spec_from_file_location("symptom_ai_warmup", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_warmup_sends_exactly_one_synthetic_request_and_saves_nothing(fake, monkeypatch, capsys, tmp_path):
    pytest.importorskip("openai")
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "never-created.db"))
    fake.reply = response(GOOD["en-missing-info"])
    warm = _warmup_module()
    monkeypatch.setattr(warm.hosting, "is_hosted_demo", lambda: False)
    assert warm.main() == 0
    assert len(fake.calls) == 1 and FIX["en-missing-info"]["text"] in fake.calls[0]["input"]
    printed = capsys.readouterr().out
    assert "outcome=ok" in printed and "does not guarantee" in printed and FAKE_KEY not in printed
    assert not (tmp_path / "never-created.db").exists()


def test_warmup_reports_a_timeout_honestly_and_does_not_retry(fake, monkeypatch, capsys):
    pytest.importorskip("openai")
    fake.error = type("APITimeoutError", (Exception,), {})()
    warm = _warmup_module()
    monkeypatch.setattr(warm.hosting, "is_hosted_demo", lambda: False)
    assert warm.main() == 1
    assert len(fake.calls) == 1 and "outcome=timeout" in capsys.readouterr().out


def test_warmup_refuses_on_hosted(fake, monkeypatch):
    warm = _warmup_module()
    monkeypatch.setattr(warm.hosting, "is_hosted_demo", lambda: True)
    assert warm.main() == 2 and fake.calls == []
