// Health memory (Sprint 2): symptom journal, factual timeline and consultation summary. Pure helpers + labels.
import type { Lang } from './i18n.ts';

export type Severity = 'mild' | 'moderate' | 'severe' | 'not_stated';
export type SymptomEntry = { id: number; symptom: string; onsetDate: string | null; onsetText: string | null; duration: string | null;
  severity: Severity; notes: string | null; source: string; createdAt: string };
export type TimelineEvent = { date: string; at: string; dateType: string; kind: string; text: string; source: string | null; basis: string };
export type Timeline = { events: TimelineEvent[]; undatedMedicines: { medicine: string; strength: string; note: string }[]; note: string };
export type SymptomForm = { symptom: string; onsetDate: string; onsetText: string; duration: string; severity: Severity; notes: string };
export const emptySymptomForm: SymptomForm = { symptom: '', onsetDate: '', onsetText: '', duration: '', severity: 'not_stated', notes: '' };
export const SEVERITIES: Severity[] = ['not_stated', 'mild', 'moderate', 'severe'];

/** Request body: blanks are omitted ("not stated"), never guessed. Returns null when the symptom itself is missing. */
export function symptomPayload(f: SymptomForm): Record<string, string> | null {
  const symptom = f.symptom.trim();
  if (!symptom) return null;
  const out: Record<string, string> = { symptom, severity: f.severity };
  for (const k of ['onsetDate', 'onsetText', 'duration', 'notes'] as const) if (f[k].trim()) out[k] = f[k].trim();
  return out;
}

type ClipboardLike = { writeText(text: string): Promise<void> } | undefined;
/** Copy plain text; resolves false (never throws) when the browser blocks clipboard access. */
export async function copyText(text: string, clipboard: ClipboardLike): Promise<boolean> {
  try { if (!clipboard) return false; await clipboard.writeText(text); return true; } catch { return false; }
}

export const SUMMARY_SECTIONS = ['patient', 'conditions', 'allergies', 'activeMedications', 'recentMedicationChanges', 'sourcePrescriptions',
  'patientReportedSymptoms', 'chronology', 'concerns', 'publishedReferences', 'awaitingReview'] as const;
export type SummarySection = typeof SUMMARY_SECTIONS[number];

export type MemoryStrings = {
  title: string; subtitle: string; rxUpdates: string; rxUpdatesEmpty: string; changed: (names: string) => string; confirmedOn: (d: string) => string;
  symptomsTitle: string; symptomsEmpty: string; addSymptom: string; save: string; cancel: string; saved: string; needSymptom: string;
  fields: Record<'symptom' | 'onsetDate' | 'onsetText' | 'duration' | 'severity' | 'notes', string>; severity: Record<Severity, string>;
  patientReported: string; fromConversation: string; urgentTitle: string; urgentBody: string;
  timelineTitle: string; timelineEmpty: string; timelineNote: string; dateTypes: Record<string, string>; undated: string;
  summaryTitle: string; prepareSummary: string; reviewBeforeSharing: string; print: string; copy: string; copied: string; copyFailed: string;
  close: string; error: string; englishNote: string;
  resetAll: string; resetAllTitle: string; resetAllBody: string; resetAllConfirm: string;
  chooseSections: string; sectionsHint: string; sections: Record<SummarySection, string>; selectAll: string; selectNone: string;
};

