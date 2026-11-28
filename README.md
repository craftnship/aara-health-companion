# Aara — Care That Listens (Hackathon Foundation)

A functional, **synthetic-data** voice-first patient-care demo. This first milestone covers the patient dashboard, a verified sample medication schedule, Tamil/English questions, spoken answers, and persistent **explicit** medicine confirmation.

## One-command Docker startup

```bash
docker compose up
```

Open **http://localhost:3000**. No `.env`, API key, installation command, or database setup is required. The compose setup builds frontend and backend containers; SQLite lives in the named `aara_data` volume. The backend health endpoint is proxied through `http://localhost:3000/api/health`.

**Note:** This package is an independent Compose implementation. If the organizers provide an official starter template, compare and adopt its required structure before submission.

## Try the voice-first flow

1. Open the app in a compatible browser; Chrome desktop is the first browser to test.
2. Select **தமிழ் · Tamil**, grant microphone permission, and ask `என் அடுத்த மாத்திரை எப்போ?` or `Aara en next tablet eppo?`.
3. The browser transcribes speech and the backend selects the next medicine from a **preverified synthetic sample schedule** using Asia/Kolkata local time.
4. Aara displays a Tamil answer and attempts Tamil speech output using an installed/browser-provided voice.
5. If voice recognition or Tamil speech is unavailable, use the text input and on-screen transcript. Support varies by OS, browser, language pack and microphone permissions.
6. Confirm a medication with **I took this** and the confirmation dialog. The status persists in SQLite across restarts. Saying “I took my tablet” alone **does not** log a dose.
7. For a non-diagnostic safety demo, ask `Enakku thala suthudhu` (dizziness), or `I have chest pain` to view urgent escalation.

## Technology

- React, TypeScript, Vite frontend; production assets served by Nginx on port 3000
- FastAPI Python backend on an internal port
- SQLite persistent storage in a Docker named volume
- Built-in Web Speech API for voice input and speech synthesis (availability browser dependent)
- Deterministic, no-key responses; no LLM or cloud voice API is required

## Optional configuration

No environment variables are needed. `.env.example` documents potential future optional AI API integration. **Do not put real healthcare data or secrets into this public demo.**

## Tests

From the project root in an environment with Python and dependencies installed:

```bash
cd backend
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

For the frontend, from `frontend/`, run `npm install && npm run build`.

## Healthcare and demo limitations

- Patient Meenakshi R., conditions, medications and follow-up are **synthetic**, not clinically validated or intended for treatment decisions.
- Schedules are illustrative; do not follow sample medicine instructions in real life.
- This milestone does not include prescription upload/OCR, doctor appointment booking, healthcare integrations, real push reminders or continuous full-duplex dialogue.
- The symptom response is a limited scripted safety flow, **not a clinical triage engine**; it may fail to recognize alternative wording or severe medical conditions. When in doubt, seek qualified care.
- No diagnosis, drug adjustment, prescription or missed-dose clinical recommendation is provided.
- The API has no login; do not expose it publicly with real patient data. For a production system, authentication, consent, encryption, data governance and clinical review are essential.
- Browser voice capability is not guaranteed across systems. Text input remains functional even when speech is unavailable.

## Hackathon submission requirements still to complete

- Verify this project against the organizers' official Docker Compose template if provided.
- Perform a clean-clone Docker test on a machine with Docker installed.
- Publish a public GitHub repository.
- Record and publish a walkthrough video on YouTube.
- Create an investment-style deck that accurately describes **implemented** functionality, market, dependencies and GTM.
- Use **Wispr Flow** to dictate your coding prompts, README and deck, as the hackathon requires. This starter code does not prove use of Wispr Flow by itself.

Figma design reference: https://www.figma.com/design/zgOLMePiXylwgkhW4dN8fI
