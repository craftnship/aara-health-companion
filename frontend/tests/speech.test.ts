import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pickVoice, speakAll, speechTextFor, splitForSpeech, type SynthLike, type UtteranceLike } from '../src/speech.ts';

const TAMIL_SPEECH = 'வணக்கம் மீனாட்சி அம்மா! இன்று சனிக்கிழமை, உங்கள் அடுத்த மருந்து Metformin 500 மில்லிகிராம். '
  + 'அதை மதியம் ஒரு மணிக்கு எடுத்துக்கொள்ள வேண்டும். மதிய உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள். '
  + 'இந்தத் தகவல் சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணையிலிருந்து எடுக்கப்பட்டது. உங்களை கவனித்துக்கொள்ளுங்கள்!';

const words = (s: string) => s.replace(/\s+/g, ' ').trim().split(' ');

test('speechTextFor prefers the spoken form and falls back to the reply', () => {
  assert.equal(speechTextFor({ reply: 'display', speech: 'spoken' }), 'spoken');
  assert.equal(speechTextFor({ reply: 'display' }), 'display');
  assert.equal(speechTextFor({ reply: 'display', speech: '  ' }), 'display');
});

test('splitForSpeech keeps every word of the full Tamil response, in order', () => {
  const chunks = splitForSpeech(TAMIL_SPEECH);
  assert.ok(chunks.length > 1, 'long answer should be split into several utterances');
  assert.deepEqual(words(chunks.join(' ')), words(TAMIL_SPEECH));
  assert.ok(chunks.at(-1)!.includes('உங்களை கவனித்துக்கொள்ளுங்கள்'), 'last sentence must not be dropped');
  assert.ok(chunks.some(c => c.includes('சரிபார்க்கப்பட்ட மாதிரி மருந்து அட்டவணை')), 'verified source is spoken');
});

test('splitForSpeech does not break medicine name and strength apart', () => {
  const chunks = splitForSpeech(TAMIL_SPEECH);
  assert.ok(chunks.some(c => c.includes('Metformin 500 மில்லிகிராம்')));
});

test('splitForSpeech does not split decimals or clock times', () => {
  assert.deepEqual(splitForSpeech('Take 2.5 mg at 08:30 today. Done.'), ['Take 2.5 mg at 08:30 today.', 'Done.']);
});

test('splitForSpeech caps chunk length without losing words', () => {
  const long = Array.from({ length: 80 }, (_, i) => `word${i}`).join(', ') + '.';
  const chunks = splitForSpeech(long, 60);
  assert.ok(chunks.every(c => c.length <= 60), 'each chunk within limit');
  assert.deepEqual(words(chunks.join(' ')), words(long));
});

test('splitForSpeech handles empty text', () => {
  assert.deepEqual(splitForSpeech('   '), []);
});

test('pickVoice matches exact language, then base language', () => {
  const voices = [{ lang: 'en-IN', name: 'en' }, { lang: 'ta_LK', name: 'ta-lk' }, { lang: 'ta-IN', name: 'ta-in' }];
  assert.equal(pickVoice(voices, 'ta-IN')?.name, 'ta-in');
  assert.equal(pickVoice(voices.filter(v => v.name !== 'ta-in'), 'ta-IN')?.name, 'ta-lk');
  assert.equal(pickVoice([{ lang: 'en-US', name: 'x' }], 'ta-IN'), undefined);
});

function fakeSynth(voices: { lang: string; name: string }[]) {
  const spoken: UtteranceLike[] = [];
  let cancels = 0;
  const synth: SynthLike = { speak: u => { spoken.push(u); }, cancel: () => { cancels++; }, getVoices: () => voices };
  const createUtterance = (text: string): UtteranceLike => ({ text, lang: '', rate: 1, voice: null, onend: null, onerror: null });
  return { synth, createUtterance, spoken, cancels: () => cancels };
}

