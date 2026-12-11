"""Aara: deterministic, synthetic healthcare demo; no medical diagnosis."""
import contextvars
import hashlib
import json
import secrets
import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import ai_providers as aip
import care_circle
import home
import chat_memory as mem
import chronology
import config
import conversation as conv
import symptom_ai
import documents
import health_profile as hp
import hosting
import orchestrator as orch
import patient_context
import prescriptions as rx
import rx_readout
import schedule

app = FastAPI(title="Aara Demo API", version="0.1.0")
logger = logging.getLogger("uvicorn.error")
TZ = ZoneInfo("Asia/Kolkata")
DB_PATH = os.getenv("AARA_DB_PATH", "/tmp/aara-demo.db")
# Hosted demo mode points each request at the visitor's own temporary database (see hosting.py).
_request_db_path: contextvars.ContextVar = contextvars.ContextVar("aara_request_db_path", default=None)


def _db_path():
    return _request_db_path.get() or DB_PATH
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
# Medicines added from a prescription the patient reviewed: never described as verified.
SOURCE_PATIENT_CONFIRMED = {
    "ta": "இந்த மருந்து நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டிலிருந்து சேர்க்கப்பட்டது; மருத்துவர் இதைச் சரிபார்க்கவில்லை.",
    "hi": "यह दवा आपके द्वारा पुष्टि किए गए पर्चे से जोड़ी गई है; डॉक्टर ने इसे सत्यापित नहीं किया है।",
    "en": "This medicine comes from a prescription you confirmed; it has not been verified by a clinician.",
}
INSTRUCTIONS_NOT_RECORDED = {"ta": "வழிமுறைகள் பதிவு செய்யப்படவில்லை.", "hi": "निर्देश दर्ज नहीं हैं।", "en": "Instructions not recorded."}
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
    path = _db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS confirmations (id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id TEXT NOT NULL, local_date TEXT NOT NULL, confirmed_at TEXT NOT NULL, UNIQUE(medicine_id,local_date))")
        conn.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, status TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_patient_status ON conversations (patient_id, status, updated_at)")
        schedule.create_tables(conn)
        rx.create_tables(conn)
        mem.create_table(conn)
        patient_context.create_table(conn)
        chronology.create_table(conn)
        home.create_table(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS patient_profile (patient_id TEXT PRIMARY KEY, profile TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS patient_preferences (patient_id TEXT PRIMARY KEY, language TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS symptom_summaries (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL UNIQUE, patient_id TEXT NOT NULL, summary TEXT NOT NULL, created_at TEXT NOT NULL)")
        conn.commit()
        yield conn
    finally:
        conn.close()

@app.middleware("http")
async def demo_session(request: Request, call_next):
    """Hosted demo only: isolate each visitor in their own temporary synthetic database."""
    if not hosting.is_hosted_demo() or request.url.path in hosting.SESSIONLESS_PATHS:
        return await call_next(request)
    sid = request.cookies.get(hosting.SESSION_COOKIE)
    new_session = not hosting.valid_session_id(sid)
    if new_session:
        sid = secrets.token_hex(16)
        hosting.prune()
    token = _request_db_path.set(str(hosting.session_db_path(sid)))
    try:
        response = await call_next(request)
    finally:
        _request_db_path.reset(token)
    if new_session:
        response.set_cookie(hosting.SESSION_COOKIE, sid, max_age=hosting.SESSION_TTL_SECONDS, httponly=True, secure=True,
                            samesite="lax", path="/")
    return response


@app.on_event("startup")
def initialize():
    # Creates the SQLite schema on first start; the synthetic patient and schedule are built into the app,
    # so a fresh volume is immediately usable without any seed step, .env file or API key.
    with db() as conn:
        _load_profile(conn)  # seeds the synthetic health profile on a fresh volume
        schedule.seed_baseline(conn, PATIENT["id"], MEDICATIONS, datetime.now(TZ).isoformat())  # seeds the synthetic schedule once
        conn.commit()
    logger.info(config.startup_summary())
    logger.info("Synthetic demo data ready: patient=%s, medications=%d, database=%s", PATIENT["id"], len(MEDICATIONS), DB_PATH)


def _database_ready():
    try:
        with db() as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {"confirmations", "conversations", "symptom_summaries", "patient_profile", "medications", "prescriptions"} <= tables
    except (sqlite3.Error, OSError):
        return False


@app.get("/api/health")
def health():
    ready = _database_ready()
    return {"status": "ok" if ready else "degraded", "mode": "synthetic-demo", "api_key_required": False,
            "database": "ready" if ready else "unavailable", "storage": hosting.deployment_info()["storage"],
            "demoData": {"patient": PATIENT["id"], "medications": len(MEDICATIONS), "synthetic": True,
                         "activeMedications": _active_count() if ready else None}}


def _active_count():
    with db() as conn:
        return len(_active_meds(conn))


def _active_meds(conn):
    """The current active schedule (seeded from the synthetic baseline on first use)."""
    if schedule.seed_baseline(conn, PATIENT["id"], MEDICATIONS, datetime.now(TZ).isoformat()):
        conn.commit()
    return schedule.medicines(conn, PATIENT["id"])


def _upload_dir():
    # Next to the SQLite database, i.e. inside the existing /data volume in Docker.
    return Path(os.getenv("AARA_UPLOAD_DIR") or Path(_db_path()).parent / "prescriptions")


@app.get("/api/features")
def features():
    """Feature-level availability. Reports whether optional credentials are configured, never their values."""
    status = aip.AIProviderFactory.settings(hosted=hosting.is_hosted_demo())
    return {"apiKeyRequired": False, "features": config.feature_status(status), "deployment": hosting.deployment_info(),
            "assistant": {"provider": status.active, "externalAllowedTasks": list(aip.ALLOWED_TASKS) if status.active != "local" else [],
                          "medicalQuestions": "local"},
            # Experimental symptom extraction: only whether it is on in THIS (local) process. Never a key or a model secret.
            "symptomAi": {"enabled": symptom_ai.settings(hosted=hosting.is_hosted_demo()).enabled}}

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


def _rx_call(fn):
    """Run a prescription operation and map its safe errors to HTTP responses."""
    try:
        return fn()
    except rx.RxError as exc:
        raise HTTPException(exc.status, exc.message)


@app.get("/api/prescriptions")
def list_prescriptions():
    with db() as conn:
        return {"prescriptions": rx.list_all(conn, PATIENT["id"]), "maxUploadBytes": rx.MAX_UPLOAD_BYTES,
                "acceptedTypes": ["application/pdf", "image/jpeg", "image/png"],
                "extraction": {"pdf": "local text extraction", "images": "no OCR: type the lines in", "maxPages": documents.MAX_PAGES,
                               "external": False},
                "notice": "Aara reads text-based PDFs on this device's server only (never sent to an external AI). What it reads is a "
                          "suggestion: every line must be reviewed and confirmed by the patient, and patient confirmation is not "
                          "clinician verification."}


@app.post("/api/prescriptions/demo")
def create_demo_prescription():
    """The predefined synthetic demo prescription (no OCR: its candidate lines are fixed demo data)."""
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _active_meds(conn)
        rx_id, created = rx.create_demo(conn, PATIENT["id"], now.isoformat())
        conn.commit()
        return {"created": created, "prescription": rx.detail(conn, rx_id, PATIENT["id"])}


def _ingest(data: bytes, ext: str, *, title, kind, display_name, meta=None, store=True, extract=None):
    """Shared pipeline for uploads and the bundled sample: validate -> extract locally -> store -> candidate lines."""
    content_type = rx.STORED_TYPE[ext]
    try:
        result = (extract or documents.extract)(data, content_type)
    except documents.MalformedDocument:
        raise HTTPException(422, f"The file could not be read as a {ext.upper()} document")
    except documents.DocumentBusy:
        raise HTTPException(503, "Aara is reading other documents right now. Please try again in a moment.")
    now = datetime.now(TZ)
    stored = rx.store_file(_upload_dir(), ext, data) if store else None
    file_meta = {"file_name": display_name, "stored_name": stored, "content_type": content_type, "size_bytes": len(data),
                 "sha256": hashlib.sha256(data).hexdigest()}
    meta = meta or rx.RxMeta()
    try:
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            _active_meds(conn)
            rx_id = rx.create_from_document(conn, PATIENT["id"], now.isoformat(), title=title, kind=kind, file_meta=file_meta, result=result,
                                            prescribed_date=meta.prescribedDate, clinician_name=meta.clinicianName,
                                            clinician_registration=meta.clinicianRegistration)
            conn.commit()
            return {"prescription": rx.detail(conn, rx_id, PATIENT["id"])}
    except Exception:
        if stored:  # never leave an orphaned file behind
            path = rx.file_path(_upload_dir(), stored)
            if path:
                path.unlink(missing_ok=True)
        raise


@app.post("/api/prescriptions/upload")
async def upload_prescription(request: Request, filename: str, prescribedDate: Optional[str] = None,
                              clinicianName: Optional[str] = None, clinicianRegistration: Optional[str] = None):
    """Raw-body upload of one PDF/JPG/PNG (AARA_MAX_UPLOAD_MB, default 10 MB). PDFs are read locally into candidate lines
    that the patient must review; images have no OCR. Disabled on the hosted demo."""
    if hosting.is_hosted_demo():
        # Public demo: never store visitor documents in shared or temporary storage.
        raise HTTPException(403, hosting.UPLOADS_DISABLED_MESSAGE)
    meta = _rx_call(lambda: _validated_meta(prescribedDate, clinicianName, clinicianRegistration))
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > rx.MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"The file is larger than {rx.MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    ext = _rx_call(lambda: rx.validate_upload(filename, request.headers.get("content-type", ""), bytes(data)))
    return _ingest(bytes(data), ext, title="Uploaded prescription", kind="upload", display_name=rx.safe_display_name(filename), meta=meta)


@app.post("/api/prescriptions/sample")
def sample_prescription():
    """'Try sample prescription': the bundled SYNTHETIC PDF goes through the same extraction and review pipeline as an
    upload (no hard-coded results). Allowed on the hosted demo because it is not visitor content; nothing is stored on disk."""
    data = rx.sample_bytes()
    rx.validate_upload(rx.SAMPLE_NAME, "application/pdf", data)
    return _ingest(data, "pdf", title="Synthetic sample prescription (PDF)", kind="sample", display_name=rx.SAMPLE_NAME, store=False,
                   extract=lambda d, _ct: rx.sample_result(d))


def _validated_meta(date_, name, registration):
    try:
        return rx.RxMeta(prescribedDate=date_, clinicianName=name, clinicianRegistration=registration)
    except ValidationError as exc:
        raise rx.RxError(422, "; ".join(e["msg"] for e in exc.errors()))


@app.get("/api/prescriptions/{rx_id}")
def get_prescription(rx_id: str):
    with db() as conn:
        return _rx_call(lambda: rx.detail(conn, rx_id, PATIENT["id"]))


@app.get("/api/prescriptions/{rx_id}/readout")
def prescription_readout(rx_id: str, language: Literal["ta-IN", "hi-IN", "en-IN"] = "en-IN",
                         kind: Literal["read", "changes", "fields"] = "read"):
    """Text for reading a prescription aloud (Sprint 3). Read-only: it never confirms or applies anything."""
    with db() as conn:
        detail = _rx_call(lambda: rx.detail(conn, rx_id, PATIENT["id"]))
    out = rx_readout.readout(detail, conv._lang(language), kind, format_date=hp.format_date)
    return {"text": out["text"], "language": language, "kind": kind}


@app.get("/api/prescriptions/{rx_id}/file")
def get_prescription_file(rx_id: str):
    with db() as conn:
        row = conn.execute("SELECT stored_name, content_type, file_name, kind FROM prescriptions WHERE id=? AND patient_id=?",
                           (rx_id, PATIENT["id"])).fetchone()
    if row and row[3] == "sample":
        body = rx.sample_bytes()                     # the bundled synthetic document, served from the app itself
    else:
        path = rx.file_path(_upload_dir(), row[0]) if row and row[0] else None
        if not path:
            raise HTTPException(404, "No document for this prescription")
        body = path.read_bytes()
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", row[2] or "prescription")
    return Response(body, media_type=row[1], headers={
        "Content-Disposition": f'inline; filename="{safe_name}"', "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox", "Cache-Control": "no-store"})


def _rx_write(rx_id, fn):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _rx_call(lambda: fn(conn, now.isoformat()))
        conn.commit()
        return _rx_call(lambda: rx.detail(conn, rx_id, PATIENT["id"]))


@app.put("/api/prescriptions/{rx_id}")
def update_prescription(rx_id: str, payload: rx.RxMeta):
    return _rx_write(rx_id, lambda conn, ts: rx.update_meta(conn, rx_id, PATIENT["id"], payload, ts))


@app.post("/api/prescriptions/{rx_id}/items")
def add_prescription_item(rx_id: str, payload: rx.ItemNew):
    return _rx_write(rx_id, lambda conn, ts: rx.add_item(conn, rx_id, PATIENT["id"], payload, ts))


@app.put("/api/prescriptions/{rx_id}/items/{item_id}")
def edit_prescription_item(rx_id: str, item_id: str, payload: rx.ItemEdit):
    return _rx_write(rx_id, lambda conn, ts: rx.edit_item(conn, rx_id, item_id, PATIENT["id"], payload, ts))


class Activation(BaseModel):
    confirm: bool = False
    planToken: str = Field(default="", max_length=64)
    # The patient acknowledges this is not clinical approval: real treatment changes need the prescribing clinician.
    acknowledgeClinicianConfirmation: bool = False


@app.post("/api/prescriptions/{rx_id}/activate")
def activate_prescription(rx_id: str, payload: Activation):
    """Apply the reviewed plan. Needs confirm=true and the current planToken; safe to repeat."""
    if not payload.confirm:
        raise HTTPException(400, "Activation needs explicit confirmation of the reviewed changes")
    if not payload.acknowledgeClinicianConfirmation:
        raise HTTPException(400, "Acknowledge that this is not clinical approval and that real treatment changes must be "
                                 "confirmed with the prescribing clinician")
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _active_meds(conn)
        result = _rx_call(lambda: rx.activate(conn, rx_id, PATIENT["id"], payload.planToken, now.isoformat()))
        conn.commit()
        return {"result": result, "prescription": rx.detail(conn, rx_id, PATIENT["id"])}


class Confirmed(BaseModel):
    confirm: bool = False


@app.post("/api/prescriptions/{rx_id}/reject")
def reject_prescription(rx_id: str, payload: Confirmed):
    if not payload.confirm:
        raise HTTPException(400, "Rejecting a prescription needs explicit confirmation")
    return _rx_write(rx_id, lambda conn, ts: rx.reject(conn, rx_id, PATIENT["id"], ts))


@app.get("/api/symptoms")
def symptom_journal():
    with db() as conn:
        return {"entries": chronology.entries(conn, PATIENT["id"]), "severities": list(chronology.SEVERITIES),
                "notice": "Patient-reported. Aara does not interpret symptoms or link them to medicines."}


@app.post("/api/symptoms")
def add_symptom(payload: chronology.SymptomEntry):
    """Record a patient-reported symptom. Warning signs in the text still trigger the independent emergency advice."""
    now = datetime.now(TZ)
    text = " ".join(x for x in (payload.symptom, payload.onsetText, payload.notes) if x)
    signs, _ = conv.find_warning_signs(text)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        entry_id = chronology.add_entry(conn, PATIENT["id"], payload, now)
        conn.commit()
        entry = next(e for e in chronology.entries(conn, PATIENT["id"]) if e["id"] == entry_id)
    urgent = {"warningSigns": [conv.FLAG_LABELS[f]["en"] for f in signs],
              "message": f"What you wrote may include a warning sign. If you have it now, call {conv.EMERGENCY_NUMBER} or go to the nearest "
                         "hospital immediately. Aara is not clinically validated and cannot rule out urgent illness."} if signs else None
    return {"entry": entry, "urgent": urgent}


@app.get("/api/timeline")
def health_timeline():
    with db() as conn:
        _active_meds(conn)
        return chronology.timeline(conn, PATIENT["id"])


@app.get("/api/consultation-summary")
def consultation_summary():
    """Clinician-ready handoff assembled from stored records only (no inference, no external services)."""
    now = datetime.now(TZ)
    with db() as conn:
        _active_meds(conn)
        profile, _ = _load_profile(conn)
        ctx = patient_context.PatientContextService(conn, PATIENT["id"], _load_profile)
        summary = chronology.consultation_summary(conn, PATIENT["id"], PATIENT, profile, ctx.concerns(10), now)
        conn.commit()
        return summary


@app.get("/api/home")
def home_dashboard():
    """Sprint 4 Home: today's snapshot, routine, appointment, pending reviews, recent activity and in-app reminders."""
    now = datetime.now(TZ)
    with db() as conn:
        _active_meds(conn)
        profile, _ = _load_profile(conn)
        out = home.summary(conn, PATIENT["id"], profile, now)
        conn.commit()
        return {**out, "patient": _patient_view(conn)}


@app.post("/api/reminders/{reminder_id}/dismiss")
def dismiss_reminder(reminder_id: str):
    """Hide an in-app reminder for today. It never confirms a dose or changes any record."""
    now = datetime.now(TZ)
    with db() as conn:
        if not home.dismiss(conn, reminder_id, now):
            raise HTTPException(422, "Unknown reminder")
        conn.commit()
    return home_dashboard()


class SummaryPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include: list[str] = Field(default_factory=list, max_length=11)


@app.post("/api/consultation-summary/preview")
def consultation_summary_preview(payload: SummaryPreview):
    """Patient-reviewed copy (S4-12): exactly the sections the patient chose. Nothing is sent anywhere."""
    unknown = set(payload.include) - set(chronology.SUMMARY_SECTIONS)
    if unknown:
        raise HTTPException(422, "Unknown summary section")
    now = datetime.now(TZ)
    with db() as conn:
        _active_meds(conn)
        profile, _ = _load_profile(conn)
        ctx = patient_context.PatientContextService(conn, PATIENT["id"], _load_profile)
        return chronology.selected_summary(conn, PATIENT["id"], PATIENT, profile, ctx.concerns(10), now, set(payload.include))


@app.get("/api/care-circle")
def care_circle_options():
    with db() as conn:
        return care_circle.options(conn, PATIENT["id"])


@app.post("/api/care-circle/preview")
def care_circle_preview(payload: care_circle.PreviewRequest):
    """SYNTHETIC caregiver preview built from the patient's own records; nothing is shared, sent or stored."""
    now = datetime.now(TZ)
    with db() as conn:
        _active_meds(conn)
        profile, _ = _load_profile(conn)
        return care_circle.preview(conn, PATIENT["id"], PATIENT, profile, payload, now)


@app.get("/api/medications/history")
def medication_history():
    with db() as conn:
        return {"history": schedule.history(conn)}


@app.post("/api/demo/reset-medications")
def reset_demo_medications(payload: Optional[Confirmed] = None):
    """DEMO ONLY: restore the synthetic baseline schedule and remove all prescriptions and uploaded files.
    Dose confirmations, the health profile and symptom conversations are not touched."""
    if not (payload and payload.confirm):
        raise HTTPException(400, "Demo-only reset replaces the schedule and removes prescriptions; resend with {\"confirm\": true}")
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        files = rx.stored_files(conn, PATIENT["id"])
        removed = conn.execute("SELECT COUNT(*) FROM prescriptions WHERE patient_id=?", (PATIENT["id"],)).fetchone()[0]
        rx.delete_all(conn, PATIENT["id"])
        schedule.reset_to_baseline(conn, PATIENT["id"], MEDICATIONS, now.isoformat())
        conn.commit()
    for name in files:
        path = rx.file_path(_upload_dir(), name)
        if path:
            path.unlink(missing_ok=True)
    return {"status": "reset", "prescriptionsRemoved": removed}


@app.get("/api/medications")
def medications():
    now = datetime.now(TZ)
    with db() as conn:
        confirmed = _confirmed_today(conn, now)
        patient_view = _patient_view(conn)
        active = _active_meds(conn)
        discontinued = schedule.medicines(conn, PATIENT["id"], status="discontinued")
    return {"patient": patient_view, "date": now.date().isoformat(), "timezone": "Asia/Kolkata",
            "medications": [{**med, "confirmed_at": confirmed.get(med["id"])} for med in active],
            "discontinuedMedications": [{**med, "confirmed_at": confirmed.get(med["id"])} for med in discontinued]}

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


def nearest_medication(now=None, meds=None):
    now = now or datetime.now(TZ)
    meds = sorted(MEDICATIONS if meds is None else meds, key=lambda m: m["time"])
    if not meds:
        return None, None
    # Show the next upcoming medicine today; after the last dose show tomorrow's first.
    now_clock = now.strftime("%H:%M")
    for med in meds:
        if med["time"] >= now_clock:
            return med, "today"
    return meds[0], "tomorrow"


def _is_patient_confirmed(med):
    return med.get("verification") == schedule.PATIENT_CONFIRMED


def _med_source(med, lang):
    if _is_patient_confirmed(med):
        return SOURCE_PATIENT_CONFIRMED[lang]
    return {"ta": SOURCE_TA, "hi": SOURCE_HI, "en": SOURCE_EN}[lang]


def _instruction(med, lang):
    """Recorded instruction (translation if recorded), or an explicit "not recorded"."""
    text = (med.get(f"instruction_{lang}") if lang in ("ta", "hi") else None) or med.get("instruction")
    if not text:
        return INSTRUCTIONS_NOT_RECORDED[lang]
    return text if lang != "en" else f"{text}."


def medication_details(med, day, now):
    dose_date = (now + timedelta(days=1)).date() if day == "tomorrow" else now.date()
    hour, _ = _parse_clock(med["time"])
    return {"id": med["id"], "name": med["name"], "strength": med["strength"], "time": med["time"],
            "time_name_ta": tamil_time_period(hour), "day": day, "date": dose_date.isoformat(),
            "time_name_hi": hindi_time_period(hour), "weekday_ta": TA_WEEKDAYS[dose_date.weekday()],
            "weekday_hi": HI_WEEKDAYS[dose_date.weekday()], "weekday_en": dose_date.strftime("%A"),
            "instruction": med.get("instruction"), "verified": med.get("verified", True),
            "source": "patient-confirmed prescription (not clinician-verified)" if _is_patient_confirmed(med) else SOURCE,
            "verification": med.get("verification", schedule.SYNTHETIC_VERIFIED), "prescriptionId": med.get("prescription_id")}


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
              "instruction": _instruction(med, "ta"), "source": _med_source(med, "ta"), "confirmed": CONFIRMED_NOTE["ta"] if confirmed else ""}
    display = template.format(**common, strength=med["strength"], time=tamil_time_display(med["time"]))
    speech = template.format(**common, strength=tamil_strength_spoken(med["strength"]), time=tamil_time_spoken(med["time"]))
    return display, speech


def english_medication_response(med, day, now=None, confirmed=False):
    """Return (display_text, speech_text) for English."""
    now = now or datetime.now(TZ)
    info = medication_details(med, day, now)
    when = f"{day}, {info['weekday_en']}"
    note = CONFIRMED_NOTE["en"] if confirmed else ""
    instruction, source = _instruction(med, "en"), _med_source(med, "en")
    display = f"Your next scheduled medicine is {med['name']} {med['strength']} at {med['time']} {when}. {instruction} {note}{source}"
    speech = f"Your next scheduled medicine is {med['name']} {med['strength']} at {english_time_spoken(med['time'])} {when}. {instruction} {note}{source}"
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
    common = {"patient": PATIENT["name_hi"], "day": day_phrase, "name": med["name"], "instruction": _instruction(med, "hi"),
              "source": _med_source(med, "hi"), "confirmed": CONFIRMED_NOTE["hi"] if confirmed else ""}
    display = template.format(**common, strength=med["strength"], time=hindi_time_display(med["time"]))
    speech = template.format(**common, strength=hindi_strength_spoken(med["strength"]), time=hindi_time_spoken(med["time"]))
    return display, speech


def medication_list_response(lang, confirmed, meds=None):
    """All of today's active medicines with their recorded time, dose, source and today's confirmation state."""
    meds = sorted(MEDICATIONS if meds is None else meds, key=lambda m: m["time"])
    status = {"ta": ("இன்று எடுத்ததாக உறுதிப்படுத்தப்பட்டது", "இன்னும் உறுதிப்படுத்தப்படவில்லை"),
              "hi": ("आज लेने की पुष्टि हो चुकी है", "अभी पुष्टि नहीं हुई है"),
              "en": ("confirmed taken today", "not yet confirmed")}[lang]
    time_fmt = {"ta": (tamil_time_display, tamil_time_spoken), "hi": (hindi_time_display, hindi_time_spoken),
                "en": (lambda c: c, english_time_spoken)}[lang]
    unit_fmt = {"ta": tamil_strength_spoken, "hi": hindi_strength_spoken, "en": lambda s: s}[lang]

    def items(spoken):
        out = []
        for med in meds:
            t = time_fmt[1 if spoken else 0](med["time"])
            strength = unit_fmt(med["strength"]) if spoken else med["strength"]
            state = status[0] if med["id"] in confirmed else status[1]
            if _is_patient_confirmed(med):
                state += PC_TAG[lang]
            out.append(f"{med['name']} {strength} at {t} — {state}" if lang == "en" else f"{t} {med['name']} {strength} — {state}")
        return "; ".join(out)

    if not meds:
        empty = {"ta": f"{PATIENT['name_ta']} அம்மா, உங்கள் செயலில் உள்ள அட்டவணையில் எந்த மருந்தும் இல்லை.",
                 "hi": f"{PATIENT['name_hi']} जी, आपकी सक्रिय दवा-सूची में कोई दवा नहीं है।",
                 "en": "There are no medicines in your active schedule."}[lang]
        return empty, empty

    head = {"ta": f"வணக்கம் {PATIENT['name_ta']} அம்மா! இன்று உங்கள் மருந்துகள்: ",
            "hi": f"नमस्ते {PATIENT['name_hi']} जी! आज आपकी दवाइयाँ ये हैं: ",
            "en": "Here are your medicines for today: "}[lang]
    source = {"ta": SOURCE_TA, "hi": SOURCE_HI, "en": SOURCE_EN}[lang]
    if any(_is_patient_confirmed(m) for m in meds):
        source = MIXED_SOURCE[lang]
    end = {"ta": ". ", "hi": "। ", "en": ". "}[lang] + source
    return head + items(False) + end, head + items(True) + end


PC_TAG = {"ta": " (நீங்கள் உறுதிப்படுத்தியது; மருத்துவர் சரிபார்க்கவில்லை)", "hi": " (आपके द्वारा पुष्टि; डॉक्टर द्वारा सत्यापित नहीं)",
          "en": " (patient-confirmed, not clinician-verified)"}
MIXED_SOURCE = {
    "ta": "இந்த அட்டவணை மாதிரி அட்டவணையையும் நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டையும் அடிப்படையாகக் கொண்டது; மருந்துச்சீட்டு மருந்துகளை மருத்துவர் சரிபார்க்கவில்லை.",
    "hi": "यह सूची नमूना दवा-सूची और आपके द्वारा पुष्टि किए गए पर्चे पर आधारित है; पर्चे वाली दवाओं को डॉक्टर ने सत्यापित नहीं किया है।",
    "en": "This schedule combines the synthetic demo schedule and a prescription you confirmed; prescription medicines are not clinician-verified.",
}


def medication_detail_response(med, lang, confirmed_at=None):
    """Timing and instructions for one named active medicine."""
    t_disp = {"ta": tamil_time_display, "hi": hindi_time_display, "en": lambda c: c}[lang]
    t_spk = {"ta": tamil_time_spoken, "hi": hindi_time_spoken, "en": english_time_spoken}[lang]
    unit = {"ta": tamil_strength_spoken, "hi": hindi_strength_spoken, "en": lambda x: x}[lang]
    note = CONFIRMED_NOTE[lang] if confirmed_at else ""

    def build(spoken):
        time_text = (t_spk if spoken else t_disp)(med["time"])
        strength = unit(med["strength"]) if spoken else med["strength"]
        if lang == "ta":
            return (f"{PATIENT['name_ta']} அம்மா, {med['name']} {strength} மருந்தை தினமும் {time_text} எடுத்துக்கொள்ள வேண்டும். "
                    f"{_instruction(med, 'ta')} {note}{_med_source(med, 'ta')}")
        if lang == "hi":
            return (f"{PATIENT['name_hi']} जी, {med['name']} {strength} रोज़ {time_text} लेनी है। "
                    f"{_instruction(med, 'hi')} {note}{_med_source(med, 'hi')}")
        return f"Take {med['name']} {strength} daily at {time_text}. {_instruction(med, 'en')} {note}{_med_source(med, 'en')}"
    return build(False), build(True)


def discontinued_detail_response(med, lang):
    return {"ta": f"{med['name']} இப்போது உங்கள் செயலில் உள்ள அட்டவணையில் இல்லை; நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டில் நிறுத்தப்பட்டது. சந்தேகம் இருந்தால் உங்கள் மருத்துவரிடம் கேளுங்கள்.",
            "hi": f"{med['name']} अब आपकी सक्रिय दवा-सूची में नहीं है; आपके द्वारा पुष्टि किए गए पर्चे में इसे बंद दिखाया गया था। कोई शंका हो तो अपने डॉक्टर से पूछिए।",
            "en": f"{med['name']} is no longer in your active schedule; it was marked as stopped on a prescription you confirmed. If you are unsure, please ask your doctor."}[lang]


MEDICATION_LIST_PATTERNS = [
    r"कौन\s*-?\s*कौन\s*सी", r"कौन\s*सी\s*दवा", r"कौनसी\s*दवा", r"(?:सारी|सभी|सब)\s*दवा", r"दवा\S*\s*की\s*(?:लिस्ट|सूची)",
    r"\bkaun\s*-?\s*kaun", r"\bkaun\s*si\s*dawa", r"\b(?:saari|sabhi|sab)\s*dawa",
    r"என்னென்ன\s*(?:மாத்திரை|மருந்து)", r"என்ன\s*என்ன\s*(?:மாத்திரை|மருந்து)", r"எல்லா\s*(?:மாத்திரை|மருந்து)", r"\bennenna\b",
    r"\b(?:which|what|all)\s+(?:of\s+)?(?:my\s+)?(?:medicines|medications|tablets|pills)\b", r"\b(?:medicine|medication)\s+list\b",
    r"\blist\s+(?:of\s+)?(?:my\s+)?(?:medicines|medications)\b", r"\btoday'?s\s+(?:medicines|medications|tablets|pills)\b",
    r"இன்றைய\s*(?:மருந்து|மாத்திரை)", r"आज\s*की\s*(?:दवा|गोली)",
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


def answer(question, language="ta-IN", now=None, style="friendly", confirmed=None, profile=None, medications=None, discontinued=None):
    now = now or datetime.now(TZ)
    result = _answer(question, language, now, style, confirmed or {}, profile if profile is not None else hp.default_profile(),
                     MEDICATIONS if medications is None else medications, discontinued or [])
    result.setdefault("speech", result["reply"])
    return result


def _mentioned_medicine(q, meds):
    """An active (or discontinued) medicine named in the question, by recorded name or recorded Tamil/Hindi name."""
    for med in meds:
        for name in (med.get("name"), med.get("name_ta"), med.get("name_hi")):
            for variant in {name, re.sub(r"\s*\([^)]*\)", "", name or "")}:
                if variant and len(variant) >= 3 and conv.normalize(variant) in q:
                    return med
    return None


def _answer(question, language, now, style, confirmed, profile, meds, discontinued):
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
    named = _mentioned_medicine(q, meds)
    stopped = None if named else _mentioned_medicine(q, discontinued)
    # "When should I take Metformin?" asks for the recorded timing; "Should I stop Metformin?" stays a safety reply.
    timing_question = bool((named or stopped) and re.search(r"\b(?:when|what\s+time)\b|எப்போ|எத்தனை\s*மணி|कब|किस\s*समय|\beppo\b|\bkab\b", q))
    if not timing_question and conv.is_med_change_or_cause_question(question) and (any(s in q for s in MEDICINE_WORDS) or named or stopped):
        return {"intent": "medication_safety", "reply": conv.msg("no_cause", lang, PATIENT), "safety": "normal"}
    if any(re.search(p, q) for p in TOOK_PATTERNS):
        return {"intent": "confirm_request", "reply": REPLIES["confirm_request"][lang], "safety": "normal"}
    if any(re.search(p, q) for p in MEDICATION_LIST_PATTERNS):
        display, speech = medication_list_response(lang, confirmed, meds)
        return {"intent": "medication_list", "reply": display, "speech": speech, "safety": "normal",
                "medications": [{"id": m["id"], "name": m["name"], "strength": m["strength"], "time": m["time"],
                                 "verification": m.get("verification", schedule.SYNTHETIC_VERIFIED),
                                 "confirmed_at": confirmed.get(m["id"])} for m in sorted(meds, key=lambda m: m["time"])]}
    if named:
        display, speech = medication_detail_response(named, lang, confirmed.get(named["id"]))
        return {"intent": "medication_detail", "medicine_id": named["id"], "reply": display, "speech": speech, "safety": "normal"}
    if stopped:
        text = discontinued_detail_response(stopped, lang)
        return {"intent": "medication_detail", "medicine_id": stopped["id"], "reply": text, "speech": text, "safety": "normal"}
    if any(s in q for s in MEDICINE_WORDS):
        med, day = nearest_medication(now, meds)
        if not med:
            text = medication_list_response(lang, confirmed, [])[0]
            return {"intent": "next_medication", "medicine_id": None, "reply": text, "speech": text, "safety": "normal"}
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
    chronology.record_from_conversation(conn, state["patientId"], summary, now)
    conn.execute("INSERT INTO symptom_summaries (conversation_id, patient_id, summary, created_at) VALUES (?,?,?,?) "
                 "ON CONFLICT(conversation_id) DO UPDATE SET summary=excluded.summary, created_at=excluded.created_at",
                 (state["id"], state["patientId"], json.dumps(summary, ensure_ascii=False), now.isoformat()))
    return summary


def _medication_reply(text, language, confirmed=None, profile=None, meds=None, discontinued=None):
    """Side questions answered mid-conversation (medicines and saved profile); the conversation stage is unchanged."""
    result = answer(text, language, confirmed=confirmed, profile=profile, medications=meds, discontinued=discontinued)
    side = ("next_medication", "medication_list", "medication_detail")
    return result if result["intent"] in side or result["intent"].startswith("profile_") else None


def _conversation_view(state):
    view = {k: state[k] for k in ("id", "patientId", "symptom", "additionalSymptoms", "stage", "status", "safetyFlags",
                                  "safetyLevel", "answers", "turns", "summarySaved", "createdAt", "updatedAt")}
    if state.get("documentation"):
        # Experimental extraction: what the patient reviews (their own words) before anything is saved.
        view["documentationReview"] = conv.documentation_items(state, conv._lang(state["language"]))
        view["documentationExcluded"] = list(state.get("documentationExcluded") or [])
        view["documentationReviewed"] = bool(state.get("documentationReviewed"))
    return view


def _conversation_payload(state, reply, language, transcript=None, summary=None, extraction=None):
    return {"extraction": extraction, "transcript": transcript, "language": language, "source": CONVERSATION_SOURCE, "mode": "no-key-demo",
            "intent": "urgent" if reply.safety_level == "urgent" else reply.intent, "event": reply.event,
            "conversationId": state["id"], "conversationStatus": state["status"], "reply": reply.reply, "speech": reply.speech,
            "questionType": reply.question_type, "safetyLevel": reply.safety_level, "requiresUserResponse": reply.requires_user_response,
            "safety": LEGACY_SAFETY[reply.safety_level], "safetyFlags": state["safetyFlags"], "conversation": _conversation_view(state),
            "summary": summary, "limitations": LIMITATIONS}


def _start_conversation(conn, language, now, text=None, symptom=None, assist=None):
    # One active conversation per patient: supersede any earlier one.
    for (old_id,) in conn.execute("SELECT id FROM conversations WHERE patient_id=? AND status='active'", (PATIENT["id"],)).fetchall():
        old = _load_conversation(conn, old_id)
        old["status"], old["stage"], old["updatedAt"] = "cancelled", "done", now.isoformat()
        _save_conversation(conn, old)
    state, reply = conv.start(PATIENT, language, now, text=text, symptom=symptom, assist=assist)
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


def _symptom_assist(text, language):
    """EXPERIMENTAL (off by default): (validated documentation for one message or None, provenance or None).
    Local warning-sign rules have already run; the provider gate (synthetic fixtures only, never hosted) is in symptom_ai.
    Provenance reports the path that ACTUALLY ran: "openai", "local" (rules; not sent) or "local_fallback" (+ reason)."""
    provider = symptom_ai.create_provider(hosted=hosting.is_hosted_demo())
    if provider is None:
        return None, None
    if conv.find_warning_signs(text)[0]:
        return None, dict(_URGENT_LOCAL)
    assist = symptom_ai.understand(text, language, provider=provider)
    return assist, {"provider": assist.provider, "reason": assist.fallback_reason}


_URGENT_LOCAL = {"provider": "local", "reason": "urgent_local"}


def _urgent_provenance():
    """For an urgent reply while the experiment is on: say plainly that local safety rules handled it (nothing sent)."""
    return dict(_URGENT_LOCAL) if symptom_ai.settings(hosted=hosting.is_hosted_demo()).enabled else None


def _continue(conn, state, text, language, now):
    confirmed, (profile, _) = _confirmed_today(conn, now), _load_profile(conn)
    meds, stopped = _active_meds(conn), schedule.medicines(conn, PATIENT["id"], status="discontinued")
    assist, extraction = _symptom_assist(text, language) if state["stage"] in ("ask_symptom", "ask_onset") else (None, None)
    reply = conv.step(state, text, language, PATIENT, now,
                      medication_reply=lambda t, l: _medication_reply(t, l, confirmed, profile, meds, stopped), assist=assist)
    summary = _save_summary(conn, state, language, now) if reply.extra.get("saveSummary") else None
    _save_conversation(conn, state)
    if reply.safety_level == "urgent":
        extraction = _urgent_provenance()
    return _conversation_payload(state, reply, language, transcript=text, summary=summary, extraction=extraction)


def _ask_core(conn, text, language, conversation_id, now, style="friendly"):
    """The deterministic Aara engine behind both /api/ask and /api/chat. Caller owns the transaction."""
    state = _load_conversation(conn, conversation_id) if conversation_id else None
    if state and state["status"] == "active":
        return _continue(conn, state, text, language, now)
    response = answer(text, language, now, style=style, confirmed=_confirmed_today(conn, now),
                      profile=_load_profile(conn)[0], medications=_active_meds(conn),
                      discontinued=schedule.medicines(conn, PATIENT["id"], status="discontinued"))
    if response["intent"] == "unknown" and not state:
        # Safety net for voice clients that lost the id (e.g. a reply sent before the page restored it):
        # a short answer such as "அரை மணி நேரமா" belongs to the patient's recent active conversation.
        recent = _recent_active_conversation(conn, now)
        if recent:
            return _continue(conn, recent, text, language, now)
    assist, extraction = _symptom_assist(text, language) if response["intent"] in ("symptom", "unknown") else (None, None)
    if response["intent"] == "symptom" or (assist and any(c in conv.SYMPTOM_PATTERNS for c in assist.categories())):
        # The experimental assist can only START a symptom conversation (whose warning-sign question is always asked).
        state, reply = _start_conversation(conn, language, now, text=text, assist=assist)
        if reply.safety_level == "urgent":
            extraction = _urgent_provenance()
        return _conversation_payload(state, reply, language, transcript=text, extraction=extraction)
    safety_level = {"urgent": "urgent", "follow_up": "follow_up"}.get(response["safety"], "normal")
    if safety_level == "urgent":
        extraction = _urgent_provenance()
    return {"transcript": text, "language": language, "source": SOURCE, "mode": "no-key-demo", "extraction": extraction, **response,
            "conversationId": None, "conversationStatus": None, "questionType": None, "safetyLevel": safety_level,
            "requiresUserResponse": False}


@app.post("/api/ask")
def ask(payload: Question):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        result = _ask_core(conn, payload.text, payload.language, payload.conversation_id, now, payload.style)
        conn.commit()
    return result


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


def _symptom_control(conn, verb, conversation_id, language, now):
    """start | repeat | cancel | summary for a symptom conversation. Caller owns the transaction."""
    if verb == "start":
        state, reply = _start_conversation(conn, language, now)
        return _conversation_payload(state, reply, language)
    if verb in ("repeat", "cancel"):
        state = _active_or_error(conn, conversation_id)
        reply = (conv.repeat if verb == "repeat" else conv.cancel)(state, language, PATIENT, now)
        _save_conversation(conn, state)
        return _conversation_payload(state, reply, language)
    state = _load_conversation(conn, conversation_id)
    if not state:
        raise HTTPException(404, "Conversation not found")
    if state["status"] == "cancelled" or not state["symptom"] and not state["safetyFlags"]:
        raise HTTPException(409, "Nothing to summarise for this conversation")
    summary = _save_summary(conn, state, language, now)
    lang = conv._lang(language)
    text = conv.msg("summary_saved_inline", lang, PATIENT)
    if state["status"] == "active":
        # Saving mid-conversation must not skip the pending question.
        text += " " + conv.current_question(state, lang, PATIENT)
    conv._add_turn(state, "aara", text, now, conv.STAGE_QUESTION_TYPE.get(state["stage"]) if state["status"] == "active" else None)
    _save_conversation(conn, state)
    reply = conv.Reply(text, text, conv.STAGE_QUESTION_TYPE.get(state["stage"]) if state["status"] == "active" else None,
                       state["safetyLevel"], state["status"] == "active", event="summary_saved")
    return _conversation_payload(state, reply, language, summary=summary)


def _control_endpoint(verb, conversation_id, language):
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        result = _symptom_control(conn, verb, conversation_id, language, now)
        conn.commit()
    return result


@app.post("/api/conversations/{conversation_id}/repeat")
def repeat_question(conversation_id: str, payload: ConversationControl):
    return _control_endpoint("repeat", conversation_id, payload.language)


@app.post("/api/conversations/{conversation_id}/cancel")
def cancel_conversation(conversation_id: str, payload: ConversationControl):
    return _control_endpoint("cancel", conversation_id, payload.language)


@app.post("/api/conversations/{conversation_id}/summary")
def save_summary(conversation_id: str, payload: ConversationControl):
    return _control_endpoint("summary", conversation_id, payload.language)


class DocumentationReview(BaseModel):
    exclude: list[str] = Field(default_factory=list, max_length=20)


@app.post("/api/conversations/{conversation_id}/documentation-review")
def review_documentation(conversation_id: str, payload: DocumentationReview):
    """The patient unticks extracted details they say are wrong. Nothing is saved here: saving still needs the patient's
    explicit "yes" to the save question, and unticked items are then left out of the summary and Health Memory."""
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _active_or_error(conn, conversation_id)
        items = {i["id"]: i for i in conv.documentation_items(state, conv._lang(state["language"]))}
        if not items:
            raise HTTPException(409, "Nothing to review in this conversation")
        unknown = [x for x in payload.exclude if x not in items or not items[x]["removable"]]
        if unknown:
            raise HTTPException(400, "Unknown or non-removable item")
        state["documentationExcluded"] = sorted(set(payload.exclude))
        state["updatedAt"] = now.isoformat()
        _save_conversation(conn, state)
        conn.commit()
    return {"conversation": _conversation_view(state)}


@app.get("/api/experimental/symptom-scenarios")
def symptom_scenarios():
    """Bundled SYNTHETIC scenarios for the local experimental demo. Not available unless the experimental provider is
    enabled, and never on the hosted demo (same gate as the provider itself)."""
    if not symptom_ai.settings(hosted=hosting.is_hosted_demo()).enabled:
        raise HTTPException(404, "Not available")
    return {"synthetic": True, "scenarios": symptom_ai.demo_scenarios()}


# --------------------------------------------------------------------------
# Ask Aara chat: orchestrated, structured, session memory (see orchestrator.py)
# --------------------------------------------------------------------------

def _chat_symptom_control(conn, verb, conversation_id, language, now):
    try:
        return _symptom_control(conn, verb, conversation_id, language, now)
    except HTTPException:
        lang = conv._lang(language)
        text = orch.TEXT["symptom_none"][lang]
        return {"intent": "symptom_check", "reply": text, "speech": text, "safetyLevel": "normal"}


def _orchestrator():
    return orch.Orchestrator(orch.Deps(
        patient=PATIENT, legacy_ask=_ask_core, symptom_control=_chat_symptom_control,
        medication_detail=lambda med, lang, confirmed_at: medication_detail_response(med, lang, confirmed_at),
        time_display=lambda clock, lang: _time_for(clock, lang, False), load_profile=_load_profile,
        provider_factory=lambda: aip.AIProviderFactory.create(hosted=hosting.is_hosted_demo())))


@app.post("/api/chat", response_model=orch.ChatResponse)
def chat(payload: orch.ChatRequest):
    """Structured Ask Aara endpoint. /api/ask remains available unchanged for existing consumers."""
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _active_meds(conn)
        response = _orchestrator().handle(conn, payload, now)
        conn.commit()
    return response


@app.get("/api/chat/{conversation_id}")
def chat_session(conversation_id: str):
    """Bounded transcript for restoring the Ask Aara panel after a refresh (this visitor's session only)."""
    with db() as conn:
        state = mem.get(conn, conversation_id, datetime.now(TZ))
    if state is None:
        raise HTTPException(404, "Conversation not found")
    return {"conversation_id": conversation_id, "language": state["language"], "turns": state["turns"],
            "pendingConfirmation": bool(state.get("pending") and state["pending"].get("kind") == "confirm_action"),
            "symptomConversationId": state.get("symptomConversationId")}


@app.post("/api/chat/{conversation_id}/reset")
def chat_reset(conversation_id: str):
    """Forget this chat session's memory. Patient records are unchanged."""
    with db() as conn:
        removed = mem.reset(conn, conversation_id)
        conn.commit()
    return {"status": "reset", "removed": removed}


@app.get("/api/symptom-summaries")
def symptom_summaries():
    with db() as conn:
        rows = conn.execute("SELECT summary FROM symptom_summaries WHERE patient_id=? ORDER BY created_at DESC", (PATIENT["id"],)).fetchall()
    return {"summaries": [json.loads(r[0]) for r in rows]}


@app.post("/api/demo/reset-all")
def reset_demo_all(payload: Optional[Confirmed] = None):
    """DEMO ONLY: restore a clean synthetic session for a repeatable demonstration. Restores the baseline schedule and the
    synthetic profile, and removes prescriptions (and uploaded files), dose confirmations, symptom conversations, summaries,
    the symptom journal, saved concerns and chat memory. Requires {"confirm": true}."""
    if not (payload and payload.confirm):
        raise HTTPException(400, "Demo-only full reset removes all demo records; resend with {\"confirm\": true}")
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        files = rx.stored_files(conn, PATIENT["id"])
        rx.delete_all(conn, PATIENT["id"])
        schedule.reset_to_baseline(conn, PATIENT["id"], MEDICATIONS, now.isoformat())
        conn.execute("DELETE FROM reminder_dismissals")
        for table in ("conversations", "symptom_summaries", "symptom_journal", "patient_concerns"):
            conn.execute(f"DELETE FROM {table} WHERE patient_id=?", (PATIENT["id"],))
        conn.execute("DELETE FROM confirmations")
        conn.execute("DELETE FROM chat_sessions")
        _save_profile(conn, hp.default_profile(), now)
        conn.commit()
    for name in files:
        path = rx.file_path(_upload_dir(), name)
        if path:
            path.unlink(missing_ok=True)
    return {"status": "reset"}


@app.post("/api/demo/reset-conversations")
def reset_demo_conversations():
    with db() as conn:
        deleted = conn.execute("DELETE FROM conversations WHERE patient_id=?", (PATIENT["id"],)).rowcount
        conn.execute("DELETE FROM symptom_summaries WHERE patient_id=?", (PATIENT["id"],))
        conn.commit()
    return {"status": "reset", "conversationsDeleted": deleted}

@app.post("/api/confirm")
def confirm(payload: Confirmation):
    with db() as conn:
        _active_meds(conn)
        med = schedule.get(conn, PATIENT["id"], payload.medicine_id)
    if not med:
        raise HTTPException(404, "Medicine not found")
    if med["status"] != "active":
        raise HTTPException(409, "This medicine is no longer in the active schedule")
    if not payload.explicitly_confirmed:
        raise HTTPException(400, "Explicit dose confirmation is required")
    now = datetime.now(TZ)
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO confirmations (medicine_id, local_date, confirmed_at) VALUES (?,?,?)", (med["id"], now.date().isoformat(), now.isoformat()))
        conn.commit()
    return {"medicine_id": med["id"], "status": "confirmed_by_patient", "date": now.date().isoformat()}
