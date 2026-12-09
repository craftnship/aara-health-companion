# Experimental symptom understanding (Cognitive Layer Phase 1)

**Status:** isolated proof of concept on branch `experiment/symptom-ai`. It is off by default and never enabled on the hosted demo. It is **not** a clinical decision-support system and has had no clinical, privacy, regulatory or vendor-policy review.

## What it does

When enabled, Aara can ask an OpenAI model to turn one symptom message into **documentation fields**:

- reported symptoms
- onset
- duration
- patient-described severity
- triggers
- explicitly denied symptoms
- missing fields
- an allowlisted follow-up prompt id

The existing rule-based conversation, consultation summary and symptom journal use these fields.

| May do | Never does |
|---|---|
| Interpret English, Tamil, Hindi and code-mixed text | Diagnose or give disease probabilities |
| Copy the patient's own words for each field | Say a medicine caused a symptom |
| Keep explicitly denied symptoms | Recommend starting, stopping or changing a medicine, or a dose |
| List what is still missing | Decide urgency |
| Pick a prompt id from a fixed list | Confirm a prescription or a dose |
| | Read the database or take any app action |

The external model only extracts fields; it doesn't write replies. All replies the patient sees or hears still come from Aara's built-in templates. Rephrasing answers with the model is deliberately not part of Phase 1.

## How it is kept safe

1. **Local warning-sign rules run first.** A message with a warning sign gets the existing urgent reply and is never sent anywhere. The model can't suppress, downgrade or override an urgent result.
2. **Verbatim spans only.** The strict JSON schema has no free-text field. Every value is either:
   - text copied exactly from the message, which the server checks is really in the message; or
   - an id from a closed list.

   An invented, paraphrased, contradictory, malformed or out-of-range response is rejected as a whole, and the local rules are used instead.
3. **Re-check.** Reported spans are checked again with the local warning-sign rules. A hit escalates to the urgent reply, so the model can only add caution.
4. **The warning-sign question is always asked** and never uses model output. When nothing is reported, the summary says so. It never says "safe".
5. **Gaps stay gaps.** Missing fields appear in the summary as "Not yet stated", never as "no".
6. **Explicit confirmations are unchanged.** Saving a summary, confirming a dose and confirming a prescription still need the existing explicit actions.

## Privacy gate

The external call happens only when **all** of the following are true:

| Condition | Setting |
|---|---|
| Experimental flag on | `AARA_EXPERIMENTAL_SYMPTOM_AI=1` |
| OpenAI selected | `AARA_SYMPTOM_PROVIDER=openai` |
| Key present on the server | `OPENAI_API_KEY` |
| Not the hosted demo | Hard-coded, with no override (unlike the Gemini guide) |
| Message is a bundled synthetic fixture | Exact match against [backend/fixtures/symptom_ai_fixtures.json](../backend/fixtures/symptom_ai_fixtures.json) |

What gets sent and stored:

- **Sent:** only the fixture text, the fixed instructions and the schema. No name, record, medicine, history, audio or summary.
- **Not kept by OpenAI's response store:** `store=False`. OpenAI's own abuse-monitoring retention still applies.
- **Retries:** none (`max_retries=0`), so each turn makes at most one request.
- **Logs:** only the outcome, latency and token counts. The prompt and response are never logged.

Anything a person types that is not a fixture is processed locally. That includes everything typed in the public demo, which can't be assumed to be synthetic. Processing real patient text would need separate privacy, vendor-policy, regulatory and clinical review.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `AARA_SYMPTOM_PROVIDER` | `local` | `openai` to opt in |
| `AARA_EXPERIMENTAL_SYMPTOM_AI` | unset | must be `1` |
| `OPENAI_API_KEY` | unset | server-side only; never logged, returned or committed |
| `AARA_OPENAI_MODEL` | `gpt-6-luna` | any Responses-API model that supports Structured Outputs |
| `AARA_AI_TIMEOUT_SECONDS` | `6` | shared; clamped to 1–30 s |

Built-in limits:

- message length: 400 characters
- span length: 120 characters
- items per list: 6
- output tokens: 800
- request rate: 6 per minute and 200 per day, per process

The SDK (`openai==3.66.0`) is in `backend/requirements-experimental.txt`. It is **not** in the Docker image, so Aara starts and works without it or a key.

## Evaluate

```bash
backend/.venv/bin/python scripts/symptom_ai_eval.py          # local rules only
AARA_SYMPTOM_PROVIDER=openai AARA_EXPERIMENTAL_SYMPTOM_AI=1 OPENAI_API_KEY=... \
  backend/.venv/bin/python scripts/symptom_ai_eval.py --live  # synthetic fixtures, one request each
```

The script reports, per fixture:

- the extracted fields
- whether they match the fixture's expectations
- latency and token counts

Tests in `backend/tests/test_symptom_ai.py` use a fake OpenAI client. They prove the gating, validation, safety ordering and fallback logic, not live model quality.
