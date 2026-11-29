"""Aara: deterministic, synthetic healthcare demo; no medical diagnosis."""
import json
import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import config
import conversation as conv
import health_profile as hp

app = FastAPI(title="Aara Demo API", version="0.1.0")
logger = logging.getLogger("uvicorn.error")
TZ = ZoneInfo("Asia/Kolkata")
DB_PATH = os.getenv("AARA_DB_PATH", "/tmp/aara-demo.db")
PATIENT = {"id": "meenakshi", "name": "Meenakshi R.", "name_ta": "மீனாட்சி", "name_hi": "मीनाक्षी", "age": 67, "language": "ta-IN", "demo": True,
           "conditions": ["Type 2 diabetes", "Hypertension"]}
MEDICATIONS = [
    {"id": "amlodipine", "name": "Amlodipine", "strength": "5 mg", "time": "08:00", "instruction": "As prescribed; check your verified instructions",
     "instruction_ta": "மருத்துவர் பரிந்துரைத்தபடி எடுத்துக்கொள்ளுங்கள்; சரிபார்க்கப்பட்ட வழிமுறைகளையும் பாருங்கள்.",
     "instruction_hi": "डॉक्टर की सलाह के अनुसार लीजिए; अपने सत्यापित निर्देश भी देख लीजिए।", "verified": True},
    {"id": "metformin", "name": "Metformin", "strength": "500 mg", "time": "13:00", "instruction": "After lunch",
     "instruction_ta": "மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்.",
     "instruction_hi": "दोपहर के खाने के बाद लीजिए।", "verified": True},
    {"id": "atorvastatin", "name": "Atorvastatin", "strength": "10 mg", "time": "20:00", "instruction": "As prescribed; check your verified instructions",
     "instruction_ta": "மருத்துவர் பரிந்துரைத்தபடி எடுத்துக்கொள்ளுங்கள்; சரிபார்க்கப்பட்ட வழிமுறைகளையும் பாருங்கள்.",
     "instruction_hi": "डॉक्टर की सलाह के अनुसार लीजिए; अपने सत्यापित निर्देश भी देख लीजिए।", "verified": True},
]
SUPPORTED_LANGUAGES = ("ta-IN", "hi-IN", "en-IN")
SOURCE = "synthetic verified schedule / scripted safety flows"
SOURCE_TA = "இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணையிலிருந்து எடுக்கப்பட்டது."
SOURCE_EN = "This is from the verified synthetic demo schedule."
SOURCE_HI = "यह जानकारी सत्यापित नमूना दवा-सूची से ली गई है।"
CONVERSATION_SOURCE = "predefined rule-based symptom flow (prototype; not a clinically validated triage system)"
ACTIVE_CONVERSATION_WINDOW = timedelta(minutes=30)
LIMITATIONS = ("Rule-based keyword prototype covering a few Tamil, Tanglish, Hindi, Hinglish and English phrasings for dizziness and headache. "
               "Not clinically validated; it may miss other wording. It never diagnoses or changes medication. "
               "Unclear answers are not treated as 'no warning signs'.")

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


def _strength_spoken(strength, units):
    match = re.fullmatch(r"\s*([\d.]+)\s*([A-Za-z]+)\s*", strength)
    if not match or match.group(2).lower() not in units:
        return strength
    return f"{match.group(1)} {units[match.group(2).lower()]}"


def tamil_strength_spoken(strength):
    """'500 mg' -> '500 மில்லிகிராம்'. The number is kept exactly; only the unit is voiced."""
    return _strength_spoken(strength, TA_UNITS_SPOKEN)


def english_time_spoken(clock):
    """'13:00' -> '1 PM'; '08:30' -> '8:30 AM'."""
    hour, minute = _parse_clock(clock)
    hour12 = hour % 12 or 12
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour12} {suffix}" if minute == 0 else f"{hour12}:{minute:02d} {suffix}"


# --- Hindi speech helpers -------------------------------------------------
HI_WEEKDAYS = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
# Hindi number words are irregular, so 1-59 are listed explicitly.
_HI_NUMBERS = ("", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह",
               "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस", "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस",
               "उनतीस", "तीस", "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस",
               "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास", "इक्यावन",
               "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ")
assert len(_HI_NUMBERS) == 60
HI_UNITS_SPOKEN = {"mg": "मिलीग्राम", "mcg": "माइक्रोग्राम", "g": "ग्राम", "ml": "मिलीलीटर", "iu": "यूनिट"}


def hindi_number(n):
    if not 1 <= n <= 59:
        raise ValueError(f"hindi_number supports 1-59, got {n}")
    return _HI_NUMBERS[n]


