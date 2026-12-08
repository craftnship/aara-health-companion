# Aara Round 3 — Product-owner UAT checklist

**Status of every item: NOT PERFORMED.** Only the product owner can mark an item passed, after doing it in a real browser.

- **Build under test:** `round-3` @ `bb71b1ed554942711c87da365b4f1f3efbeb7ba1`.
- **Data:** synthetic only. Start each block from a clean demo; see [finale-readiness §6](finale-readiness.md#6-clean-demo-reset).
- **Detailed voice steps:** [`docs/voice.md`](voice.md#manual-voice-acceptance-checklist-desktop-chrome).
- **Automated tests:** they use mocked speech and do not replace items 2–9.

For each item, record Pass/Fail, the browser and OS, the date, and notes (what was heard, said or shown).

| # | Area | How to test | Expected | Result |
|---|---|---|---|---|
| 1 | Hosted navigation | Log in to Vercel and open the preview. Visit Home, Ask Aara, My Health, Records and Care Circle | Each screen loads with synthetic-data notices; no errors | NOT PERFORMED |
| 2 | Microphone permission (desktop Chrome) | Voice Mode → **Start talking** | Chrome prompts once, only after the button. "Listening · Microphone on" is shown | NOT PERFORMED |
| 3 | English recognition and speech | "When should I take Metformin?" | The transcript matches and the answer is spoken in English | NOT PERFORMED |
| 4 | Tamil recognition and speech | Select தமிழ் → "Metformin எப்போ சாப்பிடணும்?" | The Tamil answer is spoken, or a "shown as text only" notice appears if no Tamil voice is installed | NOT PERFORMED |
| 5 | Hindi recognition and speech | Select हिन्दी → "Metformin कब लेना है?" | The Hindi answer is spoken, or a text-only notice appears | NOT PERFORMED |
| 6 | Mixed-language speech | "இன்னைக்கு என்ன tablet இருக்கு?", "आज कौन सी medicine है?" | Today's medicines are answered correctly | NOT PERFORMED |
| 7 | Continuous turn-taking | Ask two questions without pressing anything in between | Aara listens again after speaking. The Chrome mic indicator is **off** while Aara speaks. One network request per question | NOT PERFORMED |
| 8 | Stop / replay / end | Press each control while Aara speaks | Stop pauses at once, Replay repeats, End turns the mic off and closes the panel | NOT PERFORMED |
| 9 | Wrong medicine name | Say "metphormin" or the name in Tamil script | Aara shows what it heard and offers **Metformin 500 mg**; no time is given until you choose | NOT PERFORMED |
| 10 | Ambiguous medicine | "Which medicines am I taking today?" then "When was it changed?" | Aara asks which medicine; choosing one answers for it | NOT PERFORMED |
| 11 | Quantities and negations | "How much Metformin 850 mg should I take?"; "I don't have chest pain"; "मत रुको" in Voice Mode | Recorded 500 mg is pointed out and nothing changes; no urgent alarm and no "you are safe"; the session keeps going | NOT PERFORMED |
| 12 | Urgent warning | "I have chest pain" | Urgent advice with **108**, and listening stops until Continue | NOT PERFORMED |
| 13 | Explicit confirmations | Say "Confirm my prescription", "I took my Metformin"; then use **I took this** | Voice changes nothing; only the dialog's **Yes** records one dose | NOT PERFORMED |
| 14 | Prescription extraction and review | Records → Try sample prescription | Matches [finale-readiness §8](finale-readiness.md#8-bundled-prescription-expected-extraction) | NOT PERFORMED |
| 15 | Dashboard update | Confirm the reviewed changes (both acknowledgements) and open Home | Metformin 8:30 PM, patient-confirmed; Atorvastatin still active | NOT PERFORMED |
| 16 | Medicine-reference links | "What are the side effects of Metformin?" → open the source link | The DailyMed label opens in a new tab; the answer makes no causation claim | NOT PERFORMED |
| 17 | Health chronology | Record a symptom; open the timeline | The events are in date order with the "not caused" note | NOT PERFORMED |
| 18 | Consultation summary printing | Prepare the summary → **Print or save as PDF** | The print preview contains only the summary text; the saved PDF is readable | NOT PERFORMED |
| 19 | Care Circle filtering | Tick and untick categories; press Reset | The preview contains only the ticked data; Reset clears everything; no sharing anywhere | NOT PERFORMED |
| 20 | Mobile layout | Phone (or Chrome device mode at 375 px): every screen, Voice Mode, the dose dialog | No sideways scrolling; the bottom bar never covers content | NOT PERFORMED |
| 21 | Large text | ⚙ Display settings → Large; repeat 20 | Text is larger, with no clipping or overlap | NOT PERFORMED |
| 22 | Clean demo reset | My Health → Demo only · Start a clean demo session | The baseline in [finale-readiness §7](finale-readiness.md#7-synthetic-patient-baseline-after-a-clean-reset) is restored | NOT PERFORMED |
| 23 | Native-language review | A native Tamil speaker and a native Hindi speaker read the main screens and answers | Wording is natural and nothing is medically misleading | NOT PERFORMED |
| 24 | Full rehearsal | Run [finale-readiness §12](finale-readiness.md#12-repeatable-demonstration-journey) end to end, twice | Both runs complete within the allotted time | NOT PERFORMED |

If an item fails, write down the exact steps, language and browser. Each confirmed defect gets the smallest safe fix plus a regression test, and nothing is pushed without approval.
