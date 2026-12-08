import React, { useEffect, useState } from 'react';
import type { Lang } from './i18n';
import { copyText } from './memoryUi';

type Category = 'schedule' | 'doseHistory' | 'appointments' | 'symptoms' | 'prescriptions' | 'summary';
type Options = { caregiver: { name: string; relationship: string; synthetic: boolean }; categories: Category[]; default: Category[];
  symptoms: { id: number; label: string; createdAt: string }[]; prescriptions: { id: string; label: string; activatedAt: string }[]; notice: string };
type Selection = { include: Category[]; symptomIds: number[]; prescriptionIds: string[] };
export const EMPTY_SELECTION: Selection = { include: [], symptomIds: [], prescriptionIds: [] };

type CircleStrings = { title: string; badge: string; intro: string; relationship: string; choose: string; preview: string; nothing: string;
  reset: string; copy: string; copied: string; copyFailed: string; print: string; notice: string; noShare: string; entries: string;
  categories: Record<Category, string>; caregiverSees: string };
export const CIRCLE_STRINGS: Record<Lang, CircleStrings> = {
  'en-IN': { title: 'Care Circle', badge: 'Synthetic demo', intro: 'A preview of how Aara could one day help you share chosen information with family. Nothing here is real or sent.',
    relationship: 'Relationship', choose: 'Choose what Arjun would see (nothing is selected at first)', preview: 'What the caregiver would see', nothing: 'Nothing selected — the caregiver would see no health information.',
    reset: 'Reset to nothing shared', copy: 'Copy preview', copied: 'Copied.', copyFailed: 'Copy is not available here — select the text instead.', print: 'Print preview',
    notice: 'Synthetic preview only. There are no invitations, accounts, links or messages, and nothing is sent to anyone.',
    noShare: 'This demo cannot share or send anything.', entries: 'Choose entries',
    categories: { schedule: 'Recorded medication schedule', doseHistory: 'Dose confirmations (last 7 days)', appointments: 'Upcoming appointment',
      symptoms: 'Selected symptom entries', prescriptions: 'Selected prescription updates', summary: 'Consultation summary (conditions, allergy status, unverified items)' },
    caregiverSees: 'Caregiver preview' },
  'hi-IN': { title: 'केयर सर्कल', badge: 'नमूना डेमो', intro: 'यह झलक है कि आगे चलकर आरा चुनी हुई जानकारी परिवार के साथ कैसे साझा करने में मदद कर सकती है। यहाँ कुछ भी असली नहीं है और कुछ भेजा नहीं जाता।',
    relationship: 'रिश्ता', choose: 'चुनिए कि अर्जुन क्या देखेंगे (शुरू में कुछ भी चुना नहीं है)', preview: 'देखभाल करने वाला क्या देखेगा', nothing: 'कुछ नहीं चुना — देखभाल करने वाले को कोई स्वास्थ्य जानकारी नहीं दिखेगी।',
    reset: 'कुछ भी साझा न करें (रीसेट)', copy: 'झलक कॉपी करें', copied: 'कॉपी हो गया।', copyFailed: 'यहाँ कॉपी उपलब्ध नहीं — टेक्स्ट चुनिए।', print: 'झलक प्रिंट करें',
    notice: 'सिर्फ़ नमूना झलक। कोई न्योता, खाता, लिंक या संदेश नहीं है, और किसी को कुछ भेजा नहीं जाता।', noShare: 'यह डेमो कुछ भी साझा या भेज नहीं सकता।', entries: 'प्रविष्टियाँ चुनें',
    categories: { schedule: 'दर्ज दवा-सूची', doseHistory: 'खुराक की पुष्टियाँ (पिछले 7 दिन)', appointments: 'आने वाली अपॉइंटमेंट', symptoms: 'चुने हुए लक्षण',
      prescriptions: 'चुने हुए पर्चा-बदलाव', summary: 'परामर्श सारांश (बीमारियाँ, एलर्जी की स्थिति, असत्यापित बातें)' }, caregiverSees: 'देखभाल करने वाले की झलक' },
  'ta-IN': { title: 'பராமரிப்பு வட்டம்', badge: 'மாதிரி டெமோ', intro: 'தேர்ந்தெடுத்த தகவலைக் குடும்பத்துடன் பகிர ஆரா எதிர்காலத்தில் எப்படி உதவலாம் என்பதற்கான முன்னோட்டம். இங்கே எதுவும் உண்மையானது அல்ல, எதுவும் அனுப்பப்படாது.',
    relationship: 'உறவு', choose: 'அர்ஜுன் எதைப் பார்ப்பார் என்று தேர்ந்தெடுங்கள் (தொடக்கத்தில் எதுவும் தேர்ந்தெடுக்கப்படவில்லை)', preview: 'பராமரிப்பாளர் பார்ப்பது',
    nothing: 'எதுவும் தேர்ந்தெடுக்கப்படவில்லை — பராமரிப்பாளருக்கு உடல்நலத் தகவல் எதுவும் தெரியாது.', reset: 'எதையும் பகிராத நிலைக்கு மீட்டமை', copy: 'முன்னோட்டத்தை நகலெடு',
    copied: 'நகலெடுக்கப்பட்டது.', copyFailed: 'இங்கே நகலெடுக்க முடியாது — உரையைத் தேர்ந்தெடுங்கள்.', print: 'முன்னோட்டத்தை அச்சிடு',
    notice: 'மாதிரி முன்னோட்டம் மட்டுமே. அழைப்புகள், கணக்குகள், இணைப்புகள், செய்திகள் எதுவும் இல்லை; யாருக்கும் எதுவும் அனுப்பப்படாது.', noShare: 'இந்த டெமோவால் எதையும் பகிரவோ அனுப்பவோ முடியாது.',
    entries: 'பதிவுகளைத் தேர்ந்தெடுங்கள்',
    categories: { schedule: 'பதிவான மருந்து அட்டவணை', doseHistory: 'அளவு உறுதிப்படுத்தல்கள் (கடந்த 7 நாட்கள்)', appointments: 'வரவிருக்கும் சந்திப்பு', symptoms: 'தேர்ந்தெடுத்த அறிகுறிப் பதிவுகள்',
      prescriptions: 'தேர்ந்தெடுத்த மருந்துச்சீட்டு மாற்றங்கள்', summary: 'ஆலோசனைச் சுருக்கம் (உடல்நல பிரச்சனைகள், ஒவ்வாமை நிலை, சரிபார்க்கப்படாதவை)' }, caregiverSees: 'பராமரிப்பாளர் முன்னோட்டம்' },
};

