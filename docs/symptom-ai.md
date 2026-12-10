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
3. **Semantic checks.** Words can be copied exactly and still be misread, so the server also rejects three clear conflicts:
   - a symptom reported as present when a negation sits right next to it ("no fever", "காய்ச்சல் இல்லை", "उल्टी नहीं");
   - a symptom marked as denied with no negation nearby;
   - a severity level that contradicts the patient's own word (for example "हल्का" marked severe).

   These checks are deliberately narrow and catch clear conflicts only. The evaluation measures the rest.
4. **Re-check.** Reported spans are checked again with the local warning-sign rules. A hit escalates to the urgent reply, so the model can only add caution. This runs before the semantic checks, so a possible warning sign is never thrown away as a misreading.
5. **The warning-sign question is always asked** and never uses model output. When nothing is reported, the summary says so. It never says "safe".
6. **Gaps stay gaps.** Missing fields appear in the summary as "Not yet stated", never as "no".
7. **Explicit confirmations are unchanged.** Saving a summary, confirming a dose and confirming a prescription still need the existing explicit actions.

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

Two synthetic sets:

| File | Items | Purpose |
|---|---|---|
| `backend/fixtures/symptom_ai_fixtures.json` | 16 (2 urgent) | Used while writing the prompt |
| `backend/fixtures/symptom_ai_holdout.json` | 9 (1 urgent) | Independent holdout, written after the prompt was fixed. It must not be used to tune the prompt; if a holdout result prompts a change, write a fresh holdout. |

Both sets are the only texts the gate lets through. Urgent items are checked locally and never sent.

Scoring is **semantic**. The validator already guarantees that spans are verbatim, so the evaluation checks meaning instead:
- the symptom categories;
- what was denied (a flipped negation is flagged separately);
- whether a time phrase is the onset or the duration;
- the severity level;
- the triggers.

Words that exist in the message but are misclassified count as **incorrect**.

### Live run (product owner, local machine only)

Run these from the repository root. The backend virtualenv is required: the system `python` has no `openai` package, and the script stops if the SDK is missing.

```bash
cd /workspaces/aara-health-companion
git switch experiment/symptom-ai                     # working tree must be clean
backend/.venv/bin/pip install -r backend/requirements-experimental.txt
read -rs OPENAI_API_KEY && export OPENAI_API_KEY     # paste the key; not echoed, not saved in shell history
export AARA_SYMPTOM_PROVIDER=openai AARA_EXPERIMENTAL_SYMPTOM_AI=1 AARA_OPENAI_MODEL=gpt-6-luna
unset AARA_HOSTED_DEMO VERCEL
backend/.venv/bin/python scripts/symptom_ai_eval.py --live --fallback-check --out /tmp/aara-symptom-eval.json
unset OPENAI_API_KEY
git switch round-3
```

What the run does:
- Sends **22** requests, one per non-urgent synthetic item, plus one `--fallback-check` request to a model id that doesn't exist. That request should come back as `model_not_found`, and the local rules should take over.
- No retries. Requests are limited to 60 per minute for this run.
- At the `gpt-6-luna` list prices of $0.10 / $0.50 per million input / output tokens, the whole run costs well under one US cent.

For each item it prints:
- the fields extracted;
- which fields were correct, missing or incorrect;
- negation accuracy;
- the validation outcome;
- whether the local fallback was used;
- latency, and the actual input and output token counts from the API.

It then prints per-set and per-language totals. The key is never printed or written; `/tmp/aara-symptom-eval.json` holds results only.

How to read the validation outcome:

| Outcome | Meaning |
|---|---|
| `ok` | accepted |
| `auth_failed` | key rejected |
| `model_not_found` | no access to this model id |
| `bad_request` | e.g. the strict schema was not accepted by this model |
| `invalid:<reason>` | the server rejected the response, including the `semantic:*` checks |
| `refused`, `incomplete`, `timeout`, `rate_limited`, `unavailable` | as named |

Every outcome other than `ok` falls back to the local rules.

```bash
backend/.venv/bin/python scripts/symptom_ai_eval.py          # local rules only: no network, no key
```

The tests in `backend/tests/test_symptom_ai.py` use a fake OpenAI client. They cover:
- gating, validation and semantic rejection;
- safety ordering and fallback;
- the scoring itself.

They don't measure live model quality.
