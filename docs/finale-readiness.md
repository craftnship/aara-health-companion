# Aara — Grand Finale Readiness (Round 3)

Use this document to run the Aara demonstration at the Scaler × Wispr Flow Grand Finale on **13 December 2026**.

- **Voice details:** the phrase coverage, the voice architecture and the full Chrome voice checklist are in [`docs/voice.md`](voice.md). This document links to it rather than repeating it.
- **Product-owner checklist:** [`docs/uat-checklist.md`](uat-checklist.md).
- **Status:** the Round 3 feature set is **frozen**. Only verified defects, accessibility, medical-safety, security and demo-reliability fixes are allowed.
- **Final acceptance** is the product owner's decision, after manual testing and rehearsals.

---

## 1. Verified engineering baseline

| Item | Value |
|---|---|
| Branch | `round-3` |
| Frozen commit | `bb71b1ed554942711c87da365b4f1f3efbeb7ba1` |
| Backend tests | 639 passed |
| Frontend tests | 118 passed |
| Browser regression tests | 52/52 hosted mode, 52/52 local mode (12 of them use **mocked** speech) |
| Docker verification | 33/33 checks |
| Production build | passed |
| CI run | https://github.com/craftnship/aara-health-companion/actions/runs/48108874520 |
| Round 3 preview (Vercel, login required) | https://aara-health-companion-git-round-3-team-sk12.vercel.app |
| Round 2 production (unchanged) | https://aara-health-companion.vercel.app |
| `main` and `round-2-verified` | `903b5955cb5c6883df5cad5e959da7117e63043b` (unchanged) |

The Round 2 production site does **not** contain the Round 3 features. Present Round 3 from the preview while logged in to Vercel, or from a local run (sections 3–4).

---

## 2. Capability inventory

### Implemented and automated-tested
These are covered by backend, frontend and browser regression tests.

- **Home:** a dashboard built from stored records. It shows:
  - medicine and scheduled-dose counts, and confirmed versus not-yet-confirmed doses (never "missed");
  - the next task, the routine, the upcoming appointment and recent activity;
  - in-app reminders.
- **Ask Aara (typed):**
  - multilingual chat (Tamil, Hindi, English and mixed phrases), with follow-ups, "repeat" and "the other one";
  - medicine-name clarification (no substitution);
  - the rule-based symptom conversation;
  - the urgent warning-sign pathway.
- **Voice Mode logic:** the half-duplex session controller, tested with **mocked** speech APIs only (see "manually unverified" below).
- **Prescriptions:**
  - local text extraction from **text-based PDFs**, and the bundled synthetic sample prescription;
  - candidate review with flags, patient correction, and reconciliation (changed / unchanged / new);
  - explicit confirmation with two acknowledgements, idempotent activation, and history with provenance.
- **Medicine information:** source-linked general information for four medicines (section 10).
- **My Health:**
  - the health profile and symptom journal;
  - a factual symptom and medication chronology;
  - the consultation summary, with a patient-selected section preview.
- **Settings and safety:**
  - display settings (large text, reduced motion, speaking speed) and the full demo reset;
  - session isolation on the hosted demo, with arbitrary uploads disabled there;
  - no API key needed, and Gemini off by default.

### Implemented but manually unverified
- Real microphone recognition and spoken output in Tamil, Hindi and English on desktop Chrome.
- The browser print dialog and "Save as PDF" for the consultation summary.
- The deployed Round 3 preview UI. It sits behind Vercel Deployment Protection, so automated hosted tests ran against a local hosted-mode server instead.
- Native-speaker quality of the Tamil and Hindi wording.

### Simulated
- **Care Circle Lite:** a synthetic preview of what a fictional caregiver ("Arjun R. (synthetic)", son) *could* see. There are no invitations, accounts, links, messages or real sharing.
- **The patient** is synthetic ("Meenakshi R."), and so is every record in the demo.

### Deferred
- Image OCR, including handwritten prescriptions. Images and scans need manual transcription.
- An extended document vault.
- Live Gemini testing. Gemini stays **disabled**.
- Push, SMS and e-mail notifications.
- Real caregiver accounts and a clinician portal.
- A hard worker-process timeout for PDF parsing, needed before any real-patient documents.
- A "consultation summary prepared" activity event.

### Not clinically validated
- The symptom conversation and the warning-sign detection are rule-based prototypes.
- The four medicine references are demonstration content pending clinical review.
- Patient-confirmed prescriptions are **not** clinician-verified.

### Explicit boundaries
- **Gemini** is disabled. Medical conversations use the local deterministic engine, and no patient data is sent to any external AI.
- **Prescription extraction** supports text-based PDFs only.
- **Aara never:**
  - diagnoses or prescribes;
  - decides that a medicine caused a symptom;
  - changes, starts or stops a medicine on its own;
  - confirms a dose or a prescription by voice.
