// Prescription screen helpers and labels (unit tested with `node --test`).
import type { Lang } from './i18n.ts';
import type { Classification, Extraction, RxEvent } from './rxReviewUi.ts';

export type RxStatus = 'draft' | 'activated' | 'rejected';
export type Verification = 'unverified' | 'patient_confirmed' | 'clinician_verified';
export type Action = 'add' | 'update' | 'discontinue';
export type Decision = 'pending' | 'accepted' | 'rejected';
export type RxItem = {
  id: string; action: Action; targetMedicineId: string | null; name: string | null; strength: string | null; time: string | null;
  instruction: string | null; source: string; origin: 'demo_candidate' | 'patient_entered' | 'extracted'; decision: Decision; corrected: boolean; missing: string[];
  dose?: string | null; frequency?: string | null; timing?: string | null; duration?: string | null; route?: string | null; formulation?: string | null;
  genericName?: string | null; sourcePage?: number | null; flags?: string[]; openFlags?: string[]; correctedFields?: string[];
  extracted?: Record<string, unknown> | null;
};
export type Values = { name: string | null; strength: string | null; time: string | null; instruction: string | null; dose?: string | null; frequency?: string | null; duration?: string | null };
export type Blocker = { itemId: string | null; code: string; message: string };
export type Plan = {
  additions: { itemId: string; after: Values }[];
  updates: { itemId: string; medicineId: string; before: Values; after: Values; changed: string[]; newlyRecorded?: string[] }[];
  discontinuations: { itemId: string; medicineId: string; before: Values }[];
  rejected: { itemId: string; name: string | null; action: Action }[];
  unchanged: (Values & { id: string })[];
  blockers: Blocker[]; planToken: string; canActivate: boolean;
  confirmedUnchanged?: { itemId: string; medicineId: string; values: Values }[]; classifications?: Classification[];
};
export type Prescription = {
  id: string; title: string; kind: 'demo' | 'upload' | 'sample'; synthetic: boolean; prescribedDate: string | null; clinicianName: string | null;
  clinicianRegistration: string | null; status: RxStatus; verification: Verification;
  file: { name: string; contentType: string; sizeBytes: number } | null; createdAt: string; activatedAt: string | null;
  counts?: Record<Decision, number>; items?: RxItem[]; plan?: Plan | null;
  activation?: { added: string[]; updated: string[]; discontinued: string[]; unchanged: string[] } | null;
  extraction?: Extraction; pages?: { page: number; text: string }[]; events?: RxEvent[];
  recordedChanges?: { added: string[]; updated: string[]; discontinued: string[] } | null; recordedChangeNames?: string[];
};

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;  // matches the server default (AARA_MAX_UPLOAD_MB)
const ACCEPTED: Record<string, string[]> = { pdf: ['application/pdf'], png: ['image/png'], jpg: ['image/jpeg'], jpeg: ['image/jpeg'] };
export const ACCEPT_ATTR = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png';

/** Client-side check before uploading (the server validates again, including the file's content). */
export function validateFile(file: { name: string; size: number; type: string } | null): 'none' | 'type' | 'size' | 'empty' | null {
  if (!file) return 'none';
  const ext = file.name.includes('.') ? file.name.split('.').pop()!.toLowerCase() : '';
  if (!ACCEPTED[ext] || (file.type && !ACCEPTED[ext].includes(file.type))) return 'type';
  if (file.size === 0) return 'empty';
  if (file.size > MAX_UPLOAD_BYTES) return 'size';
  return null;
}

export function contentTypeFor(file: { name: string; type: string }): string {
  const ext = file.name.split('.').pop()!.toLowerCase();
  return file.type || ACCEPTED[ext]?.[0] || 'application/octet-stream';
}

export function uploadUrl(file: { name: string }, meta: { prescribedDate?: string; clinicianName?: string; clinicianRegistration?: string }): string {
  const q = new URLSearchParams({ filename: file.name });
  for (const [k, v] of Object.entries(meta)) if (v && v.trim()) q.set(k, v.trim());
  return `/api/prescriptions/upload?${q.toString()}`;
}

/** Values sent when the patient corrects a line: blanks become "not recorded", never guessed. */
export function editPayload(form: Record<string, string>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const k of ['action', 'targetMedicineId', 'name', 'strength', 'time', 'instruction', 'dose', 'frequency', 'duration']) {
    if (k in form) out[k] = form[k].trim() ? form[k].trim() : null;
  }
  if (out.action === 'add') out.targetMedicineId = null;
  return out;
}

export function fileSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

