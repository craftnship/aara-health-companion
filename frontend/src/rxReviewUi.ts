// Sprint 2 prescription review: extraction status, extracted-vs-corrected provenance, review flags, reconciliation
// classes and review history. Pure helpers + labels (unit tested with `node --test`).
import type { Lang } from './i18n.ts';

export type ExtractionStatus = 'uploaded' | 'processing' | 'extracted' | 'requires_manual_review' | 'extraction_failed' | 'confirmed';
export type Extraction = { status: ExtractionStatus | null; method: string | null; reason: string | null; message: string | null; pageCount: number | null };
export type RxEvent = { kind: string; detail: Record<string, unknown> | null; at: string };
export type Classification = { itemId: string; name: string | null; kinds: string[] };
export const DETAIL_KEYS = ['dose', 'frequency', 'timing', 'duration', 'route', 'formulation', 'genericName'] as const;
export type DetailKey = typeof DETAIL_KEYS[number];
// Server field name (snake) for each camel-case detail key, used to read `extracted` values and corrected fields.
export const SNAKE: Record<DetailKey | 'name' | 'strength' | 'time' | 'instruction', string> = {
  dose: 'dose', frequency: 'frequency', timing: 'timing', duration: 'duration', route: 'route', formulation: 'formulation',
  genericName: 'generic_name', name: 'name', strength: 'strength', time: 'time', instruction: 'instruction',
};

export type ReviewStrings = {
  trySample: string; trySampleHint: string; sampleWarningTitle: string; sampleWarningBody: string;
  extractionTitle: string; status: Record<ExtractionStatus, string>; reasons: Record<string, string>; processing: string;
  fields: Record<DetailKey, string>; flags: Record<string, string>; kinds: Record<string, string>;
  documentText: string; openDocument: string; page: (n: number) => string; extractedValue: (v: string) => string;
  correctedBadge: string; fromDocument: string; sameAsSchedule: string; reviewHistory: string; events: Record<string, string>;
  newlyRecorded: string; recordedChanges: string; noChangesRecorded: string; extractedNotice: string;
  readAloud: string; readChanges: string; readFields: string; readAloudTitle: string; voiceCannotConfirm: string;
};

const en: ReviewStrings = {
  trySample: 'Try sample prescription', trySampleHint: 'A fictional, clearly labelled PDF. Aara reads it exactly like an uploaded document.',
  sampleWarningTitle: 'Synthetic sample — not a real prescription',
  sampleWarningBody: 'This PDF is fictional and exists only to show how Aara reads and reviews a prescription. Nothing in it is an instruction or permission for any real person to change, stop or start a medicine. Real treatment changes must be confirmed with the prescribing clinician.',
  extractionTitle: 'Reading the document', processing: 'Reading the document…',
  status: { uploaded: 'Uploaded', processing: 'Processing', extracted: 'Text read · needs your review', requires_manual_review: 'Needs manual entry',
    extraction_failed: 'Could not be read', confirmed: 'Confirmed by you' },
  reasons: { ocr_unavailable: 'Aara cannot read text from images in this version. Look at the image and type each line in yourself.',
    no_text_layer: 'This PDF has no readable text (it may be a scan). Please type the lines in yourself.',
    no_medicines_found: 'Aara read the text but found no medicine lines it could recognise. Please type the lines in yourself.',
    too_many_pages: 'This PDF is too long to be a prescription. Type the lines in yourself.', too_much_text: 'This document contains too much text to be a prescription.',
    timeout: 'Reading this PDF took too long. Please type the lines in yourself.', encrypted: 'This PDF is password-protected, so Aara cannot read it.' },
  fields: { dose: 'Dose', frequency: 'How often', timing: 'Timing as printed', duration: 'Duration', route: 'Route', formulation: 'Form', genericName: 'Generic name' },
  flags: { timing_illegible: 'The timing is printed as not legible. Check the original and type the time, or reject this line.',
    multiple_times: 'More than one time is printed. Check the original and enter the time, or reject this line.',
    frequency_time_conflict: 'The frequency and the printed time do not match. Check the original.',
    identity_uncertain: 'Aara is not sure which of your medicines this is. Choose it yourself, or reject the line.',
    unreadable_time: 'A printed time could not be read. Check the original.',
    no_explicit_time: 'No clock time is printed. Aara never turns “once daily” into a time.',
    explicit_stop: 'The document says to stop this medicine.' },
  kinds: { new: 'Newly recorded medicine', changed_timing: 'Changed timing', changed_strength: 'Changed strength', changed_dose: 'Changed dose',
    changed_instructions: 'Changed instructions', changed_frequency: 'Changed frequency', changed_name: 'Changed name', unchanged: 'Unchanged',
    discontinuation: 'Documented stop', conflicting_information: 'Conflicting information', requires_clarification: 'Needs clarification',
    awaiting_decision: 'Waiting for your decision' },
  documentText: 'Text Aara read from the document', openDocument: 'Open the original document', page: n => `Page ${n}`,
  extractedValue: v => `Document: ${v}`, correctedBadge: 'Corrected by you', fromDocument: 'Read from the document',
  sameAsSchedule: 'Same as your schedule — nothing will change', reviewHistory: 'Review history',
  events: { created: 'Added', extraction: 'Document read', line_accepted: 'Line accepted', line_rejected: 'Line rejected', line_pending: 'Decision undone',
    line_corrected: 'Line corrected', line_added: 'Line typed in', details_edited: 'Details edited', activated: 'Changes confirmed and applied', rejected: 'Prescription rejected' },
  newlyRecorded: 'Recorded for the first time', recordedChanges: 'Recorded changes', noChangesRecorded: 'No changes recorded',
  extractedNotice: 'What Aara read is only a suggestion. Compare each line with the original document before accepting it.', readAloud: '🔊 Read this prescription', readChanges: '🔊 What has changed?', readFields: '🔊 What needs review?', readAloudTitle: 'Listen to this prescription', voiceCannotConfirm: 'Listening never confirms anything. Use the buttons to accept, reject or confirm.',
};