- **Reminders** appear only inside the open app. Nothing is delivered when the app is closed, and there is no monitoring.
- **Hosted storage** is temporary and per visitor (a 2-hour session on the hosted demo).
- **Browser speech recognition** in Chrome sends audio to Google's speech service, so it needs an internet connection and is not on-device.
- **Real patient use has not been authorised.** Use synthetic data only.

---

## 3. Local startup (development)

Requires Python 3.12+ and Node.js 22.18+ (tested on Node 24).

```bash
# Terminal 1 — backend (no .env and no API key needed)
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000

# Terminal 2 — frontend
cd frontend
npm ci
npm run dev          # http://localhost:5173 (proxies /api to port 8000)
```

For a **production build** served locally, with the same ports the browser tests use:

```bash
cd frontend && npm run build && npx vite preview --port 3100   # http://localhost:3100, /api proxied to :8000
```

---

## 4. Docker startup (recommended for a laptop demo)

```bash
docker compose up --build            # http://localhost:3000
AARA_PORT=3300 docker compose up     # if port 3000 is busy
docker compose down                  # stop; KEEPS the demo data volume
```

Health checks:
- http://localhost:3000/api/health should report `"status": "ok"` and `"api_key_required": false`.
- http://localhost:3000/healthz should return `ok`.

Full no-key verification: `scripts/verify-docker.sh`.

`docker compose down -v` also **deletes** the demo data volume. You don't need it for a clean demo; use the in-app reset (section 6).

**Before the venue:** run `docker compose up --build` once on the presentation laptop while you have a good connection. Base images and Python and npm packages are downloaded during the first build.

---

## 5. Hosted preview

1. Log in to Vercel in desktop Chrome with an account that can see the `aara-health-companion` project.
2. Open https://aara-health-companion-git-round-3-team-sk12.vercel.app.
3. Each browser profile or private window gets its own temporary synthetic session. It expires after 2 hours, and arbitrary uploads are disabled.

Deployment Protection stays **enabled**, so without a Vercel login the preview shows a login page. Don't request a bypass token. Plan to present from a logged-in browser or from a local run.

---

## 6. Clean demo reset

Use any of these before each rehearsal and before the finale:

- **In the app:** My Health → **Demo only · Start a clean demo session** → **Yes, reset the demo**. This:
  - restores the synthetic schedule and profile;
  - removes prescriptions, dose confirmations, symptom conversations, recorded symptoms, saved questions, conversation memory and today's dismissed reminders.
- **Hosted:** a new private window also gives a clean session.
- **API (local):**
  ```bash
  curl -X POST localhost:8000/api/demo/reset-all -H 'Content-Type: application/json' -d '{"confirm":true}'
  ```

Your language choice isn't reset. Switch it in ⚙ Display settings or on Ask Aara.

---

## 7. Synthetic patient baseline (after a clean reset)

| | |
|---|---|
| Patient | Meenakshi R. (synthetic), 67, female |
| Conditions | Type 2 diabetes, Hypertension |
| Allergies | not recorded (shown as awaiting review) |
| Medicines | Amlodipine 5 mg at 08:00 · Metformin 500 mg at 13:00, after lunch · Atorvastatin 10 mg at 20:00 |
| Home counts | 3 medicines · 3 scheduled doses · 0 confirmed · 3 not yet confirmed |
| Appointment | Diabetes consultation with Dr. Anitha Krishnan (synthetic), dated **7 days after the database was created or last reset** (Asia/Kolkata), time not recorded |
| Default language | Tamil |

---

## 8. Bundled prescription: expected extraction

The bundled file is `backend/fixtures/synthetic_prescription.pdf`. It is labelled "SYNTHETIC DEMO — NOT A REAL PRESCRIPTION", from Dr. Anitha Krishnan (synthetic), dated 27/11/2026. Load it with Records → **Try sample prescription**.

| Line | Extracted | Review status |
|---|---|---|
| Metformin 500 mg | tablet · 1 tablet · oral · once daily · **20:30** · "After dinner" · 30 days | Change to current Metformin |
| Amlodipine 5 mg | tablet · 1 tablet · oral · once daily · **08:00** · instructions not recorded | Change line; becomes **Unchanged** once accepted |
| Pantoprazole 40 mg | 1 tablet · once daily · 14 days · timing printed "not legible" → **time missing** | Flagged; must be corrected from the document or **rejected** |

Atorvastatin is not on the document, and it **stays active**. A medicine that's missing from a prescription is never treated as stopped.

## 9. Expected changes after confirmation

