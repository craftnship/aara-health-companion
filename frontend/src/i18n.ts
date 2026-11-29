// Languages, primary UI labels and language-preference persistence (unit tested with `node --test`).

export type Lang = 'ta-IN' | 'hi-IN' | 'en-IN';
export const LANGUAGES: { code: Lang; label: string; name: string }[] = [
  { code: 'ta-IN', label: 'தமிழ்', name: 'Tamil' },
  { code: 'hi-IN', label: 'हिन्दी', name: 'Hindi' },
  { code: 'en-IN', label: 'English', name: 'English' },
];
export const DEFAULT_LANG: Lang = 'ta-IN';
export const STORAGE_KEY = 'aara.language';

export function isLang(value: unknown): value is Lang {
  return value === 'ta-IN' || value === 'hi-IN' || value === 'en-IN';
}

type StorageLike = { getItem(k: string): string | null; setItem(k: string, v: string): void };

function browserStorage(): StorageLike | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage; } catch { return null; }
}

/** Last language chosen on this device (instant on load, before the server answers). */
export function readStoredLanguage(storage: StorageLike | null = browserStorage()): Lang | null {
  try { const v = storage?.getItem(STORAGE_KEY); return isLang(v) ? v : null; } catch { return null; }
}

export function storeLanguage(lang: Lang, storage: StorageLike | null = browserStorage()): void {
  try { storage?.setItem(STORAGE_KEY, lang); } catch { /* private mode / blocked storage: server copy still persists */ }
}

/** The patient's saved preference on the server wins; otherwise this device's last choice; otherwise Tamil. */
export function resolveLanguage(serverPreference: unknown, stored: Lang | null): Lang {
  if (isLang(serverPreference)) return serverPreference;
  return stored ?? DEFAULT_LANG;
}

export type Strings = {
  tag: string; demoBanner: string; eyebrow: string; greeting: (name: string) => string; introSub: string;
  assistantLabel: string; askHeading: string; askSub: string; languageLabel: string;
  tapToSpeak: string; stopListening: string; listening: string; waiting: string; tryHint: string;
  placeholderQuestion: string; placeholderAnswer: string; ask: string; answer: string; thinking: string;
  startSymptom: string; repeatQuestion: string; cancel: string; saveSummary: string; updateSummary: string; resetDemo: string;
  stopSpeaking: string; symptomCheckLabel: string; you: string; chatNote: string; savedSummary: string;
  replay: string; stop: string; replayMessage: string; verifiedNote: string;
  scheduleTitle: string; verifiedSample: string; patientConfirmed: string; awaitingConfirmation: string; iTookThis: string;
  followUpLabel: string; footer: string; publicDemo: string;
  confirmTitle: string; confirmText: (medicine: string) => string; confirmYes: string; confirmCancel: string;
  status: Record<'active' | 'completed' | 'escalated' | 'cancelled', string>;
  labels: Record<'health' | 'medicine' | 'list' | 'dose' | 'safety' | 'urgent' | 'profile', string>;
  noSynthesis: string; noVoice: string; speechError: (e: string) => string; noRecognition: string;
  micError: (code: string) => string; speechServiceHint: string; preferenceNotSaved: string;
};