// --------------------------------------------------------------------------
// Labels
// --------------------------------------------------------------------------

export type RxStrings = {
  nav: string; title: string; subtitle: string; notice: string; loadDemo: string; demoBadge: string;
  uploadTitle: string; chooseFile: string; fileHint: string; prescribedDate: string; clinicianName: string; clinicianRegistration: string;
  optional: string; upload: string; uploading: string; uploadError: Record<'none' | 'type' | 'size' | 'empty' | 'server', string>;
  listTitle: string; listEmpty: string; open: string; back: string; viewDocument: string; noDocument: string;
  status: Record<RxStatus, string>; verification: Record<Verification, string>; verificationHelp: string;
  action: Record<Action, string>; decision: Record<Decision, string>;
  accept: string; reject: string; undo: string; edit: string; save: string; cancel: string;
  fields: Record<'name' | 'strength' | 'time' | 'instruction' | 'action' | 'target', string>;
  missing: string; notRecorded: string; source: string; corrected: string; patientEntered: string; demoCandidate: string;
  addLine: string; addLineHint: string; reviewTitle: string; planTitle: string; additions: string; updates: string; discontinuations: string;
  unchanged: string; unchangedHint: string; rejectedLines: string; blockersTitle: string; before: string; after: string; none: string;
  activate: string; activateTitle: string; activateBody: string; ackLabel: string; activateConfirm: string; activated: string;
  stale: string; rejectRx: string; rejectTitle: string; rejectBody: string; rejectConfirm: string;
  resetDemo: string; resetTitle: string; resetBody: string; resetConfirm: string; errorGeneric: string;
  medVerified: string; medPatientConfirmed: string; selectMedicine: string; noDecisionsYet: string;
  demoWarningTitle: string; demoWarningBody: string; demoListNote: string; clinicianAckLabel: string; uploadsDisabled: string;
  blockers: Record<string, (name: string) => string>;
};