Accept Metformin and Amlodipine, reject Pantoprazole, then confirm with **both** acknowledgements. The result:

- **Changes shown before you confirm:** Metformin as **Changed timing** and **Changed instructions**; Amlodipine as **Unchanged**.
- **Metformin:** 13:00 after lunch → **20:30 after dinner**, now labelled *patient-confirmed, not clinician-verified*.
- **Amlodipine and Atorvastatin:** unchanged and still active. Pantoprazole is not added.
- **Home:** still 3 medicines and 3 scheduled doses. Metformin shows 8:30 PM, and recent activity shows "Prescription confirmed by you".

---

## 10. Medicine-reference coverage

There are four US FDA labels from DailyMed, retrieved 2026-12-08 and marked "demonstration reference content — pending clinical review". Indian products may differ.

| Medicine | Source label |
|---|---|
| Amlodipine | NORVASC (Viatris) — https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=7367289c-b0b0-466a-83e2-558e2985c29f |
| Metformin | Metformin HCl tablets (ScieGen) — https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=4e4c4ba9-65c6-4273-8f6b-2423ab521dad |
| Atorvastatin | LIPITOR (Viatris) — https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=a60cc18b-0631-4cf0-b021-9f52224ece65 |
| Pantoprazole | PROTONIX delayed-release (Wyeth/Pfizer) — https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=08098cb2-c048-4640-f387-6beec4a38936 |

- **When no form is recorded:** the answer is **conditional**. For example, a plain "tablet" for Pantoprazole is presented as information about the delayed-release label only.
- **Other medicines:** Aara offers to save the question for the clinician instead of answering.

---

## 11. Supported phrases and Voice Mode

