"""Aara rule-based symptom conversation engine (synthetic demo).

Deterministic, predefined rules only. No LLM or external API is used for
emergency detection or for any step of the conversation.

LIMITATIONS (also surfaced in the API and summary):
- This is a prototype; it is NOT a clinically validated triage system.
- Keyword rules cover a small set of Tamil, Tanglish and English phrasings for
  dizziness and headache; other wording or symptoms may not be recognised.
- Rules are deliberately conservative: unclear answers are never treated as
  "no warning signs", and possible warning signs are escalated immediately.
- It never diagnoses a cause, never attributes symptoms to a medicine and never
  advises changing medication.
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

DISCLAIMER_EN = ("Patient-reported information collected by a rule-based prototype. "
                 "Not a diagnosis and not a clinically validated triage assessment.")
DISCLAIMER_HI = ("सिर्फ़ मरीज़ द्वारा बताई गई जानकारी; नियम-आधारित प्रोटोटाइप। "
                 "यह बीमारी का निदान नहीं है और चिकित्सकीय रूप से प्रमाणित आकलन भी नहीं है।")
DISCLAIMER_TA = ("நோயாளி சொன்ன தகவல் மட்டும்; விதிமுறை அடிப்படையிலான முன்மாதிரி. "
                 "இது நோய் கண்டறிதல் அல்ல; மருத்துவ ரீதியாக சரிபார்க்கப்பட்ட மதிப்பீடும் அல்ல.")
EMERGENCY_NUMBER = "108"

# --------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------

def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    text = text.replace("’", "'").replace("‌", "").replace("‍", "")
    # Devanagari: drop the nukta (ड़ -> ड, फ़ -> फ) and fold chandrabindu into anusvara (ँ -> ं) so typed and
    # voice-transcribed Hindi spellings match the same patterns. Patterns below are written in this folded form.
    text = text.replace("़", "").replace("ँ", "ं")
    return re.sub(r"\s+", " ", text).strip()


def _any(patterns, text) -> bool:
    return any(re.search(p, text) for p in patterns)


# Sentence/contrast boundaries. Commas are NOT clause boundaries, so a Tamil
# negation at the end of a list ("நெஞ்சுவலி, மூச்சுத் திணறல் எதுவும் இல்லை")
# applies to the whole list.
_CLAUSE_SPLIT = r"[.!?।\n]+|\s(?:ஆனா|ஆனால்|aana|aanaa|but|however|though)\s"
_SEGMENT_SPLIT = r"[,;]"

EN_NEG = r"\b(?:no|not|never|without|none|nothing|don'?t|do not|didn'?t|haven'?t|hasn'?t|isn'?t|neither|nor)\b"
TA_NEG = r"(?:இல்ல|கிடையாது|\billa|\billai|\bille|kidaiyadhu|kidayadhu|kidayathu)"
# Present-tense/affirmative markers: if one sits between a symptom and a later
# Tamil negation, the negation belongs to a different statement.
TA_AFFIRM_VERB = r"(?:இருக்கு|இருக்கிறது|ுது|ுறது|கிறது|ிச்சு|ுச்சு|ாச்சு|ஆமா|\byes\b|\baama|\birukku|\biruku|kudhu|kuthu)"

UNCERTAIN = [r"தெரிய(?:ல|லை|வில்ல|ாது)", r"சொல்ல\s*முடிய", r"சந்தேக", r"இருக்கலாம்", r"மாதிரி\s*இருக்கு", r"ஒரு\s*மாதிரி",
             r"\btheriyal", r"\btheriyadhu", r"\birukkalam", r"\bnot sure\b", r"\bunsure\b", r"\bdon'?t know\b", r"\bdo not know\b",
             r"\bmaybe\b", r"\bmay be\b", r"\bperhaps\b", r"\bi think\b", r"\bprobably\b", r"\bkind of\b", r"\bsort of\b", r"\bnot certain\b"]
AFFIRM = [r"^(?:ஆமா|ஆமாம்|ஆம்|ஆமாங்க|ஆமாம்மா)", r"இருக்கு", r"இருக்கிறது", r"இருக்குது", r"\byes\b", r"\byeah\b", r"\byep\b", r"\baama",
          r"\birukku", r"\biruku\b", r"\bhaan\b"]
GLOBAL_NEG = [r"எதுவும்", r"ஒண்ணும்", r"ஒன்றும்", r"ஏதும்", r"எதுவுமே", r"\bedhuvum", r"\bethuvum", r"\bonnum\b", r"\bnothing\b", r"\bnone\b",
              r"\bno,? (?:nothing|none)\b", r"\bnot any\b", r"\bnone of (?:these|them|those)\b", r"\bno,? (?:i|we) don'?t\b",
              r"\b(?:don'?t|do not) have (?:any|anything)\b", r"\bnot at all\b", r"அதெல்லாம்", r"ஒன்னும்", r"\badhellam", r"\bathellam"]
NEG_ONLY_TOKENS = r"(?:இல்லை|இல்ல|இல்லே|இல்லைங்க|இல்லங்க|இல்லம்மா|கிடையாது|no|nope|nah|illa|illai|ille|illanga|illainga|kidaiyadhu|kidayadhu)"
FILLER_TOKENS = r"(?:ஆரா|aara|அம்மா|amma|சார்|sir|எனக்கு|enakku|அப்படி|appadi|ஒண்ணும்|எதுவும்|எதுவுமே|onnum|edhuvum|ethuvum|nothing|sorry|ok|okay|சரி|please)"

# --------------------------------------------------------------------------
# Symptom recognition
# --------------------------------------------------------------------------

# "Feeling as if about to faint" is a dizziness description, not fainting.
PRESYNCOPE = [r"மயக்க(?:ம்|மா)?\s*(?:வர\S*|வந்த\S*|வரு\S*)(?:\s*(?:மாதிரி|போல)\S*)?",
              r"மயக்கமா\s*(?:இருக்கு\S*|இருக்கிறது|உணர\S*)",
              r"mayakk?am\s*(?:vara|varu|vandh)\S*(?:\s*(?:mathiri|madhiri|maadhiri|maathiri)\S*)?",
              r"mayakk?ama\s*(?:irukk?u|iruku)\S*",
              r"\b(?:feel|feeling|felt|feels)\s+(?:a\s+bit\s+|a\s+little\s+|slightly\s+|kind\s+of\s+)?faint\w*",
              r"\babout\s+to\s+faint\b", r"\blike\s+i\s+(?:might|could|will|would)\s+faint\b"]

SYMPTOM_PATTERNS = {
    "dizziness": [r"தல(?:ை|ைய|ையை|ையே)?\s*(?:சுத்|சுற்|கிறு)", r"கிறுகிறு", r"கிறு\s*கிறு",
                  r"thal(?:a|ai)\s*s(?:u|o)th", r"thal(?:a|ai)\s*sut", r"tala\s*suth", r"kiru\s*kiru",
                  r"\bdizz", r"\bgiddy", r"\bgiddiness", r"light\s*-?\s*headed", r"\bvertigo", r"head\s*(?:is\s*)?spinning",
                  r"room\s*(?:is\s*)?spinning", r"\bwoozy"] + PRESYNCOPE,
    "headache": [r"தல(?:ை|ைய|ையை|ையே|ைக்கு)?\s*வலி", r"thal(?:a|ai)\s*vali", r"tala\s*vali", r"\bhead\s*-?\s*ache", r"\bheadache",
                 r"\bhead\s*(?:pain|hurts|is\s*hurting|is\s*paining|paining)", r"\bmigraine"],
}
GENERAL_UNWELL = [r"உடம்பு\s*சரி\s*இல்ல", r"உடம்பு\s*சரியில்ல", r"udambu\s*sari\s*illa", r"\bsymptom", r"feeling\s*unwell",
                  r"not\s*feeling\s*well", r"\bfeel\s*(?:sick|unwell)", r"அறிகுறி"]

SYMPTOM_LABELS = {"dizziness": {"ta": "தலைசுற்றல்", "en": "dizziness"}, "headache": {"ta": "தலைவலி", "en": "headache"}}


def _symptom_denied(t: str, start: int, end: int) -> bool:
    """AARA-UAT-004: is this symptom mention explicitly denied? Deliberately narrow, so a real symptom is not dropped:
    English negation within the three words BEFORE it ("no dizziness", "I don't have a headache"), or Tamil/Hindi/
    transliterated negation within the three words AFTER it ("தலைவலி இல்லை", "चक्कर नहीं", "thala vali illa"), in the
    same clause and comma segment, with no affirmative verb in between. Uncertain mentions ("maybe a headache") are
    never treated as denied. Uses globals at call time, so the Hindi extensions below apply."""
    bounds = [0] + [x for m in re.finditer(_CLAUSE_SPLIT, t) for x in (m.start(), m.end())] + [len(t)]
    c0 = max(b for b in bounds[::2] if b <= start)
    c1 = min(b for b in bounds[1::2] if b >= end)
    before = re.split(_SEGMENT_SPLIT, t[c0:start])[-1]
    after = re.split(_SEGMENT_SPLIT, t[end:c1])[0]
    segment = before + t[start:end] + after
    if _any(UNCERTAIN, segment):
        return False
    tail = " ".join(after.split()[:3])
    # "not only/just a headache", "தலைவலி மட்டும் இல்ல", "सिर्फ सिरदर्द नहीं": the symptom is present, plus more.
    if re.search(ONLY_BEFORE, " ".join(before.split()[-4:])) or re.search(ONLY_AFTER, tail):
        return False
    if _double_negation(before, tail):
        return False
    # A denial carries across an "or" list: "I don't have a headache or dizziness".
    window = before.split()[-3:]
    if re.search(r"\b(?:or|nor)\s+(?:any\s+|a\s+|an\s+)?$", before):
        window = re.split(r"\s(?:and|aur|और)\s", f" {before} ")[-1].split()[-8:]
    if re.search(EN_NEG, " ".join(window)):
        return True
    neg = re.search(TA_NEG, tail)
    return bool(neg and not re.search(TA_AFFIRM_VERB, tail[:neg.start()]))


ONLY_BEFORE = r"\bnot\s+(?:only|just|merely)\b|(?:^|\s)(?:सिर्फ|केवल)(?=\s|$)|\bsirf\b|\bkeval\b"
ONLY_AFTER = r"மட்டும்|மட்டுமே|\bmattum|\bmatum"
_LIST_JOIN = r"\s(?:and|or|aur|ya|और|या|மற்றும்)\s"


def _double_negation(before: str, tail: str) -> bool:
    """AARA-UAT-004 follow-up: two separate negations around one mention ("It's not that I don't have a headache",
    "I never said I had no headache", "ऐसा नहीं है कि सिरदर्द नहीं है", "தலைவலி இல்லாம இல்லை") cancel out, so the
    mention must not be dropped. A repeated emphatic "no no" / "illa illa" counts once; "neither ... nor" is one
    negation; list joins ("no headache and no dizziness") separate the negations of different symptoms."""
    words = re.split(_LIST_JOIN, f" {before} ")[-1].split()
    flags = [w != "nor" and bool(re.search(EN_NEG, w) or re.search(TA_NEG, w)) for w in words]
    runs = sum(1 for i, f in enumerate(flags) if f and (i == 0 or not flags[i - 1]))
    if runs >= 2 or (runs and re.search(TA_NEG, tail)):
        return True
    return bool(re.search(r"(?:இல்லாம|illaam|illam)\S*\s+\S*" + TA_NEG, tail))


def detect_symptoms(text: str) -> list[str]:
    """Return recognised symptoms in order of first mention (dizziness and headache are distinct).
    Explicitly denied mentions are ignored (AARA-UAT-004): "No dizziness today" does not record dizziness."""
    t = normalize(text)
    found = []
    for name, patterns in SYMPTOM_PATTERNS.items():
        positions = [m.start() for p in patterns for m in re.finditer(p, t)
                     if m.group(0).strip() and not _symptom_denied(t, m.start(), m.end())]
        if positions:
            found.append((min(positions), name))
    return [name for _, name in sorted(found)]


def mentions_general_unwell(text: str) -> bool:
    return _any(GENERAL_UNWELL, normalize(text))


# --------------------------------------------------------------------------
# Emergency warning-sign detection (checked on EVERY turn)
# --------------------------------------------------------------------------

WARNING_PATTERNS = {
    "chest_pain": [r"நெஞ்சு\s*வலி", r"நெஞ்சு\s*அடைப்", r"நெஞ்சு\s*இறுக்", r"நெஞ்சு\s*படபட", r"மார்பு\s*வலி", r"மார்பு\s*இறுக்",
                   r"nenju\s*vali", r"nenju\s*adaip", r"\bchest\s*(?:pain|tight|pressure|discomfort|hurts|is\s*hurting)"],
    "breathing": [r"மூச்சு", r"மூச்சுத்", r"\bmoochu", r"\bmuchu", r"\bbreath", r"can'?t\s*breathe", r"cannot\s*breathe",
                  r"short\s*of\s*breath", r"\bsuffocat", r"\bwheez"],
    "fainting": [r"மயங்கி", r"மயக்க", r"\bmayang", r"\bmayakk", r"\bfaint", r"passed\s*out", r"black(?:ed)?\s*out",
                 r"\bunconscious", r"\bcollaps"],
    "speech": [r"பேச\s*முடிய", r"பேசுவதில்\s*சிரம", r"பேச்சு\s*(?:குழற|வரல|சிரம|தடுமா|மாறி)", r"வாய்\s*குழற", r"குழறு",
               r"\bpesa\s*mudiy", r"\bpechu\s*(?:kuzha|varala)", r"\bslurr", r"can'?t\s*(?:speak|talk)", r"cannot\s*(?:speak|talk)",
               r"(?:trouble|difficulty|problem|hard)\s*(?:in\s*)?(?:speaking|talking)", r"\bspeech\s*(?:problem|difficult|slur|trouble)"],
    "one_sided_weakness": [r"ஒரு\s*பக்க\S*\s*(?:\S+\s*){0,3}?(?:பலவீன|மரத்து|மரத்த|உணர்ச்சி|வரல|இழு|செயலிழ|தளர)",
                           r"(?:முகம்|வாய்)\s*(?:கோண|இழு|சாய|ஒரு\s*பக்கம்)", r"கை\s*கால்\s*(?:வரல|மரத்து|பலவீன|இழு|செயலிழ)",
                           r"பக்கவாத", r"\boru\s*pakk\S*\s*(?:\S+\s*){0,3}?(?:weak|balaveena|marathu)",
                           r"\bone\s*-?\s*side\S*\s*(?:\S+\s*){0,4}?(?:weak|numb|paraly)", r"\b(?:weak|numb)\S*\s*(?:\S+\s*){0,4}?one\s*side",
                           r"\b(?:face|mouth)\s*(?:is\s*)?(?:droop|crooked)", r"\b(?:arm|leg|hand)\s*(?:is\s*|feels\s*)?(?:weak|numb)",
                           r"\bstroke\b"],
}

# Broader terms used ONLY when the patient is answering the warning-sign
# question: any positive mention of a listed sign is treated as present.
RED_FLAG_EXTRA = {
    "dizziness": {
        "chest_pain": [r"நெஞ்சு", r"மார்பு", r"\bnenju", r"\bchest"],
        "speech": [r"பேச", r"\bpesa", r"\bpechu", r"\bspeech", r"\bspeak", r"\btalk"],
        "one_sided_weakness": [r"பலவீன", r"மரத்து", r"ஒரு\s*பக்க", r"\boru\s*pakk", r"\bone\s*-?\s*side", r"\bweak", r"\bnumb", r"\bbalaveena"],
    },
    "headache": {
        "chest_pain": [r"நெஞ்சு", r"மார்பு", r"\bnenju", r"\bchest"],
        "speech": [r"பேச", r"\bpesa", r"\bpechu", r"\bspeech", r"\bspeak", r"\btalk"],
        "one_sided_weakness": [r"பலவீன", r"மரத்து", r"ஒரு\s*பக்க", r"\boru\s*pakk", r"\bone\s*-?\s*side", r"\bweak", r"\bnumb"],
        "sudden_severe_headache": [r"திடீர்", r"கடுமையான", r"ரொம்ப\s*அதிக", r"தாங்க\s*முடிய", r"\bthideer", r"\bworst", r"\bsudden",
                                   r"\bsevere", r"\bthunderclap", r"\bunbearable"],
        "stiff_neck": [r"கழுத்து", r"\bkazhuthu", r"\bneck"],
        "fever": [r"காய்ச்சல்", r"ஜுரம்", r"\bkaa?ichal", r"\bjuram", r"\bfever"],
        "confusion": [r"குழப்ப", r"\bkuzhapp", r"\bconfus", r"\bdisorient"],
        "vision_change": [r"பார்வை", r"கண்\s*(?:மங்க|தெரியல|இருட்ட)", r"\bpaarvai", r"\bvision", r"\bblur", r"can'?t\s*see"],
    },
}

FLAG_LABELS = {
    "chest_pain": {"ta": "நெஞ்சுவலி", "en": "chest pain"},
    "breathing": {"ta": "மூச்சுத் திணறல்", "en": "breathing difficulty"},
    "fainting": {"ta": "மயக்கம்", "en": "fainting"},
    "speech": {"ta": "பேசுவதில் சிரமம்", "en": "speech difficulty"},
    "one_sided_weakness": {"ta": "உடலின் ஒரு பக்க பலவீனம்", "en": "one-sided weakness"},
    "sudden_severe_headache": {"ta": "திடீர் கடுமையான தலைவலி", "en": "sudden severe headache"},
    "stiff_neck": {"ta": "கழுத்து விறைப்பு", "en": "stiff neck"},
    "fever": {"ta": "காய்ச்சல்", "en": "fever"},
    "confusion": {"ta": "குழப்பம்", "en": "confusion"},
    "vision_change": {"ta": "பார்வை மாற்றம்", "en": "vision change"},
    "unspecified_warning_sign": {"ta": "அவசர அறிகுறி", "en": "a warning sign"},
}


def _strip_presyncope(text: str) -> str:
    for p in PRESYNCOPE:
        text = re.sub(p, " <presyncope> ", text)
    return text


EN_AFFIRM = r"\b(?:i|i'm|i am|i've|i have|there is|there's|now)\s+(?:have|having|has|feel|feeling|got|get|getting|am|is|also|really)?\b"


def _is_negated(clause: str, segment_start: int, segment: str, start: int, end: int) -> bool:
    # English negation precedes the symptom within the same comma segment ("no chest pain"). AARA-UAT-005: its scope
    # ends at a list join ("No fever and I cannot breathe") and at a later affirmative ("I don't feel well, I have...")
    # so a negation of something else never suppresses an urgent warning sign.
    prefix = re.split(r"\s(?:and|plus|also)\s", f" {segment[: start - segment_start]}")[-1]
    neg = list(re.finditer(EN_NEG, prefix))
    if neg and not re.search(EN_AFFIRM, prefix[neg[-1].end():]):
        return True
    # Tamil/Tanglish negation follows the symptom ("நெஞ்சுவலி இல்லை"), possibly after a list,
    # unless an affirmative verb intervenes ("மூச்சு வாங்குது, நெஞ்சுவலி இல்லை").
    neg = re.search(TA_NEG, clause[end:])
    if neg and not re.search(TA_AFFIRM_VERB, clause[end:end + neg.start()]):
        return True
    return False


def find_warning_signs(text: str, *, extra: Optional[dict] = None, strip_presyncope: bool = True) -> tuple[list[str], list[str]]:
    """Return (present_flags, negated_flags).

    A sign mentioned with uncertainty ("maybe chest pain") counts as PRESENT.
    """
    t = normalize(text)
    if strip_presyncope:
        t = _strip_presyncope(t)
    patterns = {k: list(v) for k, v in WARNING_PATTERNS.items()}
    for k, v in (extra or {}).items():
        patterns.setdefault(k, []).extend(v)
    present, negated = [], []
    for clause in re.split(_CLAUSE_SPLIT, t):
        if not clause.strip():
            continue
        # Map character offsets to comma segments.
        segments, pos = [], 0
        for seg in re.split(f"({_SEGMENT_SPLIT})", clause):
            segments.append((pos, seg))
            pos += len(seg)
        for flag, pats in patterns.items():
            for p in pats:
                for m in re.finditer(p, clause):
                    seg_start, seg = next((s, g) for s, g in reversed(segments) if s <= m.start())
                    if _any(UNCERTAIN, seg):
                        status = "present"
                    else:
                        status = "negated" if _is_negated(clause, seg_start, seg, m.start(), m.end()) else "present"
                    (present if status == "present" else negated).append(flag)
    present = list(dict.fromkeys(present))
    negated = [f for f in dict.fromkeys(negated) if f not in present]
    return present, negated


def _is_bare_negative(t: str) -> bool:
    tokens = [tok for tok in re.split(r"[\s,.!?।]+", t) if tok]
    tokens = [tok for tok in tokens if not re.fullmatch(FILLER_TOKENS, tok)]
    return bool(tokens) and all(re.fullmatch(NEG_ONLY_TOKENS, tok) for tok in tokens)


def classify_red_flag_answer(text: str, symptom: str) -> tuple[str, list[str]]:
    """Classify the answer to the warning-sign question.

    Returns ("urgent", flags) | ("none", []) | ("partial", negated_flags) | ("ambiguous", []).
    Never returns "none" unless the patient clearly denied all warning signs.
    """
    present, negated = find_warning_signs(text, extra=RED_FLAG_EXTRA.get(symptom), strip_presyncope=False)
    if present:
        return "urgent", present
    t = normalize(text)
    if _any(UNCERTAIN, t):
        return "ambiguous", []
    has_neg = bool(re.search(EN_NEG, t) or re.search(TA_NEG, t))
    has_affirm = _any(AFFIRM, t)
    if has_affirm and not has_neg:
        return "urgent", ["unspecified_warning_sign"]
    if has_neg and not has_affirm:
        if _is_bare_negative(t) or _any(GLOBAL_NEG, t):
            return "none", []
        if negated:
            return "partial", negated
    return "ambiguous", []


# --------------------------------------------------------------------------
# Other classifiers
# --------------------------------------------------------------------------

ONSET_PATTERNS = [r"\d", r"அரை", r"மணி", r"நிமிஷ", r"நிமிட", r"நாள", r"நாளா", r"வார", r"மாச", r"காலை", r"மதிய", r"சாயங்கால", r"மாலை",
                  r"இரவு", r"ராத்திரி", r"நேத்து", r"நேற்று", r"இன்னைக்கு", r"இன்று", r"இப்போ\s*தான்", r"இப்ப\s*தான்", r"கொஞ்ச\s*நேர",
                  r"ரொம்ப\s*நேர", r"இருந்து", r"லேருந்து", r"லிருந்து", r"முன்னாடி", r"முன்பு", r"ஆரம்பி", r"நேரமா",
                  r"\barai\b", r"\bmani\b", r"\bneram", r"\bnimisham", r"\bnaal", r"\bnethu", r"\bkaalai", r"\bippo\s*(?:dhan|than|thaan)",
                  r"\birundhu", r"\bmunnadi", r"\bminute", r"\bmins?\b", r"\bhours?\b", r"\bhrs?\b", r"\bdays?\b", r"\bweeks?\b",
                  r"\bmonths?\b", r"\bsince\b", r"\bmorning\b", r"\bafternoon\b", r"\bevening\b", r"\bnight\b", r"\byesterday\b",
                  r"\btoday\b", r"\bjust now\b", r"\bago\b", r"\bstarted\b", r"\bwhile\b", r"\brecently\b", r"\bhalf an hour\b"]
STILL_PRESENT = [r"இன்னும்", r"இப்போவும்", r"இப்பவும்", r"இப்போதும்", r"இப்பவும்", r"\binnum", r"\bippovum", r"\bippavum",
                 r"\bstill\b", r"^(?:ஆமா|ஆமாம்|ஆம்)", r"^(?:yes|yeah)\b", r"சுத்துது", r"சுற்றுது", r"வலிக்குது", r"\bsuthudhu", r"\bvalikkudhu"]
RESOLVED = [r"நின்னு", r"நின்றுவிட", r"நின்னுடுச்சு", r"குறைஞ்சிடுச்சு", r"போயிடுச்சு", r"சரியாயிடுச்சு", r"இப்போ\s*இல்ல", r"இப்ப\s*இல்ல",
            r"\bstopped\b", r"\bgone\b", r"\bwent away\b", r"\bnot now\b", r"\bbetter now\b", r"\bippo\s*illa", r"\bnikkudhu\b"]

MED_CHANGE_OR_CAUSE = [r"பக்க\s*விளைவு", r"\bside\s*-?\s*effect", r"\bbecause\b", r"\bcaus", r"\bdue to\b", r"காரண", r"ஏன்", r"\bwhy\b",
                       r"\b(?:stop|skip|reduce|change|increase|double|halve)\s+(?:taking\s+)?(?:my\s+|the\s+|this\s+)?(?:tablet|medicine|medication|dose|pill)",
                       r"\bshould i (?:stop|skip|take|change|reduce)", r"(?:மாத்திரை|மருந்து)\S*\s*(?:நிறுத்த|குறைக்க|மாத்த|மாற்ற|விட்டு|கூட்ட)",
                       r"(?:நிறுத்த|குறைக்க|மாத்த|மாற்ற|கூட்ட)\S*(?:லாமா|ட்டுமா|ணுமா)", r"(?:மாத்திரை|மருந்து)\S*(?:ஆல|னால|ால்|ாலா|ால)\b",
                       r"(?:மாத்திரை|மருந்து)(?:யால|யால்|யாலா|யினால்)", r"\bmathirai\S*\s*(?:niruth|kuraik|maath)", r"\b(?:niruth|kuraik)\S*lama"]

REPEAT_CMDS = [r"(?:please\s+)?(?:repeat|say (?:that|it) again|again|pardon|come again)(?:\s+(?:the\s+)?question)?(?:\s+please)?",
               r"(?:மறுபடி(?:யும்)?|மீண்டும்|திரும்ப(?:வும்)?)\s*(?:சொல்லு\S*|கேளு\S*|கேட்\S*)?", r"புரிய(?:ல|லை|வில்லை)",
               r"(?:marupadi|thirumba|meendum)\s*(?:sollu\S*|kelu\S*)?", r"puriyal\S*"]
CANCEL_CMDS = [r"(?:please\s+)?(?:cancel|stop|end|quit)(?:\s+(?:this|the))?(?:\s+(?:conversation|chat|check|symptom check))?(?:\s+please)?",
               r"ரத்து(?:\s*செய்\S*)?", r"நிறுத்து(?:ங்க|ங்கள்)?", r"(?:உரையாடலை|பேச்சை)\s*நிறுத்து\S*", r"போதும்",
               r"rathu(?:\s*sei\S*)?", r"ratthu(?:\s*sei\S*)?", r"niru?thu(?:nga)?", r"podhum"]
SAVE_YES = [r"^(?:ஆமா|ஆமாம்|ஆம்|ஆமாங்க)", r"சேமி", r"சேவ்", r"பண்ணு", r"செய்யுங்க", r"சரி", r"\byes\b", r"\byeah\b", r"\bsure\b",
            r"\bsave\b", r"\bplease do\b", r"\bok(?:ay)?\b", r"\baama", r"\bsari\b", r"\bpannu"]
SAVE_NO = [r"வேண்டாம்", r"வேணாம்", r"இல்ல", r"\bno\b", r"\bnope\b", r"\bdon'?t\b", r"\bvendam", r"\bvenam", r"\billa", r"\bnot now\b"]



# --------------------------------------------------------------------------
# Hindi / Hinglish rules (extend the lists above; Tamil and English rules are unchanged)
# Patterns are written in normalize()'s folded form: no nukta, anusvara instead of chandrabindu.
# --------------------------------------------------------------------------

TA_NEG = TA_NEG[:-1] + r"|नही|\bnahi|\bnahin|\bnai\b)"
TA_AFFIRM_VERB = TA_AFFIRM_VERB[:-1] + r"|(?:^|\s)(?:है|हैं|हूं|था|थी|थे)(?=$|[\s,.!?।])|\bhai\b|\bhain\b|\braha\b|\brahi\b)"
UNCERTAIN += [r"पता\s*नही", r"मालूम\s*नही", r"पक्का\s*नही", r"शायद", r"कह\s*नही\s*सक", r"लगता\s*है", r"\bpata\s*nahi",
              r"\bmaloom\s*nahi", r"\bpakka\s*nahi", r"\bshayad", r"\blagta\s*hai"]
AFFIRM += [r"^(?:हां|जी\s*हां|हां\s*जी)", r"थोडा", r"थोडी", r"\bhan\s*ji\b", r"\bji\s*haan\b", r"\bthoda", r"\bthodi"]
GLOBAL_NEG += [r"कुछ\s*(?:भी\s*)?नही", r"कोई\s*(?:भी\s*)?नही", r"इनमें\s*से\s*(?:कोई|कुछ)\s*(?:भी\s*)?नही", r"ऐसा\s*कुछ\s*नही",
               r"बिल्कुल\s*नही", r"\bkuch\s*(?:bhi\s*)?nahi", r"\bkoi\s*(?:bhi\s*)?nahi", r"\bbilkul\s*nahi"]
NEG_ONLY_TOKENS = NEG_ONLY_TOKENS[:-1] + r"|नहीं|नही|ना|nahi|nahin|nai)"
FILLER_TOKENS = FILLER_TOKENS[:-1] + r"|आरा|जी|ji|मुझे|mujhe|है|hai|ऐसा|aisa|कुछ|kuch|कोई|koi|भी|bhi|बिल्कुल|bilkul|तो|to)"

PRESYNCOPE_HI = [r"बेहोशी\s*(?:जैसा|जैसी|सी)", r"बेहोश\s*होने\s*(?:जैसा|जैसी|वाली|वाला)", r"आंखों\s*के\s*आगे\s*अंधेरा",
                 r"\bbehoshi\s*(?:jaisa|jaisi|si)", r"\bbehosh\s*hone\s*(?:jaisa|wali|wala)"]
PRESYNCOPE += PRESYNCOPE_HI
SYMPTOM_PATTERNS["dizziness"] += [r"चक्कर", r"सि?र\s*(?:घूम|घुम|चकरा)", r"\bchakk?ar", r"\bs(?:i|a)r\s*gh?u?oo?m", r"\bs(?:i|a)r\s*ghum"] + PRESYNCOPE_HI
SYMPTOM_PATTERNS["headache"] += [r"सि?र\s*(?:में\s*)?(?:बहुत\s*)?दर्द", r"सि?रदर्द", r"\bs(?:i|a)r\s*(?:mein|me|main)?\s*(?:bahut\s*)?dard",
                                 r"\bs(?:i|a)rdard"]
GENERAL_UNWELL += [r"तबी?यत\s*(?:ठीक\s*)?नही", r"तबी?यत\s*खराब", r"लक्षण", r"बीमार", r"\btabiy?at\s*(?:theek\s*)?nahi", r"\btabiy?at\s*kharab"]

WARNING_PATTERNS["chest_pain"] += [r"(?:सीने|सीना|छाती)\s*(?:में\s*)?(?:बहुत\s*)?(?:दर्द|जकड|भारीपन|दबाव)",
                                   r"\b(?:seene|sine|seena|chhati|chati)\s*(?:mein|me|main)?\s*(?:dard|jakad|bharipan)"]
WARNING_PATTERNS["breathing"] += [r"सांस", r"श्वास", r"दम\s*घुट", r"\bsaa?ns", r"\bsaa?s\s*(?:lene|nahi|phool|ful)", r"\bdam\s*ghut"]
WARNING_PATTERNS["fainting"] += [r"बेहोश", r"होश\s*खो", r"\bbehosh", r"\bhosh\s*kho"]
WARNING_PATTERNS["speech"] += [r"बोलने\s*में\s*(?:दिक्कत|परेशानी|तकलीफ|मुश्किल)", r"बोल\s*नही\s*पा", r"(?:जुबान|जबान|आवाज)\s*(?:लडखडा|अटक)",
                               r"लडखडा", r"\bbolne\s*(?:mein|me|main)\s*(?:dikkat|pareshani|taklif)", r"\bbol\s*nahi\s*pa"]
WARNING_PATTERNS["one_sided_weakness"] += [r"एक\s*(?:तरफ|ओर|साइड)\S*\s*(?:\S+\s*){0,3}?(?:कमजोर|सुन्न|लकवा)",
                                           r"(?:कमजोर|सुन्न)\S*\s*(?:\S+\s*){0,4}?एक\s*(?:तरफ|ओर|साइड)", r"(?:चेहरा|मुंह)\s*(?:टेढा|लटक)",
                                           r"लकवा", r"\bek\s*(?:taraf|side)\S*\s*(?:\S+\s*){0,3}?(?:kamzor|kamjor|sunn)", r"\blakwa"]
_HI_RED_FLAG_COMMON = {
    "chest_pain": [r"सीन", r"छाती", r"\bseene", r"\bchhati"],
    "speech": [r"बोलने", r"जुबान", r"आवाज", r"\bbolne"],
    "one_sided_weakness": [r"कमजोर", r"सुन्न", r"एक\s*तरफ", r"लकवा", r"\bkamzor", r"\bkamjor", r"\bek\s*taraf"],
}
for _symptom in ("dizziness", "headache"):
    for _flag, _pats in _HI_RED_FLAG_COMMON.items():
        RED_FLAG_EXTRA[_symptom][_flag] += _pats
RED_FLAG_EXTRA["headache"]["sudden_severe_headache"] += [r"अचानक", r"बहुत\s*तेज", r"असहनीय", r"सहन\s*नही", r"\bachanak", r"\bbahut\s*tez"]
RED_FLAG_EXTRA["headache"]["stiff_neck"] += [r"गर्दन", r"\bgardan"]
RED_FLAG_EXTRA["headache"]["fever"] += [r"बुखार", r"\bbukhar"]
RED_FLAG_EXTRA["headache"]["confusion"] += [r"उलझन", r"भ्रम", r"\bul(?:a)?jhan"]
RED_FLAG_EXTRA["headache"]["vision_change"] += [r"धुंधला", r"नजर", r"दिखाई\s*नही", r"\bdhundhla", r"\bna(?:z|j)ar"]

ONSET_PATTERNS += [r"आधा", r"आधे", r"घंट", r"मिनट", r"दिन", r"हफ्त", r"महीन", r"सुबह", r"दोपहर", r"शाम", r"रात", r"कल", r"आज", r"अभी",
                   r"देर", r"पहले", r"\bghant", r"\baadh", r"\bdin\b", r"\bsubah", r"\bkal\b", r"\babhi\b", r"\bder\b", r"\bpehle", r"\bsham\b", r"\braat\b"]
STILL_PRESENT += [r"अभी\s*भी", r"अब\s*भी", r"अभी\s*तक", r"^(?:हां|जी\s*हां)", r"आ\s*रहे\s*है", r"घूम\s*रहा", r"हो\s*रहा", r"\babhi\s*(?:bhi|tak)",
                  r"\bab\s*bhi", r"\baa\s*rahe"]
RESOLVED += [r"रुक\s*गय", r"बंद\s*हो\s*गय", r"ठीक\s*हो\s*गय", r"अब\s*नही", r"चला\s*गया", r"कम\s*हो\s*गय", r"\bruk\s*gay", r"\bab\s*nahi",
             r"\btheek\s*ho\s*gay"]
MED_CHANGE_OR_CAUSE += [r"साइड\s*इफेक्ट", r"दुष्प्रभाव", r"(?:की|के)\s*(?:वजह|कारण)", r"क्यों", r"(?:दवा|गोली)\S*\s*(?:की\s*)?(?:वजह|कारण|से)\b",
                        r"(?:दवा|गोली)\S*\s*(?:को\s*)?(?:बंद|छोड|कम|बदल)", r"(?:बंद|छोड|कम|बदल)\s*(?:कर\s*)?(?:दूं|दू|दें|सकती|सकता)",
                        r"\bkyu?o?n\b", r"\bwajah", r"\bdawai\S*\s*(?:band|chhod|kam)"]
REPEAT_CMDS += [r"(?:फिर\s*से|दोबारा|एक\s*बार\s*और)(?:\s*(?:बोलिए|बोलो|कहिए|कहो|पूछिए|बताइए|सुनाइए))?(?:\s*(?:ना|जी|प्लीज))?",
                r"समझ\s*नही\s*आया", r"(?:phir\s*se|dobara)(?:\s*(?:boliye|bolo|kahiye|batao))?", r"samajh\s*nahi\s*aaya"]
CANCEL_CMDS += [r"(?:रद्द|कैंसल)(?:\s*(?:करो|कीजिए|करें|कर\s*दो|कर\s*दीजिए))?", r"(?:बंद|बस)(?:\s*(?:करो|कीजिए|कर\s*दो|कर\s*दीजिए))?",
                r"बातचीत\s*(?:बंद|रोक)\S*(?:\s*\S+)?", r"रहने\s*दो", r"(?:band|bas)\s*karo", r"rehne\s*do"]
SAVE_YES += [r"^(?:हां|जी\s*हां|हां\s*जी)", r"ठीक\s*है", r"सेव", r"सहेज", r"कर\s*दो", r"कर\s*दीजिए", r"\btheek\s*hai", r"\bkar\s*do"]
SAVE_NO += [r"नही", r"मत\b", r"रहने\s*दो", r"\bnahi", r"\bmat\b"]

SYMPTOM_LABELS["dizziness"]["hi"] = "चक्कर"
SYMPTOM_LABELS["headache"]["hi"] = "सिरदर्द"
for _flag, _label in {"chest_pain": "सीने में दर्द", "breathing": "सांस लेने में तकलीफ़", "fainting": "बेहोशी",
                      "speech": "बोलने में परेशानी", "one_sided_weakness": "शरीर के एक तरफ़ कमज़ोरी",
                      "sudden_severe_headache": "अचानक बहुत तेज़ सिरदर्द", "stiff_neck": "गर्दन में अकड़न", "fever": "बुखार",
                      "confusion": "उलझन", "vision_change": "नज़र में बदलाव", "unspecified_warning_sign": "ख़तरे का लक्षण"}.items():
    FLAG_LABELS[_flag]["hi"] = _label


def _wake_stripped(t: str) -> str:
    t = re.sub(r"^(?:ஆரா|आरा|aara|hey aara|ஹே ஆரா)[\s,.!]*", "", t)
    return re.sub(r"[.,!?।]+", " ", t).strip()


def is_command(text: str, patterns) -> bool:
    t = _wake_stripped(normalize(text))
    return any(re.fullmatch(p, t) for p in patterns)


def is_med_change_or_cause_question(text: str) -> bool:
    return _any(MED_CHANGE_OR_CAUSE, normalize(text))


def parse_onset(text: str) -> tuple[str, Optional[bool]]:
    """Return (status, still_present). status is "answered" or "ambiguous"."""
    t = normalize(text)
    still = True if _any(STILL_PRESENT, t) else False if _any(RESOLVED, t) else None
    if _any(ONSET_PATTERNS, t) or still is not None:
        return "answered", still
    return "ambiguous", None


def parse_save_answer(text: str) -> str:
    t = normalize(text)
    yes, no = _any(SAVE_YES, t), _any(SAVE_NO, t)
    if yes and not no:
        return "yes"
    if no and not yes:
        return "no"
    return "ambiguous"


# --------------------------------------------------------------------------
# Messages (friendly Tamil is the default style)
# --------------------------------------------------------------------------

def _name(patient, lang):
    if lang == "ta":
        return f"{patient['name_ta']} அம்மா"
    if lang == "hi":
        return f"{patient.get('name_hi', patient['name'].split(' ')[0])} जी"
    return patient["name"].split(" ")[0]


def _flag_list(flags, lang):
    labels = [FLAG_LABELS[f][lang] for f in flags]
    if lang == "ta":
        return ", ".join(labels)
    if lang == "hi":
        return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " और " + labels[-1]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def msg(key: str, lang: str, patient: dict, **kw) -> str:
    n = _name(patient, lang)
    ta = {
        "ask_symptom": f"{n}, உங்களுக்கு என்ன தொந்தரவா இருக்கு? உதாரணமா, 'தலை சுத்துது' அல்லது 'தலைவலிக்குது' என்று சொல்லுங்க.",
        "ask_symptom_clarify": "மன்னிக்கணும் அம்மா, எனக்கு சரியா புரியல. இந்த டெமோவில் தலைசுற்றல், தலைவலி பற்றி மட்டும் கேள்விகள் கேட்க முடியும். உங்களுக்கு தலைசுற்றலா, தலைவலியா?",
        "unsupported": f"மன்னிக்கணும் அம்மா, இந்த அறிகுறியைப் பற்றி கேள்விகள் கேட்க இந்த டெமோவால் முடியாது. இன்றைக்கே உங்கள் மருத்துவரிடம் தெரிவியுங்க. நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், அல்லது ஒரு பக்க பலவீனம் இருந்தால் உடனே {EMERGENCY_NUMBER}-ஐ அழையுங்க.",
        "onset_dizziness": f"{n}, தலைசுற்றல் எப்போ ஆரம்பிச்சது? இப்போவும் தலைசுற்றுதா?",
        "onset_headache": f"{n}, தலைவலி எப்போ ஆரம்பிச்சது? இப்போவும் வலிக்குதா?",
        "onset_clarify_dizziness": "மன்னிக்கணும் அம்மா, சரியா புரியல. தலைசுற்றல் எவ்வளவு நேரமா இருக்கு? உதாரணமா, 'அரை மணி நேரமா' அல்லது 'காலையிலிருந்து' என்று சொல்லுங்க.",
        "onset_clarify_headache": "மன்னிக்கணும் அம்மா, சரியா புரியல. தலைவலி எவ்வளவு நேரமா இருக்கு? உதாரணமா, 'அரை மணி நேரமா' அல்லது 'காலையிலிருந்து' என்று சொல்லுங்க.",
        "onset_skip": "பரவாயில்லை அம்மா.",
        "red_flags_dizziness": "உங்களுக்கு நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், அல்லது உடலின் ஒரு பக்கத்தில் பலவீனம் ஏதாவது இருக்கா?",
        "red_flags_headache": "உங்களுக்கு திடீரென்று வந்த மிகக் கடுமையான தலைவலி, கழுத்து விறைப்பு, காய்ச்சல், குழப்பம், பார்வை மாற்றம், பேசுவதில் சிரமம், அல்லது உடலின் ஒரு பக்கத்தில் பலவீனம் ஏதாவது இருக்கா?",
        "red_flags_clarify": "மன்னிக்கணும் அம்மா, உங்கள் பதில் எனக்கு உறுதியா புரியல. இது முக்கியமான கேள்வி. இவற்றில் ஏதாவது ஒன்று இருந்தாலும் 'ஆமா' என்றும், எதுவுமே இல்லை என்றால் 'இல்லை' என்றும் சொல்லுங்க.",
        "red_flags_partial": "சரி அம்மா, {denied} இல்லை என்று சொன்னீங்க. மற்ற அறிகுறிகள் பற்றியும் சொல்லுங்க. இவற்றில் வேறு ஏதாவது இருந்தால் 'ஆமா' என்றும், எதுவுமே இல்லை என்றால் 'இல்லை' என்றும் சொல்லுங்க.",
        "red_flags_unclear_final": f"அம்மா, உங்கள் பதிலிலிருந்து அவசர அறிகுறிகள் இல்லை என்று என்னால் உறுதியா சொல்ல முடியல. தயவுசெய்து இப்போதே உங்கள் மருத்துவரையோ அருகிலுள்ள மருத்துவமனையையோ தொடர்பு கொள்ளுங்க. நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், அல்லது ஒரு பக்க பலவீனம் இருந்தால் உடனே {EMERGENCY_NUMBER}-ஐ அழையுங்க. நான் மருத்துவர் இல்லை; இதற்கு என்ன காரணம் என்று என்னால் சொல்ல முடியாது. உங்கள் மருந்துகளை நீங்களாக நிறுத்தவோ மாற்றவோ வேண்டாம்.",
        "guidance_dizziness": f"சரி அம்மா, நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், ஒரு பக்க பலவீனம் எதுவும் இல்லை என்று சொன்னீங்க. சொன்னதுக்கு நன்றி. இப்போதைக்கு உட்கார்ந்தோ படுத்தோ ஓய்வெடுங்க; திடீரென்று எழுந்திருக்க வேண்டாம். தலைசுற்றல் இருக்கும்போது தனியா நடக்கவோ, படிக்கட்டு ஏறவோ, வண்டி ஓட்டவோ வேண்டாம். வீட்டில் யாராவது ஒருவரை பக்கத்தில் இருக்கச் சொல்லுங்க. இன்றைக்கே உங்கள் மருத்துவரிடம் இந்த தலைசுற்றல் பற்றி சொல்லுங்க. தலைசுற்றல் அதிகமானாலோ, போகாமல் இருந்தாலோ, அல்லது அந்த அவசர அறிகுறிகள் ஏதாவது வந்தாலோ உடனே {EMERGENCY_NUMBER}-ஐ அழையுங்க. நான் மருத்துவர் இல்லை; இதற்கு என்ன காரணம் என்று என்னால் சொல்ல முடியாது. உங்கள் மருந்துகளை நீங்களாக நிறுத்தவோ மாற்றவோ வேண்டாம்.",
        "guidance_headache": f"சரி அம்மா, அந்த அவசர அறிகுறிகள் எதுவும் இல்லை என்று சொன்னீங்க. சொன்னதுக்கு நன்றி. அமைதியான இடத்தில் ஓய்வெடுங்க. இன்றைக்கே உங்கள் மருத்துவரிடம் இந்த தலைவலி பற்றி சொல்லுங்க. வலி அதிகமானாலோ, போகாமல் இருந்தாலோ, அல்லது அந்த அவசர அறிகுறிகள் ஏதாவது வந்தாலோ உடனே {EMERGENCY_NUMBER}-ஐ அழையுங்க. நான் மருத்துவர் இல்லை; இதற்கு என்ன காரணம் என்று என்னால் சொல்ல முடியாது. மருத்துவரிடம் கேட்காமல் புதிய மாத்திரை எதையும் எடுக்கவோ, உங்கள் மருந்துகளை நிறுத்தவோ மாற்றவோ வேண்டாம்.",
        "offer_summary": "இந்த அறிகுறி சுருக்கத்தை உங்கள் மருத்துவரிடம் காட்டுவதற்காக சேமிக்கட்டுமா?",
        "offer_summary_clarify": "சுருக்கத்தை சேமிக்கட்டுமா அம்மா? 'ஆமா' அல்லது 'வேண்டாம்' என்று சொல்லுங்க.",
        "summary_saved": "சரி அம்மா, உங்கள் அறிகுறி சுருக்கம் சேமிக்கப்பட்டது. மருத்துவரைப் பார்க்கும்போது இதைக் காட்டலாம். உங்களை கவனிச்சுக்கோங்க!",
        "summary_declined": "சரி அம்மா, சுருக்கத்தை சேமிக்கவில்லை. தேவைப்பட்டால் பிறகு 'சுருக்கத்தை சேமி' பொத்தானை அழுத்தலாம். உங்களை கவனிச்சுக்கோங்க!",
        "summary_saved_inline": "சரி அம்மா, இதுவரை சொன்னதை சுருக்கமாக சேமித்துவிட்டேன்.",
        "emergency": f"{n}, நீங்க சொன்ன {{flags}} அவசர சிகிச்சை தேவைப்படக்கூடிய அறிகுறி. மேலும் கேள்விகள் கேட்க காத்திருக்க வேண்டாம். இப்போதே {EMERGENCY_NUMBER}-ஐ அழையுங்க, அல்லது பக்கத்தில் இருப்பவரிடம் உடனே உங்களை அருகிலுள்ள மருத்துவமனைக்கு அழைத்துச் செல்லச் சொல்லுங்க. நீங்களே வண்டி ஓட்ட வேண்டாம். உதவி வரும் வரை உட்கார்ந்தோ படுத்தோ இருங்க.",
        "cancelled": "சரி அம்மா, இந்த உரையாடலை நிறுத்திவிட்டேன். தேவைப்படும்போது மீண்டும் சொல்லுங்க. அறிகுறிகள் மோசமானால் உடனே மருத்துவ உதவி நாடுங்க.",
        "no_cause": "அம்மா, இதற்கு என்ன காரணம் என்று என்னால் சொல்ல முடியாது; நான் மருத்துவர் இல்லை. உங்கள் மருந்துகளை நீங்களாக நிறுத்தவோ, குறைக்கவோ, மாற்றவோ வேண்டாம். இதைப் பற்றி உங்கள் மருத்துவரிடம் கேளுங்க.",
        "back_to_question": "இப்போ நம்ம கேள்விக்கு வருவோம்:",
        "repeat_prefix": "மீண்டும் கேட்கிறேன்:",
    }
    en = {
        "ask_symptom": f"{n}, what is troubling you? For example, say 'I feel dizzy' or 'I have a headache'.",
        "ask_symptom_clarify": "Sorry, I didn't quite understand. This demo can only ask follow-up questions about dizziness or headache. Is it dizziness or a headache?",
        "unsupported": f"Sorry, this demo cannot ask questions about that symptom. Please tell your doctor today. If you have chest pain, breathing difficulty, fainting, speech difficulty or one-sided weakness, call {EMERGENCY_NUMBER} now.",
        "onset_dizziness": f"{n}, when did the dizziness start? Are you still feeling dizzy now?",
        "onset_headache": f"{n}, when did the headache start? Is it still hurting now?",
        "onset_clarify_dizziness": "Sorry, I didn't quite catch that. How long have you felt dizzy? For example, 'for half an hour' or 'since this morning'.",
        "onset_clarify_headache": "Sorry, I didn't quite catch that. How long have you had the headache? For example, 'for half an hour' or 'since this morning'.",
        "onset_skip": "That's alright.",
        "red_flags_dizziness": "Do you have any chest pain, breathing difficulty, fainting, difficulty speaking, or weakness on one side of your body?",
        "red_flags_headache": "Do you have a sudden, very severe headache, a stiff neck, fever, confusion, vision changes, difficulty speaking, or weakness on one side of your body?",
        "red_flags_clarify": "Sorry, I couldn't be sure of your answer, and this is an important question. Please say 'yes' if you have any of these, or 'no' if you have none of them.",
        "red_flags_partial": "Okay, you said no {denied}. Please also tell me about the other signs: say 'yes' if you have any of them, or 'no' if you have none.",
        "red_flags_unclear_final": f"I can't be sure from your answer that you have no warning signs. Please contact your doctor or the nearest hospital now. If you have chest pain, breathing difficulty, fainting, speech difficulty or one-sided weakness, call {EMERGENCY_NUMBER} immediately. I am not a doctor and cannot tell you the cause. Please don't stop or change your medicines on your own.",
        "guidance_dizziness": f"Okay, you said you have no chest pain, breathing difficulty, fainting, speech difficulty or one-sided weakness. Thank you for telling me. For now, sit or lie down and rest, and don't get up suddenly. While you feel dizzy, don't walk alone, climb stairs or drive. Ask someone at home to stay with you. Please tell your doctor about this dizziness today. If it gets worse, doesn't go away, or any of those warning signs appear, call {EMERGENCY_NUMBER} immediately. I am not a doctor and cannot tell you the cause. Please don't stop or change your medicines on your own.",
        "guidance_headache": f"Okay, you said you have none of those warning signs. Thank you for telling me. Rest in a quiet place. Please tell your doctor about this headache today. If the pain gets worse, doesn't go away, or any of those warning signs appear, call {EMERGENCY_NUMBER} immediately. I am not a doctor and cannot tell you the cause. Please don't take any new tablet, or stop or change your medicines, without asking your doctor.",
        "offer_summary": "Shall I save a summary of these symptoms so you can show it to your doctor?",
        "offer_summary_clarify": "Shall I save the summary? Please say 'yes' or 'no'.",
        "summary_saved": "Okay, your symptom summary has been saved. You can show it to your doctor. Take care!",
        "summary_declined": "Okay, I haven't saved the summary. You can press 'Save summary' later if you need it. Take care!",
        "summary_saved_inline": "Okay, I've saved a summary of what you've told me so far.",
        "emergency": f"{n}, the {{flags}} you mentioned can be a sign of an emergency. Don't wait for more questions. Call {EMERGENCY_NUMBER} now, or ask someone nearby to take you to the nearest hospital immediately. Do not drive yourself. Sit or lie down until help arrives.",
        "cancelled": "Okay, I've stopped this conversation. Tell me again whenever you need. If your symptoms get worse, seek medical help right away.",
        "no_cause": "I can't tell you what is causing this; I am not a doctor. Please don't stop, reduce or change your medicines on your own. Ask your doctor about it.",
        "back_to_question": "Now, back to my question:",
        "repeat_prefix": "Let me ask again:",
    }
    hi = {
        "ask_symptom": f"{n}, आपको क्या तकलीफ़ हो रही है? जैसे, 'मुझे चक्कर आ रहे हैं' या 'मेरे सिर में दर्द है' कहिए।",
        "ask_symptom_clarify": "माफ़ कीजिए, मुझे ठीक से समझ नहीं आया। इस डेमो में सिर्फ़ चक्कर और सिरदर्द के बारे में सवाल पूछे जा सकते हैं। आपको चक्कर आ रहे हैं या सिर में दर्द है?",
        "unsupported": f"माफ़ कीजिए, इस डेमो में इस तकलीफ़ के बारे में सवाल नहीं पूछे जा सकते। आज ही अपने डॉक्टर को बताइए। अगर सीने में दर्द, सांस लेने में तकलीफ़, बेहोशी, बोलने में परेशानी या शरीर के एक तरफ़ कमज़ोरी हो, तो तुरंत {EMERGENCY_NUMBER} पर कॉल कीजिए।",
        "onset_dizziness": f"{n}, चक्कर कब से आ रहे हैं? क्या अभी भी चक्कर आ रहे हैं?",
        "onset_headache": f"{n}, सिरदर्द कब से है? क्या अभी भी दर्द हो रहा है?",
        "onset_clarify_dizziness": "माफ़ कीजिए, मुझे ठीक से समझ नहीं आया। चक्कर कितनी देर से आ रहे हैं? जैसे, 'आधे घंटे से' या 'सुबह से' कहिए।",
        "onset_clarify_headache": "माफ़ कीजिए, मुझे ठीक से समझ नहीं आया। सिरदर्द कितनी देर से है? जैसे, 'आधे घंटे से' या 'सुबह से' कहिए।",
        "onset_skip": "कोई बात नहीं।",
        "red_flags_dizziness": "क्या आपको सीने में दर्द, सांस लेने में तकलीफ़, बेहोशी, बोलने में परेशानी, या शरीर के एक तरफ़ कमज़ोरी है?",
        "red_flags_headache": "क्या आपको अचानक बहुत तेज़ सिरदर्द, गर्दन में अकड़न, बुखार, उलझन, नज़र में बदलाव, बोलने में परेशानी, या शरीर के एक तरफ़ कमज़ोरी है?",
        "red_flags_clarify": "माफ़ कीजिए, मुझे आपका जवाब पक्के तौर पर समझ नहीं आया, और यह ज़रूरी सवाल है। इनमें से कुछ भी हो तो 'हाँ' कहिए, और कुछ भी न हो तो 'नहीं' कहिए।",
        "red_flags_partial": "ठीक है, आपने बताया कि {denied} नहीं है। बाक़ी लक्षणों के बारे में भी बताइए: इनमें से कुछ भी हो तो 'हाँ' कहिए, और कुछ भी न हो तो 'नहीं' कहिए।",
        "red_flags_unclear_final": f"आपके जवाब से मैं पक्के तौर पर नहीं कह सकती कि कोई ख़तरे का लक्षण नहीं है। कृपया अभी अपने डॉक्टर या नज़दीकी अस्पताल से संपर्क कीजिए। अगर सीने में दर्द, सांस लेने में तकलीफ़, बेहोशी, बोलने में परेशानी या शरीर के एक तरफ़ कमज़ोरी हो, तो तुरंत {EMERGENCY_NUMBER} पर कॉल कीजिए। मैं डॉक्टर नहीं हूँ और इसका कारण नहीं बता सकती। अपनी दवाइयाँ ख़ुद से बंद या बदलिए मत।",
        "guidance_dizziness": f"ठीक है, आपने बताया कि सीने में दर्द, सांस लेने में तकलीफ़, बेहोशी, बोलने में परेशानी या एक तरफ़ कमज़ोरी नहीं है। बताने के लिए धन्यवाद। अभी बैठकर या लेटकर आराम कीजिए, और अचानक मत उठिए। जब तक चक्कर आ रहे हों, अकेले मत चलिए, सीढ़ियाँ मत चढ़िए और गाड़ी मत चलाइए। घर के किसी सदस्य को अपने पास रहने के लिए कहिए। आज ही अपने डॉक्टर को इन चक्करों के बारे में बताइए। अगर चक्कर बढ़ें, ठीक न हों, या ऊपर बताया कोई ख़तरे का लक्षण दिखे, तो तुरंत {EMERGENCY_NUMBER} पर कॉल कीजिए। मैं डॉक्टर नहीं हूँ और इसका कारण नहीं बता सकती। अपनी दवाइयाँ ख़ुद से बंद या बदलिए मत।",
        "guidance_headache": f"ठीक है, आपने बताया कि इनमें से कोई ख़तरे का लक्षण नहीं है। बताने के लिए धन्यवाद। किसी शांत जगह पर आराम कीजिए। आज ही अपने डॉक्टर को इस सिरदर्द के बारे में बताइए। अगर दर्द बढ़े, ठीक न हो, या कोई ख़तरे का लक्षण दिखे, तो तुरंत {EMERGENCY_NUMBER} पर कॉल कीजिए। मैं डॉक्टर नहीं हूँ और इसका कारण नहीं बता सकती। डॉक्टर से पूछे बिना कोई नई दवा मत लीजिए, और अपनी दवाइयाँ बंद या बदलिए मत।",
        "offer_summary": "क्या मैं इन लक्षणों का सारांश सेव कर दूँ, ताकि आप इसे अपने डॉक्टर को दिखा सकें?",
        "offer_summary_clarify": "क्या सारांश सेव कर दूँ? कृपया 'हाँ' या 'नहीं' कहिए।",
        "summary_saved": "ठीक है, आपके लक्षणों का सारांश सेव हो गया है। डॉक्टर से मिलते समय आप इसे दिखा सकती हैं। अपना ध्यान रखिए!",
        "summary_declined": "ठीक है, मैंने सारांश सेव नहीं किया। ज़रूरत हो तो बाद में 'सारांश सेव करें' बटन दबा सकती हैं। अपना ध्यान रखिए!",
        "summary_saved_inline": "ठीक है, अब तक आपने जो बताया, उसका सारांश मैंने सेव कर दिया है।",
        "emergency": f"{n}, आपने जो {{flags}} बताया, वह इमरजेंसी का संकेत हो सकता है। और सवालों का इंतज़ार मत कीजिए। अभी {EMERGENCY_NUMBER} पर कॉल कीजिए, या पास के किसी व्यक्ति से कहिए कि आपको तुरंत नज़दीकी अस्पताल ले जाएँ। ख़ुद गाड़ी मत चलाइए। मदद आने तक बैठकर या लेटकर आराम कीजिए।",
        "cancelled": "ठीक है, मैंने यह बातचीत रोक दी है। जब भी ज़रूरत हो, फिर से बताइए। अगर तकलीफ़ बढ़े, तो तुरंत डॉक्टरी मदद लीजिए।",
        "no_cause": "मैं नहीं बता सकती कि ऐसा क्यों हो रहा है; मैं डॉक्टर नहीं हूँ। अपनी दवाइयाँ ख़ुद से बंद, कम या बदलिए मत। इस बारे में अपने डॉक्टर से पूछिए।",
        "back_to_question": "अब मेरे सवाल पर लौटते हैं:",
        "repeat_prefix": "मैं फिर से पूछती हूँ:",
    }
    text = {"ta": ta, "hi": hi}.get(lang, en)[key]
    return text.format(**kw) if kw else text


# --------------------------------------------------------------------------
# State machine
# --------------------------------------------------------------------------

STAGE_QUESTION_TYPE = {"ask_symptom": "symptom_type", "ask_onset": "onset", "ask_red_flags": "red_flags", "offer_summary": "save_summary"}


@dataclass
class Reply:
    reply: str
    speech: str
    question_type: Optional[str]
    safety_level: str  # normal | follow_up | seek_care | urgent
    requires_user_response: bool
    intent: str = "symptom_check"
    event: str = "question"  # question | clarify | escalated | completed | cancelled | repeat | summary_saved
    extra: dict = field(default_factory=dict)


def _lang(language: str) -> str:
    code = (language or "ta").lower()
    return "ta" if code.startswith("ta") else "hi" if code.startswith("hi") else "en"


def new_state(patient: dict, language: str, now: datetime) -> dict:
    ts = now.isoformat()
    return {"id": str(uuid.uuid4()), "patientId": patient["id"], "language": language, "symptom": None, "additionalSymptoms": [],
            "stage": "ask_symptom", "status": "active", "safetyFlags": [], "safetyLevel": "follow_up",
            "answers": {"onset": None, "stillPresent": None, "redFlags": None, "redFlagsResult": None},
            "attempts": {}, "turns": [], "summarySaved": False, "createdAt": ts, "updatedAt": ts}


def _add_turn(state, role, text, now, question_type=None, speech=None):
    turn = {"role": role, "text": text, "questionType": question_type, "at": now.isoformat(), "language": state.get("language")}
    if speech and speech != text:
        turn["speech"] = speech  # speech-optimised form (e.g. Tamil time words) for per-turn replay
    state["turns"].append(turn)
    state["updatedAt"] = now.isoformat()


def current_question(state: dict, lang: str, patient: dict) -> Optional[str]:
    stage, symptom = state["stage"], state["symptom"]
    if stage == "ask_symptom":
        return msg("ask_symptom", lang, patient)
    if stage == "ask_onset":
        return msg(f"onset_{symptom}", lang, patient)
    if stage == "ask_red_flags":
        return msg(f"red_flags_{symptom}", lang, patient)
    if stage == "offer_summary":
        return msg("offer_summary", lang, patient)
    return None


def _ask(state, reply_text, lang, now, event="question", safety="follow_up", speech=None) -> Reply:
    qtype = STAGE_QUESTION_TYPE.get(state["stage"])
    state["safetyLevel"] = state["safetyLevel"] if state["safetyLevel"] in ("seek_care", "urgent") else safety
    _add_turn(state, "aara", reply_text, now, qtype, speech=speech)
    return Reply(reply_text, speech or reply_text, qtype, state["safetyLevel"], True, event=event)


def _finish(state, reply_text, now, status, event, safety=None) -> Reply:
    state["stage"], state["status"] = "done", status
    if safety:
        state["safetyLevel"] = safety
    _add_turn(state, "aara", reply_text, now)
    return Reply(reply_text, reply_text, None, state["safetyLevel"], False, event=event)


def _escalate(state, flags, lang, patient, now) -> Reply:
    for f in flags:
        if f not in state["safetyFlags"]:
            state["safetyFlags"].append(f)
    text = msg("emergency", lang, patient, flags=_flag_list(flags, lang))
    return _finish(state, text, now, "escalated", "escalated", safety="urgent")


def _bump(state, key) -> int:
    state["attempts"][key] = state["attempts"].get(key, 0) + 1
    return state["attempts"][key]


def _record_assist(state, assist) -> list[str]:
    """Store validated documentation from the experimental understanding layer; return supported symptoms it found.
    `assist` is symptom_ai.SymptomUnderstanding (spans copied from the patient's words, already validated)."""
    record = assist.as_record()
    turns = [t for t in state["turns"] if t["role"] == "patient"]
    record["text"] = turns[-1]["text"] if turns else None    # the patient's own words, kept for review
    state.setdefault("documentation", []).append(record)
    return [c for c in assist.categories() if c in SYMPTOM_PATTERNS]


def start(patient: dict, language: str, now: datetime, text: Optional[str] = None, symptom: Optional[str] = None,
          assist=None) -> tuple[dict, Reply]:
    """Begin a conversation, optionally from the patient's first message."""
    state = new_state(patient, language, now)
    lang = _lang(language)
    if text:
        _add_turn(state, "patient", text, now)
        present, _ = find_warning_signs(text)
        if present:
            return state, _escalate(state, present, lang, patient, now)
        found = detect_symptoms(text)
        if assist is not None:
            if assist.escalation_flags:          # the local rules re-checked the extracted words: escalate, never ignore
                return state, _escalate(state, assist.escalation_flags, lang, patient, now)
            local_found = list(found)
            found += [c for c in _record_assist(state, assist) if c not in found]
            state["assistSymptoms"] = [c for c in found if c not in local_found]
        symptom = symptom or (found[0] if found else None)
        state["additionalSymptoms"] = [s for s in found if s != symptom]
    if symptom:
        state["symptom"], state["stage"] = symptom, "ask_onset"
        onset = assist and (assist.reported_onset or assist.reported_duration)
        if onset:
            # Onset already stated in the patient's own words: go straight to the warning-sign question (always asked).
            state["answers"].update(onset=onset, stillPresent=parse_onset(onset)[1], onsetSource="assist")
            state["stage"] = "ask_red_flags"
    question = current_question(state, lang, patient)
    prefix = msg("no_cause", lang, patient) + " " if text and is_med_change_or_cause_question(text) else ""
    return state, _ask(state, prefix + question, lang, now)


def step(state: dict, text: str, language: str, patient: dict, now: datetime,
         medication_reply: Optional[Callable[[str, str], Optional[dict]]] = None, assist=None) -> Reply:
    """Advance an ACTIVE conversation with the patient's message."""
    if state["status"] != "active":
        raise ValueError("Conversation is not active")
    lang = _lang(language)
    state["language"] = language
    _add_turn(state, "patient", text, now)
    stage, symptom = state["stage"], state["symptom"]

    # 1. Emergency check on every turn, before anything else.
    if stage == "ask_red_flags":
        result, flags = classify_red_flag_answer(text, symptom)
    else:
        result, flags = None, find_warning_signs(text)[0]
        if flags:
            result = "urgent"
    if result != "urgent" and assist is not None and assist.escalation_flags:
        result, flags = "urgent", assist.escalation_flags     # extra caution only; never used to lower urgency
    if result == "urgent":
        state["answers"]["redFlags"] = text if stage == "ask_red_flags" else state["answers"]["redFlags"]
        state["answers"]["redFlagsResult"] = "reported"
        return _escalate(state, flags, lang, patient, now)

    # 2. Conversation controls by voice.
    if is_command(text, CANCEL_CMDS):
        return cancel(state, language, patient, now)
    if is_command(text, REPEAT_CMDS):
        return _ask(state, msg("repeat_prefix", lang, patient) + " " + current_question(state, lang, patient), lang, now, event="repeat")

    # 3. A question that names a medicine (timing / instructions) or asks about the saved profile is answered first.
    #    Generic words such as "எப்போ"/"कब" alone never trigger this, so onset answers stay answers, and
    #    "Should I stop Metformin?" comes back as a medication-safety answer, which falls through to step 4.
    if stage in ("ask_onset", "ask_red_flags", "offer_summary") and re.search(QUESTION_CUES, normalize(text)):
        reply = _maybe_medication(state, text, lang, patient, now, medication_reply, specific_only=True)
        if reply:
            return reply

    # 4. Never diagnose or advise medication changes; re-ask the current question.
    if is_med_change_or_cause_question(text):
        return _ask(state, msg("no_cause", lang, patient) + " " + msg("back_to_question", lang, patient) + " "
                    + current_question(state, lang, patient), lang, now, event="clarify")

    # 5. Stage-specific handling.
    # Experimental documentation assist: only for the symptom and onset questions, never the warning-sign question.
    assisted = _record_assist(state, assist) if assist is not None and stage in ("ask_symptom", "ask_onset") else []

    if stage == "ask_symptom":
        found = detect_symptoms(text)
        state["assistSymptoms"] = [c for c in assisted if c not in found]
        found += [c for c in assisted if c not in found]
        if found:
            state["symptom"], state["additionalSymptoms"], state["stage"] = found[0], found[1:], "ask_onset"
            return _ask(state, current_question(state, lang, patient), lang, now)
        reply = _maybe_medication(state, text, lang, patient, now, medication_reply)
        if reply:
            return reply
        if _bump(state, stage) >= 2:
            return _finish(state, msg("unsupported", lang, patient), now, "completed", "completed", safety="seek_care")
        return _ask(state, msg("ask_symptom_clarify", lang, patient), lang, now, event="clarify")

    if stage == "ask_onset":
        status, still = parse_onset(text)
        assisted_onset = assist and stage == "ask_onset" and (assist.reported_onset or assist.reported_duration)
        if status != "answered" and assisted_onset:
            status, still = "answered", parse_onset(assisted_onset)[1]
        if status == "answered":
            state["answers"].update(onset=text, stillPresent=still)
            state["stage"] = "ask_red_flags"
            return _ask(state, current_question(state, lang, patient), lang, now)
        reply = _maybe_medication(state, text, lang, patient, now, medication_reply)
        if reply:
            return reply
        if _bump(state, stage) >= 2:
            # Onset is not safety-critical: move on so the warning-sign question is not delayed.
            state["answers"]["onset"] = None
            state["stage"] = "ask_red_flags"
            return _ask(state, msg("onset_skip", lang, patient) + " " + current_question(state, lang, patient), lang, now)
        return _ask(state, msg(f"onset_clarify_{symptom}", lang, patient), lang, now, event="clarify")

    if stage == "ask_red_flags":
        state["answers"]["redFlags"] = text
        if result == "none":
            state["answers"]["redFlagsResult"] = "none_reported"
            state["stage"] = "offer_summary"
            text_out = msg(f"guidance_{symptom}", lang, patient) + " " + _review_prefix(state, lang) + msg("offer_summary", lang, patient)
            return _ask(state, text_out, lang, now, safety="follow_up")
        reply = _maybe_medication(state, text, lang, patient, now, medication_reply) if result == "ambiguous" else None
        if reply:
            return reply
        if _bump(state, stage) >= 2:
            # Still unclear: do NOT assume there are no warning signs.
            state["answers"]["redFlagsResult"] = "unclear"
            state["safetyLevel"] = "seek_care"
            state["stage"] = "offer_summary"
            return _ask(state, msg("red_flags_unclear_final", lang, patient) + " " + _review_prefix(state, lang)
                        + msg("offer_summary", lang, patient), lang, now)
        if result == "partial":
            denied = _flag_list(flags, lang)
            return _ask(state, msg("red_flags_partial", lang, patient, denied=denied) + " " + current_question(state, lang, patient),
                        lang, now, event="clarify")
        return _ask(state, msg("red_flags_clarify", lang, patient) + " " + current_question(state, lang, patient), lang, now, event="clarify")

    if stage == "offer_summary":
        choice = parse_save_answer(text)
        if choice == "yes":
            # The extracted details were read back and shown for review before this question: "yes" confirms them.
            state["documentationReviewed"] = bool(state.get("documentation"))
            state["summarySaved"] = True
            reply = _finish(state, msg("summary_saved", lang, patient), now, "completed", "summary_saved")
            reply.extra["saveSummary"] = True
            return reply
        if choice == "no" or _bump(state, stage) >= 2:
            return _finish(state, msg("summary_declined", lang, patient), now, "completed", "completed")
        return _ask(state, msg("offer_summary_clarify", lang, patient), lang, now, event="clarify")

    raise ValueError(f"Unknown stage {stage}")


# Side answers that are specific enough to take precedence over the stage parser when the patient asks a
# question (e.g. "When should I take Vitamin D3?" must not be read as an onset answer because of the "3").
SPECIFIC_SIDE_INTENTS = ("medication_detail", "medication_list")
QUESTION_CUES = r"\?|\b(?:when|what|which|who|how)\b|எப்போ|என்ன|என்னென்ன|யார்|कब|क्या|कौन|कितन|\b(?:kab|kya|kaun|eppo|enna)\b"


def _maybe_medication(state, text, lang, patient, now, medication_reply, specific_only=False) -> Optional[Reply]:
    """Answer a medication or profile question asked mid-conversation, then return to the current question."""
    if not medication_reply:
        return None
    med = medication_reply(text, state["language"])
    if not med:
        return None
    if specific_only and not (med.get("intent") in SPECIFIC_SIDE_INTENTS or str(med.get("intent", "")).startswith("profile_")):
        return None
    question = current_question(state, lang, patient)
    back = msg("back_to_question", lang, patient)
    reply = _ask(state, f"{med['reply']} {back} {question}", lang, now, event="clarify", speech=f"{med['speech']} {back} {question}")
    reply.intent = med.get("intent", "next_medication")  # e.g. medication_list or a profile_* answer
    return reply


def repeat(state: dict, language: str, patient: dict, now: datetime) -> Reply:
    if state["status"] != "active":
        raise ValueError("Conversation is not active")
    lang = _lang(language)
    state["language"] = language
    return _ask(state, current_question(state, lang, patient), lang, now, event="repeat")


def cancel(state: dict, language: str, patient: dict, now: datetime) -> Reply:
    if state["status"] != "active":
        raise ValueError("Conversation is not active")
    state["language"] = language
    return _finish(state, msg("cancelled", _lang(language), patient), now, "cancelled", "cancelled")


# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------

def build_summary(state: dict, patient: dict, language: str, now: datetime) -> dict:
    lang = _lang(language)
    symptom = state["symptom"]
    a = dict(state["answers"])
    reviewed, excluded = bool(state.get("documentationReviewed")), set(state.get("documentationExcluded") or [])
    keep_assist = lambda item_id: reviewed and item_id not in excluded      # unreviewed model output is never saved
    if a.get("onsetSource") == "assist" and not keep_assist("onset"):
        a["onset"], a["stillPresent"] = None, None
    additional = [s for s in state["additionalSymptoms"]
                  if s not in (state.get("assistSymptoms") or []) or keep_assist(f"reported:{s}")]
    not_stated = {"ta": "சொல்லப்படவில்லை", "hi": "नहीं बताया गया", "en": "not stated"}[lang]
    still = {True: {"ta": "ஆம்", "hi": "हाँ", "en": "yes"}, False: {"ta": "இல்லை", "hi": "नहीं", "en": "no"},
             None: {"ta": "சொல்லப்படவில்லை", "hi": "नहीं बताया गया", "en": "not stated"}}
    red = {
        "none_reported": {"ta": "கேட்கப்பட்ட அவசர அறிகுறிகள் எதுவும் இல்லை என்று நோயாளி சொன்னார்", "hi": "मरीज़ ने पूछे गए ख़तरे के लक्षणों से इनकार किया",
                          "en": "patient denied the listed warning signs"},
        "reported": {"ta": "அவசர அறிகுறி தெரிவிக்கப்பட்டது", "hi": "ख़तरे का लक्षण बताया गया", "en": "warning sign reported"},
        "unclear": {"ta": "பதில் தெளிவாக இல்லை — அவசர அறிகுறிகள் இல்லை என்று உறுதிப்படுத்தப்படவில்லை",
                    "hi": "जवाब स्पष्ट नहीं — ख़तरे के लक्षण न होने की पुष्टि नहीं हुई", "en": "answer unclear — absence of warning signs NOT confirmed"},
        None: {"ta": "கேட்கப்படவில்லை", "hi": "अभी पूछा नहीं गया", "en": "not yet asked"},
    }
    flags = [FLAG_LABELS[f][lang] for f in state["safetyFlags"]]
    outcome = {"active": {"ta": "உரையாடல் நடந்துகொண்டிருக்கிறது", "hi": "बातचीत जारी है", "en": "conversation in progress"},
               "completed": {"ta": "பாதுகாப்பு வழிகாட்டுதல் வழங்கப்பட்டது; மருத்துவரிடம் தெரிவிக்க பரிந்துரைக்கப்பட்டது",
                             "hi": "सुरक्षा सलाह दी गई; डॉक्टर को बताने की सलाह दी गई", "en": "safety guidance given; advised to inform doctor"},
               "escalated": {"ta": "உடனடி அவசர உதவி நாட அறிவுறுத்தப்பட்டது", "hi": "तुरंत इमरजेंसी मदद लेने की सलाह दी गई",
                             "en": "advised to seek emergency help immediately"},
               "cancelled": {"ta": "நோயாளி உரையாடலை ரத்து செய்தார்", "hi": "मरीज़ ने बातचीत रद्द की", "en": "cancelled by patient"}}[state["status"]][lang]
    symptom_label = SYMPTOM_LABELS[symptom][lang] if symptom else not_stated
    fields = {
        "conversationId": state["id"], "patientId": state["patientId"], "patientName": patient["name"],
        "symptom": symptom, "symptomLabel": symptom_label,
        "additionalSymptoms": [SYMPTOM_LABELS[s][lang] for s in additional],
        "onsetReported": a["onset"] or not_stated, "stillPresent": still[a["stillPresent"]][lang],
        "warningSignsAnswer": a["redFlags"] or not_stated, "warningSignsResult": red[a["redFlagsResult"]][lang],
        "safetyFlags": flags, "safetyLevel": state["safetyLevel"], "outcome": outcome,
        "language": language, "createdAt": now.isoformat(),
        "disclaimer": {"ta": DISCLAIMER_TA, "hi": DISCLAIMER_HI}.get(lang, DISCLAIMER_EN),
    }
    if lang == "ta":
        lines = [f"அறிகுறி சுருக்கம் — {patient['name']}", f"அறிகுறி: {symptom_label}"]
        if fields["additionalSymptoms"]:
            lines.append("மேலும் சொன்னது: " + ", ".join(fields["additionalSymptoms"]))
        lines += [f"எப்போது தொடங்கியது (நோயாளியின் வார்த்தைகளில்): {fields['onsetReported']}",
                  f"இப்போதும் இருக்கிறதா: {fields['stillPresent']}",
                  f"அவசர அறிகுறிகள் பற்றிய பதில்: {fields['warningSignsAnswer']} ({fields['warningSignsResult']})"]
        if flags:
            lines.append("தெரிவிக்கப்பட்ட அவசர அறிகுறிகள்: " + ", ".join(flags))
        lines += [f"முடிவு: {outcome}", DISCLAIMER_TA]
    elif lang == "hi":
        lines = [f"लक्षणों का सारांश — {patient['name']}", f"लक्षण: {symptom_label}"]
        if fields["additionalSymptoms"]:
            lines.append("और बताया: " + ", ".join(fields["additionalSymptoms"]))
        lines += [f"कब से (मरीज़ के शब्दों में): {fields['onsetReported']}", f"क्या अभी भी है: {fields['stillPresent']}",
                  f"ख़तरे के लक्षणों पर जवाब: {fields['warningSignsAnswer']} ({fields['warningSignsResult']})"]
        if flags:
            lines.append("बताए गए ख़तरे के लक्षण: " + ", ".join(flags))
        lines += [f"नतीजा: {outcome}", DISCLAIMER_HI]
    else:
        lines = [f"Symptom summary — {patient['name']}", f"Symptom: {symptom_label}"]
        if fields["additionalSymptoms"]:
            lines.append("Also mentioned: " + ", ".join(fields["additionalSymptoms"]))
        lines += [f"Onset (patient's words): {fields['onsetReported']}", f"Still present: {fields['stillPresent']}",
                  f"Warning-sign answer: {fields['warningSignsAnswer']} ({fields['warningSignsResult']})"]
        if flags:
            lines.append("Warning signs reported: " + ", ".join(flags))
        lines += [f"Outcome: {outcome}", DISCLAIMER_EN]
    records = state.get("documentation")
    doc = merge_documentation(records, excluded) if records and reviewed else None
    if doc and a["onset"]:
        doc["missing"] = [m for m in doc["missing"] if m not in ("onset", "duration" if doc["timeCombined"] else "")]
    if doc:
        fields["documentation"] = doc
        lines[-1:-1] = _documentation_lines(doc, lang)      # before the disclaimer
    elif records:
        lines[-1:-1] = [DOC_TEXT[lang]["unreviewed"]]
    fields["text"] = "\n".join(lines)
    return fields


# Neutral, non-causal labels (Phase 2). Severity is the patient's own description, never a clinical rating.
DOC_TEXT = {
    "en": {"title": "Documented from the patient's own words (experimental extraction; not a diagnosis)",
           "reported": "Reported symptoms", "onset": "When it started", "duration": "How long it has been happening",
           "time": "When it started / how long it has been happening",
           "severity": "How the patient described it (their words, not a clinical rating)", "about": "about",
           "triggers": "When it happens or changes", "negated": "Said they do not have", "missing": "Not yet stated",
           "words": "Patient's own words",
           "medication": "A medicine was mentioned. Aara does not decide whether a medicine caused a symptom; please ask your doctor.",
           "unreviewed": "Extracted details were not reviewed by the patient, so they were not saved.",
           "review": "From your own words I noted: {items}. Untick anything that is wrong before saving."},
    "hi": {"title": "मरीज़ के अपने शब्दों से दर्ज (प्रायोगिक; निदान नहीं)",
           "reported": "बताए गए लक्षण", "onset": "कब शुरू हुआ", "duration": "कितने समय से हो रहा है",
           "time": "कब शुरू हुआ / कितने समय से हो रहा है",
           "severity": "मरीज़ ने कैसा बताया (उनके शब्द, चिकित्सकीय आकलन नहीं)", "about": "इसके बारे में",
           "triggers": "कब होता है या बदलता है", "negated": "बताया कि यह नहीं है", "missing": "अभी नहीं बताया",
           "words": "मरीज़ के अपने शब्द",
           "medication": "एक दवा का ज़िक्र हुआ। आरा यह तय नहीं करती कि किसी दवा से कोई लक्षण हुआ; कृपया अपने डॉक्टर से पूछें।",
           "unreviewed": "निकाली गई जानकारी मरीज़ ने जाँची नहीं थी, इसलिए सेव नहीं की गई।",
           "review": "आपके अपने शब्दों से मैंने यह लिखा: {items}। सेव करने से पहले जो ग़लत हो, उसका निशान हटा दीजिए।"},
    "ta": {"title": "நோயாளியின் சொந்த வார்த்தைகளிலிருந்து பதிவு (சோதனை; நோய் கண்டறிதல் அல்ல)",
           "reported": "சொன்ன அறிகுறிகள்", "onset": "எப்போது தொடங்கியது", "duration": "எவ்வளவு நாளாக இருக்கிறது",
           "time": "எப்போது தொடங்கியது / எவ்வளவு நாளாக இருக்கிறது",
           "severity": "நோயாளி எப்படி விவரித்தார் (அவர்களின் வார்த்தைகள், மருத்துவ மதிப்பீடு அல்ல)", "about": "இதைப் பற்றி",
           "triggers": "எப்போது வருகிறது அல்லது மாறுகிறது", "negated": "இல்லை என்று சொன்னது", "missing": "இன்னும் சொல்லப்படவில்லை",
           "words": "நோயாளியின் சொந்த வார்த்தைகள்",
           "medication": "ஒரு மருந்து குறிப்பிடப்பட்டது. ஒரு மருந்தால் அறிகுறி வந்ததா என்று ஆரா முடிவு செய்வதில்லை; உங்கள் மருத்துவரிடம் கேளுங்கள்.",
           "unreviewed": "பிரித்தெடுத்த விவரங்களை நோயாளி சரிபார்க்கவில்லை, அதனால் அவை சேமிக்கப்படவில்லை.",
           "review": "உங்கள் சொந்த வார்த்தைகளிலிருந்து நான் குறித்தது: {items}. சேமிப்பதற்கு முன் தவறானதை நீக்குங்கள்."},
}
DOC_FIELD_LABELS = {"onset": {"en": "when it started", "hi": "कब शुरू हुआ", "ta": "எப்போது தொடங்கியது"},
                    "duration": {"en": "how long", "hi": "कितने समय से", "ta": "எவ்வளவு நாளாக"},
                    "severity": {"en": "how it feels", "hi": "कैसा महसूस होता है", "ta": "எப்படி இருக்கிறது"},
                    "triggers": {"en": "when it happens or changes", "hi": "कब होता है या बदलता है", "ta": "எப்போது வருகிறது அல்லது மாறுகிறது"}}


def merge_documentation(records, excluded=()) -> Optional[dict]:
    """Combine validated per-turn documentation. Earlier statements are kept; nothing is inferred; gaps stay gaps.
    Items the patient removed during review (ids from documentation_items) are left out."""
    if not records:
        return None
    excluded = set(excluded)
    out = {"reported": [], "onset": None, "duration": None, "timeCombined": False, "severity": None, "triggers": [],
           "negated": [], "negatedItems": [], "words": [], "notes": [], "missing": [], "providers": []}
    for r in records:
        for item in r.get("reportedSymptoms") or []:
            if item["category"] not in {x["category"] for x in out["reported"]}:
                out["reported"].append(item)
        if not out["onset"] and r.get("onset"):
            out["onset"], out["timeCombined"] = r["onset"], bool(r.get("timeCombined"))
        out["duration"] = out["duration"] or r.get("duration")
        out["severity"] = out["severity"] or r.get("severity")
        out["triggers"] += [t for t in r.get("triggers") or [] if t not in out["triggers"]]
        for n in r.get("negated") or []:
            if n["category"] not in {x["category"] for x in out["negatedItems"]}:
                out["negatedItems"].append(n)
        out["notes"] += [n for n in r.get("notes") or [] if n not in out["notes"]]
        if r.get("text") and r["text"] not in out["words"]:
            out["words"].append(r["text"])
        if r.get("provider") not in out["providers"]:
            out["providers"].append(r.get("provider"))
    out["reported"] = [x for x in out["reported"] if f"reported:{x['category']}" not in excluded]
    out["negatedItems"] = [x for x in out["negatedItems"] if f"negated:{x['category']}" not in excluded]
    out["triggers"] = [t for i, t in enumerate(out["triggers"]) if f"trigger:{i}" not in excluded]
    for key in ("onset", "duration", "severity"):
        if key in excluded:
            out[key] = None
    if out["onset"] is None:
        out["timeCombined"] = False
    out["negated"] = [x["span"] for x in out["negatedItems"]]
    stated = {"onset": bool(out["onset"]), "duration": bool(out["duration"] or out["timeCombined"]),
              "severity": bool(out["severity"]), "triggers": bool(out["triggers"])}
    out["missing"] = [f for f in ("onset", "duration", "severity", "triggers") if not stated[f]]
    return out


def _severity_about(doc: dict) -> Optional[str]:
    category = (doc.get("severity") or {}).get("category")
    return next((r["span"] for r in doc["reported"] if r["category"] == category), None)


def documentation_items(state: dict, lang: str) -> list[dict]:
    """What the patient reviews before saving: each documented field in their own words, with a stable id.
    The symptom the check is about cannot be removed here (declining to save removes everything)."""
    doc = merge_documentation(state.get("documentation"))
    if not doc:
        return []
    h, items = DOC_TEXT[lang], []
    for r in doc["reported"]:
        items.append({"id": f"reported:{r['category']}", "label": h["reported"], "text": r["span"],
                      "removable": r["category"] != state.get("symptom")})
    if doc["onset"]:
        items.append({"id": "onset", "label": h["time" if doc["timeCombined"] else "onset"], "text": doc["onset"], "removable": True})
    if doc["duration"]:
        items.append({"id": "duration", "label": h["duration"], "text": doc["duration"], "removable": True})
    if doc["severity"]:
        about = _severity_about(doc)
        items.append({"id": "severity", "label": h["severity"],
                      "text": doc["severity"]["span"] + (f" ({h['about']}: \"{about}\")" if about else ""), "removable": True})
    for i, t in enumerate(doc["triggers"]):
        items.append({"id": f"trigger:{i}", "label": h["triggers"], "text": t, "removable": True})
    for n in doc["negatedItems"]:
        items.append({"id": f"negated:{n['category']}", "label": h["negated"], "text": n["span"], "removable": True})
    return items


def _review_prefix(state: dict, lang: str) -> str:
    items = documentation_items(state, lang)
    if not items:
        return ""
    return DOC_TEXT[lang]["review"].format(items="; ".join(f"{i['label']}: \"{i['text']}\"" for i in items)) + " "


def _documentation_lines(doc: dict, lang: str) -> list[str]:
    h = DOC_TEXT[lang]
    lines = [h["title"] + ":"]
    if doc["reported"]:
        lines.append(f"  {h['reported']}: " + "; ".join(f'"{r["span"]}"' for r in doc["reported"]))
    if doc["onset"]:
        lines.append(f"  {h['time' if doc['timeCombined'] else 'onset']}: \"{doc['onset']}\"")
    if doc["duration"]:
        lines.append(f"  {h['duration']}: \"{doc['duration']}\"")
    if doc["severity"]:
        about = _severity_about(doc)
        lines.append(f"  {h['severity']}: \"{doc['severity']['span']}\"" + (f" ({h['about']}: \"{about}\")" if about else ""))
    if doc["triggers"]:
        lines.append(f"  {h['triggers']}: " + "; ".join(f'"{t}"' for t in doc["triggers"]))
    if doc["negated"]:
        lines.append(f"  {h['negated']}: " + "; ".join(f'"{n}"' for n in doc["negated"]))
    if doc["missing"]:
        lines.append(f"  {h['missing']}: " + ", ".join(DOC_FIELD_LABELS[m][lang] for m in doc["missing"]))
    if doc["words"]:
        lines.append(f"  {h['words']}: " + " / ".join(f'"{w}"' for w in doc["words"]))
    if "medication_mentioned" in doc["notes"]:
        lines.append(f"  {h['medication']}")
    return lines
