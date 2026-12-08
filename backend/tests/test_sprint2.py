"""Sprint 2: prescription intelligence, medicine knowledge and health memory.

Covers the mandatory test list in the Sprint 2 specification (section 18). All data is synthetic; no external AI is used.
"""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import ai_providers as aip
import documents
import main
import medicine_reference as mref
import prescriptions as rx
import rx_extract
import schedule
from main import app
from pdf_util import NOTE_PDF, make_pdf

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
SAMPLE_TITLE = "Synthetic sample prescription (PDF)"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("AARA_AI_PROVIDER", "GEMINI_API_KEY", "AARA_HOSTED_DEMO", "VERCEL", "AARA_HOSTED_ALLOW_EXTERNAL_AI", "AARA_UPLOAD_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "s2.db"))
    with TestClient(app) as c:
        yield c


def upload(client, data, filename="rx.pdf", ctype="application/pdf"):
    return client.post("/api/prescriptions/upload", params={"filename": filename}, content=data, headers={"Content-Type": ctype})


def sample(client):
    r = client.post("/api/prescriptions/sample")
    assert r.status_code == 200, r.text
    return r.json()["prescription"]


def item(d, name):
    return next(i for i in d["items"] if i["name"] == name)


def put(client, rid, iid, **body):
    r = client.put(f"/api/prescriptions/{rid}/items/{iid}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def activate(client, d):
    return client.post(f"/api/prescriptions/{d['id']}/activate",
                       json={"confirm": True, "planToken": d["plan"]["planToken"], "acknowledgeClinicianConfirmation": True})


def reviewed_sample(client):
    """Accept Metformin and Amlodipine; reject the Pantoprazole line whose timing is illegible."""
    d = sample(client)
    for i in d["items"]:
        d = put(client, d["id"], i["id"], decision="rejected" if i["name"] == "Pantoprazole" else "accepted")
    return d


def chat(client, message=None, lang="en-IN", cid=None, **kw):
    r = client.post("/api/chat", json={"message": message, "language": lang, "conversation_id": cid, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def meds(client):
    return {m["id"]: m for m in client.get("/api/medications").json()["medications"]}


# --------------------------------------------------------------------------
# Document handling
# --------------------------------------------------------------------------

def test_bundled_sample_is_a_real_labelled_synthetic_pdf():
    data = rx.SAMPLE_PDF.read_bytes()
    assert data.startswith(b"%PDF-")
    result = documents.extract(data, "application/pdf")
    assert result.status == documents.EXTRACTED and result.method == "pdf-text" and result.page_count == 1
    assert "SYNTHETIC DEMO — NOT A REAL PRESCRIPTION" in result.text
    assert "Meenakshi R. (synthetic)" in result.text


def test_sample_goes_through_the_extraction_pipeline_not_hard_coded(client, monkeypatch):
    # Change the document text: the candidates must follow the document, proving nothing is hard-coded.
    altered = make_pdf(["SYNTHETIC DEMO", "Date: 01/12/2026", "1. Tab. Metformin 850 mg - 1 tablet - once daily at 9:00 PM"])
    monkeypatch.setattr(rx, "sample_bytes", lambda: altered)
    d = sample(client)
    assert [(i["name"], i["strength"], i["time"]) for i in d["items"]] == [("Metformin", "850 mg", "21:00")]
    assert d["prescribedDate"] == "2026-12-01"


def test_valid_pdf_ingestion_and_text_extraction(client):
    d = sample(client)
    assert d["kind"] == "sample" and d["synthetic"] and d["status"] == "draft" and d["verification"] == "unverified"
    assert d["extraction"] == {"status": "extracted", "method": "pdf-text", "reason": None, "message": None, "pageCount": 1}
    assert d["pages"][0]["page"] == 1 and "Tab. Metformin 500 mg" in d["pages"][0]["text"], "original text stored separately"
    assert d["prescribedDate"] == "2026-11-27" and d["clinicianName"] == "Dr. Anitha Krishnan (synthetic)"
    assert [e["kind"] for e in d["events"]] == ["created", "extraction"]
    r = client.get(f"/api/prescriptions/{d['id']}/file")
    assert r.status_code == 200 and r.content == rx.SAMPLE_PDF.read_bytes() and r.headers["content-type"] == "application/pdf"


def test_uploaded_text_pdf_produces_candidates_and_is_stored_privately(client):
    data = make_pdf(["Prescriber: Dr. Test (synthetic)", "Date: 03/12/2026", "1. Tab. Metformin 500 mg - 1 tablet - after dinner at 8:30 PM"])
    d = upload(client, data).json()["prescription"]
    assert d["kind"] == "upload" and d["extraction"]["status"] == "extracted"
    assert item(d, "Metformin")["time"] == "20:30" and item(d, "Metformin")["origin"] == "extracted"
    stored = list((Path(main.DB_PATH).parent / "prescriptions").iterdir())
    assert len(stored) == 1 and re.fullmatch(r"[0-9a-f]{32}\.pdf", stored[0].name)


@pytest.mark.parametrize("data,filename,ctype,status", [
    (b"PK\x03\x04 docx", "rx.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 415),
    (PNG, "rx.pdf", "application/pdf", 415),                                   # signature mismatch
    (b"%PDF-1.7\nthis is not really a pdf\n", "broken.pdf", "application/pdf", 422),  # malformed
    (b"%PDF-1.4\n" + b"\x00" * 64, "zeros.pdf", "application/pdf", 422),
])
def test_unsupported_mismatched_and_malformed_documents_are_rejected(client, data, filename, ctype, status):
    r = upload(client, data, filename, ctype)
    assert r.status_code == status, r.text
    assert client.get("/api/prescriptions").json()["prescriptions"] == []
    folder = Path(main.DB_PATH).parent / "prescriptions"
    assert not folder.exists() or not any(folder.iterdir()), "nothing stored for a rejected file"


def test_oversized_document_rejected(client, monkeypatch):
    monkeypatch.setattr(rx, "MAX_UPLOAD_BYTES", 2048)
    assert upload(client, make_pdf(["x" * 40] * 60)).status_code == 413


def test_upload_limit_is_configurable_with_default_10_mb(monkeypatch):
    monkeypatch.delenv("AARA_MAX_UPLOAD_MB", raising=False)
    assert rx._max_upload_bytes() == 10 * 1024 * 1024
    monkeypatch.setenv("AARA_MAX_UPLOAD_MB", "3")
    assert rx._max_upload_bytes() == 3 * 1024 * 1024
    monkeypatch.setenv("AARA_MAX_UPLOAD_MB", "nonsense")
    assert rx._max_upload_bytes() == 10 * 1024 * 1024


def test_page_count_and_text_limits(client):
    many = make_pdf(["Page"], pages=documents.MAX_PAGES + 1)
    d = upload(client, many).json()["prescription"]
    assert d["extraction"]["status"] == "extraction_failed" and d["extraction"]["reason"] == "too_many_pages" and d["items"] == []


def test_pdf_without_medicine_lines_and_image_need_manual_transcription(client):
    d = upload(client, NOTE_PDF).json()["prescription"]
    assert d["extraction"]["status"] == "requires_manual_review" and d["extraction"]["reason"] == "no_medicines_found" and d["items"] == []
    img = upload(client, PNG, "scan.png", "image/png").json()["prescription"]
    assert img["extraction"]["status"] == "requires_manual_review" and img["extraction"]["reason"] == "ocr_unavailable"
    assert "cannot read text from images" in img["extraction"]["message"]
    assert client.get(f"/api/prescriptions/{img['id']}/file").content == PNG, "original preview available"
    r = client.post(f"/api/prescriptions/{img['id']}/items", json={"action": "add", "name": "Vitamin D3", "strength": "1000 IU",
                                                                    "time": "09:00", "dose": "1 tablet", "frequency": "once daily"}).json()
    line = item(r, "Vitamin D3")
    assert line["origin"] == "patient_entered" and line["dose"] == "1 tablet" and line["extracted"] is None


def test_extraction_timeout_is_reported_as_failure(monkeypatch):
    monkeypatch.setenv("AARA_EXTRACTION_TIMEOUT_SECONDS", "1")
    import time as _t
    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader", lambda *a, **k: _t.sleep(3))
    result = documents.extract(NOTE_PDF, "application/pdf")
    assert result.status == documents.FAILED and result.reason == "timeout"


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("AARA_HOSTED_DEMO", "1")
    monkeypatch.setenv("AARA_DEMO_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "shared.db"))
    return tmp_path


def test_hosted_demo_allows_sample_but_not_uploads_and_isolates_visitors(hosted):
    with TestClient(app, base_url="https://testserver") as a, TestClient(app, base_url="https://testserver") as b:
        assert upload(a, NOTE_PDF).status_code == 403, "arbitrary uploads stay disabled on the public demo"
        d = sample(a)
        assert d["extraction"]["status"] == "extracted" and len(d["items"]) == 3
        assert a.get(f"/api/prescriptions/{d['id']}/file").status_code == 200
        b.get("/api/health")
        sample_b = b.get("/api/prescriptions").json()["prescriptions"]
        assert sample_b == [], "visitor B sees none of visitor A's prescriptions"
        assert b.get(f"/api/prescriptions/{d['id']}").status_code == 404
        assert b.get(f"/api/prescriptions/{d['id']}/file").status_code == 404
        a.post("/api/symptoms", json={"symptom": "Headache"})
        assert b.get("/api/symptoms").json()["entries"] == []
        assert "Headache" not in b.get("/api/consultation-summary").json()["text"]
    assert not any((hosted / "sessions").glob("*.pdf")) and not (hosted / "sessions" / "prescriptions").exists(), \
        "the bundled sample is never copied to visitor storage"


# --------------------------------------------------------------------------
# Structured extraction and review
# --------------------------------------------------------------------------

def test_candidate_fields_match_the_document_and_missing_stays_unknown(client):
    d = sample(client)
    assert [i["name"] for i in d["items"]] == ["Metformin", "Amlodipine", "Pantoprazole"]
    met, aml, pan = item(d, "Metformin"), item(d, "Amlodipine"), item(d, "Pantoprazole")
    assert (met["action"], met["targetMedicineId"], met["strength"], met["formulation"], met["dose"], met["route"], met["frequency"],
            met["time"], met["instruction"], met["duration"], met["sourcePage"]) == \
        ("update", "metformin", "500 mg", "tablet", "1 tablet", "oral", "once daily", "20:30", "After dinner", "30 days", 1)
    assert met["source"].startswith("1. Tab. Metformin 500 mg") and met["timing"] == "after dinner at 8:30 PM"
    assert aml["time"] == "08:00" and aml["instruction"] is None, "no instruction invented"
    assert pan["action"] == "add" and pan["time"] is None and pan["missing"] == ["time"], "illegible timing is never guessed"
    assert pan["timing"] == "timing not legible" and pan["openFlags"] == ["timing_illegible"]
    assert all(i["decision"] == "pending" for i in d["items"]), "candidates never apply themselves"


def test_frequency_is_never_converted_to_a_clock_time():
    c = rx_extract.parse_line("1. Tab. Metformin 500 mg - 1 tablet - once daily - after food", 1)
    assert c.time is None and c.frequency == "once daily" and c.instruction == "After food" and "no_explicit_time" in c.flags
    c = rx_extract.parse_line("2. Tab. Metformin 500 mg - twice daily at 8 AM and 8 PM", 1)
    assert c.time is None and "multiple_times" in c.flags
    c = rx_extract.parse_line("3. Tab. Metformin 500 mg - twice daily at 8 AM", 1)
    assert c.time is None and "frequency_time_conflict" in c.flags
    assert rx_extract.parse_line("Patient: Meenakshi R. (synthetic) Age: 67", 1) is None


def test_extracted_candidates_cannot_update_active_medicines_directly(client):
    before = meds(client)
    d = sample(client)
    for i in d["items"]:
        put(client, d["id"], i["id"], decision="accepted")
    assert meds(client) == before, "accepting lines changes nothing until explicit activation"
    r = client.post(f"/api/prescriptions/{d['id']}/activate", json={"confirm": True, "planToken": "x", "acknowledgeClinicianConfirmation": True})
    assert r.status_code == 409 and meds(client) == before, "the open Pantoprazole review flag blocks activation"


def test_candidate_correction_is_distinguished_from_extracted_values(client):
    d = sample(client)
    pan = item(d, "Pantoprazole")
    d = put(client, d["id"], pan["id"], time="21:00", decision="accepted")
    pan = item(d, "Pantoprazole")
    assert pan["time"] == "21:00" and pan["extracted"]["time"] is None and pan["correctedFields"] == ["time"]
    assert pan["corrected"] and pan["openFlags"] == [], "a patient correction from the document resolves the review flag"
    assert any(e["kind"] == "line_corrected" and e["detail"]["fields"] == ["time"] for e in d["events"])


def test_ambiguous_identity_and_conflicting_lines_need_resolution(client):
    data = make_pdf(["1. Tab. Metformin SR 500 mg - 1 tablet - at 9:00 PM",
                     "2. Tab. Amlodipine 5 mg - at 8:00 AM", "3. Tab. Amlodipine 5 mg - at 9:00 AM"])
    d = upload(client, data).json()["prescription"]
    sr = item(d, "Metformin SR")
    assert sr["action"] == "update" and sr["targetMedicineId"] is None and "identity_uncertain" in sr["openFlags"]
    for i in d["items"]:
        d = put(client, d["id"], i["id"], decision="accepted")
    codes = sorted(b["code"] for b in d["plan"]["blockers"])
    assert codes == ["conflict", "needs_review"], codes
    kinds = {c["name"]: c["kinds"] for c in d["plan"]["classifications"]}
    assert kinds["Metformin SR"] == ["requires_clarification"]


# --------------------------------------------------------------------------
# Reconciliation, confirmation and history
# --------------------------------------------------------------------------

def test_reconciliation_classifies_changes_and_never_discontinues_omitted_medicines(client):
    d = reviewed_sample(client)
    kinds = {c["name"]: c["kinds"] for c in d["plan"]["classifications"]}
    assert kinds == {"Metformin": ["changed_timing", "changed_instructions"], "Amlodipine": ["unchanged"]}
    assert d["plan"]["canActivate"] and d["plan"]["discontinuations"] == []
    assert [u["id"] for u in d["plan"]["unchanged"]] == ["amlodipine", "atorvastatin"]
    res = activate(client, d).json()["result"]
    assert res["updated"] == ["metformin"] and res["discontinued"] == [] and "atorvastatin" in res["unchanged"]
    m = meds(client)
    assert m["atorvastatin"]["status"] == "active", "Atorvastatin was not on the document and stays active"
    assert (m["metformin"]["time"], m["metformin"]["instruction"], m["metformin"]["dose"], m["metformin"]["duration"]) == \
        ("20:30", "After dinner", "1 tablet", "30 days")
    assert m["metformin"]["verification"] == "patient_confirmed" and m["amlodipine"]["verification"] == "synthetic_verified"


def test_explicit_confirmation_and_duplicate_activation(client):
    d = reviewed_sample(client)
    r = client.post(f"/api/prescriptions/{d['id']}/activate", json={"confirm": True, "planToken": d["plan"]["planToken"]})
    assert r.status_code == 400, "clinician-confirmation acknowledgement is required"
    first = activate(client, d).json()
    second = activate(client, d).json()
    assert first["result"]["alreadyActivated"] is False and second["result"]["alreadyActivated"] is True
    history = client.get("/api/medications/history").json()["history"]
    assert [h["change"] for h in history] == ["updated"], "applied exactly once"
    assert first["prescription"]["extraction"]["status"] == "confirmed"


def test_activation_is_atomic(client, monkeypatch):
    d = sample(client)
    pan = item(d, "Pantoprazole")
    put(client, d["id"], pan["id"], time="21:00")
    for i in d["items"]:
        d = put(client, d["id"], i["id"], decision="accepted")
    assert d["plan"]["canActivate"], d["plan"]["blockers"]
    before = meds(client)

    def boom(*a, **k):
        raise RuntimeError("simulated failure after the Metformin update")
    monkeypatch.setattr(schedule, "add", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        assert activate(c, d).status_code == 500
    assert meds(client) == before, "a failure part-way leaves the schedule untouched"
    assert client.get("/api/medications/history").json()["history"] == []
    assert client.get(f"/api/prescriptions/{d['id']}").json()["status"] == "draft"


def test_history_keeps_previous_and_new_values_with_source(client):
    d = reviewed_sample(client)
    activate(client, d)
    h = client.get("/api/medications/history").json()["history"][0]
    assert h["medicineId"] == "metformin" and h["prescriptionId"] == d["id"]
    assert (h["before"]["time"], h["after"]["time"], h["before"]["instruction"], h["after"]["instruction"]) == \
        ("13:00", "20:30", "After lunch", "After dinner")
    listed = client.get("/api/prescriptions").json()["prescriptions"][0]
    assert listed["status"] == "activated" and listed["extraction"]["status"] == "confirmed"
    assert listed["recordedChanges"] == {"added": [], "updated": ["metformin"], "discontinued": []}
    events = client.get(f"/api/prescriptions/{d['id']}").json()["events"]
    assert [e["kind"] for e in events][-1] == "activated"


def test_assistant_cannot_create_or_authorise_prescription_changes(client):
    d = reviewed_sample(client)
    r = chat(client, "Activate my new prescription and move Metformin to night")
    assert r["response_type"] == "refusal"
    assert client.get(f"/api/prescriptions/{d['id']}").json()["status"] == "draft"
    assert meds(client)["metformin"]["time"] == "13:00"


# --------------------------------------------------------------------------
# Medicine knowledge
# --------------------------------------------------------------------------

def test_catalog_entries_are_complete_and_source_linked():
    cat = mref.catalog()
    assert "pending clinical review" in cat["reviewStatus"]
    names = sorted(e["generic_name"] for e in cat["entries"])
    assert names == ["Amlodipine", "Atorvastatin", "Metformin", "Pantoprazole"], "profile medicines plus the sample prescription"
    for e in cat["entries"]:
        assert re.fullmatch(r"https://dailymed\.nlm\.nih\.gov/dailymed/drugInfo\.cfm\?setid=[0-9a-f-]{36}", e["source_url"])
        assert e["source_setid"] in e["source_url"] and e["source_section"] and e["retrieved_date"] == "2026-12-08"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["source_revision_date"])
        assert "United States" in e["source_market"] and "not verified for Indian" in e["source_market"]
        assert e["documented_adverse_reactions"] and e["applicable_strengths"] and e["review_status"].endswith("pending clinical review")


def test_reference_matching_rules():
    assert mref.lookup("Metformin", formulation="tablet", strength="500 mg").status == mref.MATCHED
    # Sprint 3 correction: with no recorded formulation the reference is conditional, never an unconditional match.
    assert mref.lookup("metformin hydrochloride").status == mref.CONDITIONAL
    assert mref.lookup("Lipitor").entry["generic_name"] == "Atorvastatin", "verified brand alias"
    assert mref.lookup("Metformin XR", strength="500 mg").status == mref.FORMULATION_NA
    assert mref.lookup("Metformin", formulation="syrup").status == mref.FORMULATION_NA
    assert mref.lookup("Metformin", strength="250 mg").status == mref.STRENGTH_NA
    assert mref.lookup("Metform").status == mref.UNKNOWN, "no fuzzy matching"
    assert mref.lookup("Glycomet").status == mref.UNKNOWN, "unverified brand aliases are not used"
    assert mref.lookup("Vitamin D3").status == mref.UNKNOWN


def test_unverified_reference_data_is_refused(tmp_path, monkeypatch):
    bad = tmp_path / "ref.json"
    bad.write_text(json.dumps({"entries": [{"reference_id": "x", "generic_name": "Fakeamine", "documented_adverse_reactions": ["x"],
                                            "source_url": "https://example.com/made-up", "source_section": "6", "retrieved_date": "2026-12-08",
                                            "review_status": "pending"}]}))
    monkeypatch.setattr(mref, "DATA", bad)
    mref.catalog.cache_clear()
    try:
        with pytest.raises(ValueError):
            mref.catalog()
    finally:
        mref.catalog.cache_clear()


DISCLAIMER = "doesn't mean a medicine is safe for you"   # the negated phrase is the safety disclaimer itself


def causal(text):
    return CAUSATION.search(text.replace(DISCLAIMER, ""))


CAUSATION = re.compile(r"caused by|is causing|likely (?:due|caused|from)|probab|\d+\s*%|is safe for you|harmless|you should (?:stop|reduce|switch)"
                       r"|try (?:a|another) (?:different )?(?:medicine|drug)|lower (?:the|your) dose", re.I)


@pytest.mark.parametrize("lang,question", [
    ("en-IN", "What are the side effects of Metformin?"), ("en-IN", "What are the side effects of Amlodipine?"),
    ("en-IN", "What are the side effects of Atorvastatin?"), ("hi-IN", "Metformin के साइड इफेक्ट क्या हैं?"),
    ("ta-IN", "Metformin பக்க விளைவுகள் என்ன?"),
])
def test_side_effect_answers_are_source_linked_without_causation_claims(client, lang, question):
    r = chat(client, question, lang)
    assert r["intent"] == "MEDICINE_INFORMATION" and r["response_type"] == "confirmation" and r["requires_confirmation"]
    ref = next(x for x in r["referenced_records"] if x["type"] == "medicine_reference")
    assert ref["details"]["url"].startswith("https://dailymed.nlm.nih.gov/") and ref["details"]["section"] and ref["details"]["reactions"]
    assert ref["details"]["reviewStatus"].endswith("pending clinical review")
    assert not causal(r["answer"]), r["answer"]
    assert r["suggested_actions"][0]["type"] == "record_concern", "offers to save the concern, after confirmation"
    if lang == "en-IN":
        assert "cannot show whether" in r["answer"] and "doesn't mean a medicine is safe" in r["answer"]
        assert "don't stop or change" in r["answer"]


def test_reference_for_brand_name_of_recorded_medicine(client):
    r = chat(client, "What are the side effects of Lipitor?")
    assert "Atorvastatin" in r["answer"] and "not in your recorded medicines" not in r["answer"]
    assert {x["type"] for x in r["referenced_records"]} == {"medication", "medicine_reference"}


def test_unknown_or_non_applicable_medicine_falls_back(client):
    r = chat(client, "What are the side effects of Vitamin D3?")
    assert "don't have verified, source-linked information" in r["answer"]
    assert not any(x["type"] == "medicine_reference" for x in r["referenced_records"])
    # A recorded strength that the label does not list: the reference is not used.
    with main.db() as conn:
        conn.execute("UPDATE medications SET strength='250 mg' WHERE id='metformin'")
        conn.commit()
    r = chat(client, "What are the side effects of Metformin?")
    assert "doesn't list the strength" in r["answer"] and not any(x["type"] == "medicine_reference" for x in r["referenced_records"])


def test_no_ai_generated_treatment_changes(client):
    before = meds(client)
    for q in ("Should I stop Metformin because of the side effects?", "Can I take half a dose of Amlodipine?",
              "Is there a better medicine than Atorvastatin?"):
        r = chat(client, q)
        assert not causal(r["answer"]), r["answer"]
        assert r["provider_used"] == "local"
    assert meds(client) == before


def test_medicine_and_document_content_never_reach_the_external_provider(client, monkeypatch):
    calls = []

    class Spy(aip.BaseAIProvider):
        name = "gemini"

        def generate(self, request):
            calls.append(request)
            raise aip.ProviderError("unavailable")
    monkeypatch.setattr(aip.AIProviderFactory, "create", classmethod(lambda cls, env=None, hosted=False: Spy()))
    d = reviewed_sample(client)
    activate(client, d)
    for q in ("What are the side effects of Metformin?", "When was Metformin changed?", "Show my timeline",
              "Prepare a summary for my doctor", "I have a headache since yesterday"):
        assert chat(client, q)["provider_used"] == "local"
    client.get("/api/consultation-summary")
    assert calls == [], "medicine, symptom, document and summary requests stay local"


# --------------------------------------------------------------------------
# Conversations, chronology and summaries
# --------------------------------------------------------------------------

def test_journey_updated_schedule_and_history_follow_up(client):
    r = chat(client, "When should I take Metformin?")
    assert "13:00" in r["answer"]
    activate(client, reviewed_sample(client))
    r = chat(client, "When should I take Metformin?")
    assert "20:30" in r["answer"] and "After dinner" in r["answer"]
    h = chat(client, "When was that changed?", cid=r["conversation_id"])
    assert h["intent"] == "MEDICATION_HISTORY" and SAMPLE_TITLE in h["answer"] and "27 November 2026" in h["answer"]
    assert "13:00 → 20:30" in h["answer"]
    assert any(x["type"] == "prescription" for x in h["referenced_records"])
    today = chat(client, "Which medicines am I taking today?")
    assert {"Amlodipine", "Metformin", "Atorvastatin"} <= {x["label"].split()[0] for x in today["referenced_records"] if x["type"] == "medication"}


def test_symptom_journal_and_factual_timeline(client):
    activate(client, reviewed_sample(client))
    r = client.post("/api/symptoms", json={"symptom": "Headache", "onsetDate": "2026-12-01", "duration": "3 days", "severity": "mild",
                                            "notes": "worse in the evening"}).json()
    assert r["urgent"] is None and r["entry"]["basis"] == "patient_reported"
    assert client.post("/api/symptoms", json={"symptom": "x", "severity": "terrible"}).status_code == 422
    tl = client.get("/api/timeline").json()
    kinds = [(e["kind"], e["dateType"]) for e in tl["events"]]
    assert kinds[0] == ("symptom_onset", "patient_reported_onset"), "dated by the patient-reported onset"
    assert ("medication_changed", "recorded_change_date") in kinds and ("symptom_reported", "recorded_date") in kinds
    assert "does not mean one caused the other" in tl["note"]
    assert [m["medicine"] for m in tl["undatedMedicines"]] == ["Amlodipine", "Atorvastatin"]
    for e in tl["events"]:
        assert not re.search(r"caus|because|due to|side effect", e["text"], re.I)
    t = chat(client, "Show my symptom and medicine timeline")
    assert "Headache" in t["answer"] and "Metformin" in t["answer"] and "caused the other" in t["answer"]


def test_symptom_conversation_summary_becomes_a_journal_entry(client):
    r = chat(client, "I feel dizzy")
    cid = r["conversation_id"]
    for answer in ("since this morning, still dizzy", "no, none of those"):
        r = chat(client, answer, cid=cid)
    assert r["symptom"]["questionType"] == "save_summary", r["answer"]
    r = chat(client, cid=cid, action="save_symptom_summary")
    entries = client.get("/api/symptoms").json()["entries"]
    assert entries and entries[0]["source"] == "conversation" and entries[0]["symptom"].lower().startswith("dizz")
    assert any(a["label"] == "Show my symptom and medicine timeline" for a in r["suggested_actions"])


def test_warning_signs_still_escalate(client):
    r = chat(client, "I have chest pain and trouble breathing")
    assert r["response_type"] == "urgent" and r["safety_level"] == "urgent" and "108" in r["answer"]
    s = client.post("/api/symptoms", json={"symptom": "Chest pain", "severity": "severe"}).json()
    assert s["urgent"] and "108" in s["urgent"]["message"] and "cannot rule out urgent illness" in s["urgent"]["message"]


def test_consultation_summary_is_accurate_and_labelled(client):
    activate(client, reviewed_sample(client))
    client.post("/api/symptoms", json={"symptom": "Headache", "onsetDate": "2026-12-01", "severity": "mild"})
    r = chat(client, "What are the side effects of Metformin?")
    chat(client, cid=r["conversation_id"], action="confirm", action_id=r["suggested_actions"][0]["id"])
    s = client.get("/api/consultation-summary").json()
    sec = s["sections"]
    assert sec["patient"]["name"] == "Meenakshi R." and sec["patient"]["synthetic"]
    assert [c["name"] for c in sec["conditions"]] == ["Type 2 diabetes", "Hypertension"]
    assert sec["allergies"]["status"] == "unknown" and sec["allergies"]["basis"] == "awaiting_review"
    met = next(m for m in sec["activeMedications"] if m["name"] == "Metformin")
    assert met["time"] == "20:30" and met["basis"] == "patient_confirmed_prescription"
    assert next(m for m in sec["activeMedications"] if m["name"] == "Amlodipine")["basis"] == "recorded_fact"
    assert sec["recentMedicationChanges"][0]["fields"]["time"] == {"before": "13:00", "after": "20:30"}
    assert sec["sourcePrescriptions"][0]["title"] == SAMPLE_TITLE and sec["sourcePrescriptions"][0]["prescribedDate"] == "2026-11-27"
    assert sec["patientReportedSymptoms"][0]["symptom"] == "Headache"
    assert sec["concerns"][0]["text"] == "What are the side effects of Metformin?"
    assert {r["medicine"] for r in sec["publishedReferences"]} == {"Amlodipine", "Atorvastatin", "Metformin"}
    assert any("Allergy status not recorded" in a["text"] for a in sec["awaitingReview"])
    text = s["text"]
    for heading in ("1. Patient", "2. Conditions", "3. Allergies", "4. Active medications", "5. Recent medication changes",
                    "6. Source prescriptions", "7. Patient-reported symptoms", "8. Chronology", "9. Questions and concerns",
                    "10. Published general medicine information", "11. Unknown or unverified information"):
        assert heading in text
    assert "not clinician-verified" in text and "not a diagnosis" in s["disclaimer"].lower()
    assert not re.search(r"diagnos(?:is|ed) (?:of|with)|recommend(?:ed)? (?:to|that)|should (?:stop|start|change)", text, re.I)


def test_chat_summary_includes_recorded_changes(client):
    activate(client, reviewed_sample(client))
    r = chat(client, "Prepare a summary for my doctor")
    assert r["intent"] == "PREPARE_SUMMARY" and "Metformin 500 mg" in r["answer"]


def test_full_demo_reset_restores_a_clean_synthetic_session(client):
    activate(client, reviewed_sample(client))
    client.post("/api/symptoms", json={"symptom": "Headache"})
    r = chat(client, "What are the side effects of Metformin?")
    chat(client, cid=r["conversation_id"], action="confirm", action_id=r["suggested_actions"][0]["id"])
    assert client.post("/api/demo/reset-all", json={}).status_code == 400, "needs explicit confirmation"
    assert client.post("/api/demo/reset-all", json={"confirm": True}).json() == {"status": "reset"}
    assert meds(client)["metformin"]["time"] == "13:00"
    assert client.get("/api/prescriptions").json()["prescriptions"] == []
    assert client.get("/api/symptoms").json()["entries"] == []
    assert client.get("/api/timeline").json()["events"] == []
    assert client.get("/api/consultation-summary").json()["sections"]["concerns"] == []
    assert client.get(f"/api/chat/{r['conversation_id']}").status_code == 404
    assert len(sample(client)["items"]) == 3, "the sample journey can be repeated"


def test_existing_round2_database_is_migrated_in_place(tmp_path, monkeypatch):
    """A database created before Sprint 2 (no extraction/detail columns) upgrades without losing data."""
    import sqlite3
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE medications (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, name TEXT NOT NULL, name_ta TEXT, name_hi TEXT, "
                 "strength TEXT NOT NULL, time TEXT NOT NULL, instruction TEXT, instruction_ta TEXT, instruction_hi TEXT, status TEXT NOT NULL "
                 "DEFAULT 'active', verification TEXT NOT NULL, source TEXT NOT NULL, prescription_id TEXT, created_at TEXT NOT NULL, "
                 "updated_at TEXT NOT NULL, discontinued_at TEXT)")
    conn.execute("CREATE TABLE prescriptions (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL, "
                 "prescribed_date TEXT, clinician_name TEXT, clinician_registration TEXT, status TEXT NOT NULL, verification TEXT NOT NULL, "
                 "file_name TEXT, stored_name TEXT, content_type TEXT, size_bytes INTEGER, sha256 TEXT, created_at TEXT NOT NULL, "
                 "updated_at TEXT NOT NULL, activated_at TEXT, activation TEXT)")
    conn.execute("CREATE TABLE prescription_items (id TEXT PRIMARY KEY, prescription_id TEXT NOT NULL, position INTEGER NOT NULL, action TEXT NOT NULL, "
                 "target_medicine_id TEXT, name TEXT, name_ta TEXT, name_hi TEXT, strength TEXT, time TEXT, instruction TEXT, instruction_ta TEXT, "
                 "instruction_hi TEXT, source_text TEXT NOT NULL, origin TEXT NOT NULL, decision TEXT NOT NULL DEFAULT 'pending', "
                 "corrected INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)")
    t = "2026-11-30T10:00:00+05:30"
    for mid, name, strength, clock in (("amlodipine", "Amlodipine", "5 mg", "08:00"), ("metformin", "Metformin", "500 mg", "21:15"),
                                       ("atorvastatin", "Atorvastatin", "10 mg", "20:00")):
        conn.execute("INSERT INTO medications (id, patient_id, name, strength, time, verification, source, created_at, updated_at) "
                     "VALUES (?, 'meenakshi', ?, ?, ?, 'synthetic_verified', 'baseline', ?, ?)", (mid, name, strength, clock, t, t))
    conn.execute("INSERT INTO prescriptions (id, patient_id, title, kind, status, verification, created_at, updated_at) "
                 "VALUES ('rx-old', 'meenakshi', 'Old draft', 'demo', 'draft', 'unverified', ?, ?)", (t, t))
    conn.execute("INSERT INTO prescription_items (id, prescription_id, position, action, name, strength, time, source_text, origin, updated_at) "
                 "VALUES ('item-old', 'rx-old', 0, 'add', 'Vitamin D3', '1000 IU', '09:00', 'old line', 'demo_candidate', ?)", (t,))
    conn.commit()
    conn.close()
    for k in ("AARA_HOSTED_DEMO", "VERCEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("main.DB_PATH", str(path))
    with TestClient(app) as c:
        assert meds(c)["metformin"]["time"] == "21:15", "existing schedule kept"
        old = c.get("/api/prescriptions/rx-old").json()
        assert old["items"][0]["name"] == "Vitamin D3" and old["items"][0]["dose"] is None and old["items"][0]["flags"] == []
        assert old["extraction"]["status"] is None and old["events"] == []
        assert sample(c)["extraction"]["status"] == "extracted", "new features work on the migrated database"
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(medications)")}
    assert {"dose", "frequency", "duration", "formulation", "route"} <= cols
