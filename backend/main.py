"""Aara: deterministic, synthetic healthcare demo; no medical diagnosis."""
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Aara Demo API", version="0.1.0")
TZ = ZoneInfo("Asia/Kolkata")
DB_PATH = os.getenv("AARA_DB_PATH", "/tmp/aara-demo.db")
PATIENT = {"id": "meenakshi", "name": "Meenakshi R.", "name_ta": "மீனாட்சி", "age": 67, "language": "ta-IN", "demo": True,
           "conditions": ["Type 2 diabetes", "Hypertension"]}
MEDICATIONS = [
    {"id": "amlodipine", "name": "Amlodipine", "strength": "5 mg", "time": "08:00", "instruction": "As prescribed; check your verified instructions",
     "instruction_ta": "மருத்துவர் பரிந்துரைத்தபடி எடுத்துக்கொள்ளுங்கள்; சரிபார்க்கப்பட்ட வழிமுறைகளையும் பாருங்கள்.", "verified": True},
    {"id": "metformin", "name": "Metformin", "strength": "500 mg", "time": "13:00", "instruction": "After lunch",
     "instruction_ta": "மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்.", "verified": True},
    {"id": "atorvastatin", "name": "Atorvastatin", "strength": "10 mg", "time": "20:00", "instruction": "As prescribed; check your verified instructions",
     "instruction_ta": "மருத்துவர் பரிந்துரைத்தபடி எடுத்துக்கொள்ளுங்கள்; சரிபார்க்கப்பட்ட வழிமுறைகளையும் பாருங்கள்.", "verified": True},
]
SOURCE = "synthetic verified schedule / scripted safety flows"
SOURCE_TA = "இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணையிலிருந்து எடுக்கப்பட்டது."
SOURCE_EN = "This is from the verified synthetic demo schedule."

# --- Tamil speech helpers -------------------------------------------------
TA_WEEKDAYS = ("திங்கட்கிழமை", "செவ்வாய்க்கிழமை", "புதன்கிழமை", "வியாழக்கிழமை", "வெள்ளிக்கிழமை", "சனிக்கிழமை", "ஞாயிற்றுக்கிழமை")
_TA_UNITS = ("", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது")
_TA_TEENS = ("பத்து", "பதினொன்று", "பன்னிரண்டு", "பதிமூன்று", "பதினான்கு", "பதினைந்து", "பதினாறு", "பதினேழு", "பதினெட்டு", "பத்தொன்பது")
_TA_TENS = {2: ("இருபது", "இருபத்தி"), 3: ("முப்பது", "முப்பத்தி"), 4: ("நாற்பது", "நாற்பத்தி"), 5: ("ஐம்பது", "ஐம்பத்தி")}
# Adjectival forms used before a noun ("ஒரு மணி", "பதினொரு நிமிடம்").
_TA_ADJECTIVAL = {"ஒன்று": "ஒரு", "பதினொன்று": "பதினொரு"}
TA_UNITS_SPOKEN = {"mg": "மில்லிகிராம்", "mcg": "மைக்ரோகிராம்", "g": "கிராம்", "ml": "மில்லிலிட்டர்", "iu": "யூனிட்"}


def tamil_number(n, adjectival=False):
    """Tamil words for 1-59 (enough for clock hours and minutes)."""
    if not 1 <= n <= 59:
        raise ValueError(f"tamil_number supports 1-59, got {n}")
    if n < 10:
        word = _TA_UNITS[n]
    elif n < 20:
        word = _TA_TEENS[n - 10]
    else:
        whole, prefix = _TA_TENS[n // 10]
        word = whole if n % 10 == 0 else f"{prefix} {_TA_UNITS[n % 10]}"
    if adjectival:
        head, _, last = word.rpartition(" ")
        word = f"{head} {_TA_ADJECTIVAL.get(last, last)}".strip()
    return word


def tamil_time_period(hour):
    """Time-of-day name used in spoken Tamil (காலை / மதியம் / மாலை / இரவு)."""
    if 4 <= hour < 6:
        return "அதிகாலை"
    if 6 <= hour < 12:
        return "காலை"
    if 12 <= hour < 16:
        return "மதியம்"
    if 16 <= hour < 19:
        return "மாலை"
    return "இரவு"


def _parse_clock(clock):
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", clock)
    if not match:
        raise ValueError(f"Expected HH:MM 24-hour time, got {clock!r}")
    return int(match.group(1)), int(match.group(2))


def tamil_time_display(clock):
    """'13:00' -> 'மதியம் 1 மணிக்கு (13:00)': readable, keeps the exact verified time."""
    hour, minute = _parse_clock(clock)
    hour12 = hour % 12 or 12
    shown = f"{hour12}" if minute == 0 else f"{hour12}:{minute:02d}"
    return f"{tamil_time_period(hour)} {shown} மணிக்கு ({clock})"


def tamil_time_spoken(clock):
    """'13:00' -> 'மதியம் ஒரு மணிக்கு'; '08:30' -> 'காலை எட்டு மணி முப்பது நிமிடத்துக்கு'."""
    hour, minute = _parse_clock(clock)
    hour_words = tamil_number(hour % 12 or 12, adjectival=True)
    if minute == 0:
        return f"{tamil_time_period(hour)} {hour_words} மணிக்கு"
    return f"{tamil_time_period(hour)} {hour_words} மணி {tamil_number(minute, adjectival=True)} நிமிடத்துக்கு"


def tamil_strength_spoken(strength):
    """'500 mg' -> '500 மில்லிகிராம்'. The number is kept exactly; only the unit is voiced."""
    match = re.fullmatch(r"\s*([\d.]+)\s*([A-Za-z]+)\s*", strength)
    if not match or match.group(2).lower() not in TA_UNITS_SPOKEN:
        return strength
    return f"{match.group(1)} {TA_UNITS_SPOKEN[match.group(2).lower()]}"


def english_time_spoken(clock):
    """'13:00' -> '1 PM'; '08:30' -> '8:30 AM'."""
    hour, minute = _parse_clock(clock)
    hour12 = hour % 12 or 12
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour12} {suffix}" if minute == 0 else f"{hour12}:{minute:02d} {suffix}"


@contextmanager
def db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS confirmations (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id TEXT NOT NULL, local_date TEXT NOT NULL, confirmed_at TEXT NOT NULL, UNIQUE(medicine_id,local_date))")
        conn.commit()
        yield conn
    finally:
        conn.close()

@app.on_event("startup")
def initialize():
    with db():
        pass

@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "synthetic-demo", "api_key_required": False}