const ta: Strings = {
  tag: 'உங்களைக் கேட்கும் பராமரிப்பு', demoBanner: 'மாதிரி நோயாளி டெமோ · மருத்துவ ஆலோசனை அல்ல', eyebrow: 'வணக்கம்',
  greeting: n => `வணக்கம், ${n} அம்மா!`, introSub: 'உங்கள் தினசரி பராமரிப்பு, ஒரு உரையாடல் தூரத்தில்.',
  assistantLabel: 'ஆரா குரல் உதவியாளர்', askHeading: 'என்ன கேட்க விரும்புகிறீர்கள்?',
  askSub: 'அடுத்த மருந்தைப் பற்றி கேளுங்கள், அல்லது உங்கள் உடல்நிலையைச் சொல்லுங்கள்.', languageLabel: 'மொழி',
  tapToSpeak: '🎙  பேச தட்டவும்', stopListening: '■ கேட்பதை நிறுத்து', listening: 'கேட்கிறேன்… உங்கள் பதிலைச் சொல்லுங்கள்',
  waiting: 'ஆரா உங்கள் பதிலுக்காக காத்திருக்கிறது — பேச தட்டவும் அல்லது கீழே தட்டச்சு செய்யவும்.',
  tryHint: '“என் அடுத்த மாத்திரை எப்போ?” அல்லது “எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு” என்று முயற்சிக்கவும்',
  placeholderQuestion: 'அல்லது உங்கள் கேள்வியைத் தட்டச்சு செய்யவும்…', placeholderAnswer: 'உங்கள் பதிலைத் தட்டச்சு செய்யவும்…',
  ask: 'கேள்', answer: 'பதில்', thinking: 'யோசிக்கிறேன்…',
  startSymptom: '🩺 அறிகுறி பரிசோதனை தொடங்கு', repeatQuestion: '↻ கேள்வியை மீண்டும் கேள்', cancel: '✕ ரத்து',
  saveSummary: '💾 சுருக்கத்தை சேமி', updateSummary: '💾 சுருக்கத்தைப் புதுப்பி', resetDemo: 'டெமோ உரையாடலை மீட்டமை',
  stopSpeaking: '■ பேச்சை நிறுத்து', symptomCheckLabel: 'அறிகுறி பரிசோதனை · விதிமுறை அடிப்படையிலான டெமோ', you: 'நீங்கள்',
  chatNote: 'முன்வரையறுக்கப்பட்ட விதிகள் மட்டும் — மருத்துவ ரீதியாக சரிபார்க்கப்பட்ட மதிப்பீடு அல்ல. ஆரா நோய் கண்டறியாது, மருந்துகளை மாற்றாது.',
  savedSummary: 'சேமிக்கப்பட்ட அறிகுறி சுருக்கம்', replay: '▶ மீண்டும் கேள்', stop: '■ நிறுத்து', replayMessage: 'இந்தச் செய்தியை மீண்டும் கேள்',
  verifiedNote: 'சரிபார்க்கப்பட்ட டெமோ தரவு / முன்வரையறுக்கப்பட்ட பாதுகாப்பு பதில்',
  scheduleTitle: 'இன்றைய மருந்து அட்டவணை', verifiedSample: 'சரிபார்க்கப்பட்ட மாதிரி', patientConfirmed: '✓ நோயாளி உறுதிப்படுத்தினார்',
  awaitingConfirmation: 'உறுதிப்படுத்தலுக்காக காத்திருக்கிறது', iTookThis: 'எடுத்தேன்',
  followUpLabel: 'அடுத்த சந்திப்பு · டெமோ', publicDemo: 'பொது டெமோ · மாதிரி தரவு மட்டும். உண்மையான உடல்நலத் தகவல்களை உள்ளிட வேண்டாம். உங்கள் டெமோ தரவு தற்காலிகமானது; எப்போது வேண்டுமானாலும் மீட்டமைக்கப்படலாம்.',
  footer: 'ஆரா நோய் கண்டறியவோ, மருந்து பரிந்துரைக்கவோ, சிகிச்சையை மாற்றவோ முடியாது. கவலைக்குரிய அறிகுறிகளுக்கு தகுதியான மருத்துவரை அணுகுங்கள். அவசர நிலையில் உடனடி மருத்துவ உதவியை நாடுங்கள்.',
  confirmTitle: 'மருந்து எடுத்ததை உறுதிப்படுத்தவா?', confirmText: m => `இன்று ${m} மருந்தை நீங்களே எடுத்ததாகப் பதிவு செய்கிறீர்கள். உறுதியாக இருந்தால் மட்டும் உறுதிப்படுத்துங்கள்.`,
  confirmYes: 'ஆம், எடுத்தேன்', confirmCancel: 'ரத்து / உறுதியில்லை',
  status: { active: 'உரையாடல் நடக்கிறது', completed: 'முடிந்தது', escalated: 'அவசர உதவி தேவை', cancelled: 'ரத்து செய்யப்பட்டது' },
  labels: { health: 'ஆரா · உடல்நல உரையாடல்', medicine: 'ஆரா · மருந்து அட்டவணை', list: 'ஆரா · இன்றைய மருந்துகள்', dose: 'ஆரா · மருந்து உறுதிப்படுத்தல்', safety: 'ஆரா · மருந்து பாதுகாப்பு', urgent: 'ஆரா · அவசர பாதுகாப்பு ஆலோசனை', profile: 'ஆரா · உடல்நல பதிவு' },
  noSynthesis: 'இந்த உலாவியில் குரல் வெளியீடு இல்லை. கீழே உள்ள எழுத்து பதிலைப் படிக்கவும்.',
  noVoice: 'இந்தச் சாதனத்தில் தமிழ் குரல் இல்லை. பதில் எழுத்தாகக் காட்டப்படுகிறது; சாதன மொழி அமைப்புகளில் தமிழ் குரலைச் சேர்க்கலாம் அல்லது Chrome-ஐப் பயன்படுத்தலாம்.',
  speechError: e => `குரல் பிழை: ${e}. எழுத்து பதில் கிடைக்கிறது.`,
  noRecognition: 'இந்த உலாவியில் குரல் அடையாளம் இல்லை. உங்கள் கேள்வியைத் தட்டச்சு செய்யவும், அல்லது Chrome-ஐ முயற்சிக்கவும்.',
  micError: c => ({
    'language-not-supported': 'இந்த உலாவியில் தமிழ் குரல் அடையாளம் கிடைக்கவில்லை. தட்டச்சு செய்யவும், அல்லது Chrome-ஐ முயற்சிக்கவும்.',
    'not-allowed': 'மைக்ரோஃபோன் அனுமதி மறுக்கப்பட்டது. உலாவி அமைப்புகளில் அனுமதி கொடுக்கவும், அல்லது தட்டச்சு செய்யவும்.',
    'no-speech': 'குரல் கேட்கவில்லை. மீண்டும் தட்டி பேசவும், அல்லது தட்டச்சு செய்யவும்.',
    network: 'உங்கள் உலாவியால் அதன் குரல் அடையாளச் சேவையைப் பயன்படுத்த முடியவில்லை. இது உலாவி அல்லது நெட்வொர்க் வரம்பு, ஆராவின் பிழை அல்ல — Brave, செயலிக்குள் திறக்கும் அல்லது உட்பொதிந்த உலாவிகளில், அல்லது Google குரல் சேவை தடுக்கப்பட்ட நெட்வொர்க்குகளில் இது அடிக்கடி நடக்கும். டெஸ்க்டாப் Chrome அல்லது Edge-ஐ முயற்சிக்கவும், அல்லது கீழே தட்டச்சு செய்யவும்.',
    'service-not-allowed': 'இந்த உலாவி இங்கு குரல் அடையாளத்தை அனுமதிக்கவில்லை. டெஸ்க்டாப் Chrome அல்லது Edge-ஐ முயற்சிக்கவும், அல்லது தட்டச்சு செய்யவும்.',
    'audio-capture': 'மைக்ரோஃபோன் கிடைக்கவில்லை. மைக் இணைக்கப்பட்டு அனுமதி உள்ளதா எனச் சரிபார்க்கவும், அல்லது தட்டச்சு செய்யவும்.',
  } as Record<string, string>)[c] ?? `மைக்ரோஃபோன் பிழை: ${c}. தட்டச்சு செய்யலாம்.`,
  speechServiceHint: 'இது உட்பொதிந்த அல்லது தனியுரிமை உலாவி போலத் தெரிகிறது; இவற்றில் பொதுவாக குரல் அடையாளச் சேவை இருக்காது. மைக்கைப் பயன்படுத்த இந்தப் பக்கத்தை டெஸ்க்டாப் Chrome அல்லது Edge-இல் திறக்கவும்.',
  preferenceNotSaved: 'மொழி விருப்பத்தை சேவையகத்தில் சேமிக்க முடியவில்லை; இந்தச் சாதனத்தில் மட்டும் நினைவில் வைக்கப்படும்.',
};

