"""Deterministic extraction of candidate medication fields from prescription text.

Rules (see Sprint 2 spec, S2-03):
- A field is filled only when it is explicitly printed; otherwise it stays None.
- An exact administration time is set ONLY from a printed clock time ("8:30 PM", "20:30"). A frequency such as
  "once daily" or "at night" is kept as text and never converted into a time.
- Nothing is derived from drug-label information.
- Every candidate keeps the original line it came from (and its page) as provenance.
- Uncertain or conflicting values are flagged for patient review; candidates never touch the active schedule.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Optional

MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}

_FORMS = {
    "tab": "tablet", "tab.": "tablet", "tablet": "tablet", "tabs": "tablet",
    "cap": "capsule", "cap.": "capsule", "capsule": "capsule",
    "syp": "syrup", "syp.": "syrup", "syrup": "syrup", "susp": "suspension", "susp.": "suspension",
    "inj": "injection", "inj.": "injection", "injection": "injection",
}
_UNIT = r"(?:mg|mcg|µg|g|ml|mL|IU|iu|units?)"
_LINE = re.compile(
    r"^\s*(?:(?P<num>\d{1,2})[.)]\s*)?"
    r"(?:(?P<form>tab\.?|tablet|tabs|cap\.?|capsule|syp\.?|syrup|susp\.?|inj\.?|injection)\s+)?"
    r"(?P<name>[A-Za-z][A-Za-z0-9\-]*(?:\s+(?!\d)[A-Za-z][A-Za-z0-9\-]*){0,3}?)"
    r"(?:\s*\((?:generic\s*:\s*)?(?P<generic>[A-Za-z][A-Za-z \-]{1,40})\))?"
    r"\s+(?P<strength>\d+(?:\.\d+)?\s*" + _UNIT + r")\b(?P<rest>.*)$", re.IGNORECASE)
_DOSE = re.compile(r"^\s*(?:take\s+)?(?P<v>(?:\d+(?:\.\d+)?|half|one|two|1/2)\s*(?:tablets?|tabs?|capsules?|caps?|ml|puffs?|units?|drops?))\b", re.I)
_ROUTE = re.compile(r"\b(oral(?:ly)?|by mouth|p\.?o\.?|sublingual|topical|subcutaneous|intramuscular|inhaled)\b", re.I)
_FREQ = re.compile(r"\b(once daily|once a day|twice daily|twice a day|thrice daily|three times (?:a day|daily)|four times (?:a day|daily)|"
                   r"every \d+ hours|daily|od|bd|bid|tds|tid|qid|hs|at night|at bedtime|weekly|as needed|sos|prn)\b", re.I)
_DURATION = re.compile(r"\b(?:for\s+|x\s*)?(\d+\s*(?:days?|weeks?|months?))\b", re.I)
_CLOCK = re.compile(r"\b(?P<h>[01]?\d|2[0-3])(?:[:.](?P<m>[0-5]\d))?\s*(?P<ap>a\.?m\.?|p\.?m\.?)(?![a-z])|\b(?P<h24>[01]\d|2[0-3]):(?P<m24>[0-5]\d)\b", re.I)
_MEAL = re.compile(r"\b((?:before|after|with)\s+(?:breakfast|lunch|dinner|food|meals?|supper)|empty stomach|in the morning|in the evening|"
                   r"at night|at bedtime)\b", re.I)
_ILLEGIBLE = re.compile(r"\b(not legible|illegible|unclear|unreadable|\?\?)\b", re.I)
_STOP = re.compile(r"\b(stop|discontinue[d]?|discontinuation)\b", re.I)
_DATE_NUM = re.compile(r"\b(?:date|dated)\s*[:\-]?\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", re.I)
_DATE_TXT = re.compile(r"\b(?:date|dated)\s*[:\-]?\s*(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})\b", re.I)
_DATE_ISO = re.compile(r"\b(?:date|dated)\s*[:\-]?\s*(\d{4})-(\d{2})-(\d{2})\b", re.I)
_PRESCRIBER = re.compile(r"^\s*(?:prescriber|prescribed by|doctor|consultant)\s*[:\-]\s*(?P<v>.{3,120}?)\s*$", re.I | re.M)
_NOT_MED = re.compile(r"^(patient|age|date|notes?|prescriber|doctor|review|clinic|address|phone|signature|synthetic|fictional)\b", re.I)

FIELDS = ("name", "generic_name", "strength", "formulation", "dose", "route", "frequency", "timing", "time", "duration", "instruction")
# Fields the medication schedule needs before a line can be applied.
REQUIRED = ("name", "strength", "time")


@dataclass
class Candidate:
    original_text: str
    source_page: int
    name: Optional[str] = None
    generic_name: Optional[str] = None
    strength: Optional[str] = None
    formulation: Optional[str] = None
    dose: Optional[str] = None
    route: Optional[str] = None
    frequency: Optional[str] = None
    timing: Optional[str] = None       # the timing text exactly as printed
    time: Optional[str] = None         # HH:MM, only from an explicit printed clock time
    duration: Optional[str] = None
    instruction: Optional[str] = None  # meal / time-of-day wording as printed (e.g. "after dinner")
    stop: bool = False                 # the line explicitly says stop / discontinue
    flags: list[str] = field(default_factory=list)

    def missing(self) -> list[str]:
        return [f for f in REQUIRED if not getattr(self, f)]

    def as_dict(self) -> dict:
        d = asdict(self)
        d["missing"] = self.missing() if not self.stop else []
        return d


@dataclass
class Extraction:
    prescribed_date: Optional[str]
    prescriber: Optional[str]
    candidates: list[Candidate]
    notes: list[str]


def _iso_date(text: str) -> Optional[str]:
    m = _DATE_ISO.search(text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = _DATE_NUM.search(text)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))   # Indian prescriptions: day/month/year
        else:
            m = _DATE_TXT.search(text)
            if not m or m.group(2).lower()[:3] not in MONTHS:
                return None
            d, mo, y = int(m.group(1)), MONTHS[m.group(2).lower()[:3]], int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 1900 <= y <= 2100):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _clock(m: re.Match) -> str:
    if m.group("h24"):
        return f"{int(m.group('h24')):02d}:{m.group('m24')}"
    h, mins, ap = int(m.group("h")), int(m.group("m") or 0), m.group("ap").lower().replace(".", "")
    if not 1 <= h <= 12:
        raise ValueError("bad 12-hour clock")
    h = (h % 12) + (12 if ap == "pm" else 0)
    return f"{h:02d}:{mins:02d}"


def _segments(rest: str) -> list[str]:
    return [s.strip(" .;,") for s in re.split(r"\s+[-–—]\s+|;|,|\|", rest) if s.strip(" .;,-–—")]


def parse_line(line: str, page: int) -> Optional[Candidate]:
    text = re.sub(r"\s+", " ", line).strip()
    if not text or _NOT_MED.match(re.sub(r"^\d{1,2}[.)]\s*", "", text)):
        return None
    m = _LINE.match(text)
    if not m:
        return None
    c = Candidate(original_text=text, source_page=page)
    c.name = m.group("name").strip()
    c.generic_name = m.group("generic").strip() if m.group("generic") else None
    c.strength = re.sub(r"\s+", " ", re.sub(r"(\d)\s*([A-Za-zµ])", r"\1 \2", m.group("strength"))).strip()
    c.formulation = _FORMS.get((m.group("form") or "").lower())
    rest = m.group("rest")
    c.stop = bool(_STOP.search(rest))
    timing_bits, leftovers = [], []
    for seg in _segments(rest):
        handled = False
        dm = _DOSE.match(seg)
        if dm and not c.dose:
            c.dose, handled = dm.group("v"), True
        rm = _ROUTE.search(seg)
        if rm and not c.route:
            c.route, handled = rm.group(1).lower(), True
        fm = _FREQ.search(seg)
        if fm and not c.frequency:
            c.frequency, handled = fm.group(1).lower(), True
        du = _DURATION.search(seg)
        if du and not _CLOCK.search(seg) and not c.duration:
            c.duration, handled = du.group(1), True
        if _CLOCK.search(seg) or _MEAL.search(seg) or _ILLEGIBLE.search(seg):
            # Keep the timing text exactly as printed, minus a frequency already captured from the same segment.
            timing_text = _FREQ.sub("", seg, count=1).strip(" -,") if fm else seg
            timing_bits.append(timing_text or seg)
            handled = True
        if not handled and not _STOP.fullmatch(seg):
            leftovers.append(seg)
    timing = "; ".join(t for t in timing_bits if t)
    c.timing = timing or None
    clocks = []
    for cm in _CLOCK.finditer(timing):
        try:
            clocks.append(_clock(cm))
        except ValueError:
            c.flags.append("unreadable_time")
    meal = _MEAL.search(timing)
    if meal and meal.group(1).lower() not in (c.frequency or ""):
        c.instruction = meal.group(1)[0].upper() + meal.group(1)[1:].lower()
    if leftovers:
        extra = "; ".join(leftovers)
        c.instruction = f"{c.instruction}; {extra}" if c.instruction else extra
    if _ILLEGIBLE.search(timing):
        c.flags.append("timing_illegible")
    if len(set(clocks)) == 1:
        c.time = clocks[0]
    elif len(set(clocks)) > 1:
        c.flags.append("multiple_times")      # one schedule entry cannot hold several times: patient must review
    if c.time and c.frequency and re.search(r"twice|thrice|three|four|bd|bid|tds|tid|qid|every \d+ hours", c.frequency):
        c.flags.append("frequency_time_conflict")
        c.time = None
    if not c.time and not c.stop and "timing_illegible" not in c.flags and "multiple_times" not in c.flags:
        c.flags.append("no_explicit_time")    # e.g. "once daily" alone: never converted to a clock time
    if c.stop:
        c.flags.append("explicit_stop")
    return c


def parse(pages: list[str]) -> Extraction:
    full = "\n".join(pages)
    date = _iso_date(full)
    pm = _PRESCRIBER.search(full)
    candidates, notes = [], []
    for page_no, page in enumerate(pages, start=1):
        for line in page.splitlines():
            c = parse_line(line, page_no)
            if c:
                candidates.append(c)
            elif re.match(r"^\s*notes?\s*[:\-]", line, re.I):
                notes.append(line.strip())
    return Extraction(prescribed_date=date, prescriber=pm.group("v").strip() if pm else None, candidates=candidates, notes=notes)