def hindi_time_period(hour):
    """Time-of-day name used in spoken Hindi (सुबह / दोपहर / शाम / रात)."""
    if 4 <= hour < 12:
        return "सुबह"
    if 12 <= hour < 16:
        return "दोपहर"
    if 16 <= hour < 19:
        return "शाम"
    return "रात"


def hindi_time_display(clock):
    """'13:00' -> 'दोपहर 1 बजे (13:00)': readable, keeps the exact verified time."""
    hour, minute = _parse_clock(clock)
    hour12 = hour % 12 or 12
    shown = f"{hour12}" if minute == 0 else f"{hour12}:{minute:02d}"
    return f"{hindi_time_period(hour)} {shown} बजे ({clock})"


def hindi_time_spoken(clock):
    """Natural spoken Hindi: '13:00' -> 'दोपहर एक बजे', '08:30' -> 'सुबह साढ़े आठ बजे', '13:30' -> 'दोपहर डेढ़ बजे',
    '08:15' -> 'सुबह सवा आठ बजे', '08:45' -> 'सुबह पौने नौ बजे', '08:20' -> 'सुबह आठ बजकर बीस मिनट पर'."""
    hour, minute = _parse_clock(clock)
    period, h12 = hindi_time_period(hour), hour % 12 or 12
    if minute == 0:
        return f"{period} {hindi_number(h12)} बजे"
    if minute == 30:
        special = {1: "डेढ़", 2: "ढाई"}
        return f"{period} {special[h12]} बजे" if h12 in special else f"{period} साढ़े {hindi_number(h12)} बजे"
    if minute == 15:
        return f"{period} सवा {hindi_number(h12)} बजे"
    if minute == 45:
        return f"{period} पौने {hindi_number(h12 % 12 + 1)} बजे"
    return f"{period} {hindi_number(h12)} बजकर {hindi_number(minute)} मिनट पर"


def hindi_strength_spoken(strength):
    """'500 mg' -> '500 मिलीग्राम'. The number is kept exactly; only the unit is voiced."""
    return _strength_spoken(strength, HI_UNITS_SPOKEN)


@contextmanager
def db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS confirmations (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id TEXT NOT NULL, local_date TEXT NOT NULL, confirmed_at TEXT NOT NULL, UNIQUE(medicine_id,local_date))")
        conn.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, status TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_patient_status ON conversations (patient_id, status, updated_at)")
        conn.execute("CREATE TABLE IF NOT EXISTS patient_profile (patient_id TEXT PRIMARY KEY, profile TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS patient_preferences (patient_id TEXT PRIMARY KEY, language TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS symptom_summaries (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL UNIQUE, patient_id TEXT NOT NULL, summary TEXT NOT NULL, created_at TEXT NOT NULL)")
        conn.commit()
        yield conn
    finally:
        conn.close()

@app.on_event("startup")
def initialize():
    # Creates the SQLite schema on first start; the synthetic patient and schedule are built into the app,
    # so a fresh volume is immediately usable without any seed step, .env file or API key.
    with db() as conn:
        _load_profile(conn)  # seeds the synthetic health profile on a fresh volume
        conn.commit()
    logger.info(config.startup_summary())
    logger.info("Synthetic demo data ready: patient=%s, medications=%d, database=%s", PATIENT["id"], len(MEDICATIONS), DB_PATH)


def _database_ready():
    try:
        with db() as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {"confirmations", "conversations", "symptom_summaries", "patient_profile"} <= tables
    except (sqlite3.Error, OSError):
        return False


@app.get("/api/health")
def health():
    ready = _database_ready()
    return {"status": "ok" if ready else "degraded", "mode": "synthetic-demo", "api_key_required": False,
            "database": "ready" if ready else "unavailable",
            "demoData": {"patient": PATIENT["id"], "medications": len(MEDICATIONS), "synthetic": True}}


@app.get("/api/features")
def features():
    """Feature-level availability. Reports whether optional credentials are configured, never their values."""
    return {"apiKeyRequired": False, "features": config.feature_status()}

def _confirmed_today(conn, now):
    rows = conn.execute("SELECT medicine_id, confirmed_at FROM confirmations WHERE local_date=?", (now.date().isoformat(),)).fetchall()
    return dict(rows)


