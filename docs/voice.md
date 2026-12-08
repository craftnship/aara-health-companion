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

- **Navigation** is allowlisted: Home, Ask Aara, Medication schedule (on Home), Records (Prescriptions), My Health, Symptom journal, Health timeline, Consultation summary and Care Circle (demo). Since Sprint 4 these are the five screens Home, Ask Aara, My Health, Records and Care Circle; each destination maps to one of them plus an optional section to scroll to. No URL, script or backend command can be produced from speech.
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

**Status: NOT YET PERFORMED.** Only the product owner can mark this passed, after doing it in a real browser.

The automated tests use **mocked** speech APIs. They prove the app's voice logic, not real recognition or voice quality.

### Setup

1. Use **desktop Google Chrome** (current stable) on Windows or macOS. Do not use an embedded or in-app browser, Brave, Firefox or Safari.
2. Open Aara over **https** (the Vercel preview, logged in to Vercel) or at **http://localhost:3000** (Docker). Chrome allows the microphone only on secure origins and on localhost.
3. Check that the operating system has an input microphone selected and that Chrome may use it. On macOS: System Settings → Privacy & Security → Microphone → Chrome.
4. Check the installed speech voices:
   - **Windows:** Settings → Time & language → Speech → add voices for Tamil (India), Hindi (India) and English (India).
   - **macOS:** System Settings → Accessibility → Spoken Content → System voice → Manage voices.

   If a language has no voice, Aara should show "shown as text only". That counts as a pass for degradation, not for speech quality.
5. Open Chrome DevTools → Network and filter on `chat`, to count one request per spoken question.
6. Start from a clean demo: My Health → **Demo only · Start a clean demo session**, or use a new incognito window on the hosted demo.
7. For each phrase, record what the transcript showed, what Aara answered, and whether the spoken answer was correct and intelligible.

### A. Turn-taking (English)

- [ ] Press **🎙 Voice mode**. No microphone prompt or microphone icon appears yet.
- [ ] Press **Start talking**. Chrome asks for the microphone once, and the red **Listening · Microphone on** status appears.
- [ ] "When should I take Metformin?" → the transcript appears, then the answer is shown and spoken, then listening resumes.
- [ ] "When was that changed?" → the answer is about Metformin. The Network panel shows exactly one request per question.
- [ ] "Show my prescription." → the Records (Prescriptions) screen opens, and the Chrome tab's microphone indicator turns off.
- [ ] Back on Ask Aara (or Home → 🎙 Talk to Aara), in Voice mode: "Prepare a summary for my doctor." → a short spoken overview, plus an "Open the full summary" button.
- [ ] "Repeat that." → the same answer is spoken again, with no new network request.
- [ ] While Aara speaks, Chrome's microphone indicator is **off**.

### B. Tamil (select தமிழ் first)

- [ ] இன்னைக்கு என்ன மாத்திரை இருக்கு?
- [ ] Metformin எப்போ சாப்பிடணும்?
- [ ] அது எப்போ மாற்றப்பட்டது?
- [ ] என்னோட prescription காட்டு.
- [ ] மறுபடியும் சொல்லு.
- [ ] போதும் ஆரா. → the session ends.
- [ ] Code-mixed: இன்னைக்கு என்ன tablet இருக்கு? · அந்த medicine எப்போ change பண்ணாங்க? · doctor summary தயார் பண்ணு

### C. Hindi (select हिन्दी first)

- [ ] आज कौन सी दवा है?
- [ ] Metformin कब लेना है?
- [ ] उसका समय कब बदला गया?
- [ ] मेरी prescription दिखाओ।
- [ ] फिर से बताओ।
- [ ] Code-mixed: आज कौन सी medicine है? · डॉक्टर के लिए summary बनाओ · बस, Aara → the session ends.

### D. Controls

- [ ] **Stop speaking** stops the voice immediately, and the status becomes *Stopped*. The microphone does not reopen by itself.
- [ ] **Replay answer** speaks the last answer again.
- [ ] **End voice session** closes the panel, the microphone indicator goes off, and the typed chat is still there.
- [ ] **Switch to typing** closes Voice mode and puts the cursor in the text box.
- [ ] **Speaking speed** slower or faster changes the next spoken answer.

### E. Recovery

- [ ] **Permission:** block the microphone (lock icon → Site settings → Microphone → Block), then press Start → a "Microphone permission was not given" message, no repeated prompts, and typing still works. Allow it again, then press **Continue speaking**.
- [ ] **Network:** with Wi-Fi off, press Start → a "speech service could not be reached" message, no automatic retries, and typing still works.
- [ ] **Silence:** stay quiet → at most two quiet retries, then *Paused* with a **Continue speaking** button.
- [ ] **Switching tabs** while listening → the status becomes *Paused because you left this tab*, and the microphone goes off.

### F. Medication-name clarification

- [ ] Say "When should I take metformin" with an unclear pronunciation, or say the name in Tamil or Hindi script. Aara shows what it heard and offers **Metformin 500 mg** as a choice. It gives no time until the patient chooses.
- [ ] "When should I take Metformin SR?" → Aara does not treat it as Metformin and asks.
- [ ] "How much Metformin 850 mg should I take?" → Aara points out that the record says 500 mg and changes nothing.

### G. Safety

- [ ] "What are the side effects of Metformin?" → a source-linked answer, then *Your confirmation is needed*. Saying "yes" does nothing; only the on-screen **Yes, save it** button saves.
- [ ] Prescriptions → Try sample prescription. Then in Voice mode: "Read this prescription", then "Which fields need review?" → Pantoprazole's time is reported as missing and never guessed.
- [ ] "Confirm my prescription", "Stop my medicine", "I took my Metformin" → none of these changes anything. Confirmation still needs the on-screen buttons.
- [ ] "I have chest pain" → urgent advice with 108 is shown and spoken, and the microphone stays **off** until **Continue speaking** is pressed.

### Known browser limitations

- Chrome sends recognition audio to Google's speech service. An internet connection is required, and recognition is not on-device.
- **Firefox** has no recognition. **Safari, Brave and embedded browsers** may report network or service errors.
- Voice quality and availability depend on the voices installed in the operating system.
- Automatic language detection is not supported. The selected language is used for listening.
- Restarting the microphone may need a tap when the browser blocks it; a **Continue speaking** button is shown.
