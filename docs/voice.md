# Aara Voice Mode (Round 3 / Sprint 3)

Voice Mode is an explicit, half-duplex voice conversation inside **Ask Aara**. Typed chat stays available at all times.
All patient data is synthetic. No API key is needed.

## Architecture

- `frontend/src/voiceSession.ts` is the session controller: a state machine with the browser APIs injected, unit-tested with mocks.
- `frontend/src/voiceCommands.ts` holds the local commands (stop, repeat, switch to typing) and the navigation **allowlist**.
- `frontend/src/VoiceMode.tsx` and `frontend/src/voiceUi.ts` are the accessible panel and its labels in Tamil, Hindi and English.
- The backend (`backend/voice_phrases.py`, `backend/rx_readout.py`, `backend/orchestrator.py`) covers phrases, follow-ups, medicine-name clarification, prescription read-outs and the spoken summary.

### States

`idle → requesting_permission → listening → recognizing → processing → speaking → listening …`

Other states: `awaiting_clarification` (listening for a choice), `awaiting_confirmation`, `paused`, `error` and `ended`.

Rules enforced by the controller:

- The microphone starts only when the patient presses **Start talking** or **Continue speaking**. Opening Voice Mode does not start it.
- One recognition instance at a time, and one backend request per recognised utterance. Duplicate final results are ignored.
- Recognition is stopped **before** a question is sent, and stays stopped while Aara speaks. Aara's own voice can never become input.
- Every recognition, request and speech callback carries a generation token. Late events, such as a stopped recogniser, a reply after **End** or a cancelled utterance, are ignored.
- **Automatic listening resumes** only after an answer finishes speaking. The session pauses instead when:
  - the reply asks for a **confirmation**: voice can never confirm, only the on-screen buttons can;
  - the reply is **urgent safety advice**: the patient must deliberately press Continue;
  - the patient pressed **Stop speaking**.
- **Silence:** at most 2 silent restarts after "no speech", then it pauses. A 20-second inactivity timeout also pauses.
- **Errors:** permission, missing microphone, network, service and language errors are **never retried automatically**. A recovery message and a deliberate **Continue** button are shown instead.
- **Leaving:** a hidden tab pauses the session. Leaving the page, navigating away, ending the session or resetting the conversation stops the microphone and speech.
- If the browser refuses an automatic restart, a one-tap **Continue speaking** is shown.

## Supported voice commands

These are the phrases covered by tests. Anything else goes to the normal conversation engine.

| Purpose | English | Tamil | Hindi |
|---|---|---|---|
| Medicine time | When should I take Metformin? | Metformin எப்போ சாப்பிடணும்? | Metformin कब लेना है? |
| Today's medicines | Which medicines am I taking today? | இன்னைக்கு என்ன மாத்திரை / tablet இருக்கு? | आज कौन सी दवा / medicine है? |
| When changed | When was that changed? | அது எப்போ மாற்றப்பட்டது? · அதை எப்போ மாற்றினாங்க? · அந்த medicine எப்போ change பண்ணாங்க? | उसका समय कब बदला (गया)? |
| The other one | What about the other one? | இன்னொரு மாத்திரை? | दूसरी वाली कौन सी है? |
| Repeat | Repeat that · Can you repeat that? | மறுபடியும் சொல்லு | फिर से बताओ |
| Stop listening | Stop listening · That's all | போதும் ஆரா · நிறுத்து | बस, Aara · रुको |
| Navigate | Show my prescription · Open my symptom journal · Show my consultation summary · Open my medication schedule · Go home | என்னோட prescription / health profile காட்டு | मेरी prescription दिखाओ |
| Spoken summary | Prepare a summary for my doctor · Read my doctor summary · Summarize my recent records | doctor summary தயார் பண்ணு · டாக்டருக்கான summary படிச்சு காட்டு | डॉक्टर के लिए summary बनाओ · डॉक्टर के लिए मेरी जानकारी बताओ |
| Prescription review | Read this prescription · Read the extracted medicines · What has changed? · Which fields need review? · Show the next medicine | இந்த prescription-ல என்ன மாற்றம் இருக்கு? | पर्चे में क्या बदला है? · किन लाइनों की जाँच बाक़ी है? |
| Switch to typing | Switch to typing · Let me type | டைப் பண்றேன் | मैं टाइप करूँगी |

How a phrase is handled:

