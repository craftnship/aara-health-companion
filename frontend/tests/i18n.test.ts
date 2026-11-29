import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_LANG, LANGUAGES, STORAGE_KEY, STRINGS, instructionFor, isLang, patientName, readStoredLanguage, resolveLanguage, storeLanguage, strings } from '../src/i18n.ts';
import { answerLabel, askBody, type Conversation } from '../src/conversationUi.ts';
import { pickVoice, speakAll, splitForSpeech, type SynthLike, type UtteranceLike } from '../src/speech.ts';

const DEVANAGARI = /[ऀ-ॿ]/;
const TAMIL = /[஀-௿]/;

function memoryStorage(initial: Record<string, string> = {}) {
  const data = { ...initial };
  return { data, getItem: (k: string) => data[k] ?? null, setItem: (k: string, v: string) => { data[k] = v; } };
}

test('selector offers exactly தமிழ் | हिन्दी | English', () => {
  assert.deepEqual(LANGUAGES.map(l => [l.code, l.label]), [['ta-IN', 'தமிழ்'], ['hi-IN', 'हिन्दी'], ['en-IN', 'English']]);
  assert.equal(DEFAULT_LANG, 'ta-IN');
});

test('every language defines every primary UI label', () => {
  const keys = Object.keys(STRINGS['en-IN']).sort();
  for (const lang of ['ta-IN', 'hi-IN'] as const) {
    assert.deepEqual(Object.keys(STRINGS[lang]).sort(), keys, lang);
    for (const [k, v] of Object.entries(STRINGS[lang])) {
      if (typeof v === 'string') assert.ok(v.trim().length > 0, `${lang}.${k}`);
    }
  }
  assert.ok(DEVANAGARI.test(strings('hi-IN').askHeading) && DEVANAGARI.test(strings('hi-IN').iTookThis));
  assert.ok(TAMIL.test(strings('ta-IN').askHeading));
  assert.equal(strings('fr-FR'), STRINGS['ta-IN'], 'unknown codes fall back to the default language');
});

test('language preference is saved on the device and read back', () => {
  const store = memoryStorage();
  assert.equal(readStoredLanguage(store), null);
  storeLanguage('hi-IN', store);
  assert.equal(store.data[STORAGE_KEY], 'hi-IN');
  assert.equal(readStoredLanguage(store), 'hi-IN');
  assert.equal(readStoredLanguage(memoryStorage({ [STORAGE_KEY]: 'xx-YY' })), null, 'invalid stored values are ignored');
});

test('blocked storage never breaks the app', () => {
  const broken = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
  assert.equal(readStoredLanguage(broken), null);
  assert.doesNotThrow(() => storeLanguage('en-IN', broken));
  assert.equal(readStoredLanguage(null), null);
});

test('server preference wins, then device choice, then Tamil', () => {
  assert.equal(resolveLanguage('hi-IN', 'en-IN'), 'hi-IN');
  assert.equal(resolveLanguage(undefined, 'en-IN'), 'en-IN');
  assert.equal(resolveLanguage('bogus', null), 'ta-IN');
  assert.ok(isLang('hi-IN') && !isLang('hi'));
});

test('switching language changes what is sent, not the conversation', () => {
  const conv: Conversation = { id: 'c1', symptom: 'dizziness', stage: 'ask_onset', status: 'active', safetyFlags: [], safetyLevel: 'follow_up', turns: [], summarySaved: false };
  assert.deepEqual(askBody('आधे घंटे से', 'hi-IN', conv), { text: 'आधे घंटे से', language: 'hi-IN', conversationId: 'c1' });
  assert.equal(askBody('half an hour', 'en-IN', conv).conversationId, 'c1');
});

