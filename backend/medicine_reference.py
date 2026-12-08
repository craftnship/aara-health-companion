"""Curated, source-linked medicine reference (demonstration content pending clinical review).

Matching is deliberately strict (S2-07):
- exact generic name, a listed salt variant (e.g. "metformin hydrochloride"), or a VERIFIED brand alias;
- no fuzzy or partial matching for safety-sensitive information;
- the recorded formulation must be applicable (e.g. metformin extended-release is not covered by an IR label);
- a recorded strength that the label does not list means the reference is not applied.
Anything else falls back to "no verified reference" — never to invented information.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

DATA = Path(__file__).resolve().parent / "data" / "medicine_reference.json"

MATCHED, UNKNOWN, FORMULATION_NA, STRENGTH_NA = "matched", "unknown", "formulation_not_applicable", "strength_not_listed"
# Sprint 3 correction: the recorded form is unspecified, or only compatible (e.g. a plain "tablet" for a delayed-release label).
# The reference may be shown only as conditional information about the label's own formulation.
CONDITIONAL = "conditional_formulation"
USABLE = (MATCHED, CONDITIONAL)


@lru_cache(maxsize=1)
def catalog() -> dict:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    required = ("reference_id", "generic_name", "documented_adverse_reactions", "source_url", "source_section", "retrieved_date", "review_status")
    for e in data["entries"]:
        missing = [k for k in required if not e.get(k)]
        if missing or not e["source_url"].startswith("https://dailymed.nlm.nih.gov/"):
            raise ValueError(f"invalid reference entry {e.get('reference_id')}: {missing}")
    return data


def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _keys(entry) -> set[str]:
    return {_norm(entry["generic_name"])} | {_norm(v) for v in entry.get("name_variants", [])} \
        | {_norm(b) for b in entry.get("verified_brand_aliases", [])}


def _strength(s: Optional[str]) -> str:
    return re.sub(r"\s+", "", _norm(s))


@dataclass
class Lookup:
    status: str
    entry: Optional[dict] = None
    reason: Optional[str] = None


def lookup(name: Optional[str], *, generic_name: Optional[str] = None, formulation: Optional[str] = None,
           strength: Optional[str] = None) -> Lookup:
    """Resolve a recorded medicine to a reference entry, or explain why none applies."""
    candidates = {_norm(name), _norm(generic_name)} - {""}
    if not candidates:
        return Lookup(UNKNOWN, reason="no_name")
    for entry in catalog()["entries"]:
        keys = _keys(entry)
        hit = next((c for c in candidates if c in keys), None)
        if not hit:
            # A modified-release marker next to the generic name ("Metformin XR") is a different product.
            words = {w for c in candidates for w in c.split()}
            base = next((c for c in candidates if c.split()[0] in keys), None)
            markers = set(entry.get("not_applicable_markers", []))
            if base and words & markers:
                return Lookup(FORMULATION_NA, entry, reason="modified_release_not_covered")
            continue
        form = _norm(formulation)
        if form in entry["applicable_formulations"]:
            status, reason = MATCHED, None
        elif not form:
            status, reason = CONDITIONAL, "formulation_unspecified"
        elif form in entry.get("conditional_formulations", []):
            status, reason = CONDITIONAL, f"formulation '{formulation}' is not confirmed to be {entry['formulation']}"
        else:
            return Lookup(FORMULATION_NA, entry, reason=f"formulation '{formulation}' not covered")
        if strength and _strength(strength) not in {_strength(s) for s in entry["applicable_strengths"]}:
            return Lookup(STRENGTH_NA, entry, reason=f"strength '{strength}' not listed on this label")
        return Lookup(status, entry, reason=reason)
    return Lookup(UNKNOWN, reason="not_in_catalog")


def find_in_text(text: str) -> Optional[dict]:
    """A catalog medicine named in free text (exact word match on generic name, salt variant or verified brand)."""
    t = f" {_norm(text)} "
    for entry in catalog()["entries"]:
        for key in sorted(_keys(entry), key=len, reverse=True):
            if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", t):
                return entry
    return None


def public(entry: dict) -> dict:
    keys = ("reference_id", "generic_name", "verified_brand_aliases", "formulation", "applicable_formulations", "conditional_formulations", "formulation_note",
            "applicable_strengths", "source_market", "source_label_title", "documented_adverse_reactions", "relevant_published_warnings",
            "source_url", "source_section", "source_revision_date", "retrieved_date", "review_status")
    return {k: entry.get(k) for k in keys}
