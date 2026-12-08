"""Sprint 3: spoken / code-mixed phrase coverage and safe medication-name clarification.

Everything here is deterministic and local. Patterns are matched on conversation.normalize()d text
(lower-cased, Devanagari nukta removed), so Tamil, Hindi, English and mixed phrases such as
"Metformin எப்போ சாப்பிடணும்?" or "मेरी prescription दिखाओ" are recognised without rewriting the patient's words.

Medication names are NEVER substituted. An uncertain or modified name ("metphormin", "மெட்ஃபார்மின்",
"Metformin SR", "Metformin 850 mg") only produces a clarification that shows what was heard and offers the
recorded medicines as explicit choices. Strengths, doses and schedules are never changed by a correction.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

import conversation as conv

# --------------------------------------------------------------------------
# Phrase patterns (documented in docs/voice.md)
# --------------------------------------------------------------------------

REPEAT = [r"\brepeat\b", r"\bsay\s+(?:that|it)\s+again\b", r"\bone\s+more\s+time\b", r"\bagain\s+please\b",
          r"மறுபடி(?:யும்)?", r"திரும்ப\s*(?:சொல்|சொல்லு)", r"इसे\s*दोहरा", r"दोबारा\s*(?:बता|बोल)", r"फिर\s*से\s*(?:बता|बोल|कह)", r"\bphir\s*se\b"]
OTHER = [r"\b(?:what\s+about\s+)?the\s+other\s+(?:one|medicine|tablet|pill)\b", r"\banother\s+(?:one|medicine|tablet)\b",
         r"இன்னொரு\s*(?:மாத்திரை|மருந்து|tablet|medicine)?", r"மற்ற(?:\s*|ொரு\s*)(?:மாத்திரை|மருந்து)", r"दूसरी\s*(?:वाली|दवा|दवाई|गोली|medicine)",
         r"दूसरा\s*(?:वाला)?", r"और\s*(?:कौन\s*सी|दूसरी)"]
SUMMARY_EXTRA = [r"\bread\s+(?:me\s+)?(?:my\s+)?(?:doctor(?:'s)?\s+)?summary\b", r"\bsummari[sz]e\s+(?:my\s+)?(?:recent\s+)?(?:records|health|information)\b",
                 r"\bdoctor\s+summary\b", r"\bconsultation\s+summary\b",
                 r"summary\s*(?:தயார்|படி|காட்டு|சொல்)", r"(?:டாக்டர்|மருத்துவர்)\w*\s*(?:க்கான|க்கு)?\s*(?:summary|சுருக்கம்)",
                 r"summary\s*(?:बना|बता|सुना|पढ़|पढ)", r"डॉक्टर\s*के\s*लिए\s*(?:मेरी\s*)?(?:जानकारी|सारांश|summary)"]
HISTORY_EXTRA = [r"change\s*(?:பண்ண|செய்த|ஆச்சு|ஆனது)", r"எப்போ\s*change", r"(?:कब|kab)\s*change", r"change\s*(?:किया|हुआ|हुई)"]
NAV_VERBS_EXTRA = [r"\bshow\s+(?:me\s+)?my\b", r"\bopen\s+my\b"]
# Prescription-review assistance (reads stored extraction/review records; never applies anything).
RX_REVIEW = {
    "fields": [r"\bwhich\s+(?:fields?|lines?|details?)\s+(?:need|needs|require)s?\s+(?:review|checking)\b", r"\bwhat\s+(?:is|are)\s+missing\b",
               r"\bneeds?\s+review\b", r"எது\s*(?:சரிபார்க்க|review)", r"எந்த\s*வரி\S*\s*சரிபார்", r"किन\s*लाइन", r"जाँच\s*बाक", r"என்ன\s*(?:தகவல்)?\s*இல்லை", r"क्या\s*(?:जाँच|review)", r"क्या\s*छूट"],
    "changes": [r"\bwhat\s+(?:has|have)\s+changed\b", r"\bwhat\s+(?:does|did)\s+(?:this|the)\s+prescription\s+change\b",
                r"\bchanges?\s+(?:in|on)\s+(?:this|the|my)\s+prescription\b",
                r"prescription\S*\s*(?:ல|இல்)?\s*என்ன\s*மா(?:ற்றம்|த்தம்)", r"மருந்துச்சீட்டில்\s*என்ன\s*மாற்றம்",
                r"prescription\s*(?:में|मे)\s*क्या\s*बदल", r"पर्चे\s*(?:में|मे)\s*क्या\s*बदल"],
    "read": [r"\bread\s+(?:this|the|my)\s+prescription\b", r"\bread\s+(?:the\s+)?extracted\s+(?:medicines|lines|items)\b",
             r"\bread\s+(?:it|this)\s+(?:out|aloud)\b", r"prescription\S*\s*(?:ஐ|யை)?\s*படி", r"(?:मेरा|ये|यह)?\s*prescription\s*(?:पढ़|पढ|सुना)", r"पर्चा\s*(?:पढ़|पढ|सुना)"],
    "next": [r"\b(?:show|read)\s+(?:me\s+)?the\s+next\s+(?:medicine|line|item)\b", r"\bnext\s+line\b", r"அடுத்த\s*(?:வரி|line)", r"अगली\s*(?:लाइन|line)"],
}

# --------------------------------------------------------------------------
# Medication-name clarification
# --------------------------------------------------------------------------

# Native-script spellings of the synthetic patient's medicine names, used ONLY to offer a clarification
# ("did you mean …?"); they are never treated as an exact match.
SCRIPT_SPELLINGS = {
    "metformin": ["மெட்ஃபார்மின்", "மெட்பார்மின்", "மெட்ஃபோர்மின்", "மெட்போர்மின்", "मेटफॉर्मिन", "मेटफार्मिन", "मेटफोर्मिन", "मेटफॉमिन"],
    "amlodipine": ["அம்லோடிபைன்", "அம்லோடிபின்", "அம்லோடிப்பின்", "एम्लोडिपिन", "अम्लोडिपिन", "एम्लोडिपीन", "एमलोडिपिन"],
    "atorvastatin": ["அடோர்வாஸ்டாடின்", "அட்டோர்வாஸ்டாடின்", "அடோர்வாஸ்டேட்டின்", "एटोरवास्टेटिन", "अटोरवास्टेटिन", "एटोरवास्टाटिन"],
    "pantoprazole": ["பான்டோபிரசோல்", "பேண்டோபிரசோல்", "பான்டோப்ரசோல்", "पैंटोप्राजोल", "पेंटोप्राजोल", "पैंटोप्राज़ोल"],
}
# A modified-release or variant marker next to a recorded name means a possibly different product.
MODIFIERS = r"(?:sr|xr|er|cr|dr|od|xl|la|mr|extended(?:[\s-]release)?|sustained(?:[\s-]release)?|slow[\s-]release|retard|forte|plus)"
STRENGTH = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|g|ml|iu)\b", re.I)
STOP_TOKENS = {"when", "should", "what", "about", "medicine", "tablet", "tablets", "take", "taking", "which", "today", "where",
               "there", "these", "those", "other", "changed", "change", "summary", "doctor", "prescription", "profile", "please",
               "remind", "again", "dinner", "lunch", "breakfast", "morning", "evening", "night", "health", "record", "records"}


def any_match(patterns: list[str], t: str) -> bool:
    return any(re.search(p, t) for p in patterns)


def review_kind(t: str) -> Optional[str]:
    for kind, pats in RX_REVIEW.items():
        if any_match(pats, t):
            return kind
    return None


def _distance(a: str, b: str, limit: int = 2) -> int:
    """Levenshtein distance, stopping early once it exceeds `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def _tokens(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z\-]{4,}|[஀-௿]{4,}|[ऀ-ॿ]{4,}", t)]


@lru_cache(maxsize=None)
def _spellings(name: str) -> tuple[str, ...]:
    return tuple(conv.normalize(x) for x in SCRIPT_SPELLINGS.get(name, []))


def uncertain_medicine(t: str, meds: list[dict]) -> Optional[dict]:
    """A word that sounds like, but is not exactly, a recorded medicine name.
    Returns {"heard": word, "candidates": [med, ...]} for a clarification, or None."""
    names = {m["name"].lower(): m for m in meds}
    words = set(re.findall(r"[a-z]+", t))
    if names.keys() & words:
        return None                                   # an exact recorded name is present: nothing uncertain
    hits: dict[str, dict] = {}
    heard = None
    for tok in _tokens(t):
        if tok in STOP_TOKENS:
            continue
        for name, med in names.items():
            spellings = _spellings(name)
            close = (tok[0] == name[0] and len(tok) >= 5 and _distance(tok, name) <= 2) or tok in spellings \
                or any(_distance(tok, s) <= 1 for s in spellings if len(s) >= 6)
            if close:
                hits[med["id"]] = med
                heard = heard or tok
    return {"heard": heard, "candidates": list(hits.values())} if hits else None


def modified_name(t: str, med: dict) -> Optional[str]:
    """'Metformin SR' when the record says 'Metformin': return the marker so Aara asks instead of assuming."""
    name = re.escape(med["name"].lower())
    m = re.search(rf"\b{name}[\s-]+({MODIFIERS})\b", t)
    if m and not re.search(rf"\b{MODIFIERS}\b", med["name"].lower()):
        return m.group(1)
    return None


def strength_mismatch(t: str, med: dict) -> Optional[str]:
    """A spoken strength that differs from the recorded one (e.g. '850 mg' vs recorded '500 mg')."""
    said = [f"{float(n):g} {u.lower()}" for n, u in STRENGTH.findall(t)]
    rec = STRENGTH.findall(med.get("strength") or "")
    recorded = {f"{float(n):g} {u.lower()}" for n, u in rec}
    for s in said:
        if recorded and s not in recorded:
            return s
    return None