def _load_profile(conn):
    """The patient's saved health profile; seeds the synthetic record the first time."""
    row = conn.execute("SELECT profile, updated_at FROM patient_profile WHERE patient_id=?", (PATIENT["id"],)).fetchone()
    if row:
        return json.loads(row[0]), row[1]
    profile, ts = hp.default_profile(), datetime.now(TZ).isoformat()
    conn.execute("INSERT OR IGNORE INTO patient_profile (patient_id, profile, updated_at) VALUES (?,?,?)",
                 (PATIENT["id"], json.dumps(profile, ensure_ascii=False), ts))
    return profile, ts


def _save_profile(conn, profile, now):
    conn.execute("INSERT INTO patient_profile (patient_id, profile, updated_at) VALUES (?,?,?) "
                 "ON CONFLICT(patient_id) DO UPDATE SET profile=excluded.profile, updated_at=excluded.updated_at",
                 (PATIENT["id"], json.dumps(profile, ensure_ascii=False), now.isoformat()))


def _language_preference(conn):
    row = conn.execute("SELECT language FROM patient_preferences WHERE patient_id=?", (PATIENT["id"],)).fetchone()
    return row[0] if row and row[0] in SUPPORTED_LANGUAGES else PATIENT["language"]


def _patient_view(conn):
    # One patient identity: conditions and age come from the saved health profile.
    profile, _ = _load_profile(conn)
    return {**PATIENT, "age": profile["about"].get("age"), "conditions": [c["name"] for c in profile["conditions"]],
            "language": _language_preference(conn), "supportedLanguages": list(SUPPORTED_LANGUAGES)}


@app.get("/api/patient")
def patient():
    with db() as conn:
        return _patient_view(conn)


class LanguagePreference(BaseModel):
    language: Literal["ta-IN", "hi-IN", "en-IN"]


@app.put("/api/patient/preferences")
def set_preferences(payload: LanguagePreference):
    """Persist the patient's preferred language; the patient record and schedule are unchanged."""
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("INSERT INTO patient_preferences (patient_id, language, updated_at) VALUES (?,?,?) "
                     "ON CONFLICT(patient_id) DO UPDATE SET language=excluded.language, updated_at=excluded.updated_at",
                     (PATIENT["id"], payload.language, now.isoformat()))
        conn.commit()
        return _patient_view(conn)


def _profile_payload(conn, now):
    profile, updated_at = _load_profile(conn)
    return {"patientId": PATIENT["id"], "fullName": PATIENT["name"], "synthetic": bool(profile.get("synthetic")),
            "preferredLanguage": _language_preference(conn), "profile": profile, "updatedAt": updated_at,
            "nextAppointment": hp.next_appointment(profile, now.date()), "sections": list(hp.SECTIONS),
            "notice": "Patient-recorded history for a synthetic demo patient. Not clinician-verified and not medical advice."}


@app.get("/api/profile")
def get_profile():
    with db() as conn:
        payload = _profile_payload(conn, datetime.now(TZ))
        conn.commit()
    return payload


@app.put("/api/profile/{section}")
def update_profile_section(section: str, payload: dict):
    """Replace one profile section. Validated; does not touch medications, confirmations or conversations."""
    if section not in hp.SECTIONS:
        raise HTTPException(404, f"Unknown profile section '{section}'")
    try:
        value = hp.validate_section(section, payload)
    except ValidationError as exc:  # field-level problems (checked first: it subclasses ValueError)
        raise HTTPException(422, exc.errors(include_url=False, include_context=False, include_input=False))
    except ValueError as exc:  # section-level problems, e.g. duplicate ids
        raise HTTPException(422, str(exc))
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        profile, _ = _load_profile(conn)
        _save_profile(conn, hp.merge_section(profile, section, value), now)
        conn.commit()
        return _profile_payload(conn, now)


class ProfileReset(BaseModel):
    confirm: bool = False


@app.post("/api/profile/reset")
def reset_profile(payload: Optional[ProfileReset] = None):
    """DEMO ONLY: replace the whole profile with the synthetic seed (allergy status back to unknown).
    Requires {"confirm": true}. Touches only the patient_profile row: medication confirmations,
    symptom conversations, summaries and the language preference are left unchanged."""
    if not (payload and payload.confirm):
        raise HTTPException(400, "Demo-only reset replaces all edited profile data; resend with {\"confirm\": true}")
    now = datetime.now(TZ)
    with db() as conn:
        _save_profile(conn, hp.default_profile(), now)
        conn.commit()
        return _profile_payload(conn, now)


@app.get("/api/medications")
def medications():
    now = datetime.now(TZ)
    with db() as conn:
        confirmed = _confirmed_today(conn, now)
        patient_view = _patient_view(conn)
    return {"patient": patient_view, "date": now.date().isoformat(), "timezone": "Asia/Kolkata",
            "medications": [{**med, "confirmed_at": confirmed.get(med["id"])} for med in MEDICATIONS]}