export function toggle<T>(list: T[], item: T): T[] { return list.includes(item) ? list.filter(x => x !== item) : [...list, item]; }

/** Care Circle Lite (Sprint 4 P1): a clearly labelled SYNTHETIC caregiver preview. No sharing, sending, links or accounts. */
export function CareCircle({ language }: { language: Lang }) {
  const s = CIRCLE_STRINGS[language];
  const [opts, setOpts] = useState<Options | null>(null);
  const [sel, setSel] = useState<Selection>(EMPTY_SELECTION);
  const [text, setText] = useState('');
  const [copyState, setCopyState] = useState('');
  useEffect(() => { fetch('/api/care-circle').then(r => r.ok ? r.json() : null).then(setOpts).catch(() => {}); }, []);
  useEffect(() => {
    setCopyState('');
    fetch('/api/care-circle/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(sel) })
      .then(r => r.ok ? r.json() : null).then(d => setText(d?.text ?? '')).catch(() => {});
  }, [sel]);
  if (!opts) return <p className="loading" role="status">…</p>;
  return <div className="careCircle">
    <section className="intro"><h1>{s.title} <span className="chip rx-demo">{s.badge}</span></h1><p>{s.intro}</p></section>
    <div className="profileNotice" role="note">{s.notice}</div>
    <section className="card" aria-labelledby="cg-name">
      <h2 id="cg-name">👤 {opts.caregiver.name} <span className="chip rx-demo">{s.badge}</span></h2>
      <p>{s.relationship}: {opts.caregiver.relationship}</p>
    </section>
    <section className="card" aria-labelledby="cg-choose">
      <h2 id="cg-choose">{s.choose}</h2>
      <fieldset className="choiceList"><legend className="visuallyHidden">{s.choose}</legend>
        {opts.categories.map(c => <div key={c}>
          <label className="choice"><input type="checkbox" checked={sel.include.includes(c)} onChange={() => setSel({ ...sel, include: toggle(sel.include, c) })} />
            <span>{s.categories[c]}</span></label>
          {c === 'symptoms' && sel.include.includes('symptoms') && opts.symptoms.length > 0 && <div className="subChoices" role="group" aria-label={`${s.entries}: ${s.categories.symptoms}`}>
            {opts.symptoms.map(e => <label key={e.id} className="choice"><input type="checkbox" checked={sel.symptomIds.includes(e.id)}
              onChange={() => setSel({ ...sel, symptomIds: toggle(sel.symptomIds, e.id) })} /><span>{e.label} ({e.createdAt.slice(0, 10)})</span></label>)}</div>}
          {c === 'prescriptions' && sel.include.includes('prescriptions') && opts.prescriptions.length > 0 && <div className="subChoices" role="group" aria-label={`${s.entries}: ${s.categories.prescriptions}`}>
            {opts.prescriptions.map(r => <label key={r.id} className="choice"><input type="checkbox" checked={sel.prescriptionIds.includes(r.id)}
              onChange={() => setSel({ ...sel, prescriptionIds: toggle(sel.prescriptionIds, r.id) })} /><span>{r.label}</span></label>)}</div>}
        </div>)}
      </fieldset>
      <button className="ghost" onClick={() => setSel(EMPTY_SELECTION)}>{s.reset}</button>
    </section>
    <section className="card printArea" aria-labelledby="cg-preview">
      <h2 id="cg-preview">{s.preview} <span className="chip rx-demo">{s.badge}</span></h2>
      {sel.include.length === 0 && <p className="emptyState">{s.nothing}</p>}
      <pre lang="en" aria-label={s.caregiverSees} data-testid="circle-preview">{text}</pre>
      <div className="editActions noPrint">
        <button onClick={async () => setCopyState((await copyText(text, navigator.clipboard)) ? s.copied : s.copyFailed)}>{s.copy}</button>
        <button onClick={() => window.print()}>{s.print}</button>
        {copyState && <span role="status" className="muted">{copyState}</span>}
      </div>
      <p className="muted small">{s.noShare}</p>
    </section>
  </div>;
}
