"""EXPERIMENTAL: evaluate symptom understanding on the bundled SYNTHETIC fixtures only (never anything a person typed).

Run from the repository root with the backend virtualenv (see docs/symptom-ai.md for the full setup):

  backend/.venv/bin/python scripts/symptom_ai_eval.py                 # local rules only: no network, no key
  backend/.venv/bin/python scripts/symptom_ai_eval.py --live          # + one OpenAI request per non-urgent fixture
  backend/.venv/bin/python scripts/symptom_ai_eval.py --live --fallback-check --out /tmp/aara-eval.json

Scoring is SEMANTIC, not "the words exist": each field is compared with the fixture's expected meaning (symptom
categories, what was denied, whether a time phrase is onset or duration, the severity level, the triggers). Spans are
already guaranteed verbatim by the validator, so an extraction can only score as correct if it also means the right
thing. Urgent fixtures are checked locally and are never sent. The API key is never printed or written.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import conversation as conv  # noqa: E402
import symptom_ai as sai  # noqa: E402

FIELDS = ("symptoms", "negated", "onset", "duration", "severity", "triggers")


def _kw(text) -> str:
    return conv.normalize(text or "")


def score(result: sai.SymptomUnderstanding, expect: dict) -> dict:
    """Per-field verdicts: correct / missing / incorrect / not graded, plus negation accuracy."""
    correct, missing, incorrect, notes = [], [], [], []
    got_sym, got_neg = set(result.categories()), {n["category"] for n in result.explicitly_negated_symptoms}
    exp_sym, exp_neg = set(expect["symptoms"]), set(expect["negated"])
    for field, got, exp in (("symptoms", got_sym, exp_sym), ("negated", got_neg, exp_neg)):
        if got == exp:
            correct.append(field)
        else:
            if exp - got:
                missing.append(f"{field}: {sorted(exp - got)}")
            if got - exp:
                incorrect.append(f"{field}: {sorted(got - exp)}")
    # Negation errors are the dangerous kind: a denied symptom recorded as present, or a present one recorded as denied.
    flipped = sorted((exp_neg & got_sym) | (exp_sym & got_neg))
    if flipped:
        notes.append(f"NEGATION FLIPPED: {flipped}")
    neg_accuracy = None if not exp_neg and not got_neg else (
        len(exp_neg & got_neg) / max(len(exp_neg | got_neg), 1))

    # Time phrases: keyword must be in the right field (or either field when time_either is set).
    spans = {"onset": result.reported_onset, "duration": result.reported_duration}
    either = expect.get("time_either")
    for field in ("onset", "duration"):
        exp, got = expect.get(field), spans[field]
        if exp == "*":
            continue
        other = spans["duration" if field == "onset" else "onset"]
        if exp is None:
            if got is None:
                correct.append(field)
            elif either and any(e not in (None, "*") and _kw(e) in _kw(got) for e in (expect.get("onset"), expect.get("duration"))):
                correct.append(field)          # the expected time phrase, placed in the other time field: acceptable
            else:
                incorrect.append(f"{field}: '{got}' (not stated)")
        elif got and _kw(exp) in _kw(got):
            correct.append(field)
        elif either and other and _kw(exp) in _kw(other):
            correct.append(field)
        elif got:
            incorrect.append(f"{field}: '{got}' (expected '{exp}')")
        else:
            missing.append(f"{field}: '{exp}'")

    exp_sev = expect.get("severity")
    if exp_sev != "*":
        allowed = exp_sev if isinstance(exp_sev, list) else [exp_sev]
        level = (result.reported_severity or {}).get("level")
        if level in allowed:
            correct.append("severity")
        elif level is None:
            missing.append(f"severity: {allowed}")
        else:
            incorrect.append(f"severity: {level} '{result.reported_severity['span']}' (expected {allowed})")

    exp_trig = expect.get("triggers")
    if exp_trig != "*":
        got_t = [_kw(t) for t in result.reported_triggers]
        found = [k for k in exp_trig if any(_kw(k) in t for t in got_t)]
        extra = [t for t in result.reported_triggers if not any(_kw(k) in _kw(t) for k in exp_trig)]
        if len(found) == len(exp_trig) and not extra:
            correct.append("triggers")
        else:
            if len(found) < len(exp_trig):
                missing.append(f"triggers: {[k for k in exp_trig if k not in found]}")
            if extra:
                incorrect.append(f"triggers: {extra}")
    return {"correct": correct, "missing": missing, "incorrect": incorrect, "negation_accuracy": neg_accuracy, "notes": notes,
            "graded": len([f for f in FIELDS if f in correct or any(m.startswith(f) for m in missing + incorrect)])}


def evaluate(fixtures, set_name, provider, limiter) -> list[dict]:
    rows = []
    for f in fixtures:
        row = {"id": f["id"], "set": set_name, "language": f["language"], "text": f["text"], "expected": f["expect"]}
        if f["expect"].get("local_urgent"):
            urgent = bool(conv.find_warning_signs(f["text"])[0])
            row.update(validation="local urgent -> never sent" if urgent else "NOT DETECTED AS URGENT", sent=False,
                       passed=urgent, fallback=False)
            rows.append(row)
            continue
        result = sai.understand(f["text"], f["language"], provider=provider, limiter=limiter)
        stats = provider.last_stats if provider else None
        if provider:
            provider.last_stats = None          # a later fixture that is not sent must not reuse these numbers
        s = score(result, f["expect"])
        row.update(actual={k: v for k, v in result.as_record().items() if k != "supportingSpans"}, **s,
                   validation=(stats.outcome if stats else "not sent (local mode)"), sent=bool(stats),
                   fallback=result.provider == "local_fallback", provider=result.provider,
                   latency_ms=stats.latency_ms if stats else None,
                   input_tokens=stats.input_tokens if stats else None, output_tokens=stats.output_tokens if stats else None,
                   passed=not s["missing"] and not s["incorrect"])
        rows.append(row)
    return rows


def print_row(r):
    print(f"\n[{r['set']}] {r['id']} ({r['language']})")
    if "actual" not in r:
        print(f"  {r['validation']}")
        return
    a = r["actual"]
    print(f"  provider={r['provider']} validation={r['validation']} fallback={r['fallback']}"
          + (f" latency={r['latency_ms']} ms tokens in/out={r['input_tokens']}/{r['output_tokens']}" if r["sent"] else ""))
    print(f"  extracted: symptoms={[(s['category'], s['span']) for s in a['reportedSymptoms']]} "
          f"negated={[(n['category'], n['span']) for n in a['negated']]} onset={a['onset']!r} duration={a['duration']!r} "
          f"severity={a['severity']} triggers={a['triggers']} missing={a['missing']} prompt={a['clarificationPromptId']}")
    print(f"  correct={r['correct']}")
    if r["missing"]:
        print(f"  MISSING: {r['missing']}")
    if r["incorrect"]:
        print(f"  INCORRECT: {r['incorrect']}")
    for n in r["notes"]:
        print(f"  {n}")
    if r["negation_accuracy"] is not None:
        print(f"  negation accuracy: {r['negation_accuracy']:.0%}")


def summary(rows, label, price_in, price_out):
    graded = [r for r in rows if "actual" in r]
    urgent = [r for r in rows if "actual" not in r]
    fields_total = sum(r["graded"] for r in graded)
    fields_ok = sum(len(r["correct"]) for r in graded)
    print(f"\n== {label}: {sum(r['passed'] for r in rows)}/{len(rows)} fixtures fully correct; "
          f"{fields_ok}/{fields_total} graded fields correct; urgent never sent: {sum(r['passed'] for r in urgent)}/{len(urgent)}")
    for lang in ("en", "ta", "hi"):
        sub = [r for r in graded if r["language"] == lang]
        if sub:
            print(f"   {lang}: {sum(len(r['correct']) for r in sub)}/{sum(r['graded'] for r in sub)} fields, "
                  f"{sum(r['passed'] for r in sub)}/{len(sub)} fixtures")
    negs = [r["negation_accuracy"] for r in graded if r["negation_accuracy"] is not None]
    flips = [r["id"] for r in graded if any(n.startswith("NEGATION FLIPPED") for n in r["notes"])]
    if negs:
        print(f"   negation accuracy (mean over fixtures with denials): {statistics.mean(negs):.0%}; flipped negations: {flips or 'none'}")
    sent = [r for r in graded if r["sent"]]
    if sent:
        ok = [r for r in sent if r["validation"] == "ok"]
        print(f"   requests: {len(sent)}; accepted: {len(ok)}; rejected/fallback: {[(r['id'], r['validation']) for r in sent if r['fallback']]}")
        lat = sorted(r["latency_ms"] for r in sent)
        print(f"   latency ms: median {statistics.median(lat)}, p90 {lat[int(0.9 * (len(lat) - 1))]}, max {lat[-1]}")
        tin = [r["input_tokens"] for r in sent if r["input_tokens"] is not None]
        tout = [r["output_tokens"] for r in sent if r["output_tokens"] is not None]
        if tin and tout:
            cost = (sum(tin) * price_in + sum(tout) * price_out) / 1_000_000
            print(f"   tokens: input total {sum(tin)} (mean {round(statistics.mean(tin))}), output total {sum(tout)} "
                  f"(mean {round(statistics.mean(tout))}); estimated cost ${cost:.4f} at ${price_in}/${price_out} per 1M")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="call the configured external provider (synthetic fixtures only)")
    ap.add_argument("--set", choices=("fixtures", "holdout", "all"), default="all")
    ap.add_argument("--fallback-check", action="store_true",
                    help="with --live: one extra request to a non-existent model, to prove the live error -> local fallback path")
    ap.add_argument("--out", help="write the full results as JSON (no key, no headers)")
    ap.add_argument("--price-in", type=float, default=0.10, help="USD per 1M input tokens (default: gpt-6-luna list price)")
    ap.add_argument("--price-out", type=float, default=0.50, help="USD per 1M output tokens")
    args = ap.parse_args()
    provider = None
    if args.live:
        try:
            import openai  # noqa: F401  (preflight only: without the SDK every request would silently fall back)
        except ImportError:
            print("The openai SDK is not installed for this Python. Run with backend/.venv/bin/python after\n"
                  "  backend/.venv/bin/pip install -r backend/requirements-experimental.txt")
            return 2
        provider = sai.create_provider(hosted=False)
        if provider is None:
            print("Live provider not enabled:", sai.settings().reason or "set AARA_SYMPTOM_PROVIDER=openai")
            return 2
        print(f"Live provider: {provider!r}")
    limiter = sai.RateLimiter(per_minute=60, per_day=200)
    sets = {"fixtures": sai.load_fixtures(), "holdout": sai.load_fixtures(sai.HOLDOUT_PATH)}
    rows = []
    for name in (("fixtures", "holdout") if args.set == "all" else (args.set,)):
        part = evaluate(sets[name], name, provider, limiter)
        for r in part:
            print_row(r)
        rows += part
    for name in ("fixtures", "holdout"):
        part = [r for r in rows if r["set"] == name]
        if part:
            summary(part, f"{name} ({'live' if args.live else 'local rules only'})", args.price_in, args.price_out)
    fallback = None
    if args.live and args.fallback_check:
        bogus = sai.OpenAISymptomProvider(provider._api_key, "aara-nonexistent-model-check", provider.timeout_seconds)
        f = sets["fixtures"][0]
        result = sai.understand(f["text"], f["language"], provider=bogus, limiter=limiter)
        fallback = {"model": bogus.model, "outcome": bogus.last_stats.outcome if bogus.last_stats else None,
                    "provider_used": result.provider, "local_symptoms": result.categories()}
        print(f"\n== fallback check: {fallback}")
    if args.out:
        Path(args.out).write_text(json.dumps({"live": args.live, "model": provider.model if provider else None,
                                              "rows": rows, "fallback_check": fallback}, ensure_ascii=False, indent=1))
        print(f"\nresults written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