const en: RxStrings = {
  nav: 'Prescriptions', title: 'My Prescriptions',
  subtitle: 'Review a prescription line by line, then confirm the changes to your medicine schedule.',
  notice: 'Aara can read text-based PDF prescriptions on its own server (never sent to an external AI). What it reads is only a suggestion: every line must be reviewed and confirmed by you. Your confirmation is not clinician verification, and Aara never starts, stops or changes a medicine on its own.',
  loadDemo: 'Load synthetic demo prescription', demoBadge: 'Synthetic demo',
  uploadTitle: 'Upload a prescription document', chooseFile: 'Prescription file', fileHint: 'PDF, JPG or PNG, up to 10 MB. Text-based PDFs are read for you to review; photos and scans are not read — you type the lines in.',
  prescribedDate: 'Prescription date', clinicianName: 'Doctor’s name', clinicianRegistration: 'Doctor’s registration no.', optional: 'optional',
  upload: 'Upload', uploading: 'Uploading…',
  uploadError: { none: 'Choose a file first.', type: 'Only PDF, JPG or PNG files are accepted.', size: 'The file is larger than 10 MB.',
    empty: 'The file is empty.', server: 'The upload was rejected. Check the file and try again.' },
  listTitle: 'Prescriptions', listEmpty: 'No prescriptions yet. Try the sample prescription or upload a document.', open: 'Review', back: '← All prescriptions',
  viewDocument: 'View document', noDocument: 'No document (synthetic demo data)',
  status: { draft: 'Draft · needs review', activated: 'Activated', rejected: 'Rejected' },
  verification: { unverified: 'Not verified', patient_confirmed: 'Patient-confirmed', clinician_verified: 'Clinician-verified' },
  verificationHelp: 'Patient-confirmed means you reviewed it. It is not clinician verification, which this demo cannot provide.',
  action: { add: 'New medicine', update: 'Change to a current medicine', discontinue: 'Stop a current medicine' },
  decision: { pending: 'Needs your decision', accepted: 'Accepted', rejected: 'Rejected' },
  accept: 'Accept', reject: 'Reject', undo: 'Undo', edit: 'Correct', save: 'Save correction', cancel: 'Cancel',
  fields: { name: 'Medicine', strength: 'Strength', time: 'Time', instruction: 'Instructions', action: 'Type of change', target: 'Current medicine' },
  missing: 'Missing', notRecorded: 'Not recorded', source: 'Source', corrected: 'Corrected by you', patientEntered: 'Entered by you',
  demoCandidate: 'Synthetic demo line',
  addLine: '+ Add a line from this prescription', addLineHint: 'Type exactly what is printed. Leave unknown details empty — Aara will not guess them.',
  reviewTitle: 'Review each line', planTitle: 'Changes to your schedule', additions: 'Medicines to add', updates: 'Medicines to change',
  discontinuations: 'Medicines to stop', unchanged: 'Staying active', unchangedHint: 'Not on this prescription — these stay in your schedule.',
  rejectedLines: 'Rejected lines (no change)', blockersTitle: 'Before you can activate', before: 'Now', after: 'After', none: 'None',
  activate: 'Review and activate schedule', activateTitle: 'Apply these changes to your medication schedule?',
  activateBody: 'Your medicine schedule will change exactly as listed. Your past dose confirmations are kept. This is your confirmation, not a doctor’s verification — if anything is unclear, check with your doctor first.',
  ackLabel: 'I have checked every addition, change and stop above against the original prescription.', activateConfirm: 'Yes, activate the schedule',
  activated: 'Schedule activated. Aara now uses it for your medicine reminders and answers.',
  stale: 'Something changed since you reviewed this. Please review the changes again.',
  rejectRx: 'Reject this prescription', rejectTitle: 'Reject this prescription?',
  rejectBody: 'No changes will be made to your medicine schedule. The document stays in your list as rejected.', rejectConfirm: 'Yes, reject it',
  resetDemo: 'Demo only · Reset schedule and prescriptions', resetTitle: 'Reset the demo schedule? (Demo only)',
  resetBody: 'The original synthetic schedule is restored and all prescriptions and uploaded files are removed. Dose confirmations, your health profile and symptom conversations are kept.',
  resetConfirm: 'Yes, reset the demo', errorGeneric: 'Something went wrong. Please try again.',
  medVerified: 'Verified sample', medPatientConfirmed: 'Patient-confirmed · not clinician-verified', selectMedicine: 'Choose a medicine',
  noDecisionsYet: 'Accept or reject each line to see the changes.',
  demoWarningTitle: 'Synthetic demo only — not real medical instructions',
  demoWarningBody: 'This prescription is fictional. Its changes — moving Metformin to 20:30 after dinner and stopping Atorvastatin — exist only to show how Aara works. They are not instructions or permission for any real person to change, stop or start a medicine. Real treatment changes must be confirmed with the prescribing clinician.',
  demoListNote: 'Fictional changes for demonstration only — not medical instructions.',
  uploadsDisabled: 'Uploads are turned off on this public demo so that no real medical records are stored. Use the sample prescription above.',
  clinicianAckLabel: 'I understand that confirming records my own understanding of the prescription. It is not clinical approval or clinician verification, and any real change to my treatment must first be confirmed with my prescribing clinician.',
  blockers: {
    needs_decision: n => `Accept or reject “${n}”.`, missing: n => `“${n}” is missing details. Fill them in from the prescription, or reject the line.`,
    duplicate: n => `“${n}” is already in your schedule. Change the line to “Change to a current medicine”, or reject it.`,
    conflict: n => `More than one line changes “${n}”. Reject one of them.`, no_target: n => `Choose which current medicine “${n}” refers to.`,
    no_change: n => `“${n}” matches your current schedule. Reject it instead.`, needs_review: n => `“${n}” needs checking against the original document. Correct it, or reject it.`, nothing_to_activate: () => 'No accepted changes. Reject the prescription instead.',
  },
};

