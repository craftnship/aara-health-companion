"""Personal health memory for the synthetic demo patient.

The profile is stored as one validated JSON document per patient in SQLite
(table ``patient_profile``), keyed by the existing patient id. Voice answers are
built ONLY from saved fields: nothing is inferred, and anything missing is
reported as "not recorded". Profile data is recorded history, not medical advice.
"""
from __future__ import annotations

import copy
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Callable, Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SECTIONS = ("about", "conditions", "allergies", "treatments", "doctors", "appointments", "notes")
LIST_SECTIONS = ("conditions", "treatments", "doctors", "appointments", "notes")
LOCALIZED_SUFFIXES = ("_ta", "_hi")

# --------------------------------------------------------------------------
# Synthetic seed data (clearly marked; contact details deliberately NOT invented)
# --------------------------------------------------------------------------

SEED_PROFILE = {
    "synthetic": True,
    "about": {"age": 67, "dateOfBirth": None, "sex": "female", "phone": None,
              "emergencyContactName": "Lakshmi R. (synthetic)", "emergencyContactRelation": "Daughter", "emergencyContactPhone": None},
    "conditions": [
        {"id": "cond-diabetes", "name": "Type 2 diabetes", "name_ta": "டைப் 2 நீரிழிவு நோய்", "name_hi": "टाइप 2 डायबिटीज़",
         "diagnosedYear": None, "notes": None},
        {"id": "cond-hypertension", "name": "Hypertension", "name_ta": "உயர் இரத்த அழுத்தம்", "name_hi": "हाई ब्लड प्रेशर (उच्च रक्तचाप)",
         "diagnosedYear": None, "notes": None},
    ],
    "allergies": {"status": "unknown", "items": []},
    "treatments": [
        {"id": "tx-diet", "kind": "treatment", "description": "Diabetes education and diet counselling (synthetic record)",
         "description_ta": "நீரிழிவு விழிப்புணர்வு மற்றும் உணவு ஆலோசனை (மாதிரி பதிவு)",
         "description_hi": "डायबिटीज़ की जानकारी और खान-पान परामर्श (नमूना रिकॉर्ड)", "date": "2024", "facility": None, "notes": None},
    ],
    "doctors": [
        {"id": "doc-anitha", "name": "Dr. Anitha Krishnan (synthetic)", "specialty": "Diabetologist",
         "specialty_ta": "நீரிழிவு நிபுணர்", "specialty_hi": "डायबिटीज़ विशेषज्ञ", "clinic": "Aara Demo Clinic (synthetic)",
         "phone": None, "email": None},
    ],
    "appointments": [
        # Date is filled in by default_profile(): always a week after seeding, so the synthetic demo never goes stale.
        {"id": "appt-diabetes", "date": None, "time": None, "doctor": "Dr. Anitha Krishnan (synthetic)",
         "purpose": "Diabetes consultation", "purpose_ta": "நீரிழிவு ஆலோசனை", "purpose_hi": "डायबिटीज़ परामर्श",
         "location": "Aara Demo Clinic (synthetic)", "status": "scheduled"},
    ],
    "notes": [{"id": "note-synthetic", "date": None, "text": "Synthetic demo record for a fictional patient. Not a real person."}],
}


SEED_APPOINTMENT_OFFSET_DAYS = 7


def seed_today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def default_profile(today: Optional[date] = None) -> dict:
    """The synthetic seed profile. The demo appointment is placed a week after `today` (India time)
    so the synthetic record keeps an upcoming appointment whenever it is created or reset."""
    profile = copy.deepcopy(SEED_PROFILE)
    profile["appointments"][0]["date"] = ((today or seed_today()) + timedelta(days=SEED_APPOINTMENT_OFFSET_DAYS)).isoformat()
    return profile


# --------------------------------------------------------------------------
# Validation models (one per section)
# --------------------------------------------------------------------------

_DATE = r"^\d{4}-\d{2}-\d{2}$"
_PARTIAL_DATE = r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$"
_TIME = r"^(?:[01]\d|2[0-3]):[0-5]\d$"


class _Clean(BaseModel):
    """Strips text and turns empty strings into None ("not recorded")."""
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v


