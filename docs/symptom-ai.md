# Experimental symptom understanding (Cognitive Layer Phases 1 and 2)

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

## Phase 2: finale demonstration (local experimental mode only)

Phase 2 adds a demonstrable path for the finale. It has the same gates as Phase 1: off by default, never on the hosted demo, and only exact bundled synthetic fixture texts are ever sent to OpenAI. It is still **not** a clinical system: it gives no diagnosis, treatment or medication advice, and it has not been clinically validated.

### Semantic safeguards (applied after validation, to every provider result)

| Safeguard | Behaviour |
|---|---|
| Medication is never a trigger | Spans such as "tablet", "insulin", "dawa", "goli", "மாத்திரை" are dropped from triggers. A neutral note says a medicine was mentioned. No advice is given about it. |
| Severity attribution | A severity word is attached to a symptom only when the message makes clear which one: the same span or the same clause, or the message reports only one symptom. Otherwise it is dropped, with a note, rather than guessed. Health Memory records a severity level only when it belongs to the symptom the check is about. |
| Onset / duration de-duplication | When the provider returns the same or overlapping words as both onset and duration, they are recorded once (combined). |

Summary labels are neutral and non-causal in English, Hindi and Tamil. For example, "Mentioned alongside" replaces "Trigger". Every extracted section is headed "Experimental; not a diagnosis".

### Provenance (shown on every reply in the experiment)

| Badge | When |
|---|---|
| **OpenAI — Experimental extraction** | The OpenAI result passed validation and the safeguards, and was used. |
| **Local rules** (with the reason) | Urgent safety check (never sent), not a bundled scenario (not sent), or request limit reached. |
| **Local fallback — Timeout** / **— Provider unavailable** | The OpenAI call failed; local rules were used. No retry. |

A fallback is never shown as an OpenAI success. While a turn is processing, the reply area shows "Checking safety locally, then extracting details (experimental)…". In Voice Mode the microphone stays paused until the answer has been spoken, as before.

### Patient review before saving

Before the save question is answered, a review card lists what Aara noted from the patient's own words: symptoms, onset, duration, severity, words mentioned alongside, and denied symptoms.

- The patient can untick anything that is wrong, or press "Remove all extracted details". Correction means removal; free-text editing is out of scope for this sprint.
- The symptom the check is about cannot be removed.
- **Nothing is persisted until the patient answers "Save summary" (yes).** Unticked items are left out of the summary and Health Memory. "Don't save" saves nothing.
- Unreviewed extracted details are never written to Health Memory. Saving is an upsert per conversation, so there are no duplicates.

### Synthetic scenario selector

The selector is shown only when the local backend reports the experiment enabled. It is never shown on the hosted demo, even with a spoofed flag.

- It lists bundled fixture and holdout texts that can run the full symptom journey (dizziness or headache), plus the urgent bypass examples.
- A scenario is sent as **typed text, tagged "Synthetic scenario"**. It is not speech recognition.
- Its text is the exact fixture text, so it passes the exact-fixture gate. Any other text, including spoken text that differs by a word, uses local rules.

### Run it (product owner, local machine)

Two terminals, from the repository root. The key is pasted at a hidden prompt; it is never echoed, saved, logged or sent to the browser.

```bash
# Terminal 1: backend
cd /workspaces/aara-health-companion
git switch experiment/symptom-ai                     # working tree must be clean
backend/.venv/bin/pip install -r backend/requirements-experimental.txt
read -rs OPENAI_API_KEY && export OPENAI_API_KEY
export AARA_SYMPTOM_PROVIDER=openai AARA_EXPERIMENTAL_SYMPTOM_AI=1 AARA_OPENAI_MODEL=gpt-6-luna
unset AARA_HOSTED_DEMO VERCEL
backend/.venv/bin/python scripts/symptom_ai_warmup.py   # optional: ONE request, saves nothing (see below)
cd backend && AARA_DB_PATH=/tmp/aara-finale-demo.db .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000

# Terminal 2: frontend (dev server on port 3000, proxies /api to 8000)
cd /workspaces/aara-health-companion/frontend && npm run dev
```

Open http://localhost:3000 and go to Ask Aara. Afterwards, stop both servers, run `unset OPENAI_API_KEY`, and `git switch round-3`.

### Warm-up

`scripts/symptom_ai_warmup.py` sends **one** request with the non-urgent fixture `en-missing-info`, using the same provider, model, schema and 6 s timeout as the app. There is no retry.

- It saves nothing.
- It prints the real outcome, latency and token counts.
- Exit codes: 0 = ok, 1 = any other outcome, 2 = refused (experiment disabled or hosted).

The idea that a first request with a new schema is slower is a **hypothesis**. A successful warm-up does not guarantee the latency of later requests.

### Manual UAT checklist (record evidence for each step; never mark passed without it)

1. With no environment variables set, the app shows no scenario selector, badge or review card.
2. With the run commands above, the "Synthetic demo scenarios (experimental)" selector appears on Ask Aara, and its note says it is not speech recognition.
3. Choose "Mild headache for two days, mostly in the evening." The patient bubble is tagged "Synthetic scenario", and the processing text is visible. The reply carries **OpenAI — Experimental extraction**, or a truthful fallback badge if the call failed.
4. Answer the follow-up questions. Before saving, the review card lists the extracted details, and the headache item cannot be unticked.
5. Untick one detail and choose "Don't save". Nothing appears in Health Memory or the symptom timeline.
6. Repeat step 3, untick one detail, and choose "Save summary". The summary and Health Memory show the kept details only, once, under "Experimental; not a diagnosis".
7. Choose the urgent scenario. The urgent card appears with **Local rules — urgent safety check (not sent)**, with no review card and no OpenAI request.
8. Type a message that is not a bundled scenario, for example "my head hurts since morning". The badge reads **Local rules — not a bundled scenario (not sent)**.
9. Fallback: restart the backend with `AARA_OPENAI_MODEL=no-such-model`. A scenario reply shows **Local fallback — Provider unavailable**, never the OpenAI badge.
10. Hindi or Tamil: switch language and choose a Hindi scenario, for example the headache one without vomiting. The labels are neutral, and denied symptoms are not recorded as present.
11. On a 320 px wide phone (or browser emulation), the review card's buttons are fully visible and usable. In Voice Mode the microphone stays off while a reply is processing.

### Limitations

- Spoken input rarely matches a fixture text exactly, so voice turns normally use local rules. The selector is the demonstrable OpenAI path.
- There is no Hinglish denial scenario that runs the full journey: the Hinglish fixture is nausea-only. Use the Hindi one.
- Correction is removal only, with no free-text edits. There is no historical-versus-current symptom state model.
- Severity is dropped, not guessed, when the message is ambiguous.
- Fixture metrics come from synthetic text written by the same author, with small n. They are not clinical validation.
- The browser checks use a **test double** for the experimental fields: they prove the UI behaviour, not live model quality.