class Question(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    text: str = Field(min_length=1, max_length=500)
    language: str = "ta-IN"
    style: Literal["friendly", "concise"] = "friendly"
    conversation_id: Optional[str] = Field(default=None, alias="conversationId", max_length=64)


class StartConversation(BaseModel):
    language: str = "ta-IN"
    text: Optional[str] = Field(default=None, min_length=1, max_length=500)
    symptom: Optional[Literal["dizziness", "headache"]] = None


class ConversationMessage(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "ta-IN"


class ConversationControl(BaseModel):
    language: str = "ta-IN"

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
            "time_name_hi": hindi_time_period(hour), "weekday_ta": TA_WEEKDAYS[dose_date.weekday()],
            "weekday_hi": HI_WEEKDAYS[dose_date.weekday()], "weekday_en": dose_date.strftime("%A"),
            "instruction": med["instruction"], "verified": med["verified"], "source": SOURCE}


CONFIRMED_NOTE = {"ta": "இதை இன்று எடுத்ததாக நீங்கள் ஏற்கனவே உறுதிப்படுத்தியுள்ளீர்கள். ",
                  "hi": "आप आज इसे लेने की पुष्टि पहले ही कर चुकी हैं। ",
                  "en": "You have already confirmed taking it today. "}


def tamil_medication_response(med, day, now=None, style="friendly", confirmed=False):
    """Return (display_text, speech_text). Display keeps exact HH:MM; speech uses Tamil words."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    day_word = "நாளை" if day == "tomorrow" else "இன்று"
    day_phrase = f"{day_word} {info['weekday_ta']}"
    if style == "concise":
        template = "{day} உங்கள் அடுத்த மருந்து {name} {strength}, {time}. {instruction} {confirmed}{source}"
    else:
        template = ("வணக்கம் {patient} அம்மா! {day}, உங்கள் அடுத்த மருந்து {name} {strength}. "
                    "அதை {time} எடுத்துக்கொள்ள வேண்டும். {instruction} {confirmed}{source} "
                    "உங்களை கவனித்துக்கொள்ளுங்கள்!")
    common = {"patient": PATIENT["name_ta"], "day": day_phrase, "name": med["name"],
              "instruction": med["instruction_ta"], "source": SOURCE_TA, "confirmed": CONFIRMED_NOTE["ta"] if confirmed else ""}
    display = template.format(**common, strength=med["strength"], time=tamil_time_display(med["time"]))
    speech = template.format(**common, strength=tamil_strength_spoken(med["strength"]), time=tamil_time_spoken(med["time"]))
    return display, speech


def english_medication_response(med, day, now=None, confirmed=False):
    """Return (display_text, speech_text) for English."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    when = f"{day}, {info['weekday_en']}"
    note = CONFIRMED_NOTE["en"] if confirmed else ""
    display = f"Your next scheduled medicine is {med['name']} {med['strength']} at {med['time']} {when}. {med['instruction']}. {note}{SOURCE_EN}"
    speech = f"Your next scheduled medicine is {med['name']} {med['strength']} at {english_time_spoken(med['time'])} {when}. {med['instruction']}. {note}{SOURCE_EN}"
    return display, speech


def hindi_medication_response(med, day, now=None, style="friendly", confirmed=False):
    """Return (display_text, speech_text). Display keeps exact HH:MM; speech uses natural Hindi time and units."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    day_phrase = f"{'कल' if day == 'tomorrow' else 'आज'} {info['weekday_hi']} है"
    if style == "concise":
        template = "{day}। आपकी अगली दवाई {name} {strength}, {time}। {instruction} {confirmed}{source}"
    else:
        template = ("नमस्ते {patient} जी! {day}। आपकी अगली दवाई {name} {strength} है। "
                    "इसे {time} लेना है। {instruction} {confirmed}{source} अपना ध्यान रखिए!")
    common = {"patient": PATIENT["name_hi"], "day": day_phrase, "name": med["name"], "instruction": med["instruction_hi"],
              "source": SOURCE_HI, "confirmed": CONFIRMED_NOTE["hi"] if confirmed else ""}
    display = template.format(**common, strength=med["strength"], time=hindi_time_display(med["time"]))
    speech = template.format(**common, strength=hindi_strength_spoken(med["strength"]), time=hindi_time_spoken(med["time"]))
    return display, speech


def medication_list_response(lang, confirmed):
    """All of today's medicines with their verified time, dose and today's confirmation state."""
    status = {"ta": ("இன்று எடுத்ததாக உறுதிப்படுத்தப்பட்டது", "இன்னும் உறுதிப்படுத்தப்படவில்லை"),
              "hi": ("आज लेने की पुष्टि हो चुकी है", "अभी पुष्टि नहीं हुई है"),
              "en": ("confirmed taken today", "not yet confirmed")}[lang]
    time_fmt = {"ta": (tamil_time_display, tamil_time_spoken), "hi": (hindi_time_display, hindi_time_spoken),
                "en": (lambda c: c, english_time_spoken)}[lang]
    unit_fmt = {"ta": tamil_strength_spoken, "hi": hindi_strength_spoken, "en": lambda s: s}[lang]

    def items(spoken):
        out = []
        for med in MEDICATIONS:
            t = time_fmt[1 if spoken else 0](med["time"])
            strength = unit_fmt(med["strength"]) if spoken else med["strength"]
            state = status[0] if med["id"] in confirmed else status[1]
            out.append(f"{med['name']} {strength} at {t} — {state}" if lang == "en" else f"{t} {med['name']} {strength} — {state}")
        return "; ".join(out)

    head = {"ta": f"வணக்கம் {PATIENT['name_ta']} அம்மா! இன்று உங்கள் மருந்துகள்: ",
            "hi": f"नमस्ते {PATIENT['name_hi']} जी! आज आपकी दवाइयाँ ये हैं: ",
            "en": "Here are your medicines for today: "}[lang]
    end = {"ta": ". " + SOURCE_TA, "hi": "। " + SOURCE_HI, "en": ". " + SOURCE_EN}[lang]
    return head + items(False) + end, head + items(True) + end


MEDICATION_LIST_PATTERNS = [
    r"कौन\s*-?\s*कौन\s*सी", r"कौन\s*सी\s*दवा", r"कौनसी\s*दवा", r"(?:सारी|सभी|सब)\s*दवा", r"दवा\S*\s*की\s*(?:लिस्ट|सूची)",
    r"\bkaun\s*-?\s*kaun", r"\bkaun\s*si\s*dawa", r"\b(?:saari|sabhi|sab)\s*dawa",
    r"என்னென்ன\s*(?:மாத்திரை|மருந்து)", r"என்ன\s*என்ன\s*(?:மாத்திரை|மருந்து)", r"எல்லா\s*(?:மாத்திரை|மருந்து)", r"\bennenna\b",
    r"\b(?:which|what|all)\s+(?:of\s+)?(?:my\s+)?(?:medicines|medications|tablets|pills)\b", r"\b(?:medicine|medication)\s+list\b",
    r"\blist\s+(?:of\s+)?(?:my\s+)?(?:medicines|medications)\b",
]
TOOK_PATTERNS = [r"\btook\b", r"\btaken\b", r"saapten", r"சாப்பிட்ட", r"eduthuten", r"எடுத்தேன்",
                 r"(?:ले|खा)\s*(?:ली|लिया|लिये|लिए|चुकी|चुका)(?!ज)", r"\b(?:le|kha)\s*(?:li|liya|liye|chuki|chuka)\b"]
MEDICINE_WORDS = ("tablet", "medicine", "medication", "dose", "next", "marund", "mathirai", " மாத்திரை", "மருந்து", "அடுத்த", "eppo", "எப்போ",
                  "दवा", "गोली", "अगली", "dawai", "dawa", "goli", "agli", "agali")
REPLIES = {
    "confirm_request": {
        "ta": "எந்த மருந்தை எடுத்தீர்கள் என்பதை தேர்ந்தெடுத்து 'எடுத்தேன்' பொத்தானை அழுத்தி உறுதிப்படுத்துங்கள். உங்கள் குரல் மட்டும் கொண்டு பதிவு செய்யப்படாது.",
        "hi": "कृपया दवाई चुनकर 'मैंने यह ले ली' बटन दबाकर पुष्टि कीजिए। सिर्फ़ आवाज़ से दवाई लेना दर्ज नहीं किया जाता।",
        "en": "Please select the medicine and press the confirm button. Voice alone will not mark a dose as taken."},
    "unknown": {
        "ta": "மருந்து நேரத்தைப் பற்றி கேட்கலாம், அல்லது தலைசுற்றல், தலைவலி போன்ற தொந்தரவுகளைச் சொல்லலாம். உதாரணம்: என் அடுத்த மாத்திரை எப்போது? மருத்துவ அவசர நிலைக்கு நேரடி உதவியை நாடுங்கள்.",
        "hi": "आप अपनी अगली दवाई के बारे में पूछ सकती हैं, या चक्कर या सिरदर्द जैसी तकलीफ़ बता सकती हैं। उदाहरण: मेरी अगली दवाई कब लेनी है? इमरजेंसी में तुरंत डॉक्टरी मदद लीजिए।",
        "en": "You can ask when your next medicine is scheduled, or tell me about dizziness or a headache. For urgent symptoms, seek professional medical help."},
}


def _time_for(clock, lang, spoken):
    return {"ta": (tamil_time_display, tamil_time_spoken), "hi": (hindi_time_display, hindi_time_spoken),
            "en": (lambda c: c, english_time_spoken)}[lang][1 if spoken else 0](clock)


def _patient_name(lang):
    return {"ta": PATIENT["name_ta"], "hi": PATIENT["name_hi"]}.get(lang, PATIENT["name"].split(" ")[0])


def answer(question, language="ta-IN", now=None, style="friendly", confirmed=None, profile=None):
    now = now or datetime.now(TZ)
    result = _answer(question, language, now, style, confirmed or {}, profile if profile is not None else hp.default_profile())
    result.setdefault("speech", result["reply"])
    return result


def _answer(question, language, now, style, confirmed, profile):
    q = conv.normalize(question)
    lang = conv._lang(language)
    # Emergency warning signs are checked first, with predefined negation-aware rules (no LLM).
    flags, _ = conv.find_warning_signs(question)
    if flags:
        return {"intent": "urgent", "reply": conv.msg("emergency", lang, PATIENT, flags=conv._flag_list(flags, lang)),
                "safety": "urgent", "safety_flags": flags}
    found = conv.detect_symptoms(question)
    # Questions about the saved health profile ("what conditions do I have?") are answered from the record only.
    # Checked before the general-unwell rule so "कौन-कौन सी बीमारियाँ हैं?" is not mistaken for feeling ill.
    profile_intent = None if found else hp.detect_profile_intent(q)
    if profile_intent:
        display, speech = hp.profile_answer(profile_intent, profile, lang, now.date(), _patient_name(lang), _time_for)
        return {"intent": profile_intent, "reply": display, "speech": speech, "safety": "normal", "source": "saved health profile"}
    if found or conv.mentions_general_unwell(question):
        # Stateless preview of the first question; /api/ask persists it as a conversation.
        state, reply = conv.start(PATIENT, language, now, text=question)
        return {"intent": "symptom", "symptom": state["symptom"], "reply": reply.reply, "speech": reply.speech, "safety": "follow_up"}
    if conv.is_med_change_or_cause_question(question) and any(s in q for s in MEDICINE_WORDS):
        return {"intent": "medication_safety", "reply": conv.msg("no_cause", lang, PATIENT), "safety": "normal"}
    if any(re.search(p, q) for p in TOOK_PATTERNS):
        return {"intent": "confirm_request", "reply": REPLIES["confirm_request"][lang], "safety": "normal"}
    if any(re.search(p, q) for p in MEDICATION_LIST_PATTERNS):
        display, speech = medication_list_response(lang, confirmed)
        return {"intent": "medication_list", "reply": display, "speech": speech, "safety": "normal",
                "medications": [{"id": m["id"], "name": m["name"], "strength": m["strength"], "time": m["time"],
                                 "confirmed_at": confirmed.get(m["id"])} for m in MEDICATIONS]}
    if any(s in q for s in MEDICINE_WORDS):
        med, day = nearest_medication(now)
        is_confirmed = day == "today" and med["id"] in confirmed
        if lang == "ta":
            display, speech = tamil_medication_response(med, day, now, style, confirmed=is_confirmed)
        elif lang == "hi":
            display, speech = hindi_medication_response(med, day, now, style, confirmed=is_confirmed)
        else:
            display, speech = english_medication_response(med, day, now, confirmed=is_confirmed)
        return {"intent": "next_medication", "medicine_id": med["id"], "reply": display, "speech": speech,
                "medication": {**medication_details(med, day, now), "confirmed_at": confirmed.get(med["id"]) if day == "today" else None},
                "safety": "normal"}
    return {"intent": "unknown", "reply": REPLIES["unknown"][lang], "safety": "normal"}

LEGACY_SAFETY = {"urgent": "urgent", "normal": "normal", "follow_up": "follow_up", "seek_care": "follow_up"}


def _load_conversation(conn, conversation_id):
    row = conn.execute("SELECT state FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    return json.loads(row[0]) if row else None


def _save_conversation(conn, state):
    conn.execute("INSERT INTO conversations (id, patient_id, status, state, created_at, updated_at) VALUES (?,?,?,?,?,?) "
                 "ON CONFLICT(id) DO UPDATE SET status=excluded.status, state=excluded.state, updated_at=excluded.updated_at",
                 (state["id"], state["patientId"], state["status"], json.dumps(state, ensure_ascii=False), state["createdAt"], state["updatedAt"]))


def _save_summary(conn, state, language, now):
    summary = conv.build_summary(state, PATIENT, language, now)
    state["summarySaved"] = True
    conn.execute("INSERT INTO symptom_summaries (conversation_id, patient_id, summary, created_at) VALUES (?,?,?,?) "
                 "ON CONFLICT(conversation_id) DO UPDATE SET summary=excluded.summary, created_at=excluded.created_at",
                 (state["id"], state["patientId"], json.dumps(summary, ensure_ascii=False), now.isoformat()))
    return summary


def _medication_reply(text, language, confirmed=None, profile=None):
    """Side questions answered mid-conversation (medicines and saved profile); the conversation stage is unchanged."""
    result = answer(text, language, confirmed=confirmed, profile=profile)
    return result if result["intent"] in ("next_medication", "medication_list") or result["intent"].startswith("profile_") else None


def _conversation_view(state):
    return {k: state[k] for k in ("id", "patientId", "symptom", "additionalSymptoms", "stage", "status", "safetyFlags",
                                  "safetyLevel", "answers", "turns", "summarySaved", "createdAt", "updatedAt")}


def _conversation_payload(state, reply, language, transcript=None, summary=None):
    return {"transcript": transcript, "language": language, "source": CONVERSATION_SOURCE, "mode": "no-key-demo",
            "intent": "urgent" if reply.safety_level == "urgent" else reply.intent, "event": reply.event,
            "conversationId": state["id"], "conversationStatus": state["status"], "reply": reply.reply, "speech": reply.speech,
            "questionType": reply.question_type, "safetyLevel": reply.safety_level, "requiresUserResponse": reply.requires_user_response,
            "safety": LEGACY_SAFETY[reply.safety_level], "safetyFlags": state["safetyFlags"], "conversation": _conversation_view(state),
            "summary": summary, "limitations": LIMITATIONS}


def _start_conversation(conn, language, now, text=None, symptom=None):
    # One active conversation per patient: supersede any earlier one.
    for (old_id,) in conn.execute("SELECT id FROM conversations WHERE patient_id=? AND status='active'", (PATIENT["id"],)).fetchall():
        old = _load_conversation(conn, old_id)
        old["status"], old["stage"], old["updatedAt"] = "cancelled", "done", now.isoformat()
        _save_conversation(conn, old)
    state, reply = conv.start(PATIENT, language, now, text=text, symptom=symptom)
    _save_conversation(conn, state)
    return state, reply


def _recent_active_conversation(conn, now):
    row = conn.execute("SELECT state FROM conversations WHERE patient_id=? AND status='active' ORDER BY updated_at DESC LIMIT 1",
                       (PATIENT["id"],)).fetchone()
    if not row:
        return None
    state = json.loads(row[0])
    return state if now - datetime.fromisoformat(state["updatedAt"]) <= ACTIVE_CONVERSATION_WINDOW else None


def _active_or_error(conn, conversation_id):
    state = _load_conversation(conn, conversation_id)
    if not state:
        raise HTTPException(404, "Conversation not found")
    if state["status"] != "active":
        raise HTTPException(409, f"Conversation is {state['status']}")
    return state


def _continue(conn, state, text, language, now):
    confirmed, (profile, _) = _confirmed_today(conn, now), _load_profile(conn)
    reply = conv.step(state, text, language, PATIENT, now, medication_reply=lambda t, l: _medication_reply(t, l, confirmed, profile))
    summary = _save_summary(conn, state, language, now) if reply.extra.get("saveSummary") else None
    _save_conversation(conn, state)
    return _conversation_payload(state, reply, language, transcript=text, summary=summary)


@app.post("/api/ask")
def ask(payload: Question):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _load_conversation(conn, payload.conversation_id) if payload.conversation_id else None
        if state and state["status"] == "active":
            result = _continue(conn, state, payload.text, payload.language, now)
            conn.commit()
            return result
        response = answer(payload.text, payload.language, now, style=payload.style, confirmed=_confirmed_today(conn, now),
                          profile=_load_profile(conn)[0])
        if response["intent"] == "unknown" and not state:
            # Safety net for voice clients that lost the id (e.g. a reply sent before the page restored it):
            # a short answer such as "அரை மணி நேரமா" belongs to the patient's recent active conversation.
            recent = _recent_active_conversation(conn, now)
            if recent:
                result = _continue(conn, recent, payload.text, payload.language, now)
                conn.commit()
                return result
        if response["intent"] == "symptom":
            state, reply = _start_conversation(conn, payload.language, now, text=payload.text)
            conn.commit()
            return _conversation_payload(state, reply, payload.language, transcript=payload.text)
        conn.rollback()
    safety_level = {"urgent": "urgent", "follow_up": "follow_up"}.get(response["safety"], "normal")
    return {"transcript": payload.text, "language": payload.language, "source": SOURCE, "mode": "no-key-demo", **response,
            "conversationId": None, "conversationStatus": None, "questionType": None, "safetyLevel": safety_level,
            "requiresUserResponse": False}


@app.post("/api/conversations")
def start_conversation(payload: StartConversation):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state, reply = _start_conversation(conn, payload.language, now, text=payload.text, symptom=payload.symptom)
        conn.commit()
    return _conversation_payload(state, reply, payload.language, transcript=payload.text)


@app.get("/api/conversations/active")
def active_conversation():
    with db() as conn:
        row = conn.execute("SELECT state FROM conversations WHERE patient_id=? AND status='active' ORDER BY updated_at DESC LIMIT 1",
                           (PATIENT["id"],)).fetchone()
    return {"conversation": _conversation_view(json.loads(row[0])) if row else None}


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    with db() as conn:
        state = _load_conversation(conn, conversation_id)
        row = conn.execute("SELECT summary FROM symptom_summaries WHERE conversation_id=?", (conversation_id,)).fetchone()
    if not state:
        raise HTTPException(404, "Conversation not found")
    return {"conversation": _conversation_view(state), "summary": json.loads(row[0]) if row else None}


@app.post("/api/conversations/{conversation_id}/messages")
def conversation_message(conversation_id: str, payload: ConversationMessage):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        result = _continue(conn, _active_or_error(conn, conversation_id), payload.text, payload.language, now)
        conn.commit()
    return result


@app.post("/api/conversations/{conversation_id}/repeat")
def repeat_question(conversation_id: str, payload: ConversationControl):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _active_or_error(conn, conversation_id)
        reply = conv.repeat(state, payload.language, PATIENT, now)
        _save_conversation(conn, state)
        conn.commit()
    return _conversation_payload(state, reply, payload.language)


@app.post("/api/conversations/{conversation_id}/cancel")
def cancel_conversation(conversation_id: str, payload: ConversationControl):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _active_or_error(conn, conversation_id)
        reply = conv.cancel(state, payload.language, PATIENT, now)
        _save_conversation(conn, state)
        conn.commit()
    return _conversation_payload(state, reply, payload.language)


@app.post("/api/conversations/{conversation_id}/summary")
def save_summary(conversation_id: str, payload: ConversationControl):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _load_conversation(conn, conversation_id)
        if not state:
            raise HTTPException(404, "Conversation not found")
        if state["status"] == "cancelled" or not state["symptom"] and not state["safetyFlags"]:
            raise HTTPException(409, "Nothing to summarise for this conversation")
        summary = _save_summary(conn, state, payload.language, now)
        lang = conv._lang(payload.language)
        text = conv.msg("summary_saved_inline", lang, PATIENT)
        if state["status"] == "active":
            # Saving mid-conversation must not skip the pending question.
            text += " " + conv.current_question(state, lang, PATIENT)
        conv._add_turn(state, "aara", text, now, conv.STAGE_QUESTION_TYPE.get(state["stage"]) if state["status"] == "active" else None)
        _save_conversation(conn, state)
        conn.commit()
    reply = conv.Reply(text, text, conv.STAGE_QUESTION_TYPE.get(state["stage"]) if state["status"] == "active" else None,
                       state["safetyLevel"], state["status"] == "active", event="summary_saved")
    return _conversation_payload(state, reply, payload.language, summary=summary)


@app.get("/api/symptom-summaries")
def symptom_summaries():
    with db() as conn:
        rows = conn.execute("SELECT summary FROM symptom_summaries WHERE patient_id=? ORDER BY created_at DESC", (PATIENT["id"],)).fetchall()
    return {"summaries": [json.loads(r[0]) for r in rows]}


@app.post("/api/demo/reset-conversations")
def reset_demo_conversations():
    with db() as conn:
        deleted = conn.execute("DELETE FROM conversations WHERE patient_id=?", (PATIENT["id"],)).rowcount
        conn.execute("DELETE FROM symptom_summaries WHERE patient_id=?", (PATIENT["id"],))
        conn.commit()
    return {"status": "reset", "conversationsDeleted": deleted}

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