def _check_date(v: Optional[str]) -> Optional[str]:
    if v and len(v) == 10:
        date.fromisoformat(v)  # rejects 2026-02-31 etc.
    return v


class About(_Clean):
    age: Optional[int] = Field(default=None, ge=0, le=130)
    dateOfBirth: Optional[str] = Field(default=None, pattern=_DATE)
    sex: Optional[Literal["female", "male", "other"]] = None
    phone: Optional[str] = Field(default=None, max_length=40)
    emergencyContactName: Optional[str] = Field(default=None, max_length=120)
    emergencyContactRelation: Optional[str] = Field(default=None, max_length=60)
    emergencyContactPhone: Optional[str] = Field(default=None, max_length=40)
    _d = field_validator("dateOfBirth")(lambda cls, v: _check_date(v))


class Condition(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    name_ta: Optional[str] = Field(default=None, max_length=160)
    name_hi: Optional[str] = Field(default=None, max_length=160)
    diagnosedYear: Optional[int] = Field(default=None, ge=1900, le=2100)
    notes: Optional[str] = Field(default=None, max_length=500)


class AllergyItem(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    substance: str = Field(min_length=1, max_length=120)
    reaction: Optional[str] = Field(default=None, max_length=200)
    severity: Optional[Literal["mild", "moderate", "severe"]] = None


class Allergies(_Clean):
    status: Literal["known", "none_known", "unknown"]
    items: list[AllergyItem] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _consistent(self):
        if self.status == "known" and not self.items:
            raise ValueError("status 'known' needs at least one allergy")
        if self.status != "known" and self.items:
            raise ValueError(f"status '{self.status}' cannot list allergies")
        return self


class Treatment(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    kind: Literal["treatment", "hospitalization"]
    description: str = Field(min_length=1, max_length=300)
    description_ta: Optional[str] = Field(default=None, max_length=400)
    description_hi: Optional[str] = Field(default=None, max_length=400)
    date: Optional[str] = Field(default=None, pattern=_PARTIAL_DATE)
    facility: Optional[str] = Field(default=None, max_length=160)
    notes: Optional[str] = Field(default=None, max_length=500)
    _d = field_validator("date")(lambda cls, v: _check_date(v))


class Doctor(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    specialty: Optional[str] = Field(default=None, max_length=120)
    specialty_ta: Optional[str] = Field(default=None, max_length=160)
    specialty_hi: Optional[str] = Field(default=None, max_length=160)
    clinic: Optional[str] = Field(default=None, max_length=160)
    phone: Optional[str] = Field(default=None, max_length=40)
    email: Optional[str] = Field(default=None, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Appointment(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    date: str = Field(pattern=_DATE)
    time: Optional[str] = Field(default=None, pattern=_TIME)
    doctor: Optional[str] = Field(default=None, max_length=120)
    purpose: Optional[str] = Field(default=None, max_length=200)
    purpose_ta: Optional[str] = Field(default=None, max_length=260)
    purpose_hi: Optional[str] = Field(default=None, max_length=260)
    location: Optional[str] = Field(default=None, max_length=160)
    status: Literal["scheduled", "completed", "cancelled"] = "scheduled"
    _d = field_validator("date")(lambda cls, v: _check_date(v))


class Note(_Clean):
    id: Optional[str] = Field(default=None, max_length=64)
    date: Optional[str] = Field(default=None, pattern=_DATE)
    text: str = Field(min_length=1, max_length=1000)
    _d = field_validator("date")(lambda cls, v: _check_date(v))


ITEM_MODELS = {"conditions": Condition, "treatments": Treatment, "doctors": Doctor, "appointments": Appointment, "notes": Note}


def validate_section(section: str, payload) -> object:
    """Return the validated, JSON-ready value for one section (raises pydantic.ValidationError / ValueError)."""
    if section == "about":
        return About.model_validate(payload).model_dump()
    if section == "allergies":
        data = Allergies.model_validate(payload).model_dump()
        for item in data["items"]:
            item["id"] = item["id"] or f"allergy-{uuid.uuid4().hex[:8]}"
        return data
    if section in ITEM_MODELS:
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list) or set(payload) != {"items"}:
            raise ValueError("expected {\"items\": [...]}")
        if len(payload["items"]) > 50:
            raise ValueError("at most 50 items")
        items = [ITEM_MODELS[section].model_validate(i).model_dump() for i in payload["items"]]
        for item in items:
            item["id"] = item["id"] or f"{section[:4]}-{uuid.uuid4().hex[:8]}"
        if len({i["id"] for i in items}) != len(items):
            raise ValueError("duplicate item ids")
        return items
    raise KeyError(section)


def merge_section(profile: dict, section: str, value) -> dict:
    """Apply a validated section. Recorded translations (field_ta / field_hi) are kept only while the
    base field is unchanged, so an edited value is never shown with a stale translation."""
    old = profile.get(section)
    if section in LIST_SECTIONS:
        old_by_id = {i["id"]: i for i in (old or [])}
        for item in value:
            prev = old_by_id.get(item["id"])
            for key in [k for k in item if k.endswith(LOCALIZED_SUFFIXES)]:
                base = key[:-3]
                # Server-side translations only; anything the client sends for these keys is ignored.
                item[key] = prev.get(key) if prev and item.get(base) == prev.get(base) else None
    updated = copy.deepcopy(profile)
    updated[section] = value
    return updated


# --------------------------------------------------------------------------
# Voice questions about the profile
# --------------------------------------------------------------------------

PROFILE_INTENTS = [
    ("profile_appointments", [r"அப்பாயின்ட்மென்ட்", r"அப்பாய்ண்ட்மெண்ட்", r"அப்பாயிண்ட்மெண்ட்", r"மருத்துவர்\s*சந்திப்பு", r"டாக்டர்\s*சந்திப்பு",
                              r"अप(?:ॉ|ो)इ", r"मुलाकात", r"डॉक्टर\s*(?:से|को)\s*(?:कब|मिलना)", r"\bappointment", r"\bfollow\s*-?\s*up\b",
                              r"\bwhen\s+(?:do|should)\s+i\s+see\s+(?:the|my)\s+doctor"]),
    ("profile_allergies", [r"ஒவ்வாமை", r"அலர்ஜி", r"एलर्जी", r"\ballerg"]),
    ("profile_conditions", [r"உடல்\s*நல\s*பிரச்சனை", r"உடல்நல\s*பிரச்சனை", r"என்ன(?:ென்ன)?\s*(?:நோய்|வியாதி)", r"என்னென்ன\s*(?:நோய்|வியாதி|பிரச்சனை)",
                            r"कौन\s*-?\s*(?:कौन\s*)?सी\s*बीमारि", r"(?:मेरी|मुझे\s*क्या)\s*बीमारि", r"स्वास्थ्य\s*(?:समस्या|स्थिति)",
                            r"\bkaun\s*(?:-?\s*kaun\s*)?si\s*bimari", r"\bbimariy?a", r"\bhealth\s+(?:conditions|problems|issues)\b",
                            r"\bwhat\s+(?:conditions|illnesses|diseases)\b", r"\bmy\s+(?:conditions|diagnos[ie]s)\b", r"\bdiagnosed\s+with\b"]),
    ("profile_doctors", [r"(?:என்|என்னோட|எனது)\s*(?:டாக்டர்|மருத்துவர்)", r"(?:டாக்டர்|மருத்துவர்)\s*(?:யார்|பெயர்|நம்பர்|எண்|போன்)",
                         r"(?:मेरे|मेरा|मेरी)\s*डॉक्टर", r"डॉक्टर\s*(?:कौन|का\s*(?:नंबर|नाम|फोन))", r"\bmera\s*doctor", r"\bmy\s+doctors?\b",
                         r"\bdoctor'?s?\s+(?:number|phone|contact|name)"]),
    ("profile_treatments", [r"சிகிச்சை", r"மருத்துவமனையில்\s*(?:சேர்ந்த|அனுமதி|அட்மிட்)", r"அட்மிட்", r"इलाज", r"अस्पताल\s*में\s*(?:भर्ती|दाखिल)",
                            r"भर्ती", r"\bilaj", r"\btreatments?\b", r"\bhospitali[sz]", r"\bbeen\s+admitted\b", r"\bhospital\s+stays?\b"]),
]


def detect_profile_intent(normalized: str) -> Optional[str]:
    for intent, patterns in PROFILE_INTENTS:
        if any(re.search(p, normalized) for p in patterns):
            return intent
    return None


TA_MONTHS = ("ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்")
HI_MONTHS = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")
TA_WEEKDAYS = ("திங்கட்கிழமை", "செவ்வாய்க்கிழமை", "புதன்கிழமை", "வியாழக்கிழமை", "வெள்ளிக்கிழமை", "சனிக்கிழமை", "ஞாயிற்றுக்கிழமை")
HI_WEEKDAYS = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")

# Profile answers are patient-recorded history: not verified by a clinician and not medical advice.
RECORDED_NOTE = {"ta": "இது நோயாளி பதிவு செய்த உடல்நல வரலாறு மட்டுமே; மருத்துவரால் சரிபார்க்கப்பட்ட தகவலோ மருத்துவ ஆலோசனையோ அல்ல.",
                 "hi": "यह मरीज़ द्वारा दर्ज किया गया स्वास्थ्य इतिहास है; यह डॉक्टर द्वारा सत्यापित जानकारी या चिकित्सा सलाह नहीं है।",
                 "en": "This is patient-recorded health history, not clinician-verified information or medical advice."}
NOT_RECORDED = {"ta": "பதிவு செய்யப்படவில்லை", "hi": "दर्ज नहीं है", "en": "not recorded"}


def loc(item: dict, field: str, lang: str) -> Optional[str]:
    """A recorded translation if one exists, otherwise the value exactly as recorded."""
    return (item.get(f"{field}_{lang}") if lang in ("ta", "hi") else None) or item.get(field)


def format_date(iso: str, lang: str) -> str:
    d = date.fromisoformat(iso)
    if lang == "ta":
        return f"{TA_MONTHS[d.month - 1]} {d.day}, {d.year} ({TA_WEEKDAYS[d.weekday()]})"
    if lang == "hi":
        return f"{d.day} {HI_MONTHS[d.month - 1]} {d.year}, {HI_WEEKDAYS[d.weekday()]}"
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B')} {d.year}"


def next_appointment(profile: dict, today: date) -> Optional[dict]:
    upcoming = [a for a in profile.get("appointments") or [] if a.get("status", "scheduled") == "scheduled"
                and date.fromisoformat(a["date"]) >= today]
    return min(upcoming, key=lambda a: (a["date"], a.get("time") or "99:99"), default=None)


def _join(items: list[str], lang: str) -> str:
    if len(items) <= 1:
        return "".join(items)
    conj = {"ta": " மற்றும் ", "hi": " और ", "en": " and "}[lang]
    return ", ".join(items[:-1]) + conj + items[-1]


TimeFormatter = Callable[[str, str, bool], str]  # (clock, lang, spoken) -> text


def profile_answer(intent: str, profile: dict, lang: str, today: date, patient_name: str, time_fmt: TimeFormatter) -> tuple[str, str]:
    """(display, speech) built strictly from saved profile fields."""
    builders = {"profile_conditions": _conditions, "profile_appointments": _appointment, "profile_allergies": _allergies,
                "profile_doctors": _doctors, "profile_treatments": _treatments}
    display, speech = builders[intent](profile, lang, today, patient_name, time_fmt)
    note = RECORDED_NOTE[lang]
    return f"{display} {note}", f"{speech} {note}"


def _greet(lang, name):
    return {"ta": f"{name} அம்மா, ", "hi": f"{name} जी, ", "en": ""}[lang]


def _conditions(profile, lang, today, name, time_fmt):
    items = profile.get("conditions") or []
    if not items:
        text = {"ta": "உங்கள் பதிவில் எந்த உடல்நல பிரச்சனையும் பதிவு செய்யப்படவில்லை.",
                "hi": "आपके रिकॉर्ड में कोई बीमारी दर्ज नहीं है।",
                "en": "No health conditions have been recorded in your profile."}[lang]
        return _greet(lang, name) + text, _greet(lang, name) + text
    since = {"ta": "{y} முதல்", "hi": "{y} से", "en": "since {y}"}[lang]
    names = [loc(c, "name", lang) + (f" ({since.format(y=c['diagnosedYear'])})" if c.get("diagnosedYear") else "") for c in items]
    text = {"ta": f"உங்கள் பதிவில் உள்ள உடல்நல பிரச்சனைகள்: {_join(names, lang)}.",
            "hi": f"आपके रिकॉर्ड में ये बीमारियाँ दर्ज हैं: {_join(names, lang)}।",
            "en": f"Your profile records these health conditions: {_join(names, lang)}."}[lang]
    return _greet(lang, name) + text, _greet(lang, name) + text


def _appointment(profile, lang, today, name, time_fmt):
    appt = next_appointment(profile, today)
    if not appt:
        text = {"ta": "உங்கள் பதிவில் அடுத்த மருத்துவர் சந்திப்பு எதுவும் பதிவு செய்யப்படவில்லை.",
                "hi": "आपके रिकॉर्ड में कोई आने वाली डॉक्टर अपॉइंटमेंट दर्ज नहीं है।",
                "en": "No upcoming doctor appointment has been recorded in your profile."}[lang]
        return _greet(lang, name) + text, _greet(lang, name) + text

    def build(spoken):
        when = format_date(appt["date"], lang)
        doctor, purpose, place = appt.get("doctor"), loc(appt, "purpose", lang), appt.get("location")
        time_text = time_fmt(appt["time"], lang, spoken) if appt.get("time") else None
        if lang == "ta":
            parts = [f"உங்கள் அடுத்த மருத்துவர் சந்திப்பு {when} அன்று" + (f", {time_text}" if time_text else "") + "."]
            if doctor: parts.append(f"மருத்துவர்: {doctor}.")
            if purpose: parts.append(f"நோக்கம்: {purpose}.")
            if place: parts.append(f"இடம்: {place}.")
            missing = [label for label, v in (("நேரம்", time_text), ("மருத்துவர் பெயர்", doctor), ("இடம்", place)) if not v]
            if missing: parts.append(f"{', '.join(missing)} பதிவு செய்யப்படவில்லை.")
        elif lang == "hi":
            parts = [f"आपकी अगली डॉक्टर अपॉइंटमेंट {when} को है" + (f", {time_text}" if time_text else "") + "।"]
            if doctor: parts.append(f"डॉक्टर: {doctor}।")
            if purpose: parts.append(f"मक़सद: {purpose}।")
            if place: parts.append(f"जगह: {place}।")
            missing = [label for label, v in (("समय", time_text), ("डॉक्टर का नाम", doctor), ("जगह", place)) if not v]
            if missing: parts.append(f"{', '.join(missing)} दर्ज नहीं है।")
        else:
            parts = [f"Your next recorded doctor appointment is on {when}" + (f" at {time_text}" if time_text else "") + "."]
            if doctor: parts.append(f"Doctor: {doctor}.")
            if purpose: parts.append(f"Purpose: {purpose}.")
            if place: parts.append(f"Place: {place}.")
            missing = [label for label, v in (("the time", time_text), ("the doctor's name", doctor), ("the place", place)) if not v]
            if missing: parts.append(f"{_join(missing, 'en').capitalize()} {'has' if len(missing) == 1 else 'have'} not been recorded.")
        return _greet(lang, name) + " ".join(parts)

    return build(False), build(True)


def _allergies(profile, lang, today, name, time_fmt):
    allergies = profile.get("allergies") or {"status": "unknown", "items": []}
    status = allergies.get("status", "unknown")
    if status == "known":
        items = [a["substance"] + (f" ({a['reaction']})" if a.get("reaction") else "") for a in allergies["items"]]
        text = {"ta": f"உங்கள் பதிவில் உள்ள ஒவ்வாமைகள்: {_join(items, lang)}.",
                "hi": f"आपके रिकॉर्ड में ये एलर्जी दर्ज हैं: {_join(items, lang)}।",
                "en": f"Your profile records these allergies: {_join(items, lang)}."}[lang]
    elif status == "none_known":
        text = {"ta": "உங்கள் பதிவின்படி தெரிந்த ஒவ்வாமைகள் எதுவும் இல்லை.",
                "hi": "आपके रिकॉर्ड के अनुसार कोई ज्ञात एलर्जी नहीं है।",
                "en": "Your profile records no known allergies."}[lang]
    else:
        text = {"ta": "உங்கள் ஒவ்வாமை விவரம் இன்னும் பதிவு செய்யப்படவில்லை, அதனால் அது தெரியவில்லை. உங்கள் மருத்துவரிடம் உறுதிப்படுத்துங்கள்.",
                "hi": "आपकी एलर्जी की जानकारी अभी दर्ज नहीं है, इसलिए यह अज्ञात है। कृपया अपने डॉक्टर से पुष्टि करें।",
                "en": "Your allergy status has not been recorded, so it is unknown. Please confirm it with your doctor."}[lang]
    return _greet(lang, name) + text, _greet(lang, name) + text


def _doctors(profile, lang, today, name, time_fmt):
    docs = profile.get("doctors") or []
    if not docs:
        text = {"ta": "உங்கள் பதிவில் எந்த மருத்துவரும் பதிவு செய்யப்படவில்லை.", "hi": "आपके रिकॉर्ड में कोई डॉक्टर दर्ज नहीं है।",
                "en": "No doctors have been recorded in your profile."}[lang]
        return _greet(lang, name) + text, _greet(lang, name) + text
    lines = []
    for d in docs:
        contact = ", ".join(v for v in (d.get("phone"), d.get("email")) if v)
        specialty, clinic = loc(d, "specialty", lang), d.get("clinic")
        if lang == "ta":
            line = d["name"] + (f", {specialty}" if specialty else "") + (f", {clinic}" if clinic else "")
            line += f". தொடர்பு: {contact}." if contact else ". தொடர்பு விவரங்கள் பதிவு செய்யப்படவில்லை."
        elif lang == "hi":
            line = d["name"] + (f", {specialty}" if specialty else "") + (f", {clinic}" if clinic else "")
            line += f"। संपर्क: {contact}।" if contact else "। संपर्क की जानकारी दर्ज नहीं है।"
        else:
            line = d["name"] + (f", {specialty}" if specialty else "") + (f", {clinic}" if clinic else "")
            line += f". Contact: {contact}." if contact else ". Contact details have not been recorded."
        lines.append(line)
    head = {"ta": "உங்கள் பதிவில் உள்ள மருத்துவர்கள்: ", "hi": "आपके रिकॉर्ड में दर्ज डॉक्टर: ", "en": "Your recorded doctors: "}[lang]
    text = head + " ".join(lines)
    return _greet(lang, name) + text, _greet(lang, name) + text


def _treatments(profile, lang, today, name, time_fmt):
    items = profile.get("treatments") or []
    kinds = {"treatment": {"ta": "சிகிச்சை", "hi": "इलाज", "en": "treatment"},
             "hospitalization": {"ta": "மருத்துவமனை அனுமதி", "hi": "अस्पताल में भर्ती", "en": "hospital stay"}}
    if not items:
        text = {"ta": "உங்கள் பதிவில் முந்தைய சிகிச்சைகள் அல்லது மருத்துவமனை அனுமதிகள் எதுவும் பதிவு செய்யப்படவில்லை.",
                "hi": "आपके रिकॉर्ड में पहले के इलाज या अस्पताल में भर्ती होने की कोई जानकारी दर्ज नहीं है।",
                "en": "No previous treatments or hospital stays have been recorded in your profile."}[lang]
        return _greet(lang, name) + text, _greet(lang, name) + text
    parts = [f"{loc(t, 'description', lang)} ({kinds[t['kind']][lang]}" + (f", {t['date']}" if t.get("date") else "") + ")" for t in items]
    text = {"ta": f"உங்கள் பதிவில் உள்ள சிகிச்சை வரலாறு: {_join(parts, lang)}.",
            "hi": f"आपके रिकॉर्ड में इलाज का इतिहास: {_join(parts, lang)}।",
            "en": f"Your recorded treatment history: {_join(parts, lang)}."}[lang]
    if not any(t["kind"] == "hospitalization" for t in items):
        text += " " + {"ta": "மருத்துவமனை அனுமதிகள் எதுவும் பதிவு செய்யப்படவில்லை.", "hi": "अस्पताल में भर्ती होने की कोई जानकारी दर्ज नहीं है।",
                       "en": "No hospital stays have been recorded."}[lang]
    return _greet(lang, name) + text, _greet(lang, name) + text
