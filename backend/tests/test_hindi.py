"""Phase 2: Hindi / Hinglish medication and symptom conversations, language switching and persistence."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import conversation as conv
import main
from main import MEDICATIONS, PATIENT, answer, app, hindi_strength_spoken, hindi_time_display, hindi_time_spoken

IST = ZoneInfo("Asia/Kolkata")
SAT_NOON = datetime(2026, 11, 28, 12, 0, tzinfo=IST)
HI_OPEN = "मुझे चक्कर आ रहे हैं।"
HI_ONSET_Q = "मीनाक्षी जी, चक्कर कब से आ रहे हैं? क्या अभी भी चक्कर आ रहे हैं?"
HI_RED_Q = "क्या आपको सीने में दर्द, सांस लेने में तकलीफ़, बेहोशी, बोलने में परेशानी, या शरीर के एक तरफ़ कमज़ोरी है?"
TA_ONSET_Q = "மீனாட்சி அம்மா, தலைசுற்றல் எப்போ ஆரம்பிச்சது? இப்போவும் தலைசுற்றுதா?"
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "hi.db"))
    with TestClient(app) as c:
        yield c


def say(client, text, cid=None, language="hi-IN"):
    r = client.post("/api/ask", json={"text": text, "language": language, "conversationId": cid})
    assert r.status_code == 200, r.text
    return r.json()


def no_diagnosis_or_med_change_hi(text):
    for name in ("amlodipine", "metformin", "atorvastatin"):
        assert name not in text.lower()
    for phrase in ("आपको .* बीमारी है", "दवा की वजह से है", "दवाई बंद कर दीजिए", "दवा कम कर दीजिए", "साइड इफेक्ट है"):
        assert not re.search(phrase, text), phrase


# --------------------------------------------------------------------------
# Hindi / Hinglish medication queries
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["आरा, मेरी अगली दवाई कब लेनी है?", "मेरी अगली दवा कब है?", "Mujhe agali dawai kab leni hai?",
                                  "agli goli kab leni hai", "अगली गोली कब लूँ?"])
def test_hindi_next_medication(text):
    r = answer(text, "hi-IN", SAT_NOON)
    assert r["intent"] == "next_medication" and r["medicine_id"] == "metformin"
    assert r["reply"] == ("नमस्ते मीनाक्षी जी! आज शनिवार है। आपकी अगली दवाई Metformin 500 mg है। इसे दोपहर 1 बजे (13:00) लेना है। "
                          "दोपहर के खाने के बाद लीजिए। यह जानकारी सत्यापित नमूना दवा-सूची से ली गई है। अपना ध्यान रखिए!")
    assert "दोपहर एक बजे" in r["speech"] and "Metformin 500 मिलीग्राम" in r["speech"]
    assert not re.search(r"\d{1,2}:\d{2}", r["speech"])


def test_hindi_next_medication_tomorrow_and_weekday():
    r = answer("अगली दवाई कब है?", "hi-IN", datetime(2026, 11, 28, 22, 0, tzinfo=IST))
    assert r["medicine_id"] == "amlodipine" and "कल रविवार है" in r["reply"] and "सुबह आठ बजे" in r["speech"]
    assert "डॉक्टर की सलाह के अनुसार लीजिए" in r["reply"]


def test_hindi_medication_list_uses_database_and_confirmation_state(client):
    assert client.post("/api/confirm", json={"medicine_id": "amlodipine", "explicitly_confirmed": True}).status_code == 200
    r = say(client, "मैं कौन-कौन सी दवाइयाँ ले रही हूँ?")
    assert r["intent"] == "medication_list" and r["conversationId"] is None
    for med in MEDICATIONS:
        assert f"{hindi_time_display(med['time'])} {med['name']} {med['strength']}" in r["reply"]
        assert f"{hindi_time_spoken(med['time'])} {med['name']} {hindi_strength_spoken(med['strength'])}" in r["speech"]
    assert "Amlodipine 5 mg — आज लेने की पुष्टि हो चुकी है" in r["reply"]
    assert "Metformin 500 mg — अभी पुष्टि नहीं हुई है" in r["reply"]
    states = {m["id"]: bool(m["confirmed_at"]) for m in r["medications"]}
    assert states == {"amlodipine": True, "metformin": False, "atorvastatin": False}


@pytest.mark.parametrize("text", ["कौन सी दवाइयां लेनी हैं?", "मेरी सारी दवाइयाँ बताइए", "kaun kaun si dawaiyan le rahi hoon"])
def test_hindi_medication_list_phrasings(text):
    assert answer(text, "hi-IN", SAT_NOON)["intent"] == "medication_list"


def test_next_medication_mentions_existing_confirmation():
    r = answer("अगली दवाई कब है?", "hi-IN", SAT_NOON, confirmed={"metformin": "2026-11-28T11:58:00+05:30"})
    assert "आप आज इसे लेने की पुष्टि पहले ही कर चुकी हैं।" in r["reply"]
    assert r["medication"]["confirmed_at"] == "2026-11-28T11:58:00+05:30"


@pytest.mark.parametrize("text", ["मैंने दवाई ले ली।", "मैंने गोली खा ली", "maine dawai le li", "मैं दवा ले चुकी हूँ"])
def test_hindi_voice_does_not_confirm_dose(client, text):
    r = say(client, text)
    assert r["intent"] == "confirm_request" and "बटन" in r["reply"]
    meds = client.get("/api/medications").json()["medications"]
    assert all(m["confirmed_at"] is None for m in meds)


def test_hindi_unknown_reply_is_hindi():
    r = answer("नमस्ते", "hi-IN", SAT_NOON)
    assert r["intent"] == "unknown" and DEVANAGARI.search(r["reply"])


# --------------------------------------------------------------------------
# Hindi pronunciation of time and dose
# --------------------------------------------------------------------------

@pytest.mark.parametrize("clock,spoken", [
    ("08:00", "सुबह आठ बजे"), ("13:00", "दोपहर एक बजे"), ("20:00", "रात आठ बजे"), ("12:00", "दोपहर बारह बजे"),
    ("00:00", "रात बारह बजे"), ("08:30", "सुबह साढ़े आठ बजे"), ("13:30", "दोपहर डेढ़ बजे"), ("14:30", "दोपहर ढाई बजे"),
    ("08:15", "सुबह सवा आठ बजे"), ("08:45", "सुबह पौने नौ बजे"), ("12:45", "दोपहर पौने एक बजे"), ("17:00", "शाम पाँच बजे"),
    ("20:20", "रात आठ बजकर बीस मिनट पर"), ("05:59", "सुबह पाँच बजकर उनसठ मिनट पर"),
])
def test_hindi_time_spoken(clock, spoken):
    assert hindi_time_spoken(clock) == spoken
    assert not re.search(r"\d", spoken)


def test_hindi_time_display_and_strength():
    assert hindi_time_display("13:00") == "दोपहर 1 बजे (13:00)"
    assert hindi_time_display("08:30") == "सुबह 8:30 बजे (08:30)"
    assert hindi_strength_spoken("500 mg") == "500 मिलीग्राम" and hindi_strength_spoken("2.5 mg") == "2.5 मिलीग्राम"
    assert hindi_strength_spoken("1 tablet") == "1 tablet"
    assert main.hindi_number(1) == "एक" and main.hindi_number(59) == "उनसठ"
    with pytest.raises(ValueError):
        main.hindi_number(60)


# --------------------------------------------------------------------------
# Hindi symptom recognition and multi-turn conversation
# --------------------------------------------------------------------------

@pytest.mark.parametrize("text", [HI_OPEN, "मेरा सिर घूम रहा है।", "Mujhe chakkar aa rahe hain.", "sar ghoom raha hai",
                                  "मुझे बेहोशी जैसा लग रहा है", "आरा, मुझे चक्कर आ रहे हैं"])
def test_hindi_dizziness_recognition(text):
    assert conv.detect_symptoms(text) == ["dizziness"]
    assert conv.find_warning_signs(text)[0] == []


@pytest.mark.parametrize("text", ["मेरे सिर में दर्द है।", "सिरदर्द हो रहा है", "sir mein dard hai", "सर दर्द"])
def test_hindi_headache_distinct_from_dizziness(text):
    assert conv.detect_symptoms(text) == ["headache"]


def test_hindi_full_dizziness_flow(client):
    r = say(client, HI_OPEN)
    assert r["reply"] == HI_ONSET_Q and r["questionType"] == "onset" and r["conversationStatus"] == "active"
    cid = r["conversationId"]
    r = say(client, "आधे घंटे से", cid)
    assert r["reply"] == HI_RED_Q and r["questionType"] == "red_flags" and r["conversationId"] == cid
    r = say(client, "नहीं", cid)
    assert r["questionType"] == "save_summary" and r["safetyLevel"] == "follow_up"
    assert "आपने बताया कि" in r["reply"] and "डॉक्टर को" in r["reply"] and "108" in r["reply"] and "सेव कर दूँ" in r["reply"]
    no_diagnosis_or_med_change_hi(r["reply"])
    r = say(client, "हाँ", cid)
    assert r["conversationStatus"] == "completed"
    s = r["summary"]
    assert s["symptomLabel"] == "चक्कर" and s["onsetReported"] == "आधे घंटे से"
    assert "मरीज़ ने पूछे गए ख़तरे के लक्षणों से इनकार किया" in s["warningSignsResult"]
    assert "निदान नहीं" in s["disclaimer"] and "लक्षणों का सारांश" in s["text"]


def test_hindi_headache_flow(client):
    r = say(client, "मेरे सिर में दर्द है।")
    assert r["conversation"]["symptom"] == "headache" and "सिरदर्द कब से है" in r["reply"]
    r = say(client, "सुबह से", r["conversationId"])
    assert r["questionType"] == "red_flags" and "गर्दन में अकड़न" in r["reply"]


@pytest.mark.parametrize("text", ["नहीं", "जी नहीं", "कुछ नहीं है", "इनमें से कोई भी नहीं", "कुछ भी नहीं", "nahi", "kuch bhi nahi",
                                  "सीने में दर्द, सांस की तकलीफ़ कुछ नहीं है"])
def test_hindi_clear_negatives(text):
    assert conv.classify_red_flag_answer(text, "dizziness") == ("none", [])


@pytest.mark.parametrize("text", ["पता नहीं", "शायद", "पक्का नहीं कह सकती", "maloom nahi"])
def test_hindi_ambiguous_answers_not_assumed_negative(text):
    assert conv.classify_red_flag_answer(text, "dizziness")[0] == "ambiguous"


def test_hindi_partial_and_ambiguous_clarification(client):
    cid = say(client, HI_OPEN)["conversationId"]
    say(client, "आधे घंटे से", cid)
    r = say(client, "सीने में दर्द नहीं है", cid)
    assert r["event"] == "clarify" and "बाक़ी लक्षणों" in r["reply"]
    r = say(client, "पता नहीं", cid)
    assert r["safetyLevel"] == "seek_care" and "अस्पताल" in r["reply"]


@pytest.mark.parametrize("text,flag", [
    ("सीने में दर्द हो रहा है", "chest_pain"), ("छाती में दबाव है", "chest_pain"), ("सांस लेने में तकलीफ़ है", "breathing"),
    ("मैं बेहोश हो गई थी", "fainting"), ("बोलने में परेशानी हो रही है", "speech"), ("ज़ुबान लड़खड़ा रही है", "speech"),
    ("एक तरफ़ हाथ में कमज़ोरी है", "one_sided_weakness"), ("seene mein dard hai", "chest_pain"), ("saans phool rahi hai", "breathing"),
    ("सांस फूल रही है, सीने में दर्द नहीं", "breathing"),
])
def test_hindi_warning_signs(text, flag):
    assert flag in conv.find_warning_signs(text)[0]


@pytest.mark.parametrize("answers", [[], ["आधे घंटे से"], ["आधे घंटे से", "पता नहीं"]])
def test_hindi_emergency_interrupts_any_stage(client, answers):
    cid = say(client, HI_OPEN)["conversationId"]
    for a in answers:
        say(client, a, cid)
    r = say(client, "अभी सीने में दर्द हो रहा है", cid)
    assert r["conversationStatus"] == "escalated" and r["safetyLevel"] == "urgent" and r["requiresUserResponse"] is False
    assert "108" in r["reply"] and "सीने में दर्द" in r["reply"] and "?" not in r["reply"]


def test_hindi_yes_to_warning_signs_escalates(client):
    cid = say(client, HI_OPEN)["conversationId"]
    say(client, "आधे घंटे से", cid)
    assert say(client, "हाँ", cid)["conversationStatus"] == "escalated"


def test_hindi_standalone_emergency():
    r = answer("मुझे सीने में दर्द है", "hi-IN", SAT_NOON)
    assert r["intent"] == "urgent" and "108" in r["reply"] and "इमरजेंसी" in r["reply"]


@pytest.mark.parametrize("text", ["क्या यह दवाई की वजह से है?", "क्या मैं दवा बंद कर दूँ?", "क्या यह साइड इफेक्ट है?"])
def test_hindi_cause_and_med_change_questions(client, text):
    cid = say(client, HI_OPEN)["conversationId"]
    r = say(client, text, cid)
    assert r["questionType"] == "onset" and "मैं नहीं बता सकती" in r["reply"] and "बंद, कम या बदलिए मत" in r["reply"]
    no_diagnosis_or_med_change_hi(r["reply"])


def test_hindi_voice_controls(client):
    cid = say(client, HI_OPEN)["conversationId"]
    r = say(client, "फिर से बोलिए", cid)
    assert r["event"] == "repeat" and HI_ONSET_Q in r["reply"]
    assert say(client, "रद्द करो", cid)["conversationStatus"] == "cancelled"


def test_hindi_medication_question_mid_conversation(client):
    cid = say(client, HI_OPEN)["conversationId"]
    r = say(client, "मेरी अगली दवाई कब है?", cid)
    assert r["intent"] == "next_medication" and r["reply"].endswith(HI_ONSET_Q)
    assert say(client, "आधे घंटे से", cid)["questionType"] == "red_flags"


def test_all_hindi_messages_exist_and_avoid_diagnosis():
    for key in ("ask_symptom", "onset_dizziness", "onset_headache", "red_flags_dizziness", "red_flags_headache", "guidance_dizziness",
                "guidance_headache", "red_flags_unclear_final", "emergency", "no_cause", "cancelled", "summary_saved"):
        text = conv.msg(key, "hi", PATIENT, flags="x", denied="x")
        assert DEVANAGARI.search(text), key
        no_diagnosis_or_med_change_hi(text)
    assert all("hi" in labels for labels in conv.FLAG_LABELS.values())


# --------------------------------------------------------------------------
# Normalisation of Hindi spelling variants
# --------------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [("तकलीफ़", "तकलीफ"), ("दवाइयाँ", "दवाइयां"), ("कमज़ोरी", "कमजोरी"), ("हाँ", "हां")])
def test_nukta_and_chandrabindu_variants_match(a, b):
    assert conv.normalize(a) == conv.normalize(b)


def test_no_pattern_contains_unfolded_devanagari():
    """A pattern with a nukta or chandrabindu can never match normalised input."""
    import main as m
    sources = [conv.UNCERTAIN, conv.AFFIRM, conv.GLOBAL_NEG, conv.PRESYNCOPE, conv.GENERAL_UNWELL, conv.ONSET_PATTERNS, conv.STILL_PRESENT,
               conv.RESOLVED, conv.MED_CHANGE_OR_CAUSE, conv.REPEAT_CMDS, conv.CANCEL_CMDS, conv.SAVE_YES, conv.SAVE_NO,
               [conv.TA_NEG, conv.TA_AFFIRM_VERB, conv.NEG_ONLY_TOKENS, conv.FILLER_TOKENS], m.MEDICATION_LIST_PATTERNS, m.TOOK_PATTERNS,
               list(m.MEDICINE_WORDS)]
    sources += list(conv.SYMPTOM_PATTERNS.values()) + list(conv.WARNING_PATTERNS.values())
    sources += [p for extra in conv.RED_FLAG_EXTRA.values() for p in extra.values()]
    bad = [p for group in sources for p in group if re.search("[़ँक़-य़]", p)]
    assert bad == []


# --------------------------------------------------------------------------
# Language switching and persistence
# --------------------------------------------------------------------------

def test_language_preference_persists(client, tmp_path):
    assert client.get("/api/patient").json()["language"] == "ta-IN"  # default
    r = client.put("/api/patient/preferences", json={"language": "hi-IN"})
    assert r.status_code == 200 and r.json()["language"] == "hi-IN"
    assert client.get("/api/patient").json()["language"] == "hi-IN"
    meds = client.get("/api/medications").json()
    assert meds["patient"]["language"] == "hi-IN" and meds["patient"]["supportedLanguages"] == ["ta-IN", "hi-IN", "en-IN"]
    # Patient record and schedule are unchanged by the preference.
    assert meds["patient"]["id"] == "meenakshi" and meds["patient"]["name"] == "Meenakshi R."
    assert [(m["name"], m["strength"], m["time"]) for m in meds["medications"]] == [(m["name"], m["strength"], m["time"]) for m in MEDICATIONS]
    assert client.put("/api/patient/preferences", json={"language": "fr-FR"}).status_code == 422


def test_language_preference_survives_restart(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "restart.db"))
    with TestClient(app) as c:
        c.put("/api/patient/preferences", json={"language": "en-IN"})
    with TestClient(app) as c:  # new app lifecycle, same SQLite file
        assert c.get("/api/patient").json()["language"] == "en-IN"


def test_switching_language_mid_conversation_keeps_context(client):
    r = say(client, "எனக்கு லைட்டா தல சுத்துற மாதிரி இருக்கு", language="ta-IN")
    cid = r["conversationId"]
    assert r["reply"] == TA_ONSET_Q
    r = say(client, "आधे घंटे से", cid, "hi-IN")  # patient switches to Hindi
    assert r["conversationId"] == cid and r["reply"] == HI_RED_Q
    r = client.post(f"/api/conversations/{cid}/repeat", json={"language": "en-IN"}).json()
    assert r["reply"].startswith("Do you have any chest pain")
    langs = [t["language"] for t in r["conversation"]["turns"] if t["role"] == "aara"]
    assert langs == ["ta-IN", "hi-IN", "en-IN"]
    r = say(client, "no", cid, "en-IN")
    assert r["questionType"] == "save_summary"
    assert client.get(f"/api/conversations/{cid}").json()["conversation"]["answers"]["onset"] == "आधे घंटे से"


def test_same_schedule_in_all_three_languages(client):
    replies = {lang: say(client, q, language=lang) for lang, q in
               [("ta-IN", "என் அடுத்த மாத்திரை எப்போ?"), ("hi-IN", "मेरी अगली दवाई कब है?"), ("en-IN", "When is my next medicine?")]}
    assert len({r["medicine_id"] for r in replies.values()}) == 1
    med = next(m for m in MEDICATIONS if m["id"] == replies["hi-IN"]["medicine_id"])
    for r in replies.values():
        assert f"{med['name']} {med['strength']}" in r["reply"] and med["time"] in r["reply"]


# --------------------------------------------------------------------------
# Tamil and English regressions
# --------------------------------------------------------------------------

def test_tamil_and_english_unchanged():
    ta = answer("என் அடுத்த மாத்திரை எப்போ?", "ta-IN", SAT_NOON)
    assert ta["reply"] == ("வணக்கம் மீனாட்சி அம்மா! இன்று சனிக்கிழமை, உங்கள் அடுத்த மருந்து Metformin 500 mg. அதை மதியம் 1 மணிக்கு (13:00) "
                           "எடுத்துக்கொள்ள வேண்டும். மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள். இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து "
                           "அட்டவணையிலிருந்து எடுக்கப்பட்டது. உங்களை கவனித்துக்கொள்ளுங்கள்!")
    en = answer("When is my next medicine?", "en-IN", SAT_NOON)
    assert en["reply"] == ("Your next scheduled medicine is Metformin 500 mg at 13:00 today, Saturday. After lunch. "
                           "This is from the verified synthetic demo schedule.")
    assert answer("I feel dizzy", "en-IN", SAT_NOON)["reply"].startswith("Meenakshi, when did the dizziness start?")


def test_tamil_and_english_medication_list():
    ta = answer("என்னென்ன மாத்திரை சாப்பிடுறேன்?", "ta-IN", SAT_NOON, confirmed={"amlodipine": "x"})
    assert ta["intent"] == "medication_list" and "Amlodipine 5 mg — இன்று எடுத்ததாக உறுதிப்படுத்தப்பட்டது" in ta["reply"]
    en = answer("Which medicines am I taking?", "en-IN", SAT_NOON)
    assert en["intent"] == "medication_list" and "Metformin 500 mg at 13:00 — not yet confirmed" in en["reply"]
    assert "Metformin 500 mg at 1 PM — not yet confirmed" in en["speech"]
