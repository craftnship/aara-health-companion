// Health Profile helpers: field configuration, form <-> API conversion and labels (unit tested with `node --test`).
import type { Lang } from './i18n.ts';

export type Item = Record<string, unknown> & { id?: string | null };
export type Profile = {
  synthetic: boolean;
  about: Item;
  conditions: Item[];
  allergies: { status: 'known' | 'none_known' | 'unknown'; items: Item[] };
  treatments: Item[];
  doctors: Item[];
  appointments: Item[];
  notes: Item[];
};
export type ProfileResponse = {
  patientId: string; fullName: string; synthetic: boolean; preferredLanguage: string; profile: Profile;
  updatedAt: string; nextAppointment: Item | null; notice: string;
};
export type ListSection = 'conditions' | 'treatments' | 'doctors' | 'appointments' | 'notes';
export type FieldType = 'text' | 'number' | 'date' | 'time' | 'tel' | 'email' | 'textarea' | 'select';
export type Field = { key: string; type: FieldType; required?: boolean; options?: string[]; localized?: boolean };

export const ABOUT_FIELDS: Field[] = [
  { key: 'age', type: 'number' }, { key: 'dateOfBirth', type: 'date' }, { key: 'sex', type: 'select', options: ['female', 'male', 'other'] },
  { key: 'phone', type: 'tel' }, { key: 'emergencyContactName', type: 'text' }, { key: 'emergencyContactRelation', type: 'text' },
  { key: 'emergencyContactPhone', type: 'tel' },
];
export const LIST_FIELDS: Record<ListSection, Field[]> = {
  conditions: [{ key: 'name', type: 'text', required: true, localized: true }, { key: 'diagnosedYear', type: 'number' }, { key: 'notes', type: 'textarea' }],
  treatments: [{ key: 'kind', type: 'select', required: true, options: ['treatment', 'hospitalization'] },
    { key: 'description', type: 'text', required: true, localized: true }, { key: 'date', type: 'text' }, { key: 'facility', type: 'text' },
    { key: 'notes', type: 'textarea' }],
  doctors: [{ key: 'name', type: 'text', required: true }, { key: 'specialty', type: 'text', localized: true }, { key: 'clinic', type: 'text' },
    { key: 'phone', type: 'tel' }, { key: 'email', type: 'email' }],
  appointments: [{ key: 'date', type: 'date', required: true }, { key: 'time', type: 'time' }, { key: 'doctor', type: 'text' },
    { key: 'purpose', type: 'text', localized: true }, { key: 'location', type: 'text' },
    { key: 'status', type: 'select', required: true, options: ['scheduled', 'completed', 'cancelled'] }],
  notes: [{ key: 'date', type: 'date' }, { key: 'text', type: 'textarea', required: true }],
};
export const ALLERGY_FIELDS: Field[] = [
  { key: 'substance', type: 'text', required: true }, { key: 'reaction', type: 'text' },
  { key: 'severity', type: 'select', options: ['mild', 'moderate', 'severe'] },
];

export type Form = Record<string, string>;

/** Saved value -> editable strings ("" means not recorded). Recorded translations are not edited here. */
export function toForm(item: Item, fields: Field[]): Form {
  const form: Form = {};
  for (const f of fields) {
    const v = item[f.key];
    form[f.key] = v === null || v === undefined ? '' : String(v);
  }
  if (item.id) form.id = String(item.id);
  return form;
}

/** Editable strings -> API payload: trimmed, empty -> null, numbers parsed, item id kept. */
export function fromForm(form: Form, fields: Field[]): Item {
  const out: Item = {};
  if (form.id) out.id = form.id;
  for (const f of fields) {
    const raw = (form[f.key] ?? '').trim();
    if (!raw) { out[f.key] = null; continue; }
    out[f.key] = f.type === 'number' ? (Number.isFinite(Number(raw)) ? Number(raw) : raw) : raw;
  }
  return out;
}

