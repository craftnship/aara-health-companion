# Aara browser regression tests

These are headless Chromium tests (Playwright, pinned in `requirements.txt`) that run against a production build of Aara.
They use synthetic data only, need no API key, and use no external AI.

## Requirements

- Python 3.12 and Node.js 22.
- `backend/.venv`: the script creates it from `backend/requirements.txt` if it is missing.
- `e2e/.venv`: created on first run, with Playwright and headless Chromium.
- Ports 8000 (backend) and 3100 (`vite preview`) must be free. The script refuses to start otherwise, and it only stops the processes it started.

## Run

```bash
scripts/run-browser-tests.sh                       # hosted-demo mode (per-visitor sessions, uploads off), as on Vercel
AARA_E2E_HOSTED=0 scripts/run-browser-tests.sh     # local / Docker mode
scripts/run-browser-tests.sh --suite voice         # one suite: sprint1 | journey | voice
```

The script:

1. builds the frontend;
2. starts the backend with a temporary database and no `GEMINI_API_KEY`;
3. serves the build;
4. runs the suites.

## Suites

| Suite | Checks | What it covers |
|---|---|---|
| `sprint1` | 13 | Ask Aara: medicine answers, follow-ups, clarification, confirmation, restore, reset, urgent card, local provider, console errors |
| `journey` | 15 | Sprint 2 sample prescription: extraction, review, reconciliation, confirmation, chat, references, symptom, summary, reload |
| `voice` | 12 | Sprint 3 Voice Mode with **mocked** `SpeechRecognition` and `speechSynthesis`: permission-free open, turn-taking, follow-up, stop and continue, confirmation and urgent pauses, error recovery, hidden tab, typing, navigation, Tamil turn, ending |

The mocked speech tests check the app's voice logic only. Real microphone recognition and spoken-output quality are a manual check; see `docs/voice.md`.

## Evidence

Screenshots and `results.json` are written to `e2e/evidence/`, which git ignores. Change the location with `AARA_E2E_EVIDENCE`.

Every failure saves a `FAIL-<suite>-<n>.png` screenshot. In CI, the evidence is uploaded as an artifact only when a run fails.
