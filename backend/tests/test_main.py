from datetime import datetime
from zoneinfo import ZoneInfo
from main import answer, nearest_medication

def test_tamil_next_medicine():
    result = answer("என் அடுத்த மாத்திரை எப்போ?", "ta-IN", datetime(2026,11,28,12,0,tzinfo=ZoneInfo("Asia/Kolkata")))
    assert result["medicine_id"] == "metformin"
    assert "மதியம் 1" in result["reply"]

def test_after_last_medicine():
    med, day = nearest_medication(datetime(2026,11,28,22,0,tzinfo=ZoneInfo("Asia/Kolkata")))
    assert med["id"] == "amlodipine" and day == "tomorrow"

def test_emergency_priority():
    result = answer("I have chest pain and dizziness", "en-IN")
    assert result["intent"] == "urgent"

def test_voice_does_not_confirm():
    result = answer("I took my tablet", "en-IN")
    assert result["intent"] == "confirm_request"


# --- Friendly Tamil medication response & speech ---------------------------
import re

import pytest
from fastapi.testclient import TestClient

from main import (MEDICATIONS, app, tamil_medication_response, tamil_number, tamil_strength_spoken,
                  tamil_time_display, tamil_time_period, tamil_time_spoken)

IST = ZoneInfo("Asia/Kolkata")
SAT_NOON = datetime(2026, 11, 28, 12, 0, tzinfo=IST)  # Saturday
ASK_TA = "என் அடுத்த மாத்திரை எப்போ?"


@pytest.mark.parametrize("clock,spoken", [
    ("08:00", "காலை எட்டு மணிக்கு"),
    ("13:00", "மதியம் ஒரு மணிக்கு"),
    ("20:00", "இரவு எட்டு மணிக்கு"),
    ("12:00", "மதியம் பன்னிரண்டு மணிக்கு"),
    ("00:00", "இரவு பன்னிரண்டு மணிக்கு"),
    ("05:15", "அதிகாலை ஐந்து மணி பதினைந்து நிமிடத்துக்கு"),
    ("08:30", "காலை எட்டு மணி முப்பது நிமிடத்துக்கு"),
    ("11:21", "காலை பதினொரு மணி இருபத்தி ஒரு நிமிடத்துக்கு"),
    ("17:45", "மாலை ஐந்து மணி நாற்பத்தி ஐந்து நிமிடத்துக்கு"),
    ("23:59", "இரவு பதினொரு மணி ஐம்பத்தி ஒன்பது நிமிடத்துக்கு"),
])
def test_tamil_time_spoken(clock, spoken):
    assert tamil_time_spoken(clock) == spoken
    assert not re.search(r"\d", spoken)


def test_tamil_time_display_keeps_exact_time():
    assert tamil_time_display("13:00") == "மதியம் 1 மணிக்கு (13:00)"
    assert tamil_time_display("08:30") == "காலை 8:30 மணிக்கு (08:30)"


def test_tamil_number_and_period_edges():
    assert [tamil_number(n) for n in (1, 10, 11, 19, 20, 21, 59)] == [
        "ஒன்று", "பத்து", "பதினொன்று", "பத்தொன்பது", "இருபது", "இருபத்தி ஒன்று", "ஐம்பத்தி ஒன்பது"]
    assert tamil_time_period(3) == "இரவு" and tamil_time_period(4) == "அதிகாலை"
    assert tamil_time_period(11) == "காலை" and tamil_time_period(16) == "மாலை"
    with pytest.raises(ValueError):
        tamil_number(60)
    with pytest.raises(ValueError):
        tamil_time_spoken("8:00 AM")


def test_tamil_strength_spoken_keeps_number():
    assert tamil_strength_spoken("500 mg") == "500 மில்லிகிராம்"
    assert tamil_strength_spoken("2.5 mg") == "2.5 மில்லிகிராம்"
    assert tamil_strength_spoken("1 tablet") == "1 tablet"


