// Voice Mode labels and status presentation (Sprint 3). Pure; unit tested with `node --test`.
import type { Lang } from './i18n.ts';
import type { PauseReason, VoiceError, VoiceNotice, VoiceSnapshot, VoiceState } from './voiceSession.ts';
import type { Destination } from './voiceCommands.ts';

export type VoiceStrings = {
  open: string; title: string; subtitle: string; privacy: string; start: string; end: string; continue: string; more: string; fewer: string; pauseListening: string; stopSpeaking: string;
  replay: string; typing: string; history: string; heard: string; answer: string; rate: string; slower: string; faster: string;
  micOn: string; micOff: string; language: string;
  state: Record<VoiceState, string>; pause: Record<Exclude<PauseReason, null>, string>;
  errors: Record<Exclude<VoiceError, null>, string>; notices: Record<Exclude<VoiceNotice, null>, string>;
  destinations: Record<Destination, string>; navigated: (d: string) => string; retry: string;
};

const en: VoiceStrings = {
  open: '🎙 Voice mode', title: 'Voice mode', subtitle: 'Talk with Aara. She listens, answers aloud, then listens again.',
  privacy: 'The microphone is used only after you press Start, and only while the red “Listening” label is shown. Your browser’s speech service may process the audio. Typing always works.',
  start: 'Start talking', end: 'End voice session', continue: 'Continue speaking', more: 'More', fewer: 'Less', pauseListening: 'Pause listening', stopSpeaking: 'Stop speaking', replay: 'Replay answer',
  typing: 'Switch to typing', history: 'Conversation history', heard: 'You said', answer: 'Aara', rate: 'Speaking speed',
  slower: 'Slower', faster: 'Faster', micOn: 'Microphone on', micOff: 'Microphone off', language: 'Language',
  state: { idle: 'Ready', requesting_permission: 'Waiting for microphone permission', listening: 'Listening', recognizing: 'Hearing you…',
    processing: 'Thinking…', speaking: 'Speaking', awaiting_clarification: 'Listening for your choice', awaiting_confirmation: 'Your confirmation is needed',
    paused: 'Paused', error: 'Voice problem', ended: 'Voice session ended' },
  pause: { confirmation: 'Please use the buttons in the conversation to confirm or decline. Voice cannot confirm this.',
    urgent: 'Urgent safety advice is shown. Aara has stopped listening. Please act on the advice first.',
    hidden: 'Paused because you left this tab.', inactivity: 'Paused because nothing was heard for a while.', user: 'Stopped.',
    needs_tap: 'The browser needs one more tap to listen again.', no_speech: 'I did not hear anything.' },
  errors: { unsupported: 'Speech recognition is not available in this browser. Use desktop Chrome, or type your question.',
    permission: 'Microphone permission was not given. Allow the microphone in the browser’s site settings, then try again — or type.',
    'no-mic': 'No microphone was found. Connect a microphone, or type your question.',
    network: 'The browser’s speech service could not be reached. Check the internet connection, or type your question.',
    service: 'The browser does not allow its speech service here. Type your question instead.',
    language: 'This browser cannot recognise speech in the selected language. Type your question, or choose another language.',
    backend: 'Aara could not be reached. Your words were kept — try again or type.', other: 'Something went wrong with the microphone. Try again or type.' },
  notices: { 'no-voice': 'No voice for this language is installed, so the answer is shown as text only.',
    'synthesis-failed': 'The answer could not be spoken; it is shown as text.' },
  destinations: { today: 'Home', ask: 'Ask Aara', schedule: 'Medication schedule', prescriptions: 'Records', profile: 'My Health',
    symptoms: 'Symptom journal', timeline: 'Health timeline', summary: 'Consultation summary', circle: 'Care Circle (demo)' },
  navigated: d => `Opened ${d}. Voice mode has ended; press Voice mode to talk again.`, retry: 'Try again',
};
const hi: VoiceStrings = {
  open: '🎙 वॉइस मोड', title: 'वॉइस मोड', subtitle: 'आरा से बात कीजिए। वह सुनती है, बोलकर जवाब देती है, फिर से सुनती है।',
  privacy: 'माइक्रोफ़ोन सिर्फ़ “शुरू करें” दबाने के बाद और जब तक लाल “सुन रही है” दिखे, तभी इस्तेमाल होता है। आपके ब्राउज़र की स्पीच सेवा आवाज़ को प्रोसेस कर सकती है। टाइप करना हमेशा चलता है।',
  start: 'बोलना शुरू करें', end: 'वॉइस सत्र बंद करें', continue: 'फिर से बोलें', more: 'और', fewer: 'कम', pauseListening: 'सुनना रोकें', stopSpeaking: 'बोलना रोकें', replay: 'जवाब फिर सुनें',
  typing: 'टाइप करें', history: 'बातचीत का इतिहास', heard: 'आपने कहा', answer: 'आरा', rate: 'बोलने की गति', slower: 'धीमा', faster: 'तेज़',
  micOn: 'माइक्रोफ़ोन चालू', micOff: 'माइक्रोफ़ोन बंद', language: 'भाषा',
  state: { idle: 'तैयार', requesting_permission: 'माइक्रोफ़ोन की अनुमति का इंतज़ार', listening: 'सुन रही है', recognizing: 'आपकी बात सुन रही है…',
    processing: 'सोच रही है…', speaking: 'बोल रही है', awaiting_clarification: 'आपके चुनाव को सुन रही है', awaiting_confirmation: 'आपकी पुष्टि चाहिए',
    paused: 'रुका हुआ', error: 'आवाज़ में समस्या', ended: 'वॉइस सत्र बंद' },
  pause: { confirmation: 'पुष्टि करने या मना करने के लिए बातचीत के बटन इस्तेमाल कीजिए। आवाज़ से इसकी पुष्टि नहीं हो सकती।',
    urgent: 'तुरंत सुरक्षा सलाह दिखाई गई है। आरा ने सुनना बंद कर दिया है। पहले सलाह पर अमल कीजिए।',
    hidden: 'आपने यह टैब छोड़ा, इसलिए रोका गया।', inactivity: 'कुछ देर तक कुछ सुनाई नहीं दिया, इसलिए रोका गया।', user: 'रोका गया।',
    needs_tap: 'फिर से सुनने के लिए ब्राउज़र को एक और टैप चाहिए।', no_speech: 'मुझे कुछ सुनाई नहीं दिया।' },
  errors: { unsupported: 'इस ब्राउज़र में आवाज़ पहचान उपलब्ध नहीं है। डेस्कटॉप Chrome इस्तेमाल कीजिए, या सवाल टाइप कीजिए।',
    permission: 'माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र की साइट सेटिंग में माइक्रोफ़ोन चालू करके फिर कोशिश कीजिए — या टाइप कीजिए।',
    'no-mic': 'कोई माइक्रोफ़ोन नहीं मिला। माइक्रोफ़ोन जोड़िए, या सवाल टाइप कीजिए।',
    network: 'ब्राउज़र की स्पीच सेवा तक नहीं पहुँच सके। इंटरनेट जाँचिए, या सवाल टाइप कीजिए।',
    service: 'ब्राउज़र यहाँ अपनी स्पीच सेवा की अनुमति नहीं देता। सवाल टाइप कीजिए।',
    language: 'यह ब्राउज़र चुनी गई भाषा में आवाज़ नहीं पहचान सकता। सवाल टाइप कीजिए, या दूसरी भाषा चुनिए।',
    backend: 'आरा तक नहीं पहुँच सके। आपकी बात सुरक्षित है — फिर कोशिश कीजिए या टाइप कीजिए।', other: 'माइक्रोफ़ोन में कुछ गड़बड़ हुई। फिर कोशिश कीजिए या टाइप कीजिए।' },
  notices: { 'no-voice': 'इस भाषा की आवाज़ इंस्टॉल नहीं है, इसलिए जवाब सिर्फ़ लिखकर दिखाया गया है।', 'synthesis-failed': 'जवाब बोला नहीं जा सका; लिखकर दिखाया गया है।' },
  destinations: { today: 'होम', ask: 'आरा से पूछें', schedule: 'दवा की समय-सूची', prescriptions: 'रिकॉर्ड', profile: 'मेरा स्वास्थ्य', symptoms: 'लक्षण डायरी',
    timeline: 'स्वास्थ्य समयरेखा', summary: 'परामर्श सारांश', circle: 'केयर सर्कल (डेमो)' },
  navigated: d => `${d} खोला गया। वॉइस मोड बंद हो गया है; फिर बात करने के लिए वॉइस मोड दबाइए।`, retry: 'फिर कोशिश करें',
};
const ta: VoiceStrings = {
  open: '🎙 குரல் முறை', title: 'குரல் முறை', subtitle: 'ஆராவிடம் பேசுங்கள். அவள் கேட்டு, குரலில் பதில் சொல்லி, மீண்டும் கேட்பாள்.',
  privacy: '“தொடங்கு” அழுத்திய பிறகு, சிவப்பு “கேட்கிறது” குறி தெரியும் வரை மட்டுமே மைக்ரோஃபோன் பயன்படும். உங்கள் உலாவியின் பேச்சுச் சேவை ஒலியைச் செயலாக்கலாம். தட்டச்சு எப்போதும் வேலை செய்யும்.',
  start: 'பேசத் தொடங்கு', end: 'குரல் அமர்வை முடி', continue: 'மீண்டும் பேசு', more: 'மேலும்', fewer: 'குறைவாக', pauseListening: 'கேட்பதை இடைநிறுத்து', stopSpeaking: 'பேசுவதை நிறுத்து', replay: 'பதிலை மீண்டும் கேள்',
  typing: 'தட்டச்சுக்கு மாறு', history: 'உரையாடல் வரலாறு', heard: 'நீங்கள் சொன்னது', answer: 'ஆரா', rate: 'பேசும் வேகம்', slower: 'மெதுவாக', faster: 'வேகமாக',
  micOn: 'மைக்ரோஃபோன் இயக்கத்தில்', micOff: 'மைக்ரோஃபோன் அணைப்பில்', language: 'மொழி',
  state: { idle: 'தயார்', requesting_permission: 'மைக்ரோஃபோன் அனுமதிக்குக் காத்திருக்கிறது', listening: 'கேட்கிறது', recognizing: 'நீங்கள் பேசுவதைக் கேட்கிறது…',
    processing: 'யோசிக்கிறது…', speaking: 'பேசுகிறது', awaiting_clarification: 'உங்கள் தேர்வைக் கேட்கிறது', awaiting_confirmation: 'உங்கள் உறுதிப்படுத்தல் தேவை',
    paused: 'இடைநிறுத்தம்', error: 'குரல் சிக்கல்', ended: 'குரல் அமர்வு முடிந்தது' },
  pause: { confirmation: 'உறுதிப்படுத்த அல்லது மறுக்க உரையாடலில் உள்ள பொத்தான்களைப் பயன்படுத்துங்கள். குரலால் இதை உறுதிப்படுத்த முடியாது.',
    urgent: 'அவசர பாதுகாப்பு ஆலோசனை காட்டப்பட்டுள்ளது. ஆரா கேட்பதை நிறுத்தியுள்ளாள். முதலில் ஆலோசனைப்படி செயல்படுங்கள்.',
    hidden: 'நீங்கள் இந்தத் தாவலை விட்டுச் சென்றதால் இடைநிறுத்தப்பட்டது.', inactivity: 'சிறிது நேரம் எதுவும் கேட்கவில்லை; இடைநிறுத்தப்பட்டது.', user: 'நிறுத்தப்பட்டது.',
    needs_tap: 'மீண்டும் கேட்க உலாவிக்கு இன்னொரு தட்டல் தேவை.', no_speech: 'எதுவும் கேட்கவில்லை.' },
  errors: { unsupported: 'இந்த உலாவியில் பேச்சு அறிதல் இல்லை. டெஸ்க்டாப் Chrome-ஐப் பயன்படுத்துங்கள், அல்லது தட்டச்சு செய்யுங்கள்.',
    permission: 'மைக்ரோஃபோன் அனுமதி கிடைக்கவில்லை. உலாவியின் தள அமைப்புகளில் மைக்ரோஃபோனை அனுமதித்து மீண்டும் முயலுங்கள் — அல்லது தட்டச்சு செய்யுங்கள்.',
    'no-mic': 'மைக்ரோஃபோன் கிடைக்கவில்லை. மைக்ரோஃபோனை இணையுங்கள், அல்லது தட்டச்சு செய்யுங்கள்.',
    network: 'உலாவியின் பேச்சுச் சேவையை அடைய முடியவில்லை. இணைய இணைப்பைச் சரிபாருங்கள், அல்லது தட்டச்சு செய்யுங்கள்.',
    service: 'இங்கே உலாவி தன் பேச்சுச் சேவையை அனுமதிக்கவில்லை. தட்டச்சு செய்யுங்கள்.',
    language: 'தேர்ந்தெடுத்த மொழியில் இந்த உலாவியால் பேச்சை அறிய முடியாது. தட்டச்சு செய்யுங்கள், அல்லது வேறு மொழியைத் தேர்ந்தெடுங்கள்.',
    backend: 'ஆராவை அடைய முடியவில்லை. நீங்கள் சொன்னது பாதுகாக்கப்பட்டுள்ளது — மீண்டும் முயலுங்கள் அல்லது தட்டச்சு செய்யுங்கள்.',
    other: 'மைக்ரோஃபோனில் ஏதோ தவறு நடந்தது. மீண்டும் முயலுங்கள் அல்லது தட்டச்சு செய்யுங்கள்.' },
  notices: { 'no-voice': 'இந்த மொழிக்கான குரல் நிறுவப்படவில்லை; பதில் எழுத்தாக மட்டும் காட்டப்படுகிறது.', 'synthesis-failed': 'பதிலைப் பேச முடியவில்லை; எழுத்தாகக் காட்டப்படுகிறது.' },
  destinations: { today: 'முகப்பு', ask: 'ஆராவிடம் கேள்', schedule: 'மருந்து அட்டவணை', prescriptions: 'பதிவுகள்', profile: 'என் உடல்நலம்',
    symptoms: 'அறிகுறிப் பதிவு', timeline: 'உடல்நலக் காலவரிசை', summary: 'ஆலோசனைச் சுருக்கம்', circle: 'பராமரிப்பு வட்டம் (டெமோ)' },
  navigated: d => `${d} திறக்கப்பட்டது. குரல் முறை முடிந்தது; மீண்டும் பேச குரல் முறையை அழுத்துங்கள்.`, retry: 'மீண்டும் முயலு',
};
export const VOICE_STRINGS: Record<Lang, VoiceStrings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function voiceStrings(lang: string): VoiceStrings { return VOICE_STRINGS[lang as Lang] ?? en; }