const hi: Strings = {
  tag: 'देखभाल जो सुनती है', demoBanner: 'नमूना मरीज़ डेमो · चिकित्सा सलाह नहीं', eyebrow: 'नमस्ते',
  greeting: n => `नमस्ते, ${n} जी!`, introSub: 'आपकी रोज़ की देखभाल, बस एक बातचीत की दूरी पर।',
  assistantLabel: 'आरा वॉइस असिस्टेंट', askHeading: 'आप क्या पूछना चाहती हैं?',
  askSub: 'अपनी अगली दवाई के बारे में पूछिए, या आरा को बताइए कि आप कैसा महसूस कर रही हैं।', languageLabel: 'भाषा',
  tapToSpeak: '🎙  बोलने के लिए टैप करें', stopListening: '■ सुनना बंद करें', listening: 'सुन रही हूँ… अपना जवाब बोलिए',
  waiting: 'आरा आपके जवाब का इंतज़ार कर रही है — बोलने के लिए टैप करें या नीचे लिखें।',
  tryHint: '“मेरी अगली दवाई कब लेनी है?” या “मुझे चक्कर आ रहे हैं” बोलकर देखिए',
  placeholderQuestion: 'या अपना सवाल लिखिए…', placeholderAnswer: 'अपना जवाब लिखिए…', ask: 'पूछें', answer: 'जवाब दें', thinking: 'सोच रही हूँ…',
  startSymptom: '🩺 लक्षण जाँच शुरू करें', repeatQuestion: '↻ सवाल दोहराएँ', cancel: '✕ रद्द करें',
  saveSummary: '💾 सारांश सेव करें', updateSummary: '💾 सारांश अपडेट करें', resetDemo: 'डेमो बातचीत रीसेट करें',
  stopSpeaking: '■ बोलना बंद करें', symptomCheckLabel: 'लक्षण जाँच · नियम-आधारित डेमो', you: 'आप',
  chatNote: 'सिर्फ़ पहले से तय नियम — चिकित्सकीय रूप से प्रमाणित ट्राइएज नहीं। आरा बीमारी का निदान नहीं करती और दवाइयाँ नहीं बदलती।',
  savedSummary: 'सेव किया गया लक्षण सारांश', replay: '▶ फिर से सुनें', stop: '■ रोकें', replayMessage: 'यह संदेश फिर से सुनें',
  verifiedNote: 'सत्यापित डेमो डेटा / पहले से तय सुरक्षा जवाब',
  scheduleTitle: 'आज की दवाइयों का समय', verifiedSample: 'सत्यापित नमूना', patientConfirmed: '✓ मरीज़ ने पुष्टि की',
  awaitingConfirmation: 'पुष्टि बाक़ी है', iTookThis: 'मैंने यह ले ली',
  followUpLabel: 'अगली मुलाक़ात · डेमो', publicDemo: 'सार्वजनिक डेमो · सिर्फ़ नमूना डेटा। कोई असली स्वास्थ्य जानकारी न डालें। आपका डेमो डेटा अस्थायी है और कभी भी रीसेट हो सकता है।',
  footer: 'आरा बीमारी का निदान नहीं कर सकती, दवा नहीं लिख सकती और आपका इलाज नहीं बदल सकती। चिंता वाले लक्षणों के लिए योग्य डॉक्टर से संपर्क करें। इमरजेंसी में तुरंत डॉक्टरी मदद लें।',
  confirmTitle: 'दवाई लेने की पुष्टि करें?', confirmText: m => `आप दर्ज कर रही हैं कि आज आपने ख़ुद ${m} ली है। पूरी तरह पक्का हो तभी पुष्टि करें।`,
  confirmYes: 'हाँ, मैंने ले ली', confirmCancel: 'रद्द करें / पक्का नहीं',
  status: { active: 'बातचीत जारी है', completed: 'पूरी हुई', escalated: 'इमरजेंसी मदद की सलाह', cancelled: 'रद्द की गई' },
  labels: { health: 'आरा · स्वास्थ्य बातचीत', medicine: 'आरा · दवाई का समय', list: 'आरा · आज की दवाइयाँ', dose: 'आरा · दवाई की पुष्टि', safety: 'आरा · दवाई सुरक्षा', urgent: 'आरा · तुरंत सुरक्षा सलाह', profile: 'आरा · स्वास्थ्य रिकॉर्ड' },
  noSynthesis: 'इस ब्राउज़र में आवाज़ में जवाब उपलब्ध नहीं है। नीचे लिखा जवाब पढ़िए।',
  noVoice: 'इस डिवाइस पर हिन्दी आवाज़ नहीं मिली। जवाब लिखकर दिखाया गया है; आप डिवाइस की भाषा सेटिंग में हिन्दी आवाज़ जोड़ सकती हैं या Chrome इस्तेमाल कर सकती हैं।',
  speechError: e => `आवाज़ में गड़बड़ी: ${e}। लिखा हुआ जवाब उपलब्ध है।`,
  noRecognition: 'इस ब्राउज़र में आवाज़ पहचान उपलब्ध नहीं है। अपना सवाल लिखिए, या Chrome आज़माइए।',
  micError: c => ({
    'language-not-supported': 'इस ब्राउज़र में हिन्दी आवाज़ पहचान उपलब्ध नहीं है। अपना सवाल लिखिए, या Chrome आज़माइए।',
    'not-allowed': 'माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र सेटिंग में अनुमति दीजिए, या लिखकर पूछिए।',
    'no-speech': 'कोई आवाज़ सुनाई नहीं दी। फिर से टैप करके बोलिए, या लिखिए।',
    network: 'आपका ब्राउज़र अपनी आवाज़-पहचान सेवा का इस्तेमाल नहीं कर पाया। यह ब्राउज़र या नेटवर्क की सीमा है, आरा की गड़बड़ी नहीं — अक्सर Brave, ऐप के अंदर खुलने वाले या एम्बेडेड ब्राउज़र में, या ऐसे नेटवर्क पर होता है जहाँ Google की आवाज़-सेवा बंद हो। डेस्कटॉप Chrome या Edge आज़माइए, या नीचे लिखकर पूछिए।',
    'service-not-allowed': 'यह ब्राउज़र यहाँ आवाज़ पहचान की अनुमति नहीं देता। डेस्कटॉप Chrome या Edge आज़माइए, या लिखकर पूछिए।',
    'audio-capture': 'कोई माइक्रोफ़ोन नहीं मिला। जाँचिए कि माइक जुड़ा है और अनुमति दी गई है, या लिखकर पूछिए।',
  } as Record<string, string>)[c] ?? `माइक्रोफ़ोन में गड़बड़ी: ${c}। आप लिखकर पूछ सकती हैं।`,
  speechServiceHint: 'यह एम्बेडेड या प्राइवेसी वाला ब्राउज़र लगता है, जिसमें आम तौर पर आवाज़ पहचान सेवा नहीं होती। माइक इस्तेमाल करने के लिए यह पेज डेस्कटॉप Chrome या Edge में खोलिए।',
  preferenceNotSaved: 'भाषा की पसंद सर्वर पर सेव नहीं हो सकी; यह सिर्फ़ इस डिवाइस पर याद रखी जाएगी।',
};

