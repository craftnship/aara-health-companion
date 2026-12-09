"""EXPERIMENTAL: evaluate symptom understanding on the bundled SYNTHETIC fixtures only.

  backend/.venv/bin/python scripts/symptom_ai_eval.py            # local rules only (no network, no key)
  AARA_SYMPTOM_PROVIDER=openai AARA_EXPERIMENTAL_SYMPTOM_AI=1 OPENAI_API_KEY=... \\
    backend/.venv/bin/python scripts/symptom_ai_eval.py --live   # one request per non-urgent fixture

Only fixture texts are ever sent. Prints extracted fields, checks against each fixture's expectations, and reports
latency and token usage. The key is never printed. Requires backend/requirements-experimental.txt for --live.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import conversation as conv  # noqa: E402
import symptom_ai as sai  # noqa: E402


def score(result, expect) -> list[str]:
    problems = []
    if set(result.categories()) != set(expect.get("symptoms", [])):
        problems.append(f"symptoms {result.categories()} != {expect.get('symptoms')}")
    negated = [n["category"] for n in result.explicitly_negated_symptoms]
    if sorted(negated) != sorted(expect.get("negated", [])):
        problems.append(f"negated {negated} != {expect.get('negated')}")
    for key, attr in (("onset", "reported_onset"), ("duration", "reported_duration")):
        if expect.get(key) and not getattr(result, attr):
            problems.append(f"{key} missing")
    if expect.get("triggers") and not result.reported_triggers:
        problems.append("triggers missing")
    if expect.get("severity") and (result.reported_severity or {}).get("level") != expect["severity"]:
        problems.append(f"severity {result.reported_severity} != {expect['severity']}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="call the configured external provider (synthetic fixtures only)")
    args = ap.parse_args()
    provider = None
    if args.live:
        provider = sai.create_provider(hosted=False)
        if provider is None:
            print("Live provider not enabled:", sai.settings().reason or "AARA_SYMPTOM_PROVIDER is not openai")
            return 2
        print(f"Live provider: {provider!r}")
    latencies, tokens_in, tokens_out, passed, total = [], [], [], 0, 0
    limiter = sai.RateLimiter(per_minute=60, per_day=100)
    for f in sai.load_fixtures():
        urgent = bool(conv.find_warning_signs(f["text"])[0])
        if f["expect"].get("local_urgent"):
            status = "PASS" if urgent else "FAIL"
            print(f"\n[{f['id']}] local warning sign -> urgent, never sent: {status}")
            passed += status == "PASS"
            total += 1
            continue
        result = sai.understand(f["text"], f["language"], provider=provider, limiter=limiter)
        stats = provider.last_stats if provider else None
        problems = score(result, f["expect"])
        total += 1
        passed += not problems
        print(f"\n[{f['id']}] provider={result.provider}" + (f" outcome={stats.outcome} {stats.latency_ms} ms "
                                                             f"tokens in/out={stats.input_tokens}/{stats.output_tokens}" if stats else ""))
        print("  " + json.dumps({k: v for k, v in result.as_record().items() if k != "supportingSpans"}, ensure_ascii=False))
        print("  " + ("PASS" if not problems else "GAPS: " + "; ".join(problems)))
        if stats and stats.outcome == "ok":
            latencies.append(stats.latency_ms)
            tokens_in.append(stats.input_tokens or 0)
            tokens_out.append(stats.output_tokens or 0)
    print(f"\n{passed}/{total} fixtures matched expectations")
    if latencies:
        print(f"latency ms: median {statistics.median(latencies)}, max {max(latencies)}; "
              f"tokens per call: input ~{round(statistics.mean(tokens_in))}, output ~{round(statistics.mean(tokens_out))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