/** Status shown to the patient: a text label and an icon, never colour alone. */
export function statusView(s: VoiceSnapshot, v: VoiceStrings): { label: string; detail: string | null; icon: string; tone: string } {
  const icon = { idle: '○', requesting_permission: '🔒', listening: '●', recognizing: '●', processing: '…', speaking: '🔊',
    awaiting_clarification: '●', awaiting_confirmation: '✋', paused: '⏸', error: '⚠', ended: '■' }[s.state];
  const detail = s.state === 'error' && s.error ? v.errors[s.error] : (s.state === 'paused' || s.state === 'awaiting_confirmation') && s.pauseReason ? v.pause[s.pauseReason] : null;
  const tone = s.micActive ? 'listening' : s.state === 'error' ? 'error' : s.state === 'speaking' ? 'speaking' : s.state === 'processing' ? 'processing' : 'calm';
  return { label: v.state[s.state], detail, icon, tone };
}

/** Which actions the panel offers in each state (the session itself also guards every transition). */
export function voiceActions(s: VoiceSnapshot): { start: boolean; continue: boolean; pause: boolean; stopSpeaking: boolean; replay: boolean; end: boolean } {
  const idle = s.state === 'idle' || s.state === 'ended';
  // "Continue" is always a deliberate tap: after any pause (including urgent advice), a confirmation, or a recoverable error.
  // Nothing restarts the microphone automatically after permission, microphone, network or language errors.
  const resumable = s.state === 'paused' || s.state === 'awaiting_confirmation' || (s.state === 'error' && s.error !== 'unsupported');
  return { start: idle, continue: resumable, pause: s.micActive, stopSpeaking: s.state === 'speaking',
    replay: Boolean(s.reply) && s.state !== 'speaking' && s.state !== 'processing', end: !idle };
}
