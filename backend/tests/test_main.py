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