test('response labels are localised and never show internal intents', () => {
  const base = { conversationId: null, safety: 'normal', safetyLevel: 'normal' };
  assert.equal(answerLabel({ ...base, intent: 'next_medication' }, 'hi-IN'), 'आरा · दवाई का समय');
  assert.equal(answerLabel({ ...base, intent: 'medication_list' }, 'hi-IN'), 'आरा · आज की दवाइयाँ');
  assert.equal(answerLabel({ ...base, intent: 'unknown' }, 'hi-IN'), 'आरा · स्वास्थ्य बातचीत');
  assert.equal(answerLabel({ ...base, intent: 'urgent', safety: 'urgent', safetyLevel: 'urgent' }, 'ta-IN'), 'ஆரா · அவசர பாதுகாப்பு ஆலோசனை');
  assert.equal(answerLabel({ ...base, intent: 'unknown' }), 'Aara · Health conversation', 'English default unchanged');
});

test('patient name and medicine instructions follow the selected language', () => {
  const patient = { name: 'Meenakshi R.', name_ta: 'மீனாட்சி', name_hi: 'मीनाक्षी' };
  assert.equal(patientName(patient, 'hi-IN'), 'मीनाक्षी');
  assert.equal(patientName(patient, 'ta-IN'), 'மீனாட்சி');
  assert.equal(patientName(patient, 'en-IN'), 'Meenakshi');
  const med = { instruction: 'After lunch', instruction_ta: 'மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்.', instruction_hi: 'दोपहर के खाने के बाद लीजिए।' };
  assert.equal(instructionFor(med, 'hi-IN'), 'दोपहर के खाने के बाद लीजिए।');
  assert.equal(instructionFor({ instruction: 'After lunch' }, 'hi-IN'), 'After lunch');
});

test('Hindi voice is chosen for hi-IN, with base-language fallback', () => {
  const voices = [{ lang: 'en-IN', name: 'en' }, { lang: 'ta-IN', name: 'ta' }, { lang: 'hi_IN', name: 'hi-underscore' }];
  assert.equal(pickVoice(voices, 'hi-IN')?.name, 'hi-underscore');
  assert.equal(pickVoice([{ lang: 'hi-IN', name: 'Google हिन्दी' }], 'hi-IN')?.name, 'Google हिन्दी');
  assert.equal(pickVoice([{ lang: 'en-US', name: 'x' }], 'hi-IN'), undefined);
});

test('a long Hindi medication answer is spoken completely in hi-IN (danda-separated sentences)', async () => {
  const speech = 'नमस्ते मीनाक्षी जी! आज शनिवार है। आपकी अगली दवाई Metformin 500 मिलीग्राम है। इसे दोपहर एक बजे लेना है। '
    + 'दोपहर के खाने के बाद लीजिए। यह जानकारी सत्यापित नमूना दवा-सूची से ली गई है। अपना ध्यान रखिए!';
  const chunks = splitForSpeech(speech);
  assert.ok(chunks.length >= 5, 'split on the Hindi danda');
  assert.ok(chunks.some(c => c.includes('Metformin 500 मिलीग्राम')), 'name and dose stay together');
  const spoken: UtteranceLike[] = [];
  const synth: SynthLike = { speak: u => { spoken.push(u); }, cancel: () => {}, getVoices: () => [{ lang: 'hi-IN', name: 'hi' }] };
  await speakAll({ synth, createUtterance: text => ({ text, lang: '', rate: 1, voice: null, onend: null, onerror: null }), text: speech, lang: 'hi-IN' });
  assert.equal(spoken.map(u => u.text).join(' '), chunks.join(' '));
  assert.ok(spoken.every(u => u.lang === 'hi-IN'));
});

test('clear fallback when the browser cannot recognise or speak the selected language', () => {
  assert.match(strings('hi-IN').micError('language-not-supported'), /हिन्दी आवाज़ पहचान उपलब्ध नहीं/);
  assert.match(strings('hi-IN').noVoice, /हिन्दी आवाज़ नहीं मिली/);
  assert.match(strings('ta-IN').micError('language-not-supported'), /தமிழ்/);
  assert.match(strings('en-IN').micError('not-allowed'), /permission/);
  assert.match(strings('hi-IN').micError('weird-code'), /weird-code/);
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) assert.ok(strings(lang).noRecognition.length > 10);
});
