// Local Voice Mode commands and the allowlisted navigation map (Sprint 3). Pure; unit tested with `node --test`.
//
// Only short, unambiguous utterances become local commands; everything else goes to the conversation API.
// Navigation can only target the fixed destinations below (a screen plus an optional section id). No URL, script or
// backend command can ever be produced from speech.
import type { LocalCommand } from './voiceSession.ts';

export type Screen = 'home' | 'ask' | 'health' | 'records' | 'circle';
// Sprint 4: destinations point at the new screens (Home, Ask Aara, My Health, Records, Care Circle); same allowlist idea.
export const DESTINATIONS = {
  today: { screen: 'home', section: null },
  ask: { screen: 'ask', section: 'ask-aara' },
  schedule: { screen: 'home', section: 'medication-schedule' },
  prescriptions: { screen: 'records', section: null },
  profile: { screen: 'health', section: null },
  symptoms: { screen: 'health', section: 'hm-symptoms' },
  timeline: { screen: 'health', section: 'hm-timeline' },
  summary: { screen: 'health', section: 'hm-summary' },
  circle: { screen: 'circle', section: null },
} as const satisfies Record<string, { screen: Screen; section: string | null }>;
export type Destination = keyof typeof DESTINATIONS;

export function isDestination(x: string): x is Destination {
  return Object.prototype.hasOwnProperty.call(DESTINATIONS, x);
}

const norm = (t: string) => t.toLowerCase().normalize('NFC').replace(/[़]/g, '').replace(/[.,!?।"'“”‘’]/g, ' ').replace(/\s+/g, ' ').trim();
const has = (pats: RegExp[], t: string) => pats.some(p => p.test(t));

// Whole-utterance stop phrases (never matched inside a longer sentence such as "stop my medicine").
const STOP = [/^(?:stop|stop listening|stop voice(?: mode)?|that'?s all|that is all|end(?: (?:the )?(?:session|conversation))?|bye|goodbye|enough)(?: aara)?$/,
  /^(?:aara )?(?:போதும்|போதும் ஆரா|ஆரா போதும்|நிறுத்து|கேட்பதை நிறுத்து)$/, /^(?:बस|बस आरा|बस aara|aara बस|रुको|सुनना बंद करो|बस करो)$/];
const REPEAT = [/^(?:(?:can you |please )?repeat(?: that| it)?(?: please)?|say (?:that|it) again|again)$/, /^(?:மறுபடி(?:யும்)?(?: சொல்லு| சொல்லுங்க)?|திரும்ப சொல்லு)$/,
  /^(?:फिर से (?:बताओ|बोलो|बताइए|कहो)|दोबारा (?:बताओ|बोलो)|इसे दोहराओ)$/];
const TYPING = [/^(?:switch to typing|i(?:'ll| will) type|let me type|type instead|use the keyboard)$/, /^(?:டைப் பண்றேன்|தட்டச்சு செய்கிறேன்|type பண்றேன்)$/,
  /^(?:मैं टाइप करूंगी|मैं टाइप करूँगी|टाइप करना है|मैं लिखूंगी|मैं लिखूँगी)$/];
const NAV_VERB = [/\b(?:open|show(?: me)?|go(?: back)?(?: to)?|take me(?: to)?|navigate to)\b/, /(?:திற(?:ந்து|வா)?|காட்டு)(?:\s|$)/, /(?:खोल|दिखा|पर जा|ले चल)/];
const NAV: [Destination, RegExp[]][] = [
  ['symptoms', [/\bsymptom (?:journal|diary|list)\b/, /\bmy symptoms\b/, /அறிகுறி(?:கள்)? (?:பதிவு|டைரி|journal)/, /लक्षण (?:डायरी|सूची|journal)/]],
  ['summary', [/\b(?:consultation|doctor(?:'s)?) summary\b/, /(?:ஆலோசனை|டாக்டர்|மருத்துவர்)\S* (?:summary|சுருக்கம்)/, /(?:परामर्श|डॉक्टर) (?:का )?(?:सारांश|summary)/]],
  ['schedule', [/\b(?:medication|medicine) schedule\b/, /\bmy schedule\b/, /மருந்து அட்டவணை/, /दवा(?:ई)? (?:की )?(?:सूची|समय-सारणी|schedule)/]],
  ['timeline', [/\b(?:health )?timeline\b/, /காலவரிசை/, /समयरेखा/]],
  ['circle', [/\bcare circle\b/, /பராமரிப்பு வட்டம்/, /केयर सर्कल/]],
  ['prescriptions', [/\bprescriptions?\b/, /\brecords\b/, /மருந்துச்சீட்டு/, /पर्च[ेा]/]],
  ['profile', [/\b(?:health )?profile\b/, /\bmy health\b/, /சுயவிவரம்/, /என் உடல்நலம்/, /प्रोफाइल|प्रोफ़ाइल/, /मेरा स्वास्थ्य/]],
  ['ask', [/\bask aara\b/, /\bconversation\b/]],
  ['today', [/\bhome(?: screen| page)?\b/, /\btoday (?:screen|page)\b/, /முகப்பு/, /होम/]],
];

/** A short utterance that Voice Mode handles itself, or null to send it to the conversation API. */
export function localCommand(text: string, _lang = 'en-IN'): LocalCommand | null {
  const t = norm(text);
  if (!t) return null;
  if (has(STOP, t)) return { kind: 'stop' };
  if (has(REPEAT, t)) return { kind: 'repeat' };
  if (has(TYPING, t)) return { kind: 'typing' };
  if (t.split(' ').length <= 7 && has(NAV_VERB, t)) {
    for (const [dest, pats] of NAV) if (has(pats, t)) return { kind: 'navigate', destination: dest };
  }
  return null;
}
