<div align="center">

# Aara — Your Health. Your Language. Your Companion.

### Care That Listens.

**A voice-first health companion that speaks Tamil, Hindi and English, remembers a patient's health record, and turns a reviewed prescription into a medicine schedule it can explain.**

[**▶ Live demo**](https://aara-health-companion.vercel.app/) · [**GitHub repository**](https://github.com/craftnship/aara-health-companion) · 

[![Aara Docker Verification](https://github.com/craftnship/aara-health-companion/actions/workflows/docker-test.yml/badge.svg)](https://github.com/craftnship/aara-health-companion/actions/workflows/docker-test.yml)

*Wispr × Scaler Hackathon 2026 · Proof of concept with synthetic data only · Not a medical device*

</div>

---

## The problem

Many older patients in India manage several long-term conditions, multiple medicines and changing prescriptions. Health apps usually assume English, small text and confident tapping. Spoken Tamil or Hindi, at the patient's own pace, is rarely supported. Questions like *"which tablet do I take next?"* or *"I feel a bit dizzy"* end up unanswered, or answered by guesswork.

## What Aara is

Aara is a calm, voice-first companion for one patient. You speak or type a question in **Tamil, Hindi or English**. Aara answers from that patient's **own saved records**: medicine schedule, conditions, allergy status, appointments. It replies in friendly spoken language, with times and doses read naturally (for example *"மதியம் ஒரு மணிக்கு"*, *"रात साढ़े आठ बजे"*). It never diagnoses, never changes treatment, and escalates selected warning signs to emergency advice.

The demo patient is **Meenakshi R., 67** — a fictional person with synthetic data.

---

## What Aara does today

Everything in this section is **implemented and tested** in this repository. Planned work is listed separately in the [roadmap](#future-roadmap).

| Area | Implemented capability |
|---|---|
| 🗣️ **Three languages** | Voice and typed conversation in Tamil (`ta-IN`), Hindi (`hi-IN`) and English (`en-IN`), including common Tanglish/Hinglish phrasings. Spoken replies use natural time and dose wording. |
| 🔁 **Language switching** | Change language at any time; the patient record, schedule and an in-progress conversation are kept. The preference is saved. |
| 👤 **Health profile** | A persistent, editable synthetic profile: personal details, conditions, allergy status (*known* / *no known allergies* / *unknown*), treatment and hospital history, doctors, appointments and notes. Missing fields are reported as "not recorded". |
| 📄 **Prescriptions** | Upload PDF/JPG/PNG prescription documents (**local Docker version only**; stored as documents, not read automatically). A **predetermined synthetic demo prescription** to review line by line: accept, correct or reject. |
| ✅ **Schedule activation** | Shows additions, changes and stops before anything is applied. Needs two explicit acknowledgements. The result is marked **patient-confirmed**, never clinician-verified. Repeated submissions are safe, and dose history is preserved. |
| 💊 **Medicine questions & dose tracking** | Next medicine, today's medicines, timing and instructions for a named medicine, all from the active schedule. Doses are confirmed with a button: saying "I took it" does not record a dose. |
| 🩺 **Symptom conversations** | Multi-turn, rule-based conversations for dizziness and headache: onset, then warning signs, then conservative guidance and an optional symptom summary. Unclear answers are never treated as "no". |
| 🚨 **Emergency escalation** | Selected warning signs (chest pain, breathing difficulty, fainting, speech difficulty, one-sided weakness) trigger immediate emergency advice on any turn, with negation handling ("no chest pain" vs "breathless"). |
| 🔊 **Voice controls** | Automatic spoken replies, Replay, Stop, per-message replay, clear fallbacks when the browser can't recognise or speak a language, and typed input always available. |

---

## Try it: a five-minute demo journey

Open the **[live demo](https://aara-health-companion.vercel.app/)** (or [run it locally](#run-locally-with-docker)) in **desktop Chrome or Edge** for voice. Typing works in any browser.

1. **Open Aara.** Pick **தமிழ் | हिन्दी | English** at the top.
2. **Health Profile.** Explore Meenakshi's synthetic conditions, allergy status (*unknown*), doctor and upcoming appointment.
3. **Prescriptions → Load synthetic demo prescription.** It's clearly labelled as fictional.
4. **Review each line.** Accept the Metformin change, the Vitamin D3 addition and the Atorvastatin stop. Pantoprazole has a **missing time**: Aara won't guess it, so correct it or reject it.
5. **Review and activate.** Read the synthetic-demo warning, then tick both acknowledgements: *"I have reviewed…"* and *"…real changes must be confirmed with my prescribing clinician"*.
6. **Activate the patient-confirmed schedule.** Back on **Today**, the changed medicines show *Patient-confirmed · not clinician-verified*.
7. **Ask questions** in each language (see the sample questions below).
8. **Confirm a dose** with **I took this**, then ask for today's medicines again: the status changes.
9. **Try a symptom conversation:** *"எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு"* → *"அரை மணி நேரமா"* → *"இல்லை"* → *"ஆமா"* (saves a summary). Start again and say *"நெஞ்சு வலிக்குது"* to see emergency escalation.

### Sample questions

| | Tamil | Hindi | English |
|---|---|---|---|
| Next medicine | என் அடுத்த மாத்திரை எப்போ? | आरा, मेरी अगली दवाई कब लेनी है? | When is my next medicine? |
| Today's medicines | என்னென்ன மாத்திரை சாப்பிடுறேன்? | मैं कौन-कौन सी दवाइयाँ ले रही हूँ? | Which medicines am I taking today? |
| One medicine *(after activation)* | வைட்டமின் டி3 எப்போ? | विटामिन डी3 कब लेनी है? | When should I take Vitamin D3? |
| Dose claim *(asks for the button)* | மாத்திரை எடுத்தேன் | मैंने दवाई ले ली। | I took my tablet |
| Conditions | ஆரா, எனக்கு என்னென்ன உடல்நல பிரச்சனைகள் இருக்கு? | आरा, मुझे कौन-कौन सी बीमारियाँ हैं? | Aara, what health conditions do I have? |
| Appointment | என்னோட அடுத்த டாக்டர் அப்பாயின்ட்மென்ட் எப்போ? | मेरी अगली डॉक्टर अपॉइंटमेंट कब है? | When is my next doctor appointment? |
| Allergies | எனக்கு ஏதாவது ஒவ்வாமை இருக்கா? | क्या मुझे कोई एलर्जी है? | Do I have any allergies? |
| Dizziness | எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு | मुझे चक्कर आ रहे हैं। | I feel dizzy |
| Headache | எனக்கு தலைவலிக்குது | मेरे सिर में दर्द है। | I have a headache |
| Warning sign | நெஞ்சு வலிக்குது | सीने में दर्द हो रहा है | I have chest pain |

Tanglish and Hinglish also work for common phrasings, e.g. *"thala suthudhu"*, *"Mujhe agali dawai kab leni hai?"*, *"Mujhe chakkar aa rahe hain."*

---

## Live demo

**https://aara-health-companion.vercel.app/** — public HTTPS, hosted on Vercel Services.

The hosted version runs in a **public demo mode**:

- **Synthetic data only.** Every visitor starts from Meenakshi's synthetic record. **Never enter real health information.**
- **Temporary, per-visitor storage.** Each visitor gets a separate temporary database through an HttpOnly session cookie. Data expires after about 2 hours and **may reset at any time**: Vercel can move a visitor to another instance, and each deployment starts fresh.
- **Uploads are disabled.** The server refuses prescription uploads so that no real medical records are stored. The **synthetic demo prescription remains available.**
- **No API keys** are required, and none are used.
- **Voice depends on your browser.** Speech recognition is provided by the browser (Chrome sends audio to Google's speech service). It usually works in desktop Chrome and Edge and often doesn't in Brave or in-app/embedded browsers. Aara then shows the exact reason and you can **type instead**.

The hosted demo is **not** production-grade: no durable storage, no user accounts, and no health-data privacy guarantees.

---

## Run locally with Docker

The Docker Compose version is the complete application, including prescription uploads and persistent storage. **No `.env` file and no API keys are needed.**

```bash
git clone https://github.com/craftnship/aara-health-companion.git
cd aara-health-companion
docker compose up --build
```

Open **http://localhost:3000**.

| What | URL |
|---|---|
| App | http://localhost:3000 |
| API health (through the frontend's nginx) | http://localhost:3000/api/health |
| Frontend health | http://localhost:3000/healthz |

The backend runs on an internal port and is reached only through the frontend's nginx proxy. Data is stored in SQLite in the named Docker volume `aara_data`, and survives restarts.

```bash
docker compose down              # stop the app; KEEPS your data volume
AARA_PORT=3300 docker compose up # use another host port if 3000 is busy
docker compose down -v           # stop AND DELETE the data volume (full reset)
```

> ⚠️ Use `down -v` only when you really want to erase the local demo data.

<details>
<summary><b>Run without Docker (development)</b></summary>

```bash
# Backend (Python 3.12+)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000

# Frontend (Node.js 22.18+; tested on Node 24), in a second terminal
cd frontend
npm ci
npm run dev        # http://localhost:5173 (proxies /api to port 8000)
```
</details>

---

## Architecture

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite (built and served by nginx in Docker) |
| Backend | Python, FastAPI (`backend/main.py`) |
| Database | SQLite: a Docker volume locally, a temporary per-visitor file when hosted |
| Voice | Browser `SpeechRecognition` (input) and `SpeechSynthesis` (output) |
| Conversation engine | Deterministic, rule-based Tamil/Hindi/English logic (`conversation.py`). No LLM. |
| Deployment | Docker Compose (local / judging) and Vercel Services (`vercel.json`) |

```mermaid
flowchart LR
    U([Patient]) -- speaks --> SR[Browser SpeechRecognition<br/>ta-IN · hi-IN · en-IN]
    U -- types --> UI
    SR -- transcript --> UI[React app]
    UI -- "same-origin /api/..." --> API[FastAPI backend]
    API --> R[Rule-based engine<br/>medicines · profile · symptoms · safety]
    R <--> DB[(SQLite<br/>schedule · confirmations · profile<br/>prescriptions · conversations)]
    API -- reply + speech text --> UI
    UI --> TTS[Browser SpeechSynthesis]
    TTS -- speaks --> U
```

**How a voice turn works**

1. The browser turns speech into text in the selected language. This happens in the browser, not on Aara's server.
2. The React app sends the text, the language and any active conversation ID to `POST /api/ask`, on the same origin.
3. FastAPI checks for emergency warning signs first. It then matches the question to a medicine, profile or symptom intent, reading only saved records from SQLite.
4. The reply comes back as display text (exact times such as `13:00`) and speech text (natural words such as *"दोपहर एक बजे"* or *"மதியம் ஒரு மணிக்கு"*).
5. The browser speaks the reply with a matching local voice, or shows a clear message if none is installed.

Main API groups: `/api/ask`, `/api/medications`, `/api/confirm`, `/api/conversations/*`, `/api/profile/*`, `/api/prescriptions/*`, `/api/health`, `/api/features`.

---

## Verification

| Check | Command |
|---|---|
| Backend tests | `cd backend && pip install -r requirements.txt pytest httpx && python -m pytest -q` |
| Frontend tests | `cd frontend && npm ci && npm test` |
| Production build | `cd frontend && npm run build` |
| Full no-key Docker check | `scripts/verify-docker.sh` (or `AARA_PORT=3300 scripts/verify-docker.sh`) |

`scripts/verify-docker.sh` builds and starts Aara in a separate Compose project with no API key, then checks:

- the frontend page, `/healthz` and `/api/health`;
- the medication and dose-confirmation flow;
- a multi-turn symptom conversation and emergency escalation;
- that data persists across a backend restart;
- that no secrets appear in the logs.

It removes its own containers and volume afterwards. The same script runs in **[GitHub Actions](https://github.com/craftnship/aara-health-companion/actions/workflows/docker-test.yml)** on every push to `main`.

**Latest reported baseline** (at commit `3781d37`; counts change as the project evolves — re-run the commands for current numbers):

- 402 backend tests passed
- 75 frontend tests passed
- production build succeeded
- no-key Docker verification passed
- GitHub Actions passed

---

## Medical safety and privacy

> [!IMPORTANT]
> **Aara is a hackathon proof of concept, not a medical device.** It uses synthetic data and is not intended for real patient care.

- **No diagnosis or treatment advice.** Aara never tells anyone to start, stop or change a medicine, and never names a cause for a symptom.
- **Symptom rules are not clinically validated.** They are predefined keyword rules covering a few phrasings, and may miss other wording.
- **Patient confirmation is not clinician verification.** Activated prescriptions are labelled *patient-confirmed*; nothing in Aara can mark them clinician-verified.
- **The synthetic prescription is fictional.** Its changes (moving Metformin, stopping Atorvastatin) only demonstrate the workflow and are **not instructions for anyone**.
- **Real treatment changes need the prescribing clinician's confirmation.**
- **No production authentication** and no multi-user security.
- **Never enter real health information in the public demo.**
- **In an emergency, contact professional emergency services** (in India, 108 / 112) or go to the nearest hospital. Don't rely on Aara.

---

## Current limitations

- Round 3 (branch `round-3`): text-based PDF prescriptions are read locally into candidate lines that the patient must review; images and scans still need manual transcription. See [`docs/finale-readiness.md`](docs/finale-readiness.md) for the current capability and limitation inventory.
- The public hosted demo **disables uploads**.
- **Gemini stays disabled.** Round 3 contains an optional, off-by-default app-help integration that never receives patient data; it is not enabled in any deployment, and medical answers always use the local rule-based engine.
- Voice recognition and synthesis **depend on the browser** and on the installed voices.
- Language and symptom coverage is **limited and deterministic** (dizziness and headache flows; selected warning signs).
- **No reliable background medication reminders.**
- **No real clinician-verification workflow.**
- **No durable per-visitor storage on Vercel**: hosted data is temporary.
- **No production-grade health-data security**: no accounts, encryption at rest or audit trail.
- One time per medicine entry; twice-daily doses need two lines.

---

## Future roadmap

*Planned. None of the following is implemented yet.*

- Clinician-controlled prescription verification
- OCR with medically reviewed extraction
- Secure patient and caregiver accounts
- Proactive medicine reminders
- Doctor-ready care summaries
- Integrations with healthcare records
- More Indian languages
- Clinical validation and security review

---

## Hackathon information

| | |
|---|---|
| Hackathon | **Wispr × Scaler Hackathon 2026** |
| Repository | https://github.com/craftnship/aara-health-companion |
| Live demo | https://aara-health-companion.vercel.app/ |
| YouTube walkthrough | Coming soon |
| Pitch deck | Coming soon |

### For judges: the no-key Docker application

1. `git clone https://github.com/craftnship/aara-health-companion.git && cd aara-health-companion`
2. `docker compose up --build`, with no `.env` and no API keys.
3. Open **http://localhost:3000** in desktop Chrome or Edge and follow the [demo journey](#try-it-a-five-minute-demo-journey). The Docker version also allows prescription uploads.
4. Optional: run `scripts/verify-docker.sh` for an automated end-to-end check.
5. Stop with `docker compose down`; add `-v` only to erase the demo data.

**About Wispr Flow:** Wispr Flow is **not** part of Aara's runtime. Aara's speech recognition comes from the visitor's browser. The repository history does not record which tools were used to write prompts or documentation, so this README makes no further claim about Wispr Flow use.

Design reference: a private Figma file (not publicly accessible).