const hi: RxStrings = {
  nav: 'पर्चे', title: 'मेरे पर्चे', subtitle: 'पर्चे की हर लाइन जाँचिए, फिर अपनी दवा-सूची के बदलावों की पुष्टि कीजिए।',
  notice: 'आरा टेक्स्ट वाले PDF पर्चे अपने सर्वर पर ही पढ़ सकती है (किसी बाहरी AI को नहीं भेजे जाते)। आरा जो पढ़ती है वह सिर्फ़ सुझाव है: हर लाइन आपको ख़ुद जाँचकर पुष्टि करनी होगी। आपकी पुष्टि डॉक्टर द्वारा सत्यापन नहीं है, और आरा कभी अपने आप कोई दवा शुरू, बंद या बदलती नहीं।',
  loadDemo: 'नमूना डेमो पर्चा लोड करें', demoBadge: 'नमूना डेमो',
  uploadTitle: 'पर्चे का दस्तावेज़ अपलोड करें', chooseFile: 'पर्चे की फ़ाइल', fileHint: 'PDF, JPG या PNG, 10 MB तक। टेक्स्ट वाले PDF आपकी जाँच के लिए पढ़े जाते हैं; फ़ोटो और स्कैन नहीं पढ़े जाते — लाइनें आप ख़ुद लिखते हैं।',
  prescribedDate: 'पर्चे की तारीख़', clinicianName: 'डॉक्टर का नाम', clinicianRegistration: 'डॉक्टर का रजिस्ट्रेशन नंबर', optional: 'वैकल्पिक',
  upload: 'अपलोड करें', uploading: 'अपलोड हो रहा है…',
  uploadError: { none: 'पहले फ़ाइल चुनिए।', type: 'सिर्फ़ PDF, JPG या PNG फ़ाइलें ली जाती हैं।', size: 'फ़ाइल 10 MB से बड़ी है।',
    empty: 'फ़ाइल ख़ाली है।', server: 'अपलोड स्वीकार नहीं हुआ। फ़ाइल जाँचकर फिर कोशिश करें।' },
  listTitle: 'पर्चे', listEmpty: 'अभी कोई पर्चा नहीं है। नमूना पर्चा आज़माएँ या दस्तावेज़ अपलोड करें।', open: 'जाँचें', back: '← सभी पर्चे',
  viewDocument: 'दस्तावेज़ देखें', noDocument: 'कोई दस्तावेज़ नहीं (नमूना डेमो डेटा)',
  status: { draft: 'ड्राफ़्ट · जाँच बाक़ी', activated: 'लागू किया गया', rejected: 'अस्वीकार किया गया' },
  verification: { unverified: 'सत्यापित नहीं', patient_confirmed: 'मरीज़ द्वारा पुष्टि', clinician_verified: 'डॉक्टर द्वारा सत्यापित' },
  verificationHelp: 'मरीज़ द्वारा पुष्टि का मतलब है कि आपने इसे जाँचा है। यह डॉक्टर द्वारा सत्यापन नहीं है, जो यह डेमो नहीं कर सकता।',
  action: { add: 'नई दवा', update: 'मौजूदा दवा में बदलाव', discontinue: 'मौजूदा दवा बंद' },
  decision: { pending: 'आपका फ़ैसला बाक़ी', accepted: 'स्वीकार', rejected: 'अस्वीकार' },
  accept: 'स्वीकार करें', reject: 'अस्वीकार करें', undo: 'वापस लें', edit: 'सुधारें', save: 'सुधार सेव करें', cancel: 'रद्द करें',
  fields: { name: 'दवा', strength: 'ताक़त', time: 'समय', instruction: 'निर्देश', action: 'बदलाव का प्रकार', target: 'मौजूदा दवा' },
  missing: 'जानकारी नहीं', notRecorded: 'दर्ज नहीं है', source: 'स्रोत', corrected: 'आपने सुधारा', patientEntered: 'आपने लिखा', demoCandidate: 'नमूना डेमो लाइन',
  addLine: '+ इस पर्चे से एक लाइन जोड़ें', addLineHint: 'जो छपा है, वही लिखिए। जो जानकारी नहीं पता, उसे ख़ाली छोड़िए — आरा अंदाज़ा नहीं लगाएगी।',
  reviewTitle: 'हर लाइन जाँचें', planTitle: 'आपकी दवा-सूची में बदलाव', additions: 'जोड़ी जाने वाली दवाइयाँ', updates: 'बदली जाने वाली दवाइयाँ',
  discontinuations: 'बंद की जाने वाली दवाइयाँ', unchanged: 'जारी रहेंगी', unchangedHint: 'इस पर्चे में नहीं — ये आपकी सूची में बनी रहेंगी।',
  rejectedLines: 'अस्वीकार की गई लाइनें (कोई बदलाव नहीं)', blockersTitle: 'लागू करने से पहले', before: 'अभी', after: 'बाद में', none: 'कोई नहीं',
  activate: 'जाँचकर दवा-सूची लागू करें', activateTitle: 'क्या ये बदलाव अपनी दवा-सूची में लागू करें?',
  activateBody: 'आपकी दवा-सूची ठीक ऊपर लिखे अनुसार बदलेगी। पहले की गई पुष्टियाँ सुरक्षित रहेंगी। यह आपकी पुष्टि है, डॉक्टर का सत्यापन नहीं — कुछ भी साफ़ न हो तो पहले अपने डॉक्टर से पूछिए।',
  ackLabel: 'मैंने ऊपर लिखे हर जोड़, बदलाव और बंद को मूल पर्चे से मिलाकर जाँच लिया है।', activateConfirm: 'हाँ, दवा-सूची लागू करें',
  activated: 'दवा-सूची लागू हो गई। अब आरा इसी के अनुसार याद दिलाएगी और जवाब देगी।',
  stale: 'आपके जाँचने के बाद कुछ बदल गया है। कृपया बदलाव फिर से जाँचें।',
  rejectRx: 'यह पर्चा अस्वीकार करें', rejectTitle: 'यह पर्चा अस्वीकार करें?',
  rejectBody: 'आपकी दवा-सूची में कोई बदलाव नहीं होगा। दस्तावेज़ सूची में अस्वीकार के रूप में रहेगा।', rejectConfirm: 'हाँ, अस्वीकार करें',
  resetDemo: 'सिर्फ़ डेमो · दवा-सूची और पर्चे रीसेट करें', resetTitle: 'डेमो दवा-सूची रीसेट करें? (सिर्फ़ डेमो)',
  resetBody: 'मूल नमूना दवा-सूची वापस आ जाएगी और सभी पर्चे व अपलोड की गई फ़ाइलें हट जाएँगी। दवाई की पुष्टियाँ, स्वास्थ्य प्रोफ़ाइल और लक्षण बातचीत बनी रहेंगी।',
  resetConfirm: 'हाँ, डेमो रीसेट करें', errorGeneric: 'कुछ गड़बड़ हुई। कृपया फिर कोशिश करें।',
  medVerified: 'सत्यापित नमूना', medPatientConfirmed: 'मरीज़ द्वारा पुष्टि · डॉक्टर द्वारा सत्यापित नहीं', selectMedicine: 'दवा चुनें',
  noDecisionsYet: 'बदलाव देखने के लिए हर लाइन स्वीकार या अस्वीकार करें।',
  demoWarningTitle: 'सिर्फ़ नमूना डेमो — असली चिकित्सा निर्देश नहीं',
  demoWarningBody: 'यह पर्चा काल्पनिक है। इसके बदलाव — Metformin को रात के खाने के बाद 20:30 पर करना और Atorvastatin बंद करना — सिर्फ़ यह दिखाने के लिए हैं कि आरा कैसे काम करती है। ये किसी असली व्यक्ति के लिए कोई दवा बदलने, बंद करने या शुरू करने का निर्देश या अनुमति नहीं हैं। इलाज में असली बदलाव की पुष्टि पर्चा लिखने वाले डॉक्टर से ही होनी चाहिए।',
  demoListNote: 'सिर्फ़ दिखाने के लिए काल्पनिक बदलाव — चिकित्सा निर्देश नहीं।',
  uploadsDisabled: 'इस सार्वजनिक डेमो पर अपलोड बंद है, ताकि कोई असली मेडिकल रिकॉर्ड न रखा जाए। ऊपर दिया नमूना पर्चा इस्तेमाल करें।',
  clinicianAckLabel: 'मैं समझती हूँ कि पुष्टि करना सिर्फ़ पर्चे के बारे में मेरी अपनी समझ दर्ज करता है। यह डॉक्टर की मंज़ूरी या डॉक्टर द्वारा सत्यापन नहीं है, और मेरे इलाज में कोई भी असली बदलाव पहले मेरे पर्चा लिखने वाले डॉक्टर से पक्का करना ज़रूरी है।',
  blockers: {
    needs_decision: n => `“${n}” को स्वीकार या अस्वीकार करें।`, missing: n => `“${n}” में जानकारी अधूरी है। पर्चे से भरिए, या लाइन अस्वीकार कीजिए।`,
    duplicate: n => `“${n}” पहले से आपकी सूची में है। लाइन को “मौजूदा दवा में बदलाव” कीजिए, या अस्वीकार कीजिए।`,
    conflict: n => `“${n}” को एक से ज़्यादा लाइनें बदल रही हैं। इनमें से एक अस्वीकार करें।`, no_target: n => `चुनिए कि “${n}” कौन-सी मौजूदा दवा है।`,
    no_change: n => `“${n}” आपकी मौजूदा सूची जैसी ही है। इसे अस्वीकार करें।`, needs_review: n => `“${n}” को मूल दस्तावेज़ से मिलाकर जाँचना है। इसे सुधारिए, या अस्वीकार कीजिए।`, nothing_to_activate: () => 'कोई स्वीकार किया गया बदलाव नहीं है। पर्चा अस्वीकार करें।',
  },
};