export function emptyForm(fields: Field[]): Form {
  const form: Form = {};
  for (const f of fields) form[f.key] = f.type === 'select' && f.required ? (f.options?.[0] ?? '') : '';
  return form;
}

/** Fields the patient must fill before saving (shown before the server validates). */
export function missingRequired(form: Form, fields: Field[]): string[] {
  return fields.filter(f => f.required && !(form[f.key] ?? '').trim()).map(f => f.key);
}

export function allergiesPayload(status: Profile['allergies']['status'], items: Form[]) {
  return { status, items: status === 'known' ? items.map(i => fromForm(i, ALLERGY_FIELDS)) : [] };
}

/** A recorded translation (field_ta / field_hi) when one exists, else the value exactly as recorded. */
export function localized(item: Item, key: string, lang: Lang): string | null {
  const suffix = lang === 'ta-IN' ? '_ta' : lang === 'hi-IN' ? '_hi' : null;
  const translated = suffix ? item[`${key}${suffix}`] : null;
  const value = (typeof translated === 'string' && translated) || item[key];
  return value === null || value === undefined || value === '' ? null : String(value);
}

export function formatIsoDate(iso: string, lang: Lang): string {
  const [y, m, d] = iso.split('-').map(Number);
  if (!y || !m) return iso;
  if (!d) return new Date(y, m - 1, 1).toLocaleDateString(lang, { year: 'numeric', month: 'long' });
  return new Date(y, m - 1, d).toLocaleDateString(lang, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
}

// --------------------------------------------------------------------------
// Profile labels in Tamil, Hindi and English
// --------------------------------------------------------------------------

export type ProfileStrings = {
  navToday: string; navProfile: string; title: string; subtitle: string; synthetic: string; notice: string;
  sections: Record<'about' | 'conditions' | 'allergies' | 'treatments' | 'doctors' | 'appointments' | 'notes', string>;
  fields: Record<string, string>;
  options: Record<string, string>;
  allergyStatus: Record<'known' | 'none_known' | 'unknown', string>;
  edit: string; save: string; cancel: string; add: string; remove: string; saving: string; saved: string; saveFailed: string;
  required: string; notRecorded: string; noneRecorded: string; fullNameNote: string; languageNote: string;
  conversationActive: string; backToConversation: string; reset: string; resetTitle: string; resetBody: string; resetConfirm: string;
  resetFailed: string; loading: string; loadFailed: string;
  nextAppointment: string; noUpcoming: string; viewProfile: string;
};

const ta: ProfileStrings = {
  navToday: 'இன்று', navProfile: 'உடல்நல சுயவிவரம்', title: 'என் உடல்நல சுயவிவரம்',
  subtitle: 'ஆரா நினைவில் வைத்திருக்கும் உங்கள் பதிவு செய்யப்பட்ட உடல்நல தகவல்.', synthetic: 'மாதிரி தரவு',
  notice: 'இது நோயாளி பதிவு செய்த வரலாறு மட்டுமே — மருத்துவரால் சரிபார்க்கப்பட்ட தகவலோ மருத்துவ ஆலோசனையோ அல்ல. ஆரா அறிகுறிகளிலிருந்து நோய் அல்லது ஒவ்வாமையை ஊகிக்காது.',
  sections: { about: 'என்னைப் பற்றி', conditions: 'என் உடல்நல பிரச்சனைகள்', allergies: 'ஒவ்வாமைகள்', treatments: 'சிகிச்சை வரலாறு',
    doctors: 'என் மருத்துவர்கள்', appointments: 'வரவிருக்கும் சந்திப்புகள்', notes: 'மருத்துவ வரலாற்றுக் குறிப்புகள்' },
  fields: { fullName: 'முழுப் பெயர்', preferredLanguage: 'விருப்ப மொழி', age: 'வயது', dateOfBirth: 'பிறந்த தேதி', sex: 'பாலினம்', phone: 'தொலைபேசி',
    emergencyContactName: 'அவசர தொடர்பு நபர்', emergencyContactRelation: 'உறவு', emergencyContactPhone: 'அவசர தொடர்பு எண்',
    name: 'பெயர்', diagnosedYear: 'கண்டறியப்பட்ட ஆண்டு', notes: 'குறிப்புகள்', kind: 'வகை', description: 'விவரம்', date: 'தேதி',
    facility: 'மருத்துவமனை / இடம்', specialty: 'சிறப்புத் துறை', clinic: 'கிளினிக்', email: 'மின்னஞ்சல்', time: 'நேரம்', doctor: 'மருத்துவர்',
    purpose: 'நோக்கம்', location: 'இடம்', status: 'நிலை', substance: 'ஒவ்வாமைப் பொருள்', reaction: 'எதிர்வினை', severity: 'தீவிரம்', text: 'குறிப்பு' },
  options: { female: 'பெண்', male: 'ஆண்', other: 'மற்றவை', treatment: 'சிகிச்சை', hospitalization: 'மருத்துவமனை அனுமதி',
    scheduled: 'திட்டமிடப்பட்டது', completed: 'முடிந்தது', cancelled: 'ரத்து', mild: 'லேசானது', moderate: 'மிதமானது', severe: 'கடுமையானது' },
  allergyStatus: { known: 'தெரிந்த ஒவ்வாமைகள் உள்ளன', none_known: 'தெரிந்த ஒவ்வாமை இல்லை', unknown: 'தெரியவில்லை / பதிவு செய்யப்படவில்லை' },
  edit: 'திருத்து', save: 'சேமி', cancel: 'ரத்து', add: '+ சேர்', remove: 'நீக்கு', saving: 'சேமிக்கிறது…', saved: 'சேமிக்கப்பட்டது',
  saveFailed: 'சேமிக்க முடியவில்லை. உள்ளீடுகளைச் சரிபார்க்கவும்.', required: 'கட்டாயம்', notRecorded: 'பதிவு செய்யப்படவில்லை',
  noneRecorded: 'எதுவும் பதிவு செய்யப்படவில்லை', fullNameNote: 'டெமோ நோயாளியின் அடையாளம் — மாற்ற முடியாது.',
  languageNote: 'மேலே உள்ள மொழித் தேர்வில் மாற்றலாம்.', conversationActive: 'ஒரு அறிகுறி பரிசோதனை நடந்துகொண்டிருக்கிறது. அது சேமிக்கப்பட்டுள்ளது.',
  backToConversation: 'உரையாடலுக்குத் திரும்பு', reset: 'டெமோ மட்டும் · மாதிரி சுயவிவரத்தை மீட்டமை', resetTitle: 'மாதிரி சுயவிவரத்தை மீட்டமைக்கவா? (டெமோ மட்டும்)',
  resetBody: 'நீங்கள் திருத்திய அனைத்து சுயவிவரத் தகவல்களும் அசல் மாதிரி டெமோ சுயவிவரத்தால் மாற்றப்படும். ஒவ்வாமை நிலை "தெரியவில்லை" என மாறும். மருந்து உறுதிப்படுத்தல்களும் அறிகுறி உரையாடல்களும் மாறாது.',
  resetConfirm: 'ஆம், டெமோ சுயவிவரத்தை மீட்டமை', resetFailed: 'மீட்டமைக்க முடியவில்லை.', loading: 'ஏற்றுகிறது…', loadFailed: 'சுயவிவரத்தை ஏற்ற முடியவில்லை.',
  nextAppointment: 'அடுத்த சந்திப்பு', noUpcoming: 'வரவிருக்கும் சந்திப்பு எதுவும் பதிவு செய்யப்படவில்லை', viewProfile: 'சுயவிவரத்தைப் பார்',
};

const hi: ProfileStrings = {
  navToday: 'आज', navProfile: 'स्वास्थ्य प्रोफ़ाइल', title: 'मेरी स्वास्थ्य प्रोफ़ाइल',
  subtitle: 'आपकी दर्ज की गई स्वास्थ्य जानकारी, जो आरा याद रखती है।', synthetic: 'नमूना डेटा',
  notice: 'यह मरीज़ द्वारा दर्ज किया गया इतिहास है — डॉक्टर द्वारा सत्यापित जानकारी या चिकित्सा सलाह नहीं। आरा लक्षणों से बीमारी या एलर्जी का अंदाज़ा नहीं लगाती।',
  sections: { about: 'मेरे बारे में', conditions: 'मेरी बीमारियाँ', allergies: 'एलर्जी', treatments: 'इलाज का इतिहास',
    doctors: 'मेरे डॉक्टर', appointments: 'आने वाली अपॉइंटमेंट', notes: 'स्वास्थ्य इतिहास नोट्स' },
  fields: { fullName: 'पूरा नाम', preferredLanguage: 'पसंदीदा भाषा', age: 'उम्र', dateOfBirth: 'जन्म तिथि', sex: 'लिंग', phone: 'फ़ोन',
    emergencyContactName: 'इमरजेंसी संपर्क', emergencyContactRelation: 'रिश्ता', emergencyContactPhone: 'इमरजेंसी संपर्क फ़ोन',
    name: 'नाम', diagnosedYear: 'पता चलने का साल', notes: 'नोट्स', kind: 'प्रकार', description: 'विवरण', date: 'तारीख़',
    facility: 'अस्पताल / जगह', specialty: 'विशेषज्ञता', clinic: 'क्लिनिक', email: 'ईमेल', time: 'समय', doctor: 'डॉक्टर',
    purpose: 'मक़सद', location: 'जगह', status: 'स्थिति', substance: 'किस चीज़ से एलर्जी', reaction: 'प्रतिक्रिया', severity: 'गंभीरता', text: 'नोट' },
  options: { female: 'महिला', male: 'पुरुष', other: 'अन्य', treatment: 'इलाज', hospitalization: 'अस्पताल में भर्ती',
    scheduled: 'तय', completed: 'पूरी हुई', cancelled: 'रद्द', mild: 'हल्की', moderate: 'मध्यम', severe: 'गंभीर' },
  allergyStatus: { known: 'ज्ञात एलर्जी हैं', none_known: 'कोई ज्ञात एलर्जी नहीं', unknown: 'अज्ञात / दर्ज नहीं' },
  edit: 'बदलें', save: 'सेव करें', cancel: 'रद्द करें', add: '+ जोड़ें', remove: 'हटाएँ', saving: 'सेव हो रहा है…', saved: 'सेव हो गया',
  saveFailed: 'सेव नहीं हो सका। कृपया भरी गई जानकारी जाँचें।', required: 'ज़रूरी', notRecorded: 'दर्ज नहीं है',
  noneRecorded: 'कुछ भी दर्ज नहीं है', fullNameNote: 'डेमो मरीज़ की पहचान — बदली नहीं जा सकती।',
  languageNote: 'ऊपर भाषा चुनकर बदलें।', conversationActive: 'एक लक्षण जाँच चल रही है। वह सुरक्षित रखी गई है।',
  backToConversation: 'बातचीत पर लौटें', reset: 'सिर्फ़ डेमो · नमूना प्रोफ़ाइल फिर से लाएँ', resetTitle: 'नमूना प्रोफ़ाइल फिर से लाएँ? (सिर्फ़ डेमो)',
  resetBody: 'आपकी बदली हुई सारी प्रोफ़ाइल जानकारी की जगह मूल नमूना डेमो प्रोफ़ाइल आ जाएगी। एलर्जी की स्थिति "अज्ञात" हो जाएगी। दवाई की पुष्टियाँ और लक्षण बातचीत नहीं बदलेंगी।',
  resetConfirm: 'हाँ, डेमो प्रोफ़ाइल फिर से लाएँ', resetFailed: 'रीसेट नहीं हो सका।', loading: 'लोड हो रहा है…', loadFailed: 'प्रोफ़ाइल लोड नहीं हो सकी।',
  nextAppointment: 'अगली अपॉइंटमेंट', noUpcoming: 'कोई आने वाली अपॉइंटमेंट दर्ज नहीं है', viewProfile: 'प्रोफ़ाइल देखें',
};

const en: ProfileStrings = {
  navToday: 'Today', navProfile: 'Health Profile', title: 'My Health Profile',
  subtitle: 'Your recorded health information that Aara remembers.', synthetic: 'Synthetic data',
  notice: 'Patient-recorded history only — not clinician-verified information or medical advice. Aara never infers diagnoses or allergies from symptoms.',
  sections: { about: 'About Me', conditions: 'My Health Conditions', allergies: 'Allergies', treatments: 'Treatment History',
    doctors: 'My Doctors', appointments: 'Upcoming Appointments', notes: 'Medical History Notes' },
  fields: { fullName: 'Full name', preferredLanguage: 'Preferred language', age: 'Age', dateOfBirth: 'Date of birth', sex: 'Sex', phone: 'Phone',
    emergencyContactName: 'Emergency contact', emergencyContactRelation: 'Relationship', emergencyContactPhone: 'Emergency contact phone',
    name: 'Name', diagnosedYear: 'Year diagnosed', notes: 'Notes', kind: 'Type', description: 'Description', date: 'Date',
    facility: 'Hospital / place', specialty: 'Specialty', clinic: 'Clinic', email: 'Email', time: 'Time', doctor: 'Doctor',
    purpose: 'Purpose', location: 'Place', status: 'Status', substance: 'Allergic to', reaction: 'Reaction', severity: 'Severity', text: 'Note' },
  options: { female: 'Female', male: 'Male', other: 'Other', treatment: 'Treatment', hospitalization: 'Hospital stay',
    scheduled: 'Scheduled', completed: 'Completed', cancelled: 'Cancelled', mild: 'Mild', moderate: 'Moderate', severe: 'Severe' },
  allergyStatus: { known: 'Has known allergies', none_known: 'No known allergies', unknown: 'Unknown / not recorded' },
  edit: 'Edit', save: 'Save', cancel: 'Cancel', add: '+ Add', remove: 'Remove', saving: 'Saving…', saved: 'Saved',
  saveFailed: 'Could not save. Please check the values.', required: 'required', notRecorded: 'Not recorded',
  noneRecorded: 'Nothing recorded', fullNameNote: 'Identity of the synthetic demo patient — cannot be changed.',
  languageNote: 'Change it with the language selector above.', conversationActive: 'A symptom check is in progress. It has been kept.',
  backToConversation: 'Back to the conversation', reset: 'Demo only · Restore synthetic profile', resetTitle: 'Restore the synthetic profile? (Demo only)',
  resetBody: 'All edited profile data will be replaced with the original synthetic demo profile. Allergy status will return to "Unknown". Medicine confirmations and symptom conversations will not change.',
  resetConfirm: 'Yes, restore demo profile', resetFailed: 'Could not restore the profile.', loading: 'Loading…', loadFailed: 'Could not load the profile.',
  nextAppointment: 'Next appointment', noUpcoming: 'No upcoming appointment recorded', viewProfile: 'View profile',
};

export const PROFILE_STRINGS: Record<Lang, ProfileStrings> = { 'ta-IN': ta, 'hi-IN': hi, 'en-IN': en };
export function profileStrings(lang: Lang): ProfileStrings { return PROFILE_STRINGS[lang] ?? PROFILE_STRINGS['en-IN']; }

/** Label for a stored option value (e.g. "hospitalization"), falling back to the raw value. */
export function optionLabel(p: ProfileStrings, value: unknown): string {
  return typeof value === 'string' ? p.options[value] ?? value : '';
}