const hi: ReviewStrings = {
  trySample: 'नमूना पर्चा आज़माएँ', trySampleHint: 'एक काल्पनिक, साफ़ तौर पर चिह्नित PDF। आरा इसे बिल्कुल अपलोड किए गए दस्तावेज़ की तरह पढ़ती है।',
  sampleWarningTitle: 'नमूना पर्चा — असली पर्चा नहीं',
  sampleWarningBody: 'यह PDF काल्पनिक है और सिर्फ़ यह दिखाने के लिए है कि आरा पर्चा कैसे पढ़ती और जाँचती है। इसमें लिखी कोई बात किसी असली व्यक्ति के लिए दवा बदलने, बंद करने या शुरू करने का निर्देश या अनुमति नहीं है। इलाज में असली बदलाव की पुष्टि पर्चा लिखने वाले डॉक्टर से ही होनी चाहिए।',
  extractionTitle: 'दस्तावेज़ पढ़ना', processing: 'दस्तावेज़ पढ़ा जा रहा है…',
  status: { uploaded: 'अपलोड हुआ', processing: 'प्रोसेस हो रहा है', extracted: 'टेक्स्ट पढ़ा गया · आपकी जाँच बाक़ी', requires_manual_review: 'ख़ुद लिखना होगा',
    extraction_failed: 'पढ़ा नहीं जा सका', confirmed: 'आपने पुष्टि की' },
  reasons: { ocr_unavailable: 'इस संस्करण में आरा तस्वीरों से टेक्स्ट नहीं पढ़ सकती। तस्वीर देखकर हर लाइन ख़ुद लिखिए।',
    no_text_layer: 'इस PDF में पढ़ने लायक टेक्स्ट नहीं है (शायद स्कैन है)। कृपया लाइनें ख़ुद लिखिए।',
    no_medicines_found: 'आरा ने टेक्स्ट पढ़ा, पर कोई दवा की लाइन नहीं पहचान पाई। कृपया लाइनें ख़ुद लिखिए।',
    too_many_pages: 'यह PDF पर्चे के लिए बहुत लंबा है। लाइनें ख़ुद लिखिए।', too_much_text: 'इस दस्तावेज़ में पर्चे के हिसाब से बहुत ज़्यादा टेक्स्ट है।',
    timeout: 'यह PDF पढ़ने में बहुत समय लगा। कृपया लाइनें ख़ुद लिखिए।', encrypted: 'यह PDF पासवर्ड से सुरक्षित है, इसलिए आरा इसे नहीं पढ़ सकती।' },
  fields: { dose: 'खुराक', frequency: 'कितनी बार', timing: 'छपा हुआ समय', duration: 'अवधि', route: 'कैसे लेनी है', formulation: 'रूप', genericName: 'जेनेरिक नाम' },
  flags: { timing_illegible: 'समय पढ़ने लायक नहीं छपा है। मूल पर्चा देखकर समय लिखिए, या यह लाइन अस्वीकार कीजिए।',
    multiple_times: 'एक से ज़्यादा समय छपे हैं। मूल पर्चा देखकर समय लिखिए, या लाइन अस्वीकार कीजिए।',
    frequency_time_conflict: 'कितनी बार और छपा हुआ समय मेल नहीं खाते। मूल पर्चा देखिए।',
    identity_uncertain: 'आरा को पक्का नहीं पता कि यह आपकी कौन-सी दवा है। ख़ुद चुनिए, या लाइन अस्वीकार कीजिए।',
    unreadable_time: 'एक छपा हुआ समय पढ़ा नहीं जा सका। मूल पर्चा देखिए।',
    no_explicit_time: 'घड़ी का समय नहीं छपा है। आरा “दिन में एक बार” को कभी किसी समय में नहीं बदलती।',
    explicit_stop: 'दस्तावेज़ में यह दवा बंद करने को लिखा है।' },
  kinds: { new: 'नई दर्ज दवा', changed_timing: 'समय बदला', changed_strength: 'ताक़त बदली', changed_dose: 'खुराक बदली', changed_instructions: 'निर्देश बदले',
    changed_frequency: 'कितनी बार बदला', changed_name: 'नाम बदला', unchanged: 'कोई बदलाव नहीं', discontinuation: 'दस्तावेज़ में बंद करने को लिखा',
    conflicting_information: 'आपस में टकराती जानकारी', requires_clarification: 'स्पष्टीकरण चाहिए', awaiting_decision: 'आपके फ़ैसले का इंतज़ार' },
  documentText: 'दस्तावेज़ से आरा ने जो टेक्स्ट पढ़ा', openDocument: 'मूल दस्तावेज़ खोलें', page: n => `पेज ${n}`,
  extractedValue: v => `दस्तावेज़ में: ${v}`, correctedBadge: 'आपने सुधारा', fromDocument: 'दस्तावेज़ से पढ़ा गया',
  sameAsSchedule: 'आपकी सूची जैसा ही — कुछ नहीं बदलेगा', reviewHistory: 'जाँच का इतिहास',
  events: { created: 'जोड़ा गया', extraction: 'दस्तावेज़ पढ़ा गया', line_accepted: 'लाइन स्वीकार', line_rejected: 'लाइन अस्वीकार', line_pending: 'फ़ैसला वापस लिया',
    line_corrected: 'लाइन सुधारी गई', line_added: 'लाइन ख़ुद लिखी', details_edited: 'विवरण बदले', activated: 'बदलावों की पुष्टि करके लागू किए', rejected: 'पर्चा अस्वीकार' },
  newlyRecorded: 'पहली बार दर्ज', recordedChanges: 'दर्ज बदलाव', noChangesRecorded: 'कोई बदलाव दर्ज नहीं',
  extractedNotice: 'आरा ने जो पढ़ा, वह सिर्फ़ सुझाव है। स्वीकार करने से पहले हर लाइन को मूल दस्तावेज़ से मिलाइए।', readAloud: '🔊 यह पर्चा सुनाइए', readChanges: '🔊 क्या बदला है?', readFields: '🔊 क्या जाँचना बाक़ी है?', readAloudTitle: 'यह पर्चा सुनें', voiceCannotConfirm: 'सुनने से किसी चीज़ की पुष्टि नहीं होती। स्वीकार, अस्वीकार या पुष्टि के लिए बटन इस्तेमाल कीजिए।',
};