const ta: RxStrings = {
  nav: 'மருந்துச்சீட்டுகள்', title: 'என் மருந்துச்சீட்டுகள்', subtitle: 'மருந்துச்சீட்டின் ஒவ்வொரு வரியையும் சரிபார்த்து, பிறகு அட்டவணை மாற்றங்களை உறுதிப்படுத்துங்கள்.',
  notice: 'உரை உள்ள PDF மருந்துச்சீட்டுகளை ஆரா தன் சர்வரிலேயே படிக்கும் (வெளி AI-க்கு அனுப்பப்படாது). ஆரா படிப்பது ஒரு பரிந்துரை மட்டுமே: ஒவ்வொரு வரியையும் நீங்களே சரிபார்த்து உறுதிப்படுத்த வேண்டும். உங்கள் உறுதிப்படுத்தல் மருத்துவர் சரிபார்ப்பு அல்ல; ஆரா எந்த மருந்தையும் தானாகத் தொடங்கவோ, நிறுத்தவோ, மாற்றவோ செய்யாது.',
  loadDemo: 'மாதிரி டெமோ மருந்துச்சீட்டை ஏற்று', demoBadge: 'மாதிரி டெமோ',
  uploadTitle: 'மருந்துச்சீட்டு ஆவணத்தைப் பதிவேற்று', chooseFile: 'மருந்துச்சீட்டுக் கோப்பு', fileHint: 'PDF, JPG அல்லது PNG, 10 MB வரை. உரை உள்ள PDF-கள் உங்கள் சரிபார்ப்புக்காகப் படிக்கப்படும்; புகைப்படங்களும் ஸ்கேன்களும் படிக்கப்படாது — வரிகளை நீங்களே உள்ளிடுவீர்கள்.',
  prescribedDate: 'மருந்துச்சீட்டு தேதி', clinicianName: 'மருத்துவர் பெயர்', clinicianRegistration: 'மருத்துவர் பதிவு எண்', optional: 'விருப்பம்',
  upload: 'பதிவேற்று', uploading: 'பதிவேற்றுகிறது…',
  uploadError: { none: 'முதலில் ஒரு கோப்பைத் தேர்ந்தெடுக்கவும்.', type: 'PDF, JPG அல்லது PNG கோப்புகள் மட்டுமே ஏற்கப்படும்.', size: 'கோப்பு 10 MB-ஐ விடப் பெரியது.',
    empty: 'கோப்பு காலியாக உள்ளது.', server: 'பதிவேற்றம் ஏற்கப்படவில்லை. கோப்பைச் சரிபார்த்து மீண்டும் முயற்சிக்கவும்.' },
  listTitle: 'மருந்துச்சீட்டுகள்', listEmpty: 'இன்னும் மருந்துச்சீட்டு இல்லை. மாதிரி மருந்துச்சீட்டை முயற்சி செய்யுங்கள் அல்லது ஆவணத்தைப் பதிவேற்றுங்கள்.', open: 'சரிபார்', back: '← அனைத்து மருந்துச்சீட்டுகள்',
  viewDocument: 'ஆவணத்தைப் பார்', noDocument: 'ஆவணம் இல்லை (மாதிரி டெமோ தரவு)',
  status: { draft: 'வரைவு · சரிபார்க்க வேண்டும்', activated: 'செயல்படுத்தப்பட்டது', rejected: 'நிராகரிக்கப்பட்டது' },
  verification: { unverified: 'சரிபார்க்கப்படவில்லை', patient_confirmed: 'நோயாளி உறுதிப்படுத்தியது', clinician_verified: 'மருத்துவர் சரிபார்த்தது' },
  verificationHelp: 'நோயாளி உறுதிப்படுத்தியது என்றால் நீங்கள் சரிபார்த்தீர்கள். இது மருத்துவர் சரிபார்ப்பு அல்ல; இந்த டெமோவால் அதைச் செய்ய முடியாது.',
  action: { add: 'புதிய மருந்து', update: 'தற்போதைய மருந்தில் மாற்றம்', discontinue: 'தற்போதைய மருந்தை நிறுத்துதல்' },
  decision: { pending: 'உங்கள் முடிவு தேவை', accepted: 'ஏற்கப்பட்டது', rejected: 'நிராகரிக்கப்பட்டது' },
  accept: 'ஏற்கவும்', reject: 'நிராகரி', undo: 'திரும்பப் பெறு', edit: 'திருத்து', save: 'திருத்தத்தைச் சேமி', cancel: 'ரத்து',
  fields: { name: 'மருந்து', strength: 'அளவு', time: 'நேரம்', instruction: 'வழிமுறைகள்', action: 'மாற்ற வகை', target: 'தற்போதைய மருந்து' },
  missing: 'தகவல் இல்லை', notRecorded: 'பதிவு செய்யப்படவில்லை', source: 'மூலம்', corrected: 'நீங்கள் திருத்தியது', patientEntered: 'நீங்கள் உள்ளிட்டது', demoCandidate: 'மாதிரி டெமோ வரி',
  addLine: '+ இந்த மருந்துச்சீட்டிலிருந்து ஒரு வரியைச் சேர்', addLineHint: 'அச்சிடப்பட்டதை அப்படியே எழுதுங்கள். தெரியாத விவரங்களைக் காலியாக விடுங்கள் — ஆரா ஊகிக்காது.',
  reviewTitle: 'ஒவ்வொரு வரியையும் சரிபார்', planTitle: 'உங்கள் அட்டவணையில் மாற்றங்கள்', additions: 'சேர்க்கப்படும் மருந்துகள்', updates: 'மாற்றப்படும் மருந்துகள்',
  discontinuations: 'நிறுத்தப்படும் மருந்துகள்', unchanged: 'தொடரும் மருந்துகள்', unchangedHint: 'இந்த மருந்துச்சீட்டில் இல்லை — இவை உங்கள் அட்டவணையில் தொடரும்.',
  rejectedLines: 'நிராகரிக்கப்பட்ட வரிகள் (மாற்றம் இல்லை)', blockersTitle: 'செயல்படுத்துவதற்கு முன்', before: 'இப்போது', after: 'பிறகு', none: 'எதுவும் இல்லை',
  activate: 'சரிபார்த்து அட்டவணையைச் செயல்படுத்து', activateTitle: 'இந்த மாற்றங்களை உங்கள் மருந்து அட்டவணையில் பயன்படுத்தவா?',
  activateBody: 'மேலே பட்டியலிட்டபடியே உங்கள் மருந்து அட்டவணை மாறும். முந்தைய உறுதிப்படுத்தல்கள் பாதுகாக்கப்படும். இது உங்கள் உறுதிப்படுத்தல், மருத்துவரின் சரிபார்ப்பு அல்ல — சந்தேகம் இருந்தால் முதலில் மருத்துவரிடம் கேளுங்கள்.',
  ackLabel: 'மேலே உள்ள ஒவ்வொரு சேர்ப்பு, மாற்றம், நிறுத்தத்தையும் மூல மருந்துச்சீட்டுடன் ஒப்பிட்டுச் சரிபார்த்தேன்.', activateConfirm: 'ஆம், அட்டவணையைச் செயல்படுத்து',
  activated: 'அட்டவணை செயல்படுத்தப்பட்டது. இனி ஆரா இதையே நினைவூட்டல்களுக்கும் பதில்களுக்கும் பயன்படுத்தும்.',
  stale: 'நீங்கள் சரிபார்த்த பிறகு ஏதோ மாறியுள்ளது. மாற்றங்களை மீண்டும் சரிபார்க்கவும்.',
  rejectRx: 'இந்த மருந்துச்சீட்டை நிராகரி', rejectTitle: 'இந்த மருந்துச்சீட்டை நிராகரிக்கவா?',
  rejectBody: 'உங்கள் மருந்து அட்டவணையில் எந்த மாற்றமும் செய்யப்படாது. ஆவணம் நிராகரிக்கப்பட்டதாகப் பட்டியலில் இருக்கும்.', rejectConfirm: 'ஆம், நிராகரி',
  resetDemo: 'டெமோ மட்டும் · அட்டவணை மற்றும் மருந்துச்சீட்டுகளை மீட்டமை', resetTitle: 'டெமோ அட்டவணையை மீட்டமைக்கவா? (டெமோ மட்டும்)',
  resetBody: 'அசல் மாதிரி அட்டவணை மீட்டெடுக்கப்படும்; அனைத்து மருந்துச்சீட்டுகளும் பதிவேற்றிய கோப்புகளும் நீக்கப்படும். மருந்து உறுதிப்படுத்தல்கள், உடல்நல சுயவிவரம், அறிகுறி உரையாடல்கள் மாறாது.',
  resetConfirm: 'ஆம், டெமோவை மீட்டமை', errorGeneric: 'ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.',
  medVerified: 'சரிபார்க்கப்பட்ட மாதிரி', medPatientConfirmed: 'நோயாளி உறுதிப்படுத்தியது · மருத்துவர் சரிபார்க்கவில்லை', selectMedicine: 'மருந்தைத் தேர்ந்தெடு',
  noDecisionsYet: 'மாற்றங்களைப் பார்க்க ஒவ்வொரு வரியையும் ஏற்கவும் அல்லது நிராகரிக்கவும்.',
  demoWarningTitle: 'மாதிரி டெமோ மட்டும் — உண்மையான மருத்துவ வழிமுறைகள் அல்ல',
  demoWarningBody: 'இந்த மருந்துச்சீட்டு கற்பனையானது. இதன் மாற்றங்கள் — Metformin-ஐ இரவு உணவுக்குப் பிறகு 20:30-க்கு மாற்றுவதும் Atorvastatin-ஐ நிறுத்துவதும் — ஆரா எப்படி வேலை செய்கிறது என்பதைக் காட்டுவதற்காக மட்டுமே. இவை எந்த உண்மையான நபருக்கும் மருந்தை மாற்ற, நிறுத்த அல்லது தொடங்க வழிமுறையோ அனுமதியோ அல்ல. சிகிச்சையில் உண்மையான மாற்றங்களை மருந்துச்சீட்டு எழுதிய மருத்துவரிடம் உறுதிப்படுத்த வேண்டும்.',
  demoListNote: 'காட்டுவதற்காக மட்டுமான கற்பனை மாற்றங்கள் — மருத்துவ வழிமுறைகள் அல்ல.',
  uploadsDisabled: 'உண்மையான மருத்துவ பதிவுகள் சேமிக்கப்படாமல் இருக்க, இந்தப் பொது டெமோவில் பதிவேற்றம் முடக்கப்பட்டுள்ளது. மேலே உள்ள மாதிரி மருந்துச்சீட்டைப் பயன்படுத்தவும்.',
  clinicianAckLabel: 'உறுதிப்படுத்துவது மருந்துச்சீட்டைப் பற்றிய என் சொந்தப் புரிதலை மட்டுமே பதிவு செய்கிறது என்பதை நான் புரிந்துகொண்டேன். இது மருத்துவரின் ஒப்புதலோ சரிபார்ப்போ அல்ல; என் சிகிச்சையில் எந்த உண்மையான மாற்றத்தையும் முதலில் என் மருந்துச்சீட்டு எழுதிய மருத்துவரிடம் உறுதிப்படுத்த வேண்டும்.',
  blockers: {
    needs_decision: n => `“${n}” வரியை ஏற்கவும் அல்லது நிராகரிக்கவும்.`, missing: n => `“${n}” வரியில் விவரங்கள் இல்லை. மருந்துச்சீட்டிலிருந்து நிரப்புங்கள், அல்லது நிராகரியுங்கள்.`,
    duplicate: n => `“${n}” ஏற்கனவே உங்கள் அட்டவணையில் உள்ளது. வரியை “தற்போதைய மருந்தில் மாற்றம்” ஆக மாற்றுங்கள், அல்லது நிராகரியுங்கள்.`,
    conflict: n => `“${n}” மருந்தை ஒன்றுக்கு மேற்பட்ட வரிகள் மாற்றுகின்றன. ஒன்றை நிராகரியுங்கள்.`, no_target: n => `“${n}” எந்தத் தற்போதைய மருந்து என்பதைத் தேர்ந்தெடுங்கள்.`,
    no_change: n => `“${n}” உங்கள் தற்போதைய அட்டவணையைப் போலவே உள்ளது. அதை நிராகரியுங்கள்.`, needs_review: n => `“${n}” வரியை மூல ஆவணத்துடன் ஒப்பிட்டுச் சரிபார்க்க வேண்டும். திருத்துங்கள், அல்லது நிராகரியுங்கள்.`, nothing_to_activate: () => 'ஏற்கப்பட்ட மாற்றங்கள் இல்லை. மருந்துச்சீட்டை நிராகரியுங்கள்.',
  },
};

export const RX_STRINGS: Record<Lang, RxStrings> = { 'ta-IN': ta, 'hi-IN': hi, 'en-IN': en };
export function rxStrings(lang: Lang): RxStrings { return RX_STRINGS[lang] ?? RX_STRINGS['en-IN']; }

/** Localised blocker text from the server's blocker code (falls back to the server's English message). */
export function blockerText(b: Blocker, items: RxItem[], s: RxStrings): string {
  const item = items.find(i => i.id === b.itemId);
  const fn = s.blockers[b.code];
  return fn ? fn(item?.name ?? '—') : b.message;
}

/** The schedule label shown next to a medicine on the Today screen. */
export function medSourceLabel(verification: string | undefined, s: RxStrings): string {
  return verification === 'patient_confirmed' ? s.medPatientConfirmed : s.medVerified;
}