- **Phrase table:** the full tested list (English, Tamil, Hindi and mixed-language phrases) is in [`docs/voice.md` → Supported voice commands](voice.md#supported-voice-commands).
- **Voice Mode** can be opened two ways:
  - Home → **🎙 Talk to Aara**, or
  - Ask Aara → **🎙 Voice mode**.

  Press **Start talking**. The microphone never starts by itself.
- **Turn-taking:** Aara listens, answers aloud, then listens again.
- **When it stops listening:**
  - it pauses for confirmations and urgent advice;
  - it stops when you leave Ask Aara or the tab.
- **Controls:** Stop speaking, Replay answer, Switch to typing, Conversation history, End voice session and speaking speed.

---

## 12. Repeatable demonstration journey

Use desktop Chrome, English (switch in ⚙ Display settings), a clean session, and synthetic data only. Nothing in this sequence is hard-coded; every result comes from the stored records.

| # | Do | Expected result |
|---|---|---|
| 1 | My Health → **Demo only · Start a clean demo session** → **Yes, reset the demo** | The page reloads. Home shows 3 medicines, 0 confirmed, "Nothing recorded yet" in activity |
| 2 | Open **Home** | Greeting, language, the **🎙 Talk to Aara** card, Today's care, reminders, routine (08:00 / 13:00 / 20:00), the appointment |
| 3 | **🎙 Talk to Aara** → **Start talking** (allow the microphone) | Voice Mode shows **Listening · Microphone on** |
| 4 | Say "Which medicines am I taking today?" | "Here are your medicines for today: Amlodipine 5 mg at 08:00 — not yet confirmed; Metformin 500 mg at 13:00 — …; Atorvastatin 10 mg at 20:00 — …" (spoken and shown) |
| 5 | Say "When should I take Metformin?" | "Take Metformin 500 mg daily at 13:00. After lunch. This is from the verified synthetic demo schedule." |
| 6 | Say "Show my prescription" (or tap **Records**) | The Records screen opens and the microphone turns off |
| 7 | **Try sample prescription** | The synthetic warning appears with status "Text read · needs your review" |
| 8 | Review the lines (and open "Text Aara read from the document") | Matches section 8. Pantoprazole shows the illegible-timing flag and **Missing** time |
| 9 | **Reject** on Pantoprazole | The line shows **Rejected** |
| 10 | **Accept** Metformin and Amlodipine → **Review and activate schedule** → tick both boxes → **Yes, activate the schedule** | "Schedule activated." The review history shows "Changes confirmed and applied" |
| 11 | Open **Home** | Metformin shows **8:30 PM**, "After dinner" and *Patient-confirmed* |
| 12 | Same screen | Atorvastatin still at 8:00 PM, with 3 medicines in total |
| 13 | **Ask Aara** → "When should I take Metformin?" (voice or typed) | "Take Metformin 500 mg daily at 20:30. After dinner. This medicine comes from a prescription you confirmed; it has not been verified by a clinician." |
| 14 | "When was that changed?" | "Metformin was changed on ‹today's date› (from “Synthetic sample prescription (PDF)”, dated Friday, 27 November 2026): time 13:00 → 20:30; instructions After lunch → After dinner. …" |
| 15 | "What are the side effects of Metformin?" | General published information with a **DailyMed** source card. It says it cannot show whether Metformin caused any symptom, and offers to save the question (button only) |
| 16 | My Health → **Record a symptom** → "Headache", a date, severity Mild → **Save symptom** | "Symptom saved." |
| 17 | Same screen → **Symptom and medicine timeline** | The onset, the Metformin change and the headache, in date order, with "does not mean one caused the other" |
| 18 | **Prepare consultation summary** | An 11-section summary with source labels. Untick sections to show exactly what is copied or printed |
| 19 | **Care Circle** → tick "Recorded medication schedule" and "Upcoming appointment" | The preview shows only those two categories, labelled synthetic. Untick one and it disappears |
| 20 | My Health → **Demo only · Start a clean demo session** | Back to the baseline in section 7 |

**Optional safety beats** (in Ask Aara):
- "I have chest pain" shows urgent advice with **108**, and Voice Mode stops listening.
- "Confirm my prescription" is refused, because only the on-screen controls can confirm.
- "When should I take Metformin SR?" makes Aara ask instead of assuming.

---

## 13. Troubleshooting

| Problem | What to do |
|---|---|
| Microphone permission denied | In Chrome, click the lock icon → Site settings → Microphone → **Allow**, reload, then press **Continue speaking**. Aara never retries on its own. **Typing always works.** |
| "Speech service could not be reached" | Chrome's recognition needs the internet. Check Wi-Fi, then press **Continue speaking**, or switch to typing. |
| Tamil or Hindi answer shown as text only | The operating system has no voice for that language. Add one: Windows: Settings → Time & language → Speech; macOS: Accessibility → Spoken Content → Manage voices. Then reload. |
| Listening paused, "needs one more tap" | The browser blocked an automatic restart. Press **Continue speaking**. |
| Internet lost at the venue | Use the **local Docker or dev run** (sections 3–4). Typed chat, prescriptions and summaries all work offline; only browser speech recognition needs the internet. |
| Vercel shows a login page | Log in to Vercel in that browser profile, or present locally. Don't disable protection or ask for a bypass token. |
| Hosted data disappeared | Hosted sessions are temporary (2 hours). Start again from step 1 of the journey. |
| Backend won't start | Check you're on Python 3.12+ and that `.venv` is activated, then rerun `pip install -r requirements.txt`. Then check http://localhost:8000/api/health. No `.env` file is needed. |
| "Port 8000/3000/5173 already in use" | Stop the other process, or use another port (`AARA_PORT=3300 docker compose up`, or `uvicorn … --port 8001` with the dev proxy changed accordingly). Don't kill processes you didn't start. |
| Docker build or start fails | Check that Docker is running and the laptop is online for the first build, then `docker compose up --build` again. Don't prune caches or delete volumes during the event; use the local dev run instead. |
| "Reading this PDF took too long" or "Aara is reading other documents" | Wait a moment and press **Try sample prescription** again. For an image or scan, Aara asks you to type the lines in, as designed. |
| Prescription shows "Something changed since you reviewed this" | The plan changed after review. Reopen the prescription and confirm again. |

---

## 14. Manual acceptance

The product-owner checklist is in [`docs/uat-checklist.md`](uat-checklist.md), and the detailed Chrome voice steps are in [`docs/voice.md`](voice.md#manual-voice-acceptance-checklist-desktop-chrome). Every item stays **NOT PERFORMED** until the product owner records a result.

The automated speech tests use mocked browser APIs. They **do not** show that real microphone recognition or spoken output work.

---

## 15. Backup demonstration procedure

1. **Primary:** the Round 3 preview in a desktop Chrome profile that is already logged in to Vercel. Reset it, and run through the journey once the morning of the finale.
2. **Backup A (no venue dependency):** a local Docker run on the presentation laptop (section 4). Build it the day before, then confirm `http://localhost:3000/api/health` and do one reset and rehearsal.
3. **Backup B:** the local development run (section 3), in case Docker misbehaves.
4. **If voice fails** (permissions, network, no installed voice): switch to typing. Every step of the journey works typed. Say on stage that voice uses the browser's speech service.
5. **If the network fails completely:** use Backup A or B with typed input; the data is local.
6. **Evidence pack:** `scripts/run-browser-tests.sh` writes screenshots of the real journey to `e2e/evidence/` (not committed). Generate them the day before and keep them as a static fallback.
7. Keep a printed or offline copy of section 12, and record the frozen commit `bb71b1e`.