const ta: ReviewStrings = {
  trySample: 'மாதிரி மருந்துச்சீட்டை முயற்சி செய்', trySampleHint: 'கற்பனையான, தெளிவாகக் குறிக்கப்பட்ட PDF. பதிவேற்றிய ஆவணத்தைப் போலவே ஆரா இதைப் படிக்கும்.',
  sampleWarningTitle: 'மாதிரி மட்டும் — உண்மையான மருந்துச்சீட்டு அல்ல',
  sampleWarningBody: 'இந்த PDF கற்பனையானது; ஆரா மருந்துச்சீட்டை எப்படிப் படித்துச் சரிபார்க்கிறது என்பதைக் காட்ட மட்டுமே. இதில் உள்ள எதுவும் எந்த உண்மையான நபருக்கும் மருந்தை மாற்ற, நிறுத்த அல்லது தொடங்க வழிமுறையோ அனுமதியோ அல்ல. சிகிச்சையில் உண்மையான மாற்றங்களை மருந்துச்சீட்டு எழுதிய மருத்துவரிடம் உறுதிப்படுத்த வேண்டும்.',
  extractionTitle: 'ஆவணத்தைப் படித்தல்', processing: 'ஆவணம் படிக்கப்படுகிறது…',
  status: { uploaded: 'பதிவேற்றப்பட்டது', processing: 'செயலாக்கத்தில்', extracted: 'உரை படிக்கப்பட்டது · உங்கள் சரிபார்ப்பு தேவை',
    requires_manual_review: 'நீங்களே உள்ளிட வேண்டும்', extraction_failed: 'படிக்க முடியவில்லை', confirmed: 'நீங்கள் உறுதிப்படுத்தியது' },
  reasons: { ocr_unavailable: 'இந்தப் பதிப்பில் படங்களிலிருந்து உரையை ஆராவால் படிக்க முடியாது. படத்தைப் பார்த்து ஒவ்வொரு வரியையும் நீங்களே உள்ளிடுங்கள்.',
    no_text_layer: 'இந்த PDF-இல் படிக்கக்கூடிய உரை இல்லை (ஸ்கேன் ஆக இருக்கலாம்). வரிகளை நீங்களே உள்ளிடுங்கள்.',
    no_medicines_found: 'ஆரா உரையைப் படித்தது, ஆனால் அடையாளம் காணக்கூடிய மருந்து வரிகள் இல்லை. வரிகளை நீங்களே உள்ளிடுங்கள்.',
    too_many_pages: 'இந்த PDF மருந்துச்சீட்டுக்கு மிக நீளமானது. வரிகளை நீங்களே உள்ளிடுங்கள்.', too_much_text: 'இந்த ஆவணத்தில் மருந்துச்சீட்டுக்கு மிக அதிக உரை உள்ளது.',
    timeout: 'இந்த PDF-ஐப் படிக்க அதிக நேரம் ஆனது. வரிகளை நீங்களே உள்ளிடுங்கள்.', encrypted: 'இந்த PDF கடவுச்சொல்லால் பாதுகாக்கப்பட்டுள்ளது; ஆராவால் படிக்க முடியாது.' },
  fields: { dose: 'அளவு (ஒரு முறைக்கு)', frequency: 'எத்தனை முறை', timing: 'அச்சிடப்பட்ட நேரம்', duration: 'காலம்', route: 'எப்படி எடுப்பது', formulation: 'வடிவம்', genericName: 'பொதுப் பெயர்' },
  flags: { timing_illegible: 'நேரம் படிக்க முடியாதபடி அச்சிடப்பட்டுள்ளது. மூல ஆவணத்தைப் பார்த்து நேரத்தை உள்ளிடுங்கள், அல்லது இந்த வரியை நிராகரியுங்கள்.',
    multiple_times: 'ஒன்றுக்கு மேற்பட்ட நேரங்கள் அச்சிடப்பட்டுள்ளன. மூல ஆவணத்தைப் பார்த்து நேரத்தை உள்ளிடுங்கள், அல்லது நிராகரியுங்கள்.',
    frequency_time_conflict: 'எத்தனை முறை என்பதும் அச்சிடப்பட்ட நேரமும் பொருந்தவில்லை. மூல ஆவணத்தைப் பாருங்கள்.',
    identity_uncertain: 'இது உங்கள் எந்த மருந்து என்று ஆராவுக்கு உறுதியாகத் தெரியவில்லை. நீங்களே தேர்ந்தெடுங்கள், அல்லது நிராகரியுங்கள்.',
    unreadable_time: 'அச்சிடப்பட்ட ஒரு நேரத்தைப் படிக்க முடியவில்லை. மூல ஆவணத்தைப் பாருங்கள்.',
    no_explicit_time: 'கடிகார நேரம் அச்சிடப்படவில்லை. “தினமும் ஒருமுறை” என்பதை ஆரா ஒருபோதும் ஒரு நேரமாக மாற்றாது.',
    explicit_stop: 'இந்த மருந்தை நிறுத்தும்படி ஆவணத்தில் உள்ளது.' },
  kinds: { new: 'புதிதாகப் பதிவாகும் மருந்து', changed_timing: 'நேரம் மாறியது', changed_strength: 'அளவு மாறியது', changed_dose: 'ஒரு முறை அளவு மாறியது',
    changed_instructions: 'வழிமுறைகள் மாறின', changed_frequency: 'எத்தனை முறை மாறியது', changed_name: 'பெயர் மாறியது', unchanged: 'மாற்றம் இல்லை',
    discontinuation: 'நிறுத்தம் ஆவணத்தில் உள்ளது', conflicting_information: 'முரண்படும் தகவல்', requires_clarification: 'தெளிவு தேவை',
    awaiting_decision: 'உங்கள் முடிவுக்குக் காத்திருக்கிறது' },
  documentText: 'ஆவணத்திலிருந்து ஆரா படித்த உரை', openDocument: 'மூல ஆவணத்தைத் திற', page: n => `பக்கம் ${n}`,
  extractedValue: v => `ஆவணத்தில்: ${v}`, correctedBadge: 'நீங்கள் திருத்தியது', fromDocument: 'ஆவணத்திலிருந்து படிக்கப்பட்டது',
  sameAsSchedule: 'உங்கள் அட்டவணையைப் போலவே — எதுவும் மாறாது', reviewHistory: 'சரிபார்ப்பு வரலாறு',
  events: { created: 'சேர்க்கப்பட்டது', extraction: 'ஆவணம் படிக்கப்பட்டது', line_accepted: 'வரி ஏற்கப்பட்டது', line_rejected: 'வரி நிராகரிக்கப்பட்டது',
    line_pending: 'முடிவு திரும்பப் பெறப்பட்டது', line_corrected: 'வரி திருத்தப்பட்டது', line_added: 'வரி உள்ளிடப்பட்டது', details_edited: 'விவரங்கள் திருத்தப்பட்டன',
    activated: 'மாற்றங்கள் உறுதிப்படுத்தப்பட்டுப் பயன்படுத்தப்பட்டன', rejected: 'மருந்துச்சீட்டு நிராகரிக்கப்பட்டது' },
  newlyRecorded: 'முதல் முறையாகப் பதிவு', recordedChanges: 'பதிவான மாற்றங்கள்', noChangesRecorded: 'மாற்றங்கள் பதிவாகவில்லை',
  extractedNotice: 'ஆரா படித்தது ஒரு பரிந்துரை மட்டுமே. ஏற்கும் முன் ஒவ்வொரு வரியையும் மூல ஆவணத்துடன் ஒப்பிடுங்கள்.', readAloud: '🔊 இந்த மருந்துச்சீட்டைப் படி', readChanges: '🔊 என்ன மாற்றம்?', readFields: '🔊 எதைச் சரிபார்க்க வேண்டும்?', readAloudTitle: 'இந்த மருந்துச்சீட்டைக் கேளுங்கள்', voiceCannotConfirm: 'கேட்பதால் எதுவும் உறுதிப்படுத்தப்படாது. ஏற்க, நிராகரிக்க அல்லது உறுதிப்படுத்த பொத்தான்களைப் பயன்படுத்துங்கள்.',
};

