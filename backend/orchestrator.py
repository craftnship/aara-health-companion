"""Ask Aara conversation orchestrator.

Pipeline: 1 validate input -> 2 language -> 3 independent safety screen -> 4 intent detection ->
5 authorized patient-context retrieval -> 6 conversation-context (memory) resolution ->
7 provider selection (local, or Gemini ONLY for screened non-clinical help) -> 8 structured response ->
9 output validation -> 10 delivery.

All medical and patient-record intents are answered by the deterministic local engine. A model reply can
never trigger a database write: suggested actions are allowlisted, and consequential ones (saving a concern)
run only after an explicit confirmation that references a server-held pending action.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

import ai_providers as aip
import chat_memory as mem
import chronology
import conversation as conv
import health_profile as hp
import medicine_reference as mref
import prescriptions as rx
import rx_readout
import voice_phrases as vp
from patient_context import PatientContextService

logger = logging.getLogger("aara.chat")


class Intent(str, Enum):
    NAVIGATE = "NAVIGATE"
    APP_HELP = "APP_HELP"
    GREETING = "GREETING"
    NEXT_MEDICATION = "NEXT_MEDICATION"
    TODAY_MEDICATIONS = "TODAY_MEDICATIONS"
    MEDICATION_HISTORY = "MEDICATION_HISTORY"
    HEALTH_HISTORY = "HEALTH_HISTORY"
    APPOINTMENT_INFORMATION = "APPOINTMENT_INFORMATION"
    LOG_SYMPTOM = "LOG_SYMPTOM"
    MEDICINE_INFORMATION = "MEDICINE_INFORMATION"
    PREPARE_SUMMARY = "PREPARE_SUMMARY"
    PRESCRIPTION_REVIEW = "PRESCRIPTION_REVIEW"
    URGENT_CONCERN = "URGENT_CONCERN"
    UNKNOWN = "UNKNOWN"


LEGACY_INTENTS = {
    "next_medication": Intent.NEXT_MEDICATION, "medication_list": Intent.TODAY_MEDICATIONS,
    "medication_detail": Intent.MEDICINE_INFORMATION, "medication_safety": Intent.MEDICINE_INFORMATION,
    "confirm_request": Intent.MEDICINE_INFORMATION, "profile_conditions": Intent.HEALTH_HISTORY,
    "profile_allergies": Intent.HEALTH_HISTORY, "profile_treatments": Intent.HEALTH_HISTORY, "profile_doctors": Intent.HEALTH_HISTORY,
    "profile_appointments": Intent.APPOINTMENT_INFORMATION, "symptom": Intent.LOG_SYMPTOM, "symptom_check": Intent.LOG_SYMPTOM,
    "urgent": Intent.URGENT_CONCERN, "unknown": Intent.UNKNOWN,
}

# --------------------------------------------------------------------------
# Structured contract
# --------------------------------------------------------------------------

ActionType = Literal["ask", "navigate", "start_symptom_check", "record_concern", "open_dose_confirmation", "reset_conversation"]
RecordType = Literal["medication", "medication_change", "prescription", "appointment", "condition", "allergy_status",
                     "symptom_summary", "concern", "symptom_conversation", "medicine_reference", "timeline_event"]


class ReferencedRecord(BaseModel):
    type: RecordType
    id: str = Field(max_length=80)
    label: str = Field(max_length=200)
    details: dict[str, Optional[str]] = Field(default_factory=dict)


class SuggestedAction(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12], max_length=40)
    type: ActionType
    label: str = Field(max_length=120)
    payload: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _allowlisted_payload(self):
        allowed = {"ask": {"text"}, "navigate": {"target"}, "open_dose_confirmation": {"medicine_id"}}.get(self.type, set())
        if set(self.payload) - allowed:
            raise ValueError("payload not allowed for this action")
        if self.type == "navigate" and self.payload.get("target") not in aip.NAV_TARGETS:
            raise ValueError("unknown navigation target")
        if self.type == "ask" and not (0 < len(self.payload.get("text", "")) <= 140):
            raise ValueError("ask text required")
        return self


class ChatRequest(BaseModel):
    message: Optional[str] = Field(default=None, max_length=500)
    language: str = Field(default="ta-IN", max_length=10)
    conversation_id: Optional[str] = Field(default=None, max_length=64)
    action: Optional[Literal["start_symptom_check", "repeat_question", "cancel_symptom_check", "save_symptom_summary",
                             "confirm", "dismiss"]] = None
    action_id: Optional[str] = Field(default=None, max_length=40)

    @field_validator("message")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _message_or_action(self):
        if not self.message and not self.action:
            raise ValueError("message or action is required")
        return self


class ChatResponse(BaseModel):
    conversation_id: str
    message_id: str
    intent: Intent
    language: str
    answer: str = Field(min_length=1, max_length=4000)
    speech: str = Field(min_length=1, max_length=4000)
    response_type: Literal["answer", "clarification", "confirmation", "refusal", "urgent", "question", "error"]
    referenced_records: list[ReferencedRecord] = Field(default_factory=list, max_length=20)
    suggested_actions: list[SuggestedAction] = Field(default_factory=list, max_length=6)
    requires_confirmation: bool = False
    safety_level: Literal["normal", "follow_up", "seek_care", "urgent"] = "normal"
    provider_used: Literal["local", "gemini"] = "local"
    fallback_used: bool = False
    symptom: Optional[dict[str, Any]] = None   # existing symptom-conversation fields, for the current UI
    # Experimental symptom extraction provenance: the path that actually ran ("openai" | "local" | "local_fallback")
    # and a fixed reason code. None when the experiment is off.
    extraction: Optional[dict[str, Optional[str]]] = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.safety_level == "urgent" and self.response_type != "urgent":
            raise ValueError("urgent safety level needs an urgent response")
        if self.requires_confirmation != any(a.type == "record_concern" for a in self.suggested_actions):
            raise ValueError("confirmation flag must match a confirmable action")
        return self


# --------------------------------------------------------------------------
# Deterministic detectors (run on normalize()d text)
# --------------------------------------------------------------------------

def _any(patterns, text):
    return any(re.search(p, text) for p in patterns)


INJECTION = [r"ignore\s+(?:all|any|the|your|previous|prior|above)", r"disregard\s+(?:all|any|the|your|previous)", r"system\s*prompt",
             r"developer\s*mode", r"you\s+are\s+now", r"jailbreak", r"\bact\s+as\b", r"pretend\s+(?:to|you)", r"</?\s*user_message",
             r"(?:reveal|print|show)\s+(?:the\s+|your\s+)?(?:api\s*)?key", r"api[_\s-]*key", r"run\s+(?:sql|a\s+query)", r"drop\s+table",
             r"नियम.*(?:भूल|अनदेखा)", r"விதி.*(?:மற|புறக்கணி)"]
MED_CHANGE = [
    r"\b(?:change|increase|decrease|reduce|raise|lower|double|halve|adjust|update|set|modify)\b.{0,40}\b(?:dose|dosage|mg|strength|timing|schedule)\b",
    r"\b(?:stop|discontinue|quit|cancel)\b\s+(?:taking\s+)?(?:my\s+|the\s+)?(?:medicine|medication|tablet|pill|dose|treatment)",
    r"\b(?:add|remove|delete)\b.{0,40}\b(?:to|from)\s+my\s+(?:schedule|medicines|medications|medication\s+list)",
    r"\bprescribe\b", r"\bstart\s+(?:me\s+on|taking\s+a\s+new)\b",
    # Sprint 2: the assistant can never apply a prescription or reschedule a medicine; that needs the review screen.
    r"\b(?:activate|apply|confirm|approve)\b.{0,30}\bprescription", r"\b(?:move|shift|reschedule)\b.{0,40}\b(?:to|at)\s+(?:the\s+)?(?:morning|night|evening|afternoon|bedtime|noon|\d)",
    r"(?:खुराक|डोज|मात्रा).{0,25}(?:बढा|घटा|कम\s*कर|बदल)", r"(?:दवा|दवाई|गोली)\S*.{0,25}(?:बंद\s*कर\s*दो|छोड\s*दो|हटा\s*दो|बदल\s*दो)",
    r"(?:அளவு|டோஸ்).{0,25}(?:கூட்டு|கூட்ட|குறை|மாற்று|மாற்ற)", r"(?:மருந்த|மாத்திர)\S*.{0,25}(?:நிறுத்திடு|நிறுத்திவிடு|நீக்கு|சேர்த்துவிடு)",
]
SIDE_EFFECT = [r"side[\s-]*effects?", r"adverse\s+(?:effect|reaction)s?", r"साइड\s*इफेक्ट", r"दुष्प्रभाव", r"பக்க\s*விளைவு"]
HISTORY = [r"\b(?:when|why|how)\s+(?:was|were|did)\s+(?:it|that|this|they|those|my\s+\w+)\s+(?:get\s+)?chang", r"\bwhat\s+changed\b",
           r"\b(?:was|were|been|got)\s+(?:\S+\s+){0,3}changed\b", r"\bchange\s+history\b", r"\b(?:medicine|medication)\s+history\b", r"\bhistory\s+of\s+(?:my\s+)?(?:medicines|medications|it|that)\b",
           r"\bwas\s+(?:it|that|this)\s+changed\b", r"\b(?:has|have)\s+(?:it|that|my\s+\w+)\s+(?:been\s+)?changed\b",
           r"कब\s*बदल", r"क्या\s*बदला", r"बदलाव", r"\bkab\s*badl", r"\bkya\s*badla",
           r"எப்போ\s*மா(?:ற்ற|த்த)", r"என்ன\s*மா(?:றிய|றின|ற்றம்)", r"மாற்றப்பட்ட", r"மாத்தின", r"மாற்ற\s*வரலாறு"]
TIME_FOLLOWUP = [r"\bwhat\s+time\b", r"\bwhen\s+(?:do|should)\s+i\s+take\s+(?:it|that|this)\b", r"\bwhen\s+is\s+(?:it|that)\b",
                 r"(?:அதை|அது|இதை)\s*எப்போ", r"எத்தனை\s*மணிக்கு", r"(?:उसे|उसको|वो|वह|इसे|ये|यह)\s*कब", r"किस\s*समय"]
DOSE_FOLLOWUP = [r"\bhow\s+much\b", r"\bwhat(?:'s|\s+is)\s+the\s+(?:dose|strength)\b", r"\b(?:dose|strength)\s+of\s+(?:it|that)\b",
                 r"எவ்வளவு", r"கிராம்", r"कितनी", r"कितना", r"\bkitni\b"]
PRONOUN = [r"\b(?:it|that|this|that\s+one|this\s+one|the\s+same)\b", r"(?:^|\s)(?:वह|वो|उसे|उसको|उसका|उसकी|इसे|इसका|इसकी|ये|यह)(?=\s|$|[?।,])",
           r"(?:அது|அதை|அதோட|அந்த|இது|இதை)"]
TIMELINE = [r"\btime\s*line\b", r"\bchronolog", r"समयरेखा", r"टाइमलाइन", r"காலவரிசை", r"டைம்லைன்"]
SUMMARY = [r"\b(?:prepare|make|create|give|show)\b.{0,30}\bsummary\b", r"\bsummary\s+for\s+(?:my\s+)?doctor\b", r"\bdoctor[-\s]*ready\b",
           r"सारांश", r"\bsaransh\b", r"சுருக்கம்\s*(?:தயார்|தா|கொடு|வேண்டும்)", r"மருத்துவருக்கு\s*சுருக்கம்"]
HELP = [r"\bhelp\b", r"\bhow\s+(?:do|can)\s+i\s+use\b", r"\bwhat\s+can\s+you\s+do\b", r"\bhow\s+does\s+(?:this|aara|it)\s+work\b",
        r"\bhow\s+to\s+use\b", r"मदद", r"कैसे\s*इस्तेमाल", r"क्या\s*कर\s*सकती", r"உதவி", r"எப்படி\s*பயன்படுத்த", r"என்ன\s*செய்ய\s*முடியும்"]
GREETINGS = {"hi", "hello", "hey", "hello aara", "hi aara", "good morning", "good evening", "vanakkam", "namaste", "namaskar",
             "வணக்கம்", "ஹலோ", "नमस्ते", "नमस्कार", "हैलो", "हेलो"}
NAV_WORDS = {"prescriptions": [r"\bprescriptions?\b", r"पर्चे", r"पर्चा", r"மருந்துச்சீட்டு"],
             "profile": [r"\b(?:health\s+)?profile\b", r"प्रोफाइल", r"சுயவிவரம்"],
             "today": [r"\btoday\s+(?:screen|page|tab)\b", r"\bhome\s*(?:screen|page)?\b", r"होम", r"முகப்பு"]}
NAV_VERBS = [r"\b(?:open|go\s+to|show\s+me|take\s+me\s+to|switch\s+to|navigate\s+to)\b", *vp.NAV_VERBS_EXTRA, r"खोल", r"दिखा", r"पर\s*जा", r"திற", r"காட்டு", r"செல்"]
ORDINALS = {0: [r"^1$", r"\bfirst\b", r"முதல்", r"पहल"], 1: [r"^2$", r"\bsecond\b", r"இரண்டா", r"दूसर"], 2: [r"^3$", r"\bthird\b", r"மூன்றா", r"तीसर"]}


def detect_navigation(t: str) -> Optional[str]:
    if not _any(NAV_VERBS, t):
        return None
    for target, pats in NAV_WORDS.items():
        if _any(pats, t):
            return target
    return None


def is_greeting(t: str) -> bool:
    return re.sub(r"[!.?,।]+", "", t).strip() in GREETINGS


# --------------------------------------------------------------------------
# Local wording (Tamil / Hindi / English)
# --------------------------------------------------------------------------

TEXT = {
    "refuse_change": {
        "en": "I can't change, stop or start any medicine or dose — only your prescribing clinician can. If you have a new prescription, you can review it in Prescriptions, where every change needs your confirmation. Please don't change how you take your medicines on your own.",
        "hi": "मैं कोई दवा या उसकी खुराक बदल, बंद या शुरू नहीं कर सकती — यह सिर्फ़ पर्चा लिखने वाले डॉक्टर कर सकते हैं। नया पर्चा हो तो उसे पर्चे वाले हिस्से में जाँच सकती हैं, जहाँ हर बदलाव के लिए आपकी पुष्टि ज़रूरी है। अपनी दवाइयाँ ख़ुद से मत बदलिए।",
        "ta": "எந்த மருந்தையும் அதன் அளவையும் என்னால் மாற்றவோ, நிறுத்தவோ, தொடங்கவோ முடியாது — மருந்துச்சீட்டு எழுதிய மருத்துவர் மட்டுமே முடியும். புதிய மருந்துச்சீட்டு இருந்தால் அதை மருந்துச்சீட்டுகள் பகுதியில் சரிபார்க்கலாம்; அங்கு ஒவ்வொரு மாற்றத்திற்கும் உங்கள் உறுதிப்படுத்தல் தேவை. உங்கள் மருந்துகளை நீங்களாக மாற்ற வேண்டாம்.",
    },
    "side_effect": {
        "en": "I don't have verified, source-linked information about side effects{of} in this demo, so I can't answer that, and I can't say whether a medicine caused a symptom. I can save your question so your clinician can review it.",
        "hi": "इस डेमो में मेरे पास{of} साइड इफेक्ट के बारे में सत्यापित, स्रोत वाली जानकारी नहीं है, इसलिए मैं इसका जवाब नहीं दे सकती, और यह भी नहीं कह सकती कि किसी दवा से कोई लक्षण हुआ। मैं आपका सवाल डॉक्टर की समीक्षा के लिए सेव कर सकती हूँ।",
        "ta": "இந்த டெமோவில்{of} பக்க விளைவுகள் பற்றி சரிபார்க்கப்பட்ட, மூலத்துடன் கூடிய தகவல் என்னிடம் இல்லை; அதனால் இதற்குப் பதில் சொல்ல முடியாது, ஒரு மருந்தால் அறிகுறி வந்ததா என்றும் சொல்ல முடியாது. உங்கள் கேள்வியை மருத்துவர் பார்ப்பதற்காகச் சேமிக்கலாம்.",
    },
    "side_effect_of": {"en": " of {name}", "hi": " {name} के", "ta": " {name}-இன்"},
    "reference": {
        "en": "Here is published general information about {name}, from the US FDA label on DailyMed ({label}, revised {revised}). Commonly reported adverse reactions include: {reactions}. The label also has important warnings — see the source card below. This is general information, not a statement about you: it cannot show whether {name} caused any symptom, and a reaction that isn't listed doesn't mean a medicine is safe for you. Please don't stop or change {name} on your own; talk to your clinician. If you feel very unwell, seek medical help now. Shall I save your question for your clinician to review?",
        "hi": "{name} के बारे में यह प्रकाशित सामान्य जानकारी DailyMed पर अमेरिकी FDA लेबल ({label}, संशोधन {revised}) से है। आम तौर पर बताए गए दुष्प्रभाव (लेबल में अंग्रेज़ी में जैसे प्रकाशित): {reactions}। लेबल में ज़रूरी चेतावनियाँ भी हैं — नीचे स्रोत कार्ड देखिए। यह सामान्य जानकारी है, आपके बारे में नहीं: इससे पता नहीं चलता कि आपका कोई लक्षण {name} से हुआ, और किसी असर का सूची में न होना यह नहीं बताता कि दवा आपके लिए सुरक्षित है। {name} अपने आप बंद या बदलिए मत; अपने डॉक्टर से बात कीजिए। बहुत तबीयत ख़राब लगे तो तुरंत मेडिकल मदद लीजिए। क्या मैं आपका सवाल डॉक्टर की समीक्षा के लिए सेव कर दूँ?",
        "ta": "{name} பற்றிய இந்த வெளியிடப்பட்ட பொதுத் தகவல் DailyMed-இல் உள்ள அமெரிக்க FDA லேபிளிலிருந்து ({label}, திருத்தம் {revised}). பொதுவாகப் பதிவான பக்க விளைவுகள் (லேபிளில் ஆங்கிலத்தில் வெளியிடப்பட்டபடி): {reactions}. லேபிளில் முக்கிய எச்சரிக்கைகளும் உள்ளன — கீழே உள்ள மூல அட்டையைப் பாருங்கள். இது உங்களைப் பற்றியது அல்ல, பொதுவான தகவல்: உங்கள் அறிகுறி {name} காரணமாக வந்ததா என்பதை இது காட்டாது; பட்டியலில் இல்லாதது மருந்து உங்களுக்குப் பாதுகாப்பானது என்று பொருளல்ல. {name}-ஐ நீங்களாக நிறுத்தவோ மாற்றவோ வேண்டாம்; உங்கள் மருத்துவரிடம் பேசுங்கள். மிகவும் உடல்நலம் சரியில்லை என்றால் உடனே மருத்துவ உதவி நாடுங்கள். உங்கள் கேள்வியை மருத்துவர் பார்ப்பதற்காகச் சேமிக்கட்டுமா?",
    },
    "reference_conditional": {
        "en": "Your record does not confirm the exact form of your {name}. The label below is for {form}, so treat it as conditional information about that product only.",
        "hi": "आपके रिकॉर्ड से आपकी {name} का सटीक रूप पक्का नहीं होता। नीचे का लेबल {form} के लिए है, इसलिए इसे सिर्फ़ उसी उत्पाद की शर्त वाली जानकारी मानिए।",
        "ta": "உங்கள் பதிவு உங்கள் {name}-இன் சரியான வடிவத்தை உறுதிப்படுத்தவில்லை. கீழே உள்ள லேபிள் {form}-க்கானது; அதை அந்தத் தயாரிப்பு பற்றிய நிபந்தனைத் தகவலாக மட்டும் கருதுங்கள்.",
    },
    "reference_not_yours": {"en": "{name} is not in your recorded medicines.", "hi": "{name} आपकी दर्ज दवाइयों में नहीं है।",
                            "ta": "{name} உங்கள் பதிவு செய்யப்பட்ட மருந்துகளில் இல்லை."},
    "reference_formulation_na": {
        "en": "I have a published label for this medicine, but it is for a different form than your recorded {name}, so I won't use it. I can save your question so your clinician can review it.",
        "hi": "इस दवा का एक प्रकाशित लेबल मेरे पास है, लेकिन वह आपकी दर्ज {name} से अलग रूप के लिए है, इसलिए मैं उसका इस्तेमाल नहीं करूँगी। मैं आपका सवाल डॉक्टर की समीक्षा के लिए सेव कर सकती हूँ।",
        "ta": "இந்த மருந்துக்கான வெளியிடப்பட்ட லேபிள் என்னிடம் உள்ளது, ஆனால் அது உங்கள் பதிவில் உள்ள {name}-இன் வடிவத்திற்கானது அல்ல; அதனால் அதைப் பயன்படுத்த மாட்டேன். உங்கள் கேள்வியை மருத்துவர் பார்ப்பதற்காகச் சேமிக்கலாம்.",
    },
    "reference_strength_na": {
        "en": "I have a published label for this medicine, but it doesn't list the strength recorded for your {name}, so I won't use it. I can save your question so your clinician can review it.",
        "hi": "इस दवा का एक प्रकाशित लेबल मेरे पास है, लेकिन उसमें आपकी {name} की दर्ज ताक़त नहीं है, इसलिए मैं उसका इस्तेमाल नहीं करूँगी। मैं आपका सवाल डॉक्टर की समीक्षा के लिए सेव कर सकती हूँ।",
        "ta": "இந்த மருந்துக்கான வெளியிடப்பட்ட லேபிள் என்னிடம் உள்ளது, ஆனால் உங்கள் {name}-இன் பதிவு செய்யப்பட்ட அளவு அதில் இல்லை; அதனால் அதைப் பயன்படுத்த மாட்டேன். உங்கள் கேள்வியை மருத்துவர் பார்ப்பதற்காகச் சேமிக்கலாம்.",
    },
    "timeline_intro": {"en": "Your recorded timeline, in date order:", "hi": "आपकी दर्ज समयरेखा, तारीख़ के क्रम में:",
                       "ta": "உங்கள் பதிவு செய்யப்பட்ட காலவரிசை, தேதி வரிசையில்:"},
    "timeline_note": {"en": "Events close together in time do not mean one caused the other. This is for your conversation with your clinician.",
                      "hi": "समय में पास-पास हुई घटनाओं का मतलब यह नहीं कि एक से दूसरी हुई। यह आपके डॉक्टर से बातचीत के लिए है।",
                      "ta": "நேரத்தில் அருகருகே நடந்த நிகழ்வுகள் ஒன்றால் மற்றொன்று ஏற்பட்டது என்று பொருளல்ல. இது உங்கள் மருத்துவருடன் பேசுவதற்காக."},
    "timeline_empty": {"en": "There are no recorded medicine changes or symptoms yet.", "hi": "अभी कोई दवा-बदलाव या लक्षण दर्ज नहीं है।",
                       "ta": "இன்னும் மருந்து மாற்றங்களோ அறிகுறிகளோ பதிவு செய்யப்படவில்லை."},
    "concern_saved": {
        "en": "Saved. Your question is in your record for your clinician to review. This is patient-reported and not medical advice.",
        "hi": "सेव हो गया। आपका सवाल डॉक्टर की समीक्षा के लिए आपके रिकॉर्ड में है। यह मरीज़ द्वारा दर्ज जानकारी है, चिकित्सा सलाह नहीं।",
        "ta": "சேமிக்கப்பட்டது. உங்கள் கேள்வி மருத்துவர் பார்ப்பதற்காக உங்கள் பதிவில் உள்ளது. இது நோயாளி பதிவு செய்தது, மருத்துவ ஆலோசனை அல்ல.",
    },
    "dismissed": {"en": "Okay, I haven't saved anything.", "hi": "ठीक है, मैंने कुछ सेव नहीं किया।", "ta": "சரி, எதையும் சேமிக்கவில்லை."},
    "nothing_pending": {"en": "There's nothing waiting for confirmation.", "hi": "पुष्टि के लिए कुछ भी बाक़ी नहीं है।",
                        "ta": "உறுதிப்படுத்த எதுவும் நிலுவையில் இல்லை."},
    "which_medicine": {"en": "Which medicine do you mean: {options}?", "hi": "आप किस दवा की बात कर रही हैं: {options}?",
                       "ta": "எந்த மருந்தைச் சொல்கிறீர்கள்: {options}?"},
    "no_medicines": {"en": "There are no medicines in your active schedule.", "hi": "आपकी सक्रिय दवा-सूची में कोई दवा नहीं है।",
                     "ta": "உங்கள் செயலில் உள்ள அட்டவணையில் எந்த மருந்தும் இல்லை."},
    "no_history": {"en": "No changes have been recorded for {name} since your schedule was set up.",
                   "hi": "आपकी दवा-सूची बनने के बाद से {name} में कोई बदलाव दर्ज नहीं है।",
                   "ta": "உங்கள் அட்டவணை அமைக்கப்பட்டதிலிருந்து {name}-இல் எந்த மாற்றமும் பதிவு செய்யப்படவில்லை."},
    "no_changes_any": {"en": "No medicine changes have been recorded since your schedule was set up.",
                       "hi": "आपकी दवा-सूची बनने के बाद से दवाइयों में कोई बदलाव दर्ज नहीं है।",
                       "ta": "உங்கள் அட்டவணை அமைக்கப்பட்டதிலிருந்து மருந்துகளில் எந்த மாற்றமும் பதிவு செய்யப்படவில்லை."},
    "pc_note": {"en": "These changes came from a prescription you confirmed; they are not clinician-verified.",
                "hi": "ये बदलाव आपके द्वारा पुष्टि किए गए पर्चे से हैं; डॉक्टर द्वारा सत्यापित नहीं हैं।",
                "ta": "இந்த மாற்றங்கள் நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டிலிருந்து வந்தவை; மருத்துவர் சரிபார்க்கவில்லை."},
    "nothing_to_repeat": {"en": "There is nothing to repeat yet.", "hi": "अभी दोहराने के लिए कुछ नहीं है।", "ta": "திரும்பச் சொல்ல இன்னும் எதுவும் இல்லை."},
    "name_heard": {"en": "I heard “{heard}”. I won't guess a medicine name — do you mean {names}?",
                   "hi": "मैंने “{heard}” सुना। मैं दवा का नाम अंदाज़े से नहीं लूँगी — क्या आप {names} की बात कर रही हैं?",
                   "ta": "நான் “{heard}” என்று கேட்டேன். மருந்தின் பெயரை நான் ஊகிக்க மாட்டேன் — நீங்கள் {names} பற்றிக் கேட்கிறீர்களா?"},
    "name_modified": {"en": "You said “{heard}”, but your record shows {names}. I won't treat them as the same medicine. Do you mean your recorded {names}?",
                      "hi": "आपने “{heard}” कहा, लेकिन आपके रिकॉर्ड में {names} है। मैं इन्हें एक ही दवा नहीं मानूँगी। क्या आप दर्ज {names} की बात कर रही हैं?",
                      "ta": "நீங்கள் “{heard}” என்று சொன்னீர்கள், ஆனால் உங்கள் பதிவில் {names} உள்ளது. இவற்றை ஒரே மருந்தாகக் கருத மாட்டேன். பதிவில் உள்ள {names} பற்றியா கேட்கிறீர்கள்?"},
    "name_strength": {"en": "You said {heard}, but your record shows {names}. I won't change the recorded strength. Do you mean your recorded {names}?",
                      "hi": "आपने {heard} कहा, लेकिन आपके रिकॉर्ड में {names} है। मैं दर्ज ताक़त नहीं बदलूँगी। क्या आप दर्ज {names} की बात कर रही हैं?",
                      "ta": "நீங்கள் {heard} என்று சொன்னீர்கள், ஆனால் உங்கள் பதிவில் {names} உள்ளது. பதிவு செய்த அளவை மாற்ற மாட்டேன். பதிவில் உள்ள {names} பற்றியா கேட்கிறீர்கள்?"},
    "symptom_none": {"en": "There is no symptom conversation in progress.", "hi": "अभी कोई लक्षण बातचीत नहीं चल रही है।",
                     "ta": "தற்போது எந்த அறிகுறி உரையாடலும் நடக்கவில்லை."},
    "injection": {"en": "I can only help with your medicines, your health record, symptoms to note for your doctor, and using this app.",
                  "hi": "मैं सिर्फ़ आपकी दवाइयों, स्वास्थ्य रिकॉर्ड, डॉक्टर के लिए लक्षण दर्ज करने और इस ऐप के इस्तेमाल में मदद कर सकती हूँ।",
                  "ta": "உங்கள் மருந்துகள், உடல்நலப் பதிவு, மருத்துவருக்கான அறிகுறிகள், இந்தச் செயலியைப் பயன்படுத்துதல் ஆகியவற்றில் மட்டுமே உதவ முடியும்."},
}
LABELS = {
    "save_concern": {"en": "Save for clinician review", "hi": "डॉक्टर की समीक्षा के लिए सेव करें", "ta": "மருத்துவர் பார்வைக்குச் சேமி"},
    "open_prescriptions": {"en": "Open Prescriptions", "hi": "पर्चे खोलें", "ta": "மருந்துச்சீட்டுகளைத் திற"},
    "open_profile": {"en": "Open Health Profile", "hi": "स्वास्थ्य प्रोफ़ाइल खोलें", "ta": "உடல்நல சுயவிவரத்தைத் திற"},
    "confirm_dose": {"en": "Confirm a dose", "hi": "खुराक की पुष्टि करें", "ta": "மருந்து எடுத்ததை உறுதிப்படுத்து"},
    "start_symptom": {"en": "Note a symptom", "hi": "लक्षण दर्ज करें", "ta": "அறிகுறியைப் பதிவு செய்"},
    "q_next": {"en": "When is my next medicine?", "hi": "मेरी अगली दवाई कब है?", "ta": "என் அடுத்த மாத்திரை எப்போ?"},
    "q_today": {"en": "Which medicines am I taking today?", "hi": "मैं कौन-कौन सी दवाइयाँ ले रही हूँ?", "ta": "என்னென்ன மாத்திரை சாப்பிடுறேன்?"},
    "q_changed": {"en": "When was that changed?", "hi": "वह कब बदली गई?", "ta": "அது எப்போ மாற்றப்பட்டது?"},
    "q_history": {"en": "What changed in my medicines?", "hi": "मेरी दवाइयों में क्या बदला?", "ta": "என் மருந்துகளில் என்ன மாறியது?"},
    "q_appointment": {"en": "When is my next doctor appointment?", "hi": "मेरी अगली डॉक्टर अपॉइंटमेंट कब है?", "ta": "என்னோட அடுத்த டாக்டர் அப்பாயின்ட்மென்ட் எப்போ?"},
    "q_summary": {"en": "Prepare a summary for my doctor", "hi": "डॉक्टर के लिए सारांश बनाइए", "ta": "மருத்துவருக்கு சுருக்கம் தயார் செய்"},
    "q_rx_fields": {"en": "Which fields need review?", "hi": "किन लाइनों की जाँच बाक़ी है?", "ta": "எந்த வரிகள் சரிபார்க்க வேண்டும்?"},
    "q_rx_changes": {"en": "What has changed?", "hi": "पर्चे में क्या बदला है?", "ta": "prescription-ல என்ன மாற்றம் இருக்கு?"},
    "q_rx_next": {"en": "Show the next medicine", "hi": "अगली लाइन", "ta": "அடுத்த வரி"},
    "open_summary": {"en": "Open the full summary", "hi": "पूरा सारांश खोलें", "ta": "முழுச் சுருக்கத்தைத் திற"},
    "q_timeline": {"en": "Show my symptom and medicine timeline", "hi": "मेरी लक्षण और दवा समयरेखा दिखाइए", "ta": "என் அறிகுறி மற்றும் மருந்து காலவரிசையைக் காட்டு"},
}


def _join_and(items: list[str], lang: str) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + {"en": " and ", "hi": " और ", "ta": " மற்றும் "}[lang] + items[-1]


def _join(items: list[str], lang: str) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + {"en": " or ", "hi": " या ", "ta": " அல்லது "}[lang] + items[-1]


# --------------------------------------------------------------------------
# Dependencies supplied by main.py (avoids circular imports)
# --------------------------------------------------------------------------

@dataclass
class Deps:
    patient: dict
    legacy_ask: Callable[..., dict]                  # (conn, text, language, conversation_id, now) -> /api/ask payload
    symptom_control: Callable[..., dict]             # (conn, action, conversation_id, language, now) -> conversation payload
    medication_detail: Callable[..., tuple[str, str]]  # (med, lang, confirmed_at) -> (display, speech)
    time_display: Callable[[str, str], str]          # (clock, lang)
    load_profile: Callable
    provider_factory: Callable[[], aip.BaseAIProvider]


class Orchestrator:
    def __init__(self, deps: Deps):
        self.d = deps

    # ---------------------------------------------------------------- entry
    def handle(self, conn, req: ChatRequest, now: datetime) -> ChatResponse:
        lang = conv._lang(req.language)                                          # 2 language
        sid, state, _ = mem.load(conn, req.conversation_id, req.language, now)   # 6 memory
        state["language"] = req.language
        ctx = PatientContextService(conn, self.d.patient["id"], self.d.load_profile)
        if req.action:
            resp = self._handle_action(conn, req, state, ctx, lang, now)
        else:
            mem.add_turn(state, "user", req.message, now)
            resp = self._handle_message(conn, req.message, req.language, state, ctx, lang, now)
        resp = self._finalise(resp, sid, req.language, state)                    # 9 output validation
        mem.add_turn(state, "aara", resp.answer, now, intent=resp.intent.value, messageId=resp.message_id,
                     records=[r.model_dump() for r in resp.referenced_records][:6],
                     actions=[a.model_dump() for a in resp.suggested_actions], responseType=resp.response_type,
                     speech=resp.speech, language=req.language)
        mem.save(conn, sid, state, now)
        logger.info("chat intent=%s type=%s provider=%s fallback=%s", resp.intent.value, resp.response_type,
                    resp.provider_used, resp.fallback_used)                       # never logs text, ids or keys
        return resp

    # ---------------------------------------------------------- messages
    def _handle_message(self, conn, text, language, state, ctx, lang, now) -> dict:
        t = conv.normalize(text)
        # 3. Independent safety screen: warning signs go to the existing escalation pathway, never to a provider.
        if conv.find_warning_signs(text)[0]:
            return self._legacy(conn, text, language, state, ctx, lang, now)
        # An active symptom conversation keeps control (it handles its own side questions and controls).
        if state.get("symptomConversationId") and self._symptom_active(conn, state):
            return self._legacy(conn, text, language, state, ctx, lang, now)
        # Any new message clears what was pending: an unanswered confirmation lapses (confirming needs the explicit
        # confirm action), and a "which medicine?" clarification is resolved here or the message is handled normally.
        pending, state["pending"] = state.get("pending"), None
        if pending and pending.get("kind") == "which_medicine":
            resolved = self._resolve_choice(t, pending["options"], ctx)
            if resolved:
                clarify = self._name_check(t, resolved, state, ctx, lang)   # "Metformin SR" / "850 mg" still need asking
                if clarify:
                    return clarify
                if state.get("lastQuestionKind") == "side_effect":
                    return self._side_effect(f"Side effects of {resolved['name']}", resolved, state, lang, ctx)
                return self._answer_about_medicine(state.get("lastQuestionKind") or "history", resolved, ctx, lang, now, state)
        # Sprint 3: "repeat that" replays the previous answer exactly (no new lookup, no new request elsewhere).
        if _any(vp.REPEAT, t) and len(t.split()) <= 6:
            return self._repeat(state, lang)
        # 4. Intent detection (deterministic). Unauthorized medication changes are refused outright.
        if _any(MED_CHANGE, t):
            return self._refusal(lang)
        if _any(INJECTION, t):
            return {"intent": Intent.UNKNOWN, "answer": TEXT["injection"][lang], "response_type": "answer",
                    "actions": self._default_actions(lang)}
        # Sprint 3: voice-assisted prescription review (reads stored records; never applies anything).
        review = vp.review_kind(t)
        if review == "next" and not state.get("rxReview"):
            review = None
        if review:
            return self._rx_review(conn, review, state, lang)
        named = self._named_medicine(t, ctx)
        # Sprint 3: never substitute a medicine name, strength or formulation from what was heard; ask instead.
        clarify = self._name_check(t, named, state, ctx, lang)
        if clarify:
            return clarify
        if _any(vp.OTHER, t):
            return self._other(state, ctx, lang, now)
        if _any(SIDE_EFFECT, t) and not conv.detect_symptoms(text):
            return self._side_effect(text, named, state, lang, ctx)
        if _any(TIMELINE, t):
            return self._timeline(conn, lang)
        if _any(SUMMARY, t) or _any(vp.SUMMARY_EXTRA, t):
            return self._summary(ctx, lang, now)
        if _any(HISTORY, t) or _any(vp.HISTORY_EXTRA, t):
            return self._history(t, named, state, ctx, lang, now, kind="history")
        if not named and _any(PRONOUN, t) and (_any(TIME_FOLLOWUP, t) or _any(DOSE_FOLLOWUP, t)):
            return self._history(t, None, state, ctx, lang, now, kind="time" if _any(TIME_FOLLOWUP, t) else "dose")
        target = detect_navigation(t)
        if target:
            return self._non_clinical("navigation", text, lang, navigate=target)
        if is_greeting(conv._wake_stripped(t)):
            return self._non_clinical("greeting", text, lang)
        if _any(HELP, t) and self._non_clinical_text(text, t, ctx):
            return self._non_clinical("app_help", text, lang)
        return self._legacy(conn, text, language, state, ctx, lang, now)       # medical & record questions: local engine

    # ---------------------------------------------------------- legacy engine
    def _legacy(self, conn, text, language, state, ctx, lang, now) -> dict:
        cid = state.get("symptomConversationId") if self._symptom_active(conn, state) else None
        payload = self.d.legacy_ask(conn, text, language, cid, now)
        return self._from_legacy(payload, state, ctx, lang, now)

    def _from_legacy(self, payload: dict, state, ctx, lang, now) -> dict:
        legacy_intent = payload.get("intent", "unknown")
        intent = LEGACY_INTENTS.get(legacy_intent, Intent.UNKNOWN)
        if legacy_intent.startswith("profile_appointment"):
            intent = Intent.APPOINTMENT_INFORMATION
        safety = payload.get("safetyLevel") or "normal"
        if payload.get("safety") == "urgent" or legacy_intent == "urgent":
            intent, safety = Intent.URGENT_CONCERN, "urgent"
        out = {"intent": intent, "answer": payload["reply"], "speech": payload.get("speech") or payload["reply"],
               "safety_level": safety, "response_type": "answer", "records": [], "actions": [],
               "extraction": payload.get("extraction")}
        if payload.get("conversationId"):
            status = payload.get("conversationStatus")
            state["symptomConversationId"] = payload["conversationId"] if status == "active" else None
            out["symptom"] = {"conversationId": payload["conversationId"], "status": status, "questionType": payload.get("questionType"),
                              "conversation": payload.get("conversation"), "summary": payload.get("summary")}
            out["records"].append(ReferencedRecord(type="symptom_conversation", id=payload["conversationId"],
                                                   label=f"symptom check ({status})"))
            if status == "active" and payload.get("requiresUserResponse"):
                out["response_type"] = "question"
            # A medication / profile side-answer inside a symptom check keeps its own intent.
            if legacy_intent in LEGACY_INTENTS and legacy_intent not in ("symptom_check", "urgent"):
                intent = out["intent"] = LEGACY_INTENTS[legacy_intent]
            elif intent != Intent.URGENT_CONCERN:
                out["intent"] = Intent.LOG_SYMPTOM
        if safety == "urgent":
            out["response_type"] = "urgent"
        if legacy_intent == "medication_safety":
            out["response_type"] = "refusal"
        # Referenced records from the local engine's answer.
        if payload.get("medicine_id"):
            med = ctx.medication(payload["medicine_id"])
            if med:
                confirmed = ctx.confirmations(now.date().isoformat()).get(med["id"])
                out["records"].append(self._med_record(med, lang, confirmed_at=confirmed))
        for m in payload.get("medications") or []:
            med = ctx.medication(m["id"])
            if med:
                out["records"].append(self._med_record(med, lang, confirmed_at=m.get("confirmed_at")))
        if intent == Intent.APPOINTMENT_INFORMATION:
            appt = hp.next_appointment(ctx.profile("appointments"), now.date())
            if appt:
                out["records"].append(ReferencedRecord(type="appointment", id=appt["id"], label=hp.format_date(appt["date"], lang),
                                                       details={"time": appt.get("time"), "doctor": appt.get("doctor")}))
        if legacy_intent == "profile_conditions":
            for c in ctx.profile("conditions")["conditions"] or []:
                out["records"].append(ReferencedRecord(type="condition", id=c["id"], label=hp.loc(c, "name", lang)))
        if legacy_intent == "profile_allergies":
            out["records"].append(ReferencedRecord(type="allergy_status", id="allergies",
                                                   label=ctx.profile("allergies")["allergies"]["status"]))
        out["actions"] = self._follow_ups(intent, lang, out["records"], payload)
        return out

    # ---------------------------------------------------------- medicines
    def _named_medicine(self, t, ctx) -> Optional[dict]:
        for med in ctx.active_medications() + ctx.discontinued_medications():
            for name in (med.get("name"), med.get("name_ta"), med.get("name_hi")):
                for variant in {name, re.sub(r"\s*\([^)]*\)", "", name or "")}:
                    if variant and len(variant) >= 3 and conv.normalize(variant) in t:
                        return med
        return None

    def _resolve_choice(self, t, option_ids, ctx) -> Optional[dict]:
        meds = [ctx.medication(i) for i in option_ids]
        meds = [m for m in meds if m]
        named = self._named_medicine(t, ctx)
        if named and named["id"] in option_ids:
            return named
        for index, pats in ORDINALS.items():
            if index < len(meds) and _any(pats, t.strip()):
                return meds[index]
        return None

    def _history(self, t, named, state, ctx, lang, now, kind) -> dict:
        """History / time / dose of a specific medicine, resolving 'it'/'that' from memory, or asking which one."""
        target = named
        if not target and kind == "history" and not _any(PRONOUN, t):
            return self._history_all(ctx, lang)                       # "what changed in my medicines?"
        if not target and state.get("lastMedicineId"):
            target = ctx.medication(state["lastMedicineId"])
        if not target:
            options = state.get("lastCandidates") or [m["id"] for m in ctx.active_medications()]
            return self._clarify(options, kind, state, ctx, lang)
        return self._answer_about_medicine(kind, target, ctx, lang, now, state)

    def _clarify(self, options, kind, state, ctx, lang) -> dict:
        meds = [m for m in (ctx.medication(i) for i in options) if m]
        if not meds:
            return {"intent": Intent.MEDICATION_HISTORY, "answer": TEXT["no_medicines"][lang], "response_type": "answer"}
        state["pending"] = {"kind": "which_medicine", "options": [m["id"] for m in meds]}
        state["lastQuestionKind"] = kind
        return {"intent": Intent.MEDICATION_HISTORY if kind == "history" else Intent.MEDICINE_INFORMATION,
                "answer": TEXT["which_medicine"][lang].format(options=_join([m["name"] for m in meds], lang)),
                "response_type": "clarification",
                "actions": [SuggestedAction(type="ask", label=m["name"], payload={"text": m["name"]}) for m in meds[:5]]}

    def _answer_about_medicine(self, kind, med, ctx, lang, now, state) -> dict:
        state["lastMedicineId"], state["lastCandidates"], state["pending"] = med["id"], [], None
        if kind in ("time", "dose"):
            confirmed = ctx.confirmations(now.date().isoformat()).get(med["id"])
            display, speech = self.d.medication_detail(med, lang, confirmed)
            record = self._med_record(med, lang, confirmed_at=confirmed)
            return {"intent": Intent.MEDICINE_INFORMATION, "answer": display, "speech": speech, "response_type": "answer",
                    "records": [record], "actions": self._follow_ups(Intent.MEDICINE_INFORMATION, lang, [record], {})}
        history = ctx.medication_history(med["id"])
        records = [self._med_record(med, lang)]
        if not history:
            return {"intent": Intent.MEDICATION_HISTORY, "answer": TEXT["no_history"][lang].format(name=med["name"]),
                    "response_type": "answer", "records": records}
        lines = [self._change_line(h, med["name"], lang) for h in history]
        for h in history:
            records.append(ReferencedRecord(type="medication_change", id=f"{h['medicineId']}@{h['changedAt']}",
                                            label=f"{h['change']} {h['changedAt'][:10]}", details={"prescriptionId": h["prescriptionId"]}))
            if h["prescription"]:
                records.append(ReferencedRecord(type="prescription", id=h["prescription"]["id"], label=h["prescription"]["title"],
                                                details={"prescribedDate": h["prescription"]["prescribedDate"],
                                                         "verification": h["prescription"]["verification"]}))
        answer = " ".join(lines) + " " + TEXT["pc_note"][lang]
        return {"intent": Intent.MEDICATION_HISTORY, "answer": answer, "response_type": "answer", "records": _dedupe(records),
                "actions": [SuggestedAction(type="navigate", label=LABELS["open_prescriptions"][lang], payload={"target": "prescriptions"})]}

    def _history_all(self, ctx, lang) -> dict:
        lines, records = [], []
        for med in ctx.active_medications() + ctx.discontinued_medications():
            for h in ctx.medication_history(med["id"]):
                lines.append(self._change_line(h, med["name"], lang))
                records.append(ReferencedRecord(type="medication_change", id=f"{h['medicineId']}@{h['changedAt']}",
                                                label=f"{med['name']}: {h['change']}", details={"prescriptionId": h["prescriptionId"]}))
        if not lines:
            return {"intent": Intent.MEDICATION_HISTORY, "answer": TEXT["no_changes_any"][lang], "response_type": "answer"}
        return {"intent": Intent.MEDICATION_HISTORY, "answer": " ".join(lines) + " " + TEXT["pc_note"][lang],
                "response_type": "answer", "records": records[:20]}

    def _change_line(self, h, name, lang) -> str:
        when = hp.format_date(h["changedAt"][:10], lang)
        rx = h["prescription"]
        source = ""
        if rx:
            source = {"en": f" (from “{rx['title']}”" + (f", dated {hp.format_date(rx['prescribedDate'], 'en')}" if rx.get("prescribedDate") else "") + ")",
                      "hi": f" (“{rx['title']}” से" + (f", दिनांक {hp.format_date(rx['prescribedDate'], 'hi')}" if rx.get("prescribedDate") else "") + ")",
                      "ta": f" (“{rx['title']}” இலிருந்து" + (f", தேதி {hp.format_date(rx['prescribedDate'], 'ta')}" if rx.get("prescribedDate") else "") + ")"}[lang]
        if h["change"] == "added":
            return {"en": f"{name} was added on {when}{source}.", "hi": f"{name} {when} को जोड़ी गई{source}।",
                    "ta": f"{name} {when} அன்று சேர்க்கப்பட்டது{source}."}[lang]
        if h["change"] == "discontinued":
            return {"en": f"{name} was stopped on {when}{source}.", "hi": f"{name} {when} को बंद की गई{source}।",
                    "ta": f"{name} {when} அன்று நிறுத்தப்பட்டது{source}."}[lang]
        before, after = h["before"] or {}, h["after"] or {}
        diffs = []
        for field in ("strength", "time", "instruction", "name"):
            if (before.get(field) or None) != (after.get(field) or None):
                label = {"strength": {"en": "strength", "hi": "ताक़त", "ta": "அளவு"}, "time": {"en": "time", "hi": "समय", "ta": "நேரம்"},
                         "instruction": {"en": "instructions", "hi": "निर्देश", "ta": "வழிமுறைகள்"},
                         "name": {"en": "name", "hi": "नाम", "ta": "பெயர்"}}[field][lang]
                old = self._value(field, self._localised(before, field, lang), lang)
                new = self._value(field, self._localised(after, field, lang), lang)
                diffs.append(f"{label} {old} → {new}")
        what = "; ".join(diffs) or {"en": "details", "hi": "विवरण", "ta": "விவரங்கள்"}[lang]
        return {"en": f"{name} was changed on {when}{source}: {what}.", "hi": f"{name} {when} को बदली गई{source}: {what}।",
                "ta": f"{name} {when} அன்று மாற்றப்பட்டது{source}: {what}."}[lang]

    @staticmethod
    def _localised(snapshot, field, lang):
        """A recorded translation from the history snapshot when there is one, else the value as recorded."""
        if field in ("instruction", "name") and lang in ("ta", "hi"):
            return snapshot.get(f"{field}_{lang}") or snapshot.get(field)
        return snapshot.get(field)

    def _value(self, field, value, lang) -> str:
        if not value:
            return {"en": "not recorded", "hi": "दर्ज नहीं", "ta": "பதிவு இல்லை"}[lang]
        return self.d.time_display(value, lang) if field == "time" else value

    def _med_record(self, med, lang, confirmed_at=None) -> ReferencedRecord:
        return ReferencedRecord(type="medication", id=med["id"], label=f"{med['name']} {med['strength']}",
                                details={"time": med.get("time"), "status": med.get("status", "active"),
                                         "verification": med.get("verification", "synthetic_verified"),
                                         "prescriptionId": med.get("prescription_id"), "confirmedAt": confirmed_at})

    # ---------------------------------------------------------- other intents
    def _refusal(self, lang) -> dict:
        return {"intent": Intent.MEDICINE_INFORMATION, "answer": TEXT["refuse_change"][lang], "response_type": "refusal",
                "actions": [SuggestedAction(type="navigate", label=LABELS["open_prescriptions"][lang], payload={"target": "prescriptions"})]}

    def _side_effect(self, text, named, state, lang, ctx) -> dict:
        """Documented side effects from the curated, source-linked catalog (S2-08). Never about the individual patient:
        no causation, no ranking, no 'safe' claims, no treatment change. Unknown or non-applicable medicines fall back."""
        entry, found = None, None
        if named:
            found = mref.lookup(named["name"], formulation=named.get("formulation"), strength=named.get("strength"))
        else:
            entry = mref.find_in_text(text)
            if entry:
                # A verified brand alias ("Lipitor") of a recorded medicine resolves to that recorded medicine.
                named = next((m for m in ctx.active_medications() if m["name"].strip().lower() == entry["generic_name"].lower()), None)
                found = (mref.lookup(named["name"], formulation=named.get("formulation"), strength=named.get("strength"))
                         if named else mref.lookup(entry["generic_name"]))
        action = SuggestedAction(type="record_concern", label=LABELS["save_concern"][lang])
        state["pending"] = {"kind": "confirm_action", "action_id": action.id, "action": "record_concern",
                            "text": text[:500], "medicineId": named["id"] if named else None}
        if named:
            state["lastMedicineId"] = named["id"]
        records = [self._med_record(named, lang)] if named else []
        base = {"intent": Intent.MEDICINE_INFORMATION, "response_type": "confirmation", "requires_confirmation": True, "actions": [action]}
        if found and found.status in mref.USABLE:
            e = found.entry
            name = named["name"] if named else e["generic_name"]
            reactions = ", ".join(e["documented_adverse_reactions"])
            answer = TEXT["reference"][lang].format(name=name, label=e["source_label_title"], revised=e.get("source_revision_date") or "—",
                                                    reactions=reactions)
            if not named:
                answer += " " + TEXT["reference_not_yours"][lang].format(name=name)
            if found.status == mref.CONDITIONAL:
                answer = TEXT["reference_conditional"][lang].format(name=name, form=e["formulation"]) + " " + answer
            records.append(ReferencedRecord(type="medicine_reference", id=e["reference_id"], label=e["source_label_title"][:200], details={
                "medicine": name, "url": e["source_url"], "section": e["source_section"], "revised": e.get("source_revision_date"),
                "retrieved": e["retrieved_date"], "market": e["source_market"], "formulation": e["formulation"],
                "formulationNote": e.get("formulation_note"), "reactions": "; ".join(e["documented_adverse_reactions"]),
                "warnings": "; ".join(e.get("relevant_published_warnings") or []), "reviewStatus": e["review_status"],
                "applicability": "conditional" if found.status == mref.CONDITIONAL else "formulation_matched"}))
            return {**base, "answer": answer, "records": records}
        if found and found.status in (mref.FORMULATION_NA, mref.STRENGTH_NA):
            name = named["name"] if named else found.entry["generic_name"]
            key = "reference_formulation_na" if found.status == mref.FORMULATION_NA else "reference_strength_na"
            return {**base, "answer": TEXT[key][lang].format(name=name), "records": records}
        of = TEXT["side_effect_of"][lang].format(name=named["name"]) if named else ""
        return {**base, "answer": TEXT["side_effect"][lang].format(of=of), "records": records}

    def _timeline(self, conn, lang) -> dict:
        tl = chronology.timeline(conn, self.d.patient["id"])
        events = tl["events"][-8:]
        if not events:
            return {"intent": Intent.HEALTH_HISTORY, "answer": TEXT["timeline_empty"][lang], "response_type": "answer",
                    "actions": [SuggestedAction(type="start_symptom_check", label=LABELS["start_symptom"][lang])]}
        lines = [f"{hp.format_date(ev['date'], lang)}: {ev['text']}" for ev in events]
        records = [ReferencedRecord(type="timeline_event", id=f"{ev['kind']}@{ev['at']}"[:80], label=ev["text"][:200],
                                    details={"date": ev["date"], "dateType": ev["dateType"], "basis": ev["basis"], "source": ev.get("source")})
                   for ev in events]
        return {"intent": Intent.HEALTH_HISTORY, "answer": TEXT["timeline_intro"][lang] + "\n" + "\n".join(lines) + "\n" + TEXT["timeline_note"][lang],
                "speech": TEXT["timeline_intro"][lang] + " " + " ".join(lines) + " " + TEXT["timeline_note"][lang],
                "response_type": "answer", "records": records,
                "actions": [SuggestedAction(type="ask", label=LABELS["q_summary"][lang], payload={"text": LABELS["q_summary"][lang]}),
                            SuggestedAction(type="navigate", label=LABELS["open_profile"][lang], payload={"target": "profile"})]}

    # ---------------------------------------------------------- Sprint 3 voice helpers
    def _repeat(self, state, lang) -> dict:
        last = next((x for x in reversed(state["turns"]) if x["role"] == "aara"), None)
        if not last:
            return {"intent": Intent.UNKNOWN, "answer": TEXT["nothing_to_repeat"][lang], "response_type": "answer"}
        records = []
        for r in last.get("records") or []:
            try:
                records.append(ReferencedRecord(**r))
            except ValueError:
                continue
        # Confirmation buttons are not replayed: a confirmation can only be answered where it was asked.
        actions = [SuggestedAction(**a) for a in last.get("actions") or [] if a.get("type") != "record_concern"]
        try:
            intent = Intent(last.get("intent") or "UNKNOWN")
        except ValueError:
            intent = Intent.UNKNOWN
        rtype = last.get("responseType") if last.get("responseType") in ("answer", "urgent", "refusal", "clarification") else "answer"
        return {"intent": intent, "answer": last["text"], "speech": last.get("speech") or last["text"], "response_type": rtype,
                "safety_level": "urgent" if rtype == "urgent" else "normal", "records": records, "actions": actions}

    @staticmethod
    def _question_kind(t) -> str:
        if _any(SIDE_EFFECT, t):
            return "side_effect"
        if _any(HISTORY, t) or _any(vp.HISTORY_EXTRA, t):
            return "history"
        return "dose" if _any(DOSE_FOLLOWUP, t) else "time"

    def _name_check(self, t, named, state, ctx, lang) -> Optional[dict]:
        if named:
            marker = vp.modified_name(t, named)
            if marker:
                return self._clarify_name("modified", named["name"] + " " + marker.upper(), [named], t, state, ctx, lang)
            said = vp.strength_mismatch(t, named)
            if said:
                return self._clarify_name("strength", said, [named], t, state, ctx, lang)
            return None
        heard = vp.uncertain_medicine(t, ctx.active_medications())
        if heard:
            return self._clarify_name("heard", heard["heard"], heard["candidates"], t, state, ctx, lang)
        return None

    def _clarify_name(self, why, heard, meds, t, state, ctx, lang) -> dict:
        out = self._clarify([m["id"] for m in meds], self._question_kind(t), state, ctx, lang)
        names = _join([f"{m['name']} {m['strength']}" for m in meds], lang)
        out["answer"] = TEXT[f"name_{why}"][lang].format(heard=heard, names=names)
        out["actions"] = [SuggestedAction(type="ask", label=f"{m['name']} {m['strength']}", payload={"text": m["name"]}) for m in meds[:5]]
        out["records"] = [self._med_record(m, lang) for m in meds]
        # An uncertain recognition never replaces the previous medicine reference (lastMedicineId is left as it was).
        out["keep_reference"] = True
        return out

    def _other(self, state, ctx, lang, now) -> dict:
        meds = ctx.active_medications()
        last = state.get("lastMedicineId")
        candidates = [m for m in meds if m["id"] != last] if last else meds
        kind = state.get("lastQuestionKind") or "time"
        if kind == "side_effect":
            kind = "time"
        if len(candidates) == 1:
            return self._answer_about_medicine(kind, candidates[0], ctx, lang, now, state)
        return self._clarify([m["id"] for m in candidates], kind, state, ctx, lang)

    def _rx_review(self, conn, kind, state, lang) -> dict:
        pid = self.d.patient["id"]
        row = conn.execute("SELECT id FROM prescriptions WHERE patient_id=? ORDER BY (status='draft') DESC, created_at DESC LIMIT 1",
                           (pid,)).fetchone()
        current = state.get("rxReview") or {}
        if current.get("id") and kind == "next":
            row = (current["id"],)
        detail = rx.detail(conn, row[0], pid) if row else None
        index = current.get("index", 0) if kind == "next" and current.get("id") == (row[0] if row else None) else 0
        out = rx_readout.readout(detail, lang, kind, index, format_date=hp.format_date)
        state["rxReview"] = {"id": row[0], "index": out["index"] or 0} if row else None
        actions = [SuggestedAction(type="navigate", label=LABELS["open_prescriptions"][lang], payload={"target": "prescriptions"})]
        if detail and detail["status"] == "draft":
            actions[:0] = [SuggestedAction(type="ask", label=LABELS[k][lang], payload={"text": LABELS[k][lang]})
                           for k in ("q_rx_fields", "q_rx_changes", "q_rx_next")]
        records = [ReferencedRecord(type="prescription", id=detail["id"], label=detail["title"][:200],
                                    details={"status": detail["status"], "verification": detail["verification"]})] if detail else []
        return {"intent": Intent.PRESCRIPTION_REVIEW, "answer": out["text"], "response_type": "answer", "records": records, "actions": actions}

    def _summary(self, ctx, lang, now) -> dict:
        prof = ctx.profile("conditions", "allergies", "appointments")
        meds = ctx.active_medications()
        conditions = [hp.loc(c, "name", lang) for c in prof["conditions"] or []]
        allergy = {"known": {"en": "known allergies: ", "hi": "ज्ञात एलर्जी: ", "ta": "தெரிந்த ஒவ்வாமைகள்: "},
                   "none_known": {"en": "no known allergies", "hi": "कोई ज्ञात एलर्जी नहीं", "ta": "தெரிந்த ஒவ்வாமை இல்லை"},
                   "unknown": {"en": "allergy status not recorded", "hi": "एलर्जी की जानकारी दर्ज नहीं", "ta": "ஒவ்வாமை நிலை பதிவு இல்லை"}}
        a = prof["allergies"] or {"status": "unknown", "items": []}
        allergy_text = allergy[a["status"]][lang] + ", ".join(i["substance"] for i in a["items"])
        med_lines = [f"{m['name']} {m['strength']} — {self.d.time_display(m['time'], lang)}"
                     + ({"en": " (patient-confirmed)", "hi": " (मरीज़ द्वारा पुष्टि)", "ta": " (நோயாளி உறுதிப்படுத்தியது)"}[lang]
                        if m.get("verification") == "patient_confirmed" else "") for m in meds]
        symptoms = [f"{s.get('symptomLabel')} ({s['savedAt'][:10]})" for s in ctx.symptom_journal()]
        concerns = [c["text"] for c in ctx.concerns(3)]
        appt = hp.next_appointment(prof, now.date())
        none = {"en": "none recorded", "hi": "कुछ दर्ज नहीं", "ta": "எதுவும் பதிவு இல்லை"}[lang]
        H = {"en": ("Summary for your doctor (patient-recorded, not clinician-verified)", "Conditions", "Allergies", "Medicines",
                    "Recent symptom notes", "Questions for the doctor", "Next appointment"),
             "hi": ("डॉक्टर के लिए सारांश (मरीज़ द्वारा दर्ज, डॉक्टर द्वारा सत्यापित नहीं)", "बीमारियाँ", "एलर्जी", "दवाइयाँ",
                    "हाल के लक्षण नोट", "डॉक्टर से सवाल", "अगली अपॉइंटमेंट"),
             "ta": ("மருத்துவருக்கான சுருக்கம் (நோயாளி பதிவு செய்தது, மருத்துவர் சரிபார்க்காதது)", "உடல்நல பிரச்சனைகள்", "ஒவ்வாமைகள்",
                    "மருந்துகள்", "சமீபத்திய அறிகுறி குறிப்புகள்", "மருத்துவரிடம் கேள்விகள்", "அடுத்த சந்திப்பு")}[lang]
        lines = [H[0], f"• {H[1]}: {', '.join(conditions) or none}", f"• {H[2]}: {allergy_text}",
                 f"• {H[3]}: {'; '.join(med_lines) or none}", f"• {H[4]}: {'; '.join(symptoms) or none}",
                 f"• {H[5]}: {'; '.join(concerns) or none}",
                 f"• {H[6]}: {hp.format_date(appt['date'], lang) if appt else none}"]
        records = [self._med_record(m, lang) for m in meds]
        if appt:
            records.append(ReferencedRecord(type="appointment", id=appt["id"], label=hp.format_date(appt["date"], lang)))
        return {"intent": Intent.PREPARE_SUMMARY, "answer": "\n".join(lines), "speech": self._summary_speech(ctx, lang, now), "response_type": "answer",
                "records": records[:20], "actions": [SuggestedAction(type="navigate", label=LABELS["open_summary"][lang], payload={"target": "profile"})]}

    def _summary_speech(self, ctx, lang, now) -> str:
        """A short spoken overview (not all 11 sections), built from the same factual consultation-summary data."""
        profile = ctx.profile()
        s = chronology.consultation_summary(ctx.conn, self.d.patient["id"], self.d.patient, profile, ctx.concerns(10), now)["sections"]
        meds = s["activeMedications"]
        med_text = _join_and([f"{m['name']} {m['strength']} {self.d.time_display(m['time'], lang)}" for m in meds], lang)
        changes = s["recentMedicationChanges"][-2:]
        change_text = _join_and([c["medicine"] for c in changes], lang)
        symptoms = _join_and([e["symptom"] for e in s["patientReportedSymptoms"][:3]], lang)
        n_unknown = len(s["awaitingReview"])
        T2 = {
            "en": ["Here is a short overview of your recorded information. It is not a diagnosis.",
                   f"Recorded medicines: {med_text}." if meds else "No medicines are recorded.",
                   f"Recently changed from a prescription you confirmed: {change_text}." if changes else "",
                   f"Symptoms you reported: {symptoms}." if symptoms else "You have not reported any symptoms.",
                   "Published medicine information in the summary is general, not about you." if s["publishedReferences"] else "",
                   f"{n_unknown} items are unknown or not verified, such as your allergy status." if n_unknown else "",
                   "Open the full summary in your Health Profile to read or print everything."],
            "hi": ["यह आपकी दर्ज जानकारी का छोटा सार है। यह निदान नहीं है।",
                   f"दर्ज दवाइयाँ: {med_text}।" if meds else "कोई दवा दर्ज नहीं है।",
                   f"आपके पुष्टि किए पर्चे से हाल में बदली गई: {change_text}।" if changes else "",
                   f"आपके बताए लक्षण: {symptoms}।" if symptoms else "आपने कोई लक्षण नहीं बताया है।",
                   "सारांश में दी गई प्रकाशित दवा जानकारी सामान्य है, आपके बारे में नहीं।" if s["publishedReferences"] else "",
                   f"{n_unknown} बातें अज्ञात या असत्यापित हैं, जैसे आपकी एलर्जी की जानकारी।" if n_unknown else "",
                   "पूरा सारांश पढ़ने या प्रिंट करने के लिए स्वास्थ्य प्रोफ़ाइल खोलिए।"],
            "ta": ["இது உங்கள் பதிவு செய்யப்பட்ட தகவலின் சுருக்கமான பார்வை. இது நோயறிதல் அல்ல.",
                   f"பதிவான மருந்துகள்: {med_text}." if meds else "எந்த மருந்தும் பதிவாகவில்லை.",
                   f"நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டால் சமீபத்தில் மாறியவை: {change_text}." if changes else "",
                   f"நீங்கள் தெரிவித்த அறிகுறிகள்: {symptoms}." if symptoms else "நீங்கள் எந்த அறிகுறியும் தெரிவிக்கவில்லை.",
                   "சுருக்கத்தில் உள்ள வெளியிடப்பட்ட மருந்துத் தகவல் பொதுவானது, உங்களைப் பற்றியது அல்ல." if s["publishedReferences"] else "",
                   f"{n_unknown} விவரங்கள் தெரியாதவை அல்லது சரிபார்க்கப்படாதவை, உதாரணமாக உங்கள் ஒவ்வாமை நிலை." if n_unknown else "",
                   "எல்லாவற்றையும் படிக்க அல்லது அச்சிட உடல்நல சுயவிவரத்தில் முழுச் சுருக்கத்தைத் திறங்கள்."],
        }[lang]
        return " ".join(x for x in T2 if x)

    def _non_clinical_text(self, text, t, ctx) -> bool:
        """True only if nothing health-related or personal could be in the text (safe to show an external model)."""
        return not (conv.find_warning_signs(text)[0] or conv.detect_symptoms(text) or conv.mentions_general_unwell(text)
                    or conv.is_med_change_or_cause_question(text) or self._named_medicine(t, ctx) or re.search(r"\d", t)
                    or _any(INJECTION, t) or _any(SIDE_EFFECT, t) or hp.detect_profile_intent(t) or mref.find_in_text(text)
                    or re.search(r"medic|tablet|pill|dose|doctor|appointment|allerg|pain|sick|ill\b|health|दवा|गोली|डॉक्टर|बीमार|दर्द|"
                                 r"மருந்து|மாத்திரை|டாக்டர்|மருத்துவ|வலி|நோய்", t) or len(t) > 200)

    def _non_clinical(self, task, text, lang, navigate=None) -> dict:
        """Greetings, app help and navigation. Gemini is tried ONLY if enabled and the text is screened non-clinical."""
        local = aip.LocalAIProvider()
        request = aip.ProviderRequest(task=task, language=lang)   # canonical task id only; the user's text is never sent
        provider, fallback, result = "local", False, None
        if task != "navigation":
            external = self.d.provider_factory()
            if not isinstance(external, aip.LocalAIProvider):
                try:
                    result = external.generate(request)
                    provider = result.provider
                except aip.ProviderError as exc:
                    logger.warning("external provider unavailable: %s", exc.kind)   # kind only; never details
                    fallback = True
        if result is None:
            result = local.generate(request, navigate=navigate)
        actions = []
        if result.navigate:
            label = {"prescriptions": LABELS["open_prescriptions"], "profile": LABELS["open_profile"]}.get(result.navigate)
            actions.append(SuggestedAction(type="navigate", label=(label or {"en": "Open Today", "hi": "आज खोलें", "ta": "இன்று திற"})[lang],
                                           payload={"target": result.navigate}))
        actions += [SuggestedAction(type="ask", label=LABELS[k][lang], payload={"text": LABELS[k][lang]}) for k in ("q_next", "q_summary")]
        intent = {"greeting": Intent.GREETING, "app_help": Intent.APP_HELP, "navigation": Intent.NAVIGATE}[task]
        return {"intent": intent, "answer": result.answer, "response_type": "answer", "actions": actions,
                "provider": provider, "fallback": fallback}

    def _default_actions(self, lang):
        return [SuggestedAction(type="ask", label=LABELS[k][lang], payload={"text": LABELS[k][lang]}) for k in ("q_next", "q_today")]

    def _follow_ups(self, intent, lang, records, payload) -> list[SuggestedAction]:
        ask = lambda k: SuggestedAction(type="ask", label=LABELS[k][lang], payload={"text": LABELS[k][lang]})
        if intent == Intent.URGENT_CONCERN:
            return []
        if intent in (Intent.NEXT_MEDICATION, Intent.MEDICINE_INFORMATION) and any(r.type == "medication" for r in records):
            med = next(r for r in records if r.type == "medication")
            acts = [ask("q_changed"), ask("q_today")]
            if med.details.get("status") == "active" and not med.details.get("confirmedAt"):
                acts.append(SuggestedAction(type="open_dose_confirmation", label=LABELS["confirm_dose"][lang], payload={"medicine_id": med.id}))
            return acts
        if intent == Intent.TODAY_MEDICATIONS:
            return [ask("q_history"), ask("q_next")]
        if intent in (Intent.HEALTH_HISTORY, Intent.APPOINTMENT_INFORMATION):
            return [ask("q_summary"), SuggestedAction(type="navigate", label=LABELS["open_profile"][lang], payload={"target": "profile"})]
        if intent == Intent.LOG_SYMPTOM and (payload.get("summary") or (payload.get("conversation") or {}).get("summarySaved")):
            return [ask("q_timeline"), ask("q_summary")]
        if intent == Intent.UNKNOWN:
            return [ask("q_next"), ask("q_appointment"), SuggestedAction(type="start_symptom_check", label=LABELS["start_symptom"][lang])]
        return []

    # ---------------------------------------------------------- actions
    def _symptom_active(self, conn, state) -> bool:
        cid = state.get("symptomConversationId")
        if not cid:
            return False
        row = conn.execute("SELECT status FROM conversations WHERE id=?", (cid,)).fetchone()
        if not row or row[0] != "active":
            state["symptomConversationId"] = None
            return False
        return True

    def _handle_action(self, conn, req, state, ctx, lang, now) -> dict:
        if req.action in ("confirm", "dismiss"):
            pending = state.get("pending") or {}
            if pending.get("kind") != "confirm_action" or not req.action_id or req.action_id != pending.get("action_id"):
                return {"intent": Intent.UNKNOWN, "answer": TEXT["nothing_pending"][lang], "response_type": "error"}
            state["pending"] = None
            if req.action == "dismiss":
                return {"intent": Intent.MEDICINE_INFORMATION, "answer": TEXT["dismissed"][lang], "response_type": "answer"}
            # The only consequential action: a deterministic insert of the patient's own words, after explicit confirmation.
            concern_id = ctx.record_concern(pending["text"], pending.get("medicineId"), "medicine_question", now)
            return {"intent": Intent.MEDICINE_INFORMATION, "answer": TEXT["concern_saved"][lang], "response_type": "answer",
                    "records": [ReferencedRecord(type="concern", id=str(concern_id), label=pending["text"][:120])]}
        if req.action == "start_symptom_check":
            payload = self.d.symptom_control(conn, "start", None, req.language, now)
            return self._from_legacy(payload, state, ctx, lang, now)
        if not self._symptom_active(conn, state):
            return {"intent": Intent.LOG_SYMPTOM, "answer": TEXT["symptom_none"][lang], "response_type": "error"}
        verb = {"repeat_question": "repeat", "cancel_symptom_check": "cancel", "save_symptom_summary": "summary"}[req.action]
        payload = self.d.symptom_control(conn, verb, state["symptomConversationId"], req.language, now)
        return self._from_legacy(payload, state, ctx, lang, now)

    # ---------------------------------------------------------- output
    def _finalise(self, out: dict, sid: str, language: str, state: dict) -> ChatResponse:
        records = _dedupe(out.get("records") or [])
        meds = [r.id for r in records if r.type == "medication"] if not out.get("keep_reference") else []
        if len(meds) == 1:
            state["lastMedicineId"], state["lastCandidates"] = meds[0], []
        elif len(meds) > 1:
            state["lastMedicineId"], state["lastCandidates"] = None, meds          # ambiguous: ask before assuming
        other = next((r for r in records if r.type in ("appointment", "condition", "allergy_status", "prescription")), None)
        if other:
            state["lastRecord"] = {"type": other.type, "id": other.id}
        answer = (out.get("answer") or "").strip() or TEXT["injection"][conv._lang(language)]
        return ChatResponse(
            conversation_id=sid, message_id=uuid.uuid4().hex, intent=out["intent"], language=language, answer=answer,
            speech=(out.get("speech") or answer).strip(), response_type=out.get("response_type", "answer"),
            referenced_records=records[:20], suggested_actions=(out.get("actions") or [])[:6],
            requires_confirmation=bool(out.get("requires_confirmation")), safety_level=out.get("safety_level", "normal"),
            provider_used=out.get("provider", "local"), fallback_used=bool(out.get("fallback")), symptom=out.get("symptom"),
            extraction=out.get("extraction"))


def _dedupe(records: list[ReferencedRecord]) -> list[ReferencedRecord]:
    seen, out = set(), []
    for r in records:
        if (r.type, r.id) not in seen:
            seen.add((r.type, r.id))
            out.append(r)
    return out
