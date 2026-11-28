"""Aara: deterministic, synthetic healthcare demo; no medical diagnosis."""
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Aara Demo API", version="0.1.0")
TZ = ZoneInfo("Asia/Kolkata")
DB_PATH = os.getenv("AARA_DB_PATH", "/tmp/aara-demo.db")
PATIENT = {"id": "meenakshi", "name": "Meenakshi R.", "age": 67, "language": "ta-IN", "demo": True,
           "conditions": ["Type 2 diabetes", "Hypertension"]}
MEDICATIONS = [
    {"id": "amlodipine", "name": "Amlodipine", "strength": "5 mg", "time": "08:00", "instruction": "As prescribed; check your verified instructions", "verified": True},
    {"id": "metformin", "name": "Metformin", "strength": "500 mg", "time": "13:00", "instruction": "After lunch", "verified": True},
    {"id": "atorvastatin", "name": "Atorvastatin", "strength": "10 mg", "time": "20:00", "instruction": "As prescribed; check your verified instructions", "verified": True},
]
TA_TIMES = {"08:00": "காலை 8 மணிக்கு", "13:00": "மதியம் 1 மணிக்கு", "20:00": "இரவு 8 மணிக்கு"}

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


def tamil_medication_response(med, day):
    day_name = "நாளை" if day == "tomorrow" else "இன்று"
    instruction = " உணவுக்குப் பிறகு." if med["id"] == "metformin" else ""
    return f"{day_name} உங்கள் அடுத்த மருந்து {med['name']} {med['strength']}, {TA_TIMES[med['time']]}.{instruction} இது சரிபார்க்கப்பட்ட மாதிரி மருந்துப் பட்டியலின் தகவல்."


def english_medication_response(med, day):
    return f"Your next scheduled medicine is {med['name']} {med['strength']} at {med['time']} {day}. {med['instruction']}. This is from the verified synthetic demo schedule."


def answer(question, language="ta-IN", now=None):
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
        return {"intent": "next_medication", "medicine_id": med["id"], "reply": tamil_medication_response(med, day) if tamil else english_medication_response(med, day), "safety": "normal"}
    return {"intent": "unknown", "reply": ("மருந்து நேரத்தைப் பற்றி கேட்கலாம். உதாரணம்: என் அடுத்த மாத்திரை எப்போது? மருத்துவ அவசர நிலைக்கு நேரடி உதவியை நாடுங்கள்." if tamil else "You can ask when your next medicine is scheduled. For urgent symptoms, seek professional medical help."), "safety": "normal"}

@app.post("/api/ask")
def ask(payload: Question):
    response = answer(payload.text, payload.language)
    return {"transcript": payload.text, "language": payload.language, "source": "synthetic verified schedule / scripted safety flows", "mode": "no-key-demo", **response}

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