const en: MemoryStrings = {
  title: 'Health memory', subtitle: 'Your recorded prescription updates, symptoms and a timeline to share with your doctor.',
  rxUpdates: 'Recent prescription updates', rxUpdatesEmpty: 'No prescription changes confirmed yet.', changed: n => `Changed: ${n}`,
  confirmedOn: d => `Confirmed by you on ${d}`,
  symptomsTitle: 'Recorded symptoms', symptomsEmpty: 'No symptoms recorded yet.', addSymptom: 'Record a symptom', save: 'Save symptom', cancel: 'Cancel',
  saved: 'Symptom saved.', needSymptom: 'Please describe the symptom.',
  fields: { symptom: 'Symptom', onsetDate: 'When it started (date)', onsetText: 'When it started (your words)', duration: 'How long', severity: 'How bad (your view)', notes: 'Anything else' },
  severity: { not_stated: 'Not stated', mild: 'Mild', moderate: 'Moderate', severe: 'Severe' },
  patientReported: 'Patient-reported', fromConversation: 'From a symptom conversation',
  urgentTitle: 'This may be urgent', urgentBody: 'What you wrote may include a warning sign. If you have it now, call 108 or go to the nearest hospital immediately. Aara is not clinically validated and cannot rule out urgent illness.',
  timelineTitle: 'Symptom and medicine timeline', timelineEmpty: 'Nothing recorded yet.',
  timelineNote: 'Listed in date order to help you talk with your doctor. Things happening close together does not mean one caused the other.',
  dateTypes: { recorded_change_date: 'Recorded change', recorded_date: 'Recorded', patient_reported_onset: 'Onset you reported' },
  undated: 'Start date not recorded',
  summaryTitle: 'Consultation summary', prepareSummary: 'Prepare consultation summary',
  reviewBeforeSharing: 'Check this summary before you share it. It is built only from your records; it is not a diagnosis and not clinician-verified.',
  print: 'Print or save as PDF', copy: 'Copy text', copied: 'Copied.', copyFailed: 'Copy is not available here — select the text and copy it.',
  close: 'Close', error: 'Something went wrong. Please try again.', englishNote: 'Clinical details are shown in English exactly as recorded.', resetAll: 'Demo only · Start a clean demo session', resetAllTitle: 'Reset the whole demo? (Demo only)', resetAllBody: 'The synthetic schedule and profile are restored. All prescriptions, dose confirmations, symptom conversations, recorded symptoms, saved questions and conversation memory are removed.', resetAllConfirm: 'Yes, reset the demo', chooseSections: 'Choose what to include', sectionsHint: 'The text below is exactly what will be copied or printed. Left-out sections are named at the end. Nothing is sent anywhere.',
  sections: { patient: 'Patient', conditions: 'Conditions', allergies: 'Allergies', activeMedications: 'Active medications', recentMedicationChanges: 'Recent medication changes',
    sourcePrescriptions: 'Source prescriptions', patientReportedSymptoms: 'Symptoms you reported', chronology: 'Timeline', concerns: 'Your questions',
    publishedReferences: 'Published medicine information', awaitingReview: 'Unknown or unverified information' }, selectAll: 'Select all', selectNone: 'Clear all',
};
const hi: MemoryStrings = {
  title: 'स्वास्थ्य स्मृति', subtitle: 'आपके दर्ज पर्चा-बदलाव, लक्षण और डॉक्टर को दिखाने के लिए एक समयरेखा।',
  rxUpdates: 'हाल के पर्चा-बदलाव', rxUpdatesEmpty: 'अभी तक किसी पर्चे के बदलाव की पुष्टि नहीं हुई।', changed: n => `बदली गई: ${n}`,
  confirmedOn: d => `आपने ${d} को पुष्टि की`,
  symptomsTitle: 'दर्ज लक्षण', symptomsEmpty: 'अभी कोई लक्षण दर्ज नहीं है।', addSymptom: 'लक्षण दर्ज करें', save: 'लक्षण सेव करें', cancel: 'रद्द करें',
  saved: 'लक्षण सेव हो गया।', needSymptom: 'कृपया लक्षण लिखिए।',
  fields: { symptom: 'लक्षण', onsetDate: 'कब शुरू हुआ (तारीख़)', onsetText: 'कब शुरू हुआ (आपके शब्दों में)', duration: 'कितने समय से', severity: 'कितना ज़्यादा (आपकी राय)', notes: 'और कुछ' },
  severity: { not_stated: 'नहीं बताया', mild: 'हल्का', moderate: 'मध्यम', severe: 'ज़्यादा' },
  patientReported: 'मरीज़ द्वारा बताया गया', fromConversation: 'लक्षण बातचीत से',
  urgentTitle: 'यह ज़रूरी हो सकता है', urgentBody: 'आपने जो लिखा उसमें ख़तरे का कोई लक्षण हो सकता है। अगर अभी ऐसा है, तो 108 पर कॉल कीजिए या तुरंत नज़दीकी अस्पताल जाइए। आरा चिकित्सकीय रूप से प्रमाणित नहीं है और गंभीर बीमारी को नकार नहीं सकती।',
  timelineTitle: 'लक्षण और दवा की समयरेखा', timelineEmpty: 'अभी कुछ दर्ज नहीं है।',
  timelineNote: 'डॉक्टर से बात करने में मदद के लिए तारीख़ के क्रम में। पास-पास हुई बातों का मतलब यह नहीं कि एक से दूसरी हुई।',
  dateTypes: { recorded_change_date: 'दर्ज बदलाव', recorded_date: 'दर्ज', patient_reported_onset: 'आपका बताया शुरू होने का समय' },
  undated: 'शुरू होने की तारीख़ दर्ज नहीं',
  summaryTitle: 'परामर्श सारांश', prepareSummary: 'परामर्श सारांश बनाइए',
  reviewBeforeSharing: 'साझा करने से पहले यह सारांश जाँच लीजिए। यह सिर्फ़ आपके रिकॉर्ड से बना है; यह निदान नहीं है और डॉक्टर द्वारा सत्यापित नहीं है।',
  print: 'प्रिंट करें या PDF सेव करें', copy: 'टेक्स्ट कॉपी करें', copied: 'कॉपी हो गया।', copyFailed: 'यहाँ कॉपी उपलब्ध नहीं है — टेक्स्ट चुनकर कॉपी कीजिए।',
  close: 'बंद करें', error: 'कुछ गड़बड़ हुई। कृपया फिर कोशिश करें।', englishNote: 'चिकित्सा विवरण ठीक वैसे ही अंग्रेज़ी में दिखाए गए हैं जैसे दर्ज हैं।', resetAll: 'सिर्फ़ डेमो · नया साफ़ डेमो सत्र शुरू करें', resetAllTitle: 'पूरा डेमो रीसेट करें? (सिर्फ़ डेमो)', resetAllBody: 'नमूना दवा-सूची और प्रोफ़ाइल वापस आ जाएँगी। सभी पर्चे, दवाई की पुष्टियाँ, लक्षण बातचीत, दर्ज लक्षण, सेव किए सवाल और बातचीत की याद हट जाएगी।', resetAllConfirm: 'हाँ, डेमो रीसेट करें', chooseSections: 'चुनिए क्या शामिल करना है', sectionsHint: 'नीचे का टेक्स्ट ठीक वही है जो कॉपी या प्रिंट होगा। छोड़े गए हिस्सों के नाम आख़िर में लिखे होते हैं। कुछ भी कहीं भेजा नहीं जाता।',
  sections: { patient: 'मरीज़', conditions: 'बीमारियाँ', allergies: 'एलर्जी', activeMedications: 'चालू दवाइयाँ', recentMedicationChanges: 'हाल के दवा-बदलाव',
    sourcePrescriptions: 'स्रोत पर्चे', patientReportedSymptoms: 'आपके बताए लक्षण', chronology: 'समयरेखा', concerns: 'आपके सवाल',
    publishedReferences: 'प्रकाशित दवा जानकारी', awaitingReview: 'अज्ञात या असत्यापित जानकारी' }, selectAll: 'सब चुनें', selectNone: 'सब हटाएँ',
};
const ta: MemoryStrings = {
  title: 'உடல்நல நினைவகம்', subtitle: 'உங்கள் பதிவான மருந்துச்சீட்டு மாற்றங்கள், அறிகுறிகள் மற்றும் மருத்துவரிடம் காட்ட ஒரு காலவரிசை.',
  rxUpdates: 'சமீபத்திய மருந்துச்சீட்டு மாற்றங்கள்', rxUpdatesEmpty: 'இன்னும் எந்த மருந்துச்சீட்டு மாற்றமும் உறுதிப்படுத்தப்படவில்லை.', changed: n => `மாறியவை: ${n}`,
  confirmedOn: d => `${d} அன்று நீங்கள் உறுதிப்படுத்தினீர்கள்`,
  symptomsTitle: 'பதிவான அறிகுறிகள்', symptomsEmpty: 'இன்னும் அறிகுறி எதுவும் பதிவாகவில்லை.', addSymptom: 'அறிகுறியைப் பதிவு செய்', save: 'அறிகுறியைச் சேமி', cancel: 'ரத்து',
  saved: 'அறிகுறி சேமிக்கப்பட்டது.', needSymptom: 'அறிகுறியை விவரியுங்கள்.',
  fields: { symptom: 'அறிகுறி', onsetDate: 'எப்போது தொடங்கியது (தேதி)', onsetText: 'எப்போது தொடங்கியது (உங்கள் வார்த்தைகளில்)', duration: 'எவ்வளவு காலமாக', severity: 'எவ்வளவு தீவிரம் (உங்கள் பார்வை)', notes: 'வேறு ஏதாவது' },
  severity: { not_stated: 'சொல்லப்படவில்லை', mild: 'லேசானது', moderate: 'மிதமானது', severe: 'கடுமையானது' },
  patientReported: 'நோயாளி தெரிவித்தது', fromConversation: 'அறிகுறி உரையாடலிலிருந்து',
  urgentTitle: 'இது அவசரமாக இருக்கலாம்', urgentBody: 'நீங்கள் எழுதியதில் அவசர அறிகுறி இருக்கலாம். இப்போது அது இருந்தால், 108-ஐ அழையுங்கள் அல்லது உடனே அருகிலுள்ள மருத்துவமனைக்குச் செல்லுங்கள். ஆரா மருத்துவ ரீதியாகச் சரிபார்க்கப்படவில்லை; அவசர நோயை நிராகரிக்க முடியாது.',
  timelineTitle: 'அறிகுறி மற்றும் மருந்து காலவரிசை', timelineEmpty: 'இன்னும் எதுவும் பதிவாகவில்லை.',
  timelineNote: 'மருத்துவரிடம் பேச உதவ தேதி வரிசையில். அருகருகே நடந்தவை ஒன்றால் மற்றொன்று ஏற்பட்டது என்று பொருளல்ல.',
  dateTypes: { recorded_change_date: 'பதிவான மாற்றம்', recorded_date: 'பதிவு', patient_reported_onset: 'நீங்கள் சொன்ன தொடக்கம்' },
  undated: 'தொடக்கத் தேதி பதிவாகவில்லை',
  summaryTitle: 'ஆலோசனைச் சுருக்கம்', prepareSummary: 'ஆலோசனைச் சுருக்கத்தைத் தயார் செய்',
  reviewBeforeSharing: 'பகிர்வதற்கு முன் இந்தச் சுருக்கத்தைச் சரிபாருங்கள். இது உங்கள் பதிவுகளிலிருந்து மட்டுமே உருவாக்கப்பட்டது; இது நோயறிதல் அல்ல, மருத்துவர் சரிபார்த்ததும் அல்ல.',
  print: 'அச்சிடு அல்லது PDF ஆகச் சேமி', copy: 'உரையை நகலெடு', copied: 'நகலெடுக்கப்பட்டது.', copyFailed: 'இங்கே நகலெடுக்க முடியாது — உரையைத் தேர்ந்தெடுத்து நகலெடுங்கள்.',
  close: 'மூடு', error: 'ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.', englishNote: 'மருத்துவ விவரங்கள் பதிவானபடியே ஆங்கிலத்தில் காட்டப்படுகின்றன.', resetAll: 'டெமோ மட்டும் · புதிய சுத்தமான டெமோ அமர்வைத் தொடங்கு', resetAllTitle: 'முழு டெமோவையும் மீட்டமைக்கவா? (டெமோ மட்டும்)', resetAllBody: 'மாதிரி அட்டவணையும் சுயவிவரமும் மீட்டெடுக்கப்படும். அனைத்து மருந்துச்சீட்டுகள், மருந்து உறுதிப்படுத்தல்கள், அறிகுறி உரையாடல்கள், பதிவான அறிகுறிகள், சேமித்த கேள்விகள், உரையாடல் நினைவகம் நீக்கப்படும்.', resetAllConfirm: 'ஆம், டெமோவை மீட்டமை', chooseSections: 'எதைச் சேர்க்க வேண்டும் என்று தேர்ந்தெடுங்கள்', sectionsHint: 'கீழே உள்ள உரையே நகலெடுக்கப்படும் அல்லது அச்சிடப்படும். விடுபட்ட பகுதிகளின் பெயர்கள் இறுதியில் குறிப்பிடப்படும். எதுவும் எங்கும் அனுப்பப்படாது.',
  sections: { patient: 'நோயாளி', conditions: 'உடல்நல பிரச்சனைகள்', allergies: 'ஒவ்வாமைகள்', activeMedications: 'தற்போதைய மருந்துகள்', recentMedicationChanges: 'சமீபத்திய மருந்து மாற்றங்கள்',
    sourcePrescriptions: 'மூல மருந்துச்சீட்டுகள்', patientReportedSymptoms: 'நீங்கள் தெரிவித்த அறிகுறிகள்', chronology: 'காலவரிசை', concerns: 'உங்கள் கேள்விகள்',
    publishedReferences: 'வெளியிடப்பட்ட மருந்துத் தகவல்', awaitingReview: 'தெரியாத அல்லது சரிபார்க்கப்படாத தகவல்' }, selectAll: 'அனைத்தையும் தேர்ந்தெடு', selectNone: 'அனைத்தையும் நீக்கு',
};
export const MEMORY_STRINGS: Record<Lang, MemoryStrings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function memoryStrings(lang: Lang): MemoryStrings { return MEMORY_STRINGS[lang] ?? en; }