test('speakAll (used by Replay) queues the complete response in the answer language', async () => {
  const f = fakeSynth([{ lang: 'en-IN', name: 'en' }, { lang: 'ta-IN', name: 'ta' }]);
  let done = false;
  await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: TAMIL_SPEECH, lang: 'ta-IN', onDone: () => { done = true; } });
  assert.equal(f.cancels(), 1, 'previous speech is cancelled first');
  assert.deepEqual(words(f.spoken.map(u => u.text).join(' ')), words(TAMIL_SPEECH));
  assert.ok(f.spoken.every(u => u.lang === 'ta-IN' && (u.voice as { name: string }).name === 'ta'));
  f.spoken.at(-1)!.onend!();
  assert.ok(done, 'onDone fires after the last chunk');
});

test('speakAll replays identically when called twice', async () => {
  const f = fakeSynth([{ lang: 'ta-IN', name: 'ta' }]);
  await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: TAMIL_SPEECH, lang: 'ta-IN' });
  const first = f.spoken.map(u => u.text);
  f.spoken.length = 0;
  await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: TAMIL_SPEECH, lang: 'ta-IN' });
  assert.deepEqual(f.spoken.map(u => u.text), first);
});

test('speakAll reports a missing voice and does not read the text with an unrelated voice (Sprint 3)', async () => {
  const f = fakeSynth([{ lang: 'en-US', name: 'en' }]);
  let missing = false;
  const u = await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: 'வணக்கம்.', lang: 'ta-IN', onMissingVoice: () => { missing = true; } });
  assert.ok(missing);
  assert.equal(f.spoken.length, 0, 'Tamil text is not spoken with an English voice; it stays on screen');
  assert.deepEqual(u, []);
});

test('speakAll ignores interruption errors from cancel()', async () => {
  const f = fakeSynth([{ lang: 'ta-IN', name: 'ta' }]);
  const errors: string[] = [];
  await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: 'ஒன்று. இரண்டு.', lang: 'ta-IN', onError: e => errors.push(e) });
  f.spoken[0].onerror!({ error: 'interrupted' });
  f.spoken[0].onerror!({ error: 'synthesis-failed' });
  assert.deepEqual(errors, ['synthesis-failed']);
});

test('long multi-sentence symptom guidance is spoken completely, ending with the summary offer', async () => {
  const guidance = 'சரி அம்மா, நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், ஒரு பக்க பலவீனம் எதுவும் இல்லை என்று சொன்னீங்க. சொன்னதுக்கு நன்றி. '
    + 'இப்போதைக்கு உட்கார்ந்தோ படுத்தோ ஓய்வெடுங்க; திடீரென்று எழுந்திருக்க வேண்டாம். இன்றைக்கே உங்கள் மருத்துவரிடம் இந்த தலைசுற்றல் பற்றி சொல்லுங்க. '
    + 'அந்த அவசர அறிகுறிகள் ஏதாவது வந்தாலோ உடனே 108-ஐ அழையுங்க. இந்த அறிகுறி சுருக்கத்தை உங்கள் மருத்துவரிடம் காட்டுவதற்காக சேமிக்கட்டுமா?';
  const f = fakeSynth([{ lang: 'ta-IN', name: 'ta' }]);
  await speakAll({ synth: f.synth, createUtterance: f.createUtterance, text: guidance, lang: 'ta-IN' });
  assert.ok(f.spoken.length >= 5);
  assert.deepEqual(words(f.spoken.map(u => u.text).join(' ')), words(guidance));
  assert.ok(f.spoken.at(-1)!.text.endsWith('சேமிக்கட்டுமா?'));
});

test('chat replay speaks the stored speech-optimised Tamil text (migrated from the removed conversationUi tests)', () => {
  const text = 'வணக்கம் மீனாட்சி அம்மா! ... Metformin 500 mg. அதை மதியம் 1 மணிக்கு (13:00) எடுத்துக்கொள்ள வேண்டும்.';
  const speech = 'வணக்கம் மீனாட்சி அம்மா! ... Metformin 500 மில்லிகிராம். அதை மதியம் ஒரு மணிக்கு எடுத்துக்கொள்ள வேண்டும்.';
  const spoken = speechTextFor({ reply: text, speech });
  assert.ok(spoken.includes('மதியம் ஒரு மணிக்கு') && !/\d{1,2}:\d{2}/.test(spoken));
  assert.ok(spoken.includes('Metformin 500'));
});