export const REVIEW_STRINGS: Record<Lang, ReviewStrings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function reviewStrings(lang: Lang): ReviewStrings { return REVIEW_STRINGS[lang] ?? en; }

/** Patient-facing explanation for a document that could not be read automatically (localised by reason code). */
export function extractionMessage(x: Extraction | null | undefined, s: ReviewStrings): string | null {
  if (!x || !x.reason) return null;
  return s.reasons[x.reason] ?? x.message ?? null;
}

/** The value Aara read from the document, when the patient has since corrected it ("Document: not recorded" if it was empty). */
export function extractedHint(item: { extracted: Record<string, unknown> | null; correctedFields: string[] }, key: keyof typeof SNAKE,
  s: ReviewStrings, notRecorded: string): string | null {
  const field = SNAKE[key];
  if (!item.extracted || !item.correctedFields.includes(field)) return null;
  const v = item.extracted[field];
  return s.extractedValue(v === null || v === undefined || v === '' ? notRecorded : String(v));
}

export function kindLabels(kinds: string[], s: ReviewStrings): string[] {
  return kinds.map(k => s.kinds[k] ?? k);
}

export function eventLabel(e: RxEvent, s: ReviewStrings): string {
  const name = e.detail && typeof e.detail.name === 'string' ? `: ${e.detail.name}` : '';
  return `${s.events[e.kind] ?? e.kind}${name}`;
}