const en: Strings = {
  tag: 'Care that listens', demoBanner: 'SYNTHETIC PATIENT DEMO · Not medical advice', eyebrow: 'Hello',
  greeting: n => `Good day, ${n}!`, introSub: 'Your daily care, just a conversation away.',
  assistantLabel: 'AARA VOICE ASSISTANT', askHeading: 'What would you like to ask?',
  askSub: 'Ask about your next medicine or tell Aara how you feel.', languageLabel: 'Language',
  tapToSpeak: '🎙  Tap to speak', stopListening: '■ Stop listening', listening: 'Listening… speak your answer',
  waiting: 'Aara is waiting for your answer — tap to speak or type below.',
  tryHint: 'Try “When is my next medicine?” or “I feel dizzy”',
  placeholderQuestion: 'Or type your question…', placeholderAnswer: 'Type your answer…', ask: 'Ask', answer: 'Answer', thinking: 'Thinking…',
  startSymptom: '🩺 Start symptom check', repeatQuestion: '↻ Repeat question', cancel: '✕ Cancel',
  saveSummary: '💾 Save summary', updateSummary: '💾 Update summary', resetDemo: 'Reset demo conversation',
  stopSpeaking: '■ Stop speaking', symptomCheckLabel: 'SYMPTOM CHECK · RULE-BASED DEMO', you: 'You',
  chatNote: 'Predefined rules only — not a clinically validated triage system. Aara does not diagnose or change medicines.',
  savedSummary: 'SAVED SYMPTOM SUMMARY', replay: '▶ Replay', stop: '■ Stop', replayMessage: 'Replay this message',
  verifiedNote: 'Verified demo data / scripted safety response',
  scheduleTitle: "Today's medication schedule", verifiedSample: 'Verified sample', patientConfirmed: '✓ Patient confirmed',
  awaitingConfirmation: 'Awaiting confirmation', iTookThis: 'I took this',
  followUpLabel: 'NEXT FOLLOW-UP · DEMO', publicDemo: 'Public demo · synthetic data only. Do not enter real health information. Your demo data is temporary and may reset at any time.',
  footer: 'Aara cannot diagnose, prescribe or change your treatment. For concerning symptoms, contact a qualified clinician. For emergencies, seek immediate medical help.',
  confirmTitle: 'Confirm medicine taken?', confirmText: m => `You are recording that you personally took ${m} today. Confirm only if you are certain.`,
  confirmYes: 'Yes, I took it', confirmCancel: 'Cancel / Not sure',
  status: { active: 'In progress', completed: 'Completed', escalated: 'Emergency advised', cancelled: 'Cancelled' },
  labels: { health: 'Aara · Health conversation', medicine: 'Aara · Medicine schedule', list: "Aara · Today's medicines", dose: 'Aara · Dose confirmation', safety: 'Aara · Medicine safety', urgent: 'Aara · Urgent safety advice', profile: 'Aara · Health record' },
  noSynthesis: 'Audio output is not available in this browser. Read the transcript below.',
  noVoice: 'No English voice was found on this device. The answer is shown as text; you can add a voice in your device language settings or use Chrome.',
  speechError: e => `Speech error: ${e}. The text answer is available.`,
  noRecognition: 'Speech recognition is not supported in this browser. Type your question instead, or try Chrome.',
  micError: c => ({
    'language-not-supported': 'Speech recognition for this language is not available in this browser. Type instead, or try Chrome.',
    'not-allowed': 'Microphone permission was denied. Allow it in your browser settings, or type instead.',
    'no-speech': 'No speech was heard. Tap and speak again, or type instead.',
    network: "Your browser couldn't use its speech recognition service. This is a browser or network limitation, not a problem with Aara — it often happens in Brave, in-app or embedded browsers, or on networks that block Google's speech service. Try desktop Chrome or Edge, or type your question below.",
    'service-not-allowed': "This browser doesn't allow speech recognition here. Try desktop Chrome or Edge, or type your question below.",
    'audio-capture': 'No microphone was found. Check that one is connected and allowed, or type instead.',
  } as Record<string, string>)[c] ?? `Microphone error: ${c}. You can type instead.`,
  speechServiceHint: 'This looks like an embedded or privacy-focused browser, which usually has no speech recognition service. Open the page in desktop Chrome or Edge to use the microphone.',
  preferenceNotSaved: 'Could not save the language preference on the server; it is remembered on this device only.',
};

export const STRINGS: Record<Lang, Strings> = { 'ta-IN': ta, 'hi-IN': hi, 'en-IN': en };

export function strings(lang: string): Strings {
  return isLang(lang) ? STRINGS[lang] : STRINGS[DEFAULT_LANG];
}

/** The patient's name as written in the selected language. */
export function patientName(patient: { name: string; name_ta?: string; name_hi?: string } | undefined, lang: Lang): string {
  if (lang === 'ta-IN') return patient?.name_ta ?? 'மீனாட்சி';
  if (lang === 'hi-IN') return patient?.name_hi ?? 'मीनाक्षी';
  return patient?.name.split(' ')[0] ?? 'Meenakshi';
}

/** Medicine instruction in the selected language, falling back to English. */
export function instructionFor(med: { instruction: string; instruction_ta?: string; instruction_hi?: string }, lang: Lang): string {
  if (lang === 'ta-IN') return med.instruction_ta ?? med.instruction;
  if (lang === 'hi-IN') return med.instruction_hi ?? med.instruction;
  return med.instruction;
}