- **Navigation** is allowlisted: Today, Ask Aara, Medication schedule, Prescriptions, Health Profile, Symptom journal and Consultation summary. Each destination maps to an existing screen and an optional section to scroll to. No URL, script or backend command can be produced from speech.
- **Matching:** code-mixed phrases are matched by local patterns on normalised text. The patient's words are never rewritten.
- **Preserved values:** medicine names, strengths, times, dates, numbers and negations are kept as spoken.
- **Ambiguity:** when a reference is ambiguous, Aara asks instead of guessing.

### Medicine names

The vocabulary is the patient's recorded medicines plus the catalogue's verified aliases.

- An uncertain name produces a **clarification** that shows what was heard and offers the recorded medicine(s). This covers:
  - a near-miss spelling ("metphormin");
  - the same name in Tamil or Hindi script ("மெட்ஃபார்மின்", "मेटफॉर्मिन").
- **Variant markers:** a name with SR, XR, ER, CR or DR ("Metformin SR") is not treated as the recorded "Metformin".
- **Strengths:** a different spoken strength ("Metformin 850 mg") is never applied. Aara points out the recorded strength.
- An uncertain recognition never replaces the previous medicine reference.

## Browser compatibility

- **Primary:** desktop Chrome. Recognition uses the browser's Web Speech API. **Chrome sends audio to Google's speech service**, so recognition is not offline or on-device.
- **Other browsers:**
  - Firefox has no recognition, so Voice Mode shows "not available" and typing works.
  - Safari, Brave and in-app or embedded browsers may return network or service errors. These are reported and not retried.
- **Speaking:** speech synthesis uses an installed voice for the selected language. If none is installed, Aara shows the answer as text and says so. It does **not** read Tamil or Hindi with an English voice.
- **Language:** the recognition language is the explicitly selected one (`ta-IN`, `hi-IN` or `en-IN`). Automatic language detection is **not** claimed.

## Safety boundaries kept by voice

- Voice cannot:
  - activate or confirm a prescription;
  - confirm reconciliation;
  - change a dose;
  - stop a medicine;
  - mark a dose as taken;
  - save a concern.

  Those still need the on-screen controls.
- Prescription read-outs describe extracted lines as "read from the document, not yet confirmed". They name patient corrections and say missing fields are missing; for the synthetic Pantoprazole line Aara advises rejecting it or checking with a clinician, and never guesses a time.
- Warning signs still go through the independent emergency pathway, and listening stops until the patient deliberately continues.
- Voice, medicine, symptom, document and summary content is processed locally. Nothing is sent to Gemini.

## Known limitations

- Phrase coverage is a fixed, tested list. Other wording may not be recognised, and native-speaker review is still pending.
- Native-script medicine spellings exist only for the synthetic patient's four medicines.
- Continuous listening depends on the browser allowing `start()` without a fresh tap. When it doesn't, a one-tap Continue is shown.
- PDF parsing uses a thread timeout with at most 2 concurrent parses. **A hard worker-process timeout is still required before real-patient documents are processed.**

## Manual voice acceptance checklist (desktop Chrome)

**Status: NOT YET PERFORMED.** The automated tests use mocked speech APIs and do not prove real recognition or voice quality.

Run each line in Voice Mode with the matching language selected. Record what was heard and what Aara said.

- **English:**
  - When should I take Metformin?
  - When was that changed?
  - Show my prescription.
  - Prepare a summary for my doctor.
  - Repeat that.
- **Tamil:**
  - இன்னைக்கு என்ன மாத்திரை இருக்கு?
  - Metformin எப்போ சாப்பிடணும்?
  - அது எப்போ மாற்றப்பட்டது?
  - என்னோட prescription காட்டு.
  - மறுபடியும் சொல்லு.
  - போதும் ஆரா.
- **Hindi:**
  - आज कौन सी दवा है?
  - Metformin कब लेना है?
  - उसका समय कब बदला गया?
  - मेरी prescription दिखाओ।
  - फिर से बताओ।
- **Also check:**
  - The microphone permission prompt appears only after **Start talking**.
  - Spoken output is intelligible in each language. If a language has no installed voice, the "shown as text" notice appears.
  - Continuous turns work: Aara listens again after answering.
  - The Chrome microphone indicator is off while Aara speaks.
  - Silence, then a spoken retry, recovers correctly.
  - One request per question (watch the network panel).
  - **Stop speaking** stops at once.
  - **End voice session** turns the microphone off.
  - **Switch to typing** works.
  - Saying "yes" to a confirmation does nothing: only the buttons work.