@app.get("/api/patient")
def patient():
    return PATIENT

@app.get("/api/medications")
def medications():
    today = datetime.now(TZ).date().isoformat()
    with db() as conn:
        records = conn.execute("SELECT medicine_id, confirmed_at FROM confirmations WHERE local_date=?", (today,)).fetchall()
    confirmed = dict(records)
    return {"patient": PATIENT, "date": today, "timezone": "Asia/Kolkata",
            "medications": [{**med, "confirmed_at": confirmed.get(med["id"])} for med in MEDICATIONS]}

class Question(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "ta-IN"
    style: Literal["friendly", "concise"] = "friendly"

class Confirmation(BaseModel):
    medicine_id: str
    explicitly_confirmed: bool = False


def nearest_medication(now=None):
    now = now or datetime.now(TZ)
    # Show the next upcoming medicine today; after the last dose show tomorrow's first.
    now_clock = now.strftime("%H:%M")
    for med in MEDICATIONS:
        if med["time"] >= now_clock:
            return med, "today"
    return MEDICATIONS[0], "tomorrow"


def medication_details(med, day, now):
    dose_date = (now + timedelta(days=1)).date() if day == "tomorrow" else now.date()
    hour, _ = _parse_clock(med["time"])
    return {"id": med["id"], "name": med["name"], "strength": med["strength"], "time": med["time"],
            "time_name_ta": tamil_time_period(hour), "day": day, "date": dose_date.isoformat(),
            "weekday_ta": TA_WEEKDAYS[dose_date.weekday()], "weekday_en": dose_date.strftime("%A"),
            "instruction": med["instruction"], "verified": med["verified"], "source": SOURCE}


def tamil_medication_response(med, day, now=None, style="friendly"):
    """Return (display_text, speech_text). Display keeps exact HH:MM; speech uses Tamil words."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    day_word = "நாளை" if day == "tomorrow" else "இன்று"
    day_phrase = f"{day_word} {info['weekday_ta']}"
    if style == "concise":
        template = "{day} உங்கள் அடுத்த மருந்து {name} {strength}, {time}. {instruction} {source}"
    else:
        template = ("வணக்கம் {patient} அம்மா! {day}, உங்கள் அடுத்த மருந்து {name} {strength}. "
                    "அதை {time} எடுத்துக்கொள்ள வேண்டும். {instruction} {source} "
                    "உங்களை கவனித்துக்கொள்ளுங்கள்!")
    common = {"patient": PATIENT["name_ta"], "day": day_phrase, "name": med["name"],
              "instruction": med["instruction_ta"], "source": SOURCE_TA}
    display = template.format(**common, strength=med["strength"], time=tamil_time_display(med["time"]))
    speech = template.format(**common, strength=tamil_strength_spoken(med["strength"]), time=tamil_time_spoken(med["time"]))
    return display, speech


def english_medication_response(med, day, now=None):
    """Return (display_text, speech_text) for English."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    when = f"{day}, {info['weekday_en']}"
    display = f"Your next scheduled medicine is {med['name']} {med['strength']} at {med['time']} {when}. {med['instruction']}. {SOURCE_EN}"
    speech = f"Your next scheduled medicine is {med['name']} {med['strength']} at {english_time_spoken(med['time'])} {when}. {med['instruction']}. {SOURCE_EN}"
    return display, speech


def answer(question, language="ta-IN", now=None, style="friendly"):
    now = now or datetime.now(TZ)
    result = _answer(question, language, now, style)
    result.setdefault("speech", result["reply"])
    return result


def _answer(question, language, now, style):
    q = question.strip().lower()
    tamil = language.startswith("ta")
    warning = ("chest pain", "breathless", "can't breathe", "difficulty breathing", "fainting", "unconscious", "nenju vali", "moochu", "மார்பு வலி", "மூச்சு", "மயக்கம் அடைந்து")
    symptoms = ("dizzy", "dizziness", "head spinning", "thala suth", "தலை சுற்ற", "தலை சுத்த", "symptom", "feeling unwell")
    medicine = ("tablet", "medicine", "medication", "dose", "next", "marund", "mathirai", " மாத்திரை", "மருந்து", "அடுத்த", "eppo", "எப்போ")
    if any(w in q for w in warning):
        return {"intent": "urgent", "reply": ("மார்பு வலி, மூச்சுத்திணறல் அல்லது மயக்கம் போன்ற அறிகுறிகள் அவசர சிகிச்சை தேவைப்படலாம். உடனே மருத்துவ அவசர உதவியை நாடுங்கள்." if tamil else "Chest pain, breathing difficulty or fainting can be an emergency. Seek urgent medical help now."), "safety": "urgent"}
    if any(s in q for s in symptoms):
        return {"intent": "symptom", "reply": ("தலைசுற்றல் பல காரணங்களால் வரலாம். எப்போது தொடங்கியது? மார்பு வலி, மூச்சுத் திணறல் அல்லது மயக்கம் இருக்கிறதா? கடுமையாக இருந்தால் உடனடியாக மருத்துவ உதவியை நாடுங்கள்." if tamil else "Dizziness can have several causes. When did it start? Do you have chest pain, breathing difficulty or fainting? Seek urgent care if severe."), "safety": "follow_up"}
    if any(s in q for s in ("took", "taken", "saapten", "சாப்பிட்ட", "eduthuten", "எடுத்தேன்")):
        return {"intent": "confirm_request", "reply": ("எந்த மருந்தை எடுத்தீர்கள் என்பதை தேர்ந்தெடுத்து 'எடுத்தேன்' பொத்தானை அழுத்தி உறுதிப்படுத்துங்கள். உங்கள் குரல் மட்டும் கொண்டு பதிவு செய்யப்படாது." if tamil else "Please select the medicine and press the confirm button. Voice alone will not mark a dose as taken."), "safety": "normal"}
    if any(s in q for s in medicine):
        med, day = nearest_medication(now)
        display, speech = tamil_medication_response(med, day, now, style) if tamil else english_medication_response(med, day, now)
        return {"intent": "next_medication", "medicine_id": med["id"], "reply": display, "speech": speech,
                "medication": medication_details(med, day, now), "safety": "normal"}
    return {"intent": "unknown", "reply": ("மருந்து நேரத்தைப் பற்றி கேட்கலாம். உதாரணம்: என் அடுத்த மாத்திரை எப்போது? மருத்துவ அவசர நிலைக்கு நேரடி உதவியை நாடுங்கள்." if tamil else "You can ask when your next medicine is scheduled. For urgent symptoms, seek professional medical help."), "safety": "normal"}

@app.post("/api/ask")
def ask(payload: Question):
    response = answer(payload.text, payload.language, style=payload.style)
    return {"transcript": payload.text, "language": payload.language, "source": SOURCE, "mode": "no-key-demo", **response}

@app.post("/api/confirm")
def confirm(payload: Confirmation):
    med = next((m for m in MEDICATIONS if m["id"] == payload.medicine_id), None)
    if not med:
        raise HTTPException(404, "Medicine not found")
    if not payload.explicitly_confirmed:
        raise HTTPException(400, "Explicit dose confirmation is required")
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO confirmations (medicine_id, local_date, confirmed_at) VALUES (?,?,?)", (med["id"], now.date().isoformat(), now.isoformat()))
        conn.commit()
    return {"medicine_id": med["id"], "status": "confirmed_by_patient", "date": now.date().isoformat()}
