"""EXPERIMENTAL: ONE warm-up request before a live demonstration (product-owner approved, Phase 2).

  backend/.venv/bin/python scripts/symptom_ai_warmup.py

What it does:
- Sends exactly ONE request, using the same provider, model, schema, timeout and output-token limit as the app, with
  the bundled NON-URGENT synthetic fixture "en-missing-info" ("I feel dizzy."). No patient data; no retry.
- Saves nothing: it does not touch the database, Health Memory or any conversation.
- Prints the ACTUAL outcome (ok / timeout / unavailable / ...), latency and reported token counts. The API key, the
  request and the response are never printed.

It is NOT a demonstration interaction and it does NOT guarantee the latency of later requests: the idea that the
first request with a new structured-output schema is slower is a hypothesis, not a proven cause.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import conversation as conv  # noqa: E402
import hosting  # noqa: E402
import symptom_ai as sai  # noqa: E402

WARMUP_FIXTURE = "en-missing-info"


def main() -> int:
    if hosting.is_hosted_demo():
        print("Refusing: the experimental provider is never used on the hosted demo.")
        return 2
    try:
        import openai  # noqa: F401
    except ImportError:
        print("The openai SDK is not installed for this Python. Use backend/.venv/bin/python after\n"
              "  backend/.venv/bin/pip install -r backend/requirements-experimental.txt")
        return 2
    provider = sai.create_provider(hosted=False)
    if provider is None:
        print("Experimental provider not enabled:", sai.settings().reason or "set AARA_SYMPTOM_PROVIDER=openai")
        return 2
    text = next(f["text"] for f in sai.load_fixtures() if f["id"] == WARMUP_FIXTURE)
    # Same gates as the app: a bundled synthetic fixture, not urgent, within the request limits.
    assert sai.is_synthetic_fixture(text) and not conv.find_warning_signs(text)[0]
    if not sai.RateLimiter().allow():
        print("Request limit reached; not sending.")
        return 2
    try:
        provider.understand(text, "en-IN")
    except sai.SymptomProviderError:
        pass                                   # the outcome kind is in last_stats; nothing is retried
    stats = provider.last_stats
    print(f"Warm-up (1 request, synthetic fixture '{WARMUP_FIXTURE}', model {provider.model}): outcome={stats.outcome} "
          f"latency_ms={stats.latency_ms} input_tokens={stats.input_tokens} output_tokens={stats.output_tokens}")
    print("Not a demonstration result; it does not guarantee the latency of later requests. Nothing was saved.")
    return 0 if stats.outcome == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