@pytest.mark.parametrize("now,med_id,day_phrase", [
    (datetime(2026, 11, 28, 7, 0, tzinfo=IST), "amlodipine", "இன்று சனிக்கிழமை"),
    (SAT_NOON, "metformin", "இன்று சனிக்கிழமை"),
    (datetime(2026, 11, 28, 15, 0, tzinfo=IST), "atorvastatin", "இன்று சனிக்கிழமை"),
    (datetime(2026, 11, 28, 22, 0, tzinfo=IST), "amlodipine", "நாளை ஞாயிற்றுக்கிழமை"),
])
def test_friendly_tamil_is_default_and_complete(now, med_id, day_phrase):
    med = next(m for m in MEDICATIONS if m["id"] == med_id)
    result = answer(ASK_TA, "ta-IN", now)
    assert result["medicine_id"] == med_id
    hour = int(med["time"][:2])
    for text in (result["reply"], result["speech"]):
        assert text.startswith("வணக்கம் மீனாட்சி அம்மா!")       # friendly style by default
        assert day_phrase in text                                 # correct day
        assert med["name"] in text                                # exact medicine name
        assert tamil_time_period(hour) in text                    # time-of-day name
        assert med["instruction_ta"] in text
        assert "சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணை" in text  # verified source
    # Display keeps the exact verified strength and HH:MM time.
    assert f"{med['name']} {med['strength']}" in result["reply"]
    assert f"({med['time']})" in result["reply"]
    # Speech has natural Tamil time words and no digit clock time.
    assert tamil_time_spoken(med["time"]) in result["speech"]
    assert not re.search(r"\d{1,2}:\d{2}", result["speech"])
    assert tamil_strength_spoken(med["strength"]) in result["speech"]


def test_medication_details_are_exact():
    result = answer(ASK_TA, "ta-IN", SAT_NOON)
    assert result["medication"] == {
        "id": "metformin", "name": "Metformin", "strength": "500 mg", "time": "13:00",
        "time_name_ta": "மதியம்", "time_name_hi": "दोपहर", "day": "today", "date": "2026-11-28",
        "weekday_ta": "சனிக்கிழமை", "weekday_hi": "शनिवार", "weekday_en": "Saturday", "instruction": "After lunch",
        "verified": True, "source": "synthetic verified schedule / scripted safety flows", "confirmed_at": None,
        "verification": "synthetic_verified", "prescriptionId": None}


def test_tomorrow_date_rolls_over():
    result = answer(ASK_TA, "ta-IN", datetime(2026, 11, 30, 21, 0, tzinfo=IST))  # Monday night
    assert result["medication"]["date"] == "2026-12-01"
    assert "நாளை செவ்வாய்க்கிழமை" in result["speech"]


def test_concise_style_still_complete():
    med = next(m for m in MEDICATIONS if m["id"] == "metformin")
    display, speech = tamil_medication_response(med, "today", SAT_NOON, style="concise")
    assert not display.startswith("வணக்கம்")
    assert "Metformin 500 mg" in display and "மதியம் 1 மணிக்கு (13:00)" in display
    assert "மதியம் ஒரு மணிக்கு" in speech and "சரிபார்க்கப்பட்ட" in speech


def test_english_response_and_speech():
    result = answer("When is my next tablet?", "en-IN", SAT_NOON)
    assert "Metformin 500 mg at 13:00 today, Saturday" in result["reply"]
    assert "at 1 PM today, Saturday" in result["speech"]
    assert "verified synthetic demo schedule" in result["speech"]


def test_non_medication_intents_have_speech():
    for text in ("I have chest pain", "Enakku thala suthudhu", "I took my tablet", "hello"):
        result = answer(text, "ta-IN", SAT_NOON)
        assert result["speech"] == result["reply"]


# --- API contract: existing endpoints unchanged, new fields additive --------
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("main.DB_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as c:
        yield c


def test_api_ask_backward_compatible(client):
    body = client.post("/api/ask", json={"text": ASK_TA}).json()
    for key in ("transcript", "language", "source", "mode", "intent", "reply", "safety", "medicine_id"):
        assert key in body
    assert body["language"] == "ta-IN"
    assert body["reply"].startswith("வணக்கம்") and body["speech"].startswith("வணக்கம்")
    concise = client.post("/api/ask", json={"text": ASK_TA, "style": "concise"}).json()
    assert not concise["reply"].startswith("வணக்கம்")
    assert client.post("/api/ask", json={"text": ASK_TA, "style": "rude"}).status_code == 422


def test_other_endpoints_unchanged(client):
    health = client.get("/api/health").json()
    assert {k: health[k] for k in ("status", "mode", "api_key_required")} == {"status": "ok", "mode": "synthetic-demo", "api_key_required": False}
    assert client.get("/api/patient").json()["id"] == "meenakshi"
    meds = client.get("/api/medications").json()
    assert [(m["name"], m["strength"], m["time"]) for m in meds["medications"]] == [
        ("Amlodipine", "5 mg", "08:00"), ("Metformin", "500 mg", "13:00"), ("Atorvastatin", "10 mg", "20:00")]
    assert client.post("/api/confirm", json={"medicine_id": "metformin"}).status_code == 400
    assert client.post("/api/confirm", json={"medicine_id": "nope", "explicitly_confirmed": True}).status_code == 404
    assert client.post("/api/confirm", json={"medicine_id": "metformin", "explicitly_confirmed": True}).json()["status"] == "confirmed_by_patient"
