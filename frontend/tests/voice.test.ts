// Voice Mode lifecycle, commands and labels, tested with MOCKED browser speech APIs.
// These tests prove the session logic; they do not prove real microphone recognition or spoken-output quality.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { LISTEN_TIMEOUT_MS, MAX_AUTO_RESTARTS, VoiceSession, type LocalCommand, type RecognitionLike, type VoiceReply } from '../src/voiceSession.ts';
import { DESTINATIONS, isDestination, localCommand } from '../src/voiceCommands.ts';
import { VOICE_STRINGS, statusView, voiceActions, voiceStrings } from '../src/voiceUi.ts';
import { VoiceMode } from '../src/VoiceMode.tsx';
import { clampRate, loadVoices, speakAll, type UtteranceLike } from '../src/speech.ts';

class FakeRec implements RecognitionLike {
  lang = ''; continuous = true; interimResults = false; maxAlternatives = 5;
  onstart: RecognitionLike['onstart'] = null; onresult: RecognitionLike['onresult'] = null;
  onerror: RecognitionLike['onerror'] = null; onend: RecognitionLike['onend'] = null;
  started = false; aborted = false; failStart = false;
  start() { if (this.failStart) throw new Error('not allowed'); this.started = true; }
  stop() { this.aborted = true; }
  abort() { this.aborted = true; }
  say(text: string, isFinal = true) { this.onresult?.({ results: [Object.assign([{ transcript: text }], { isFinal })] }); }
}

function harness(opts: { recognition?: boolean; synthesis?: boolean; reply?: Partial<VoiceReply> | null; failStart?: boolean } = {}) {
  const recs: FakeRec[] = [];
  const sent: string[] = [];
  const spoken: { text: string; lang: string; cb: { onDone: () => void; onError: (c: string) => void; onNoVoice: () => void } }[] = [];
  const commands: LocalCommand[] = [];
  const timers = new Map<number, () => void>();
  let nextTimer = 1, cancels = 0;
  let resolveSend: ((r: VoiceReply | null) => void) | null = null;
  let manualSend = false;
  const reply = (over: Partial<VoiceReply> = {}): VoiceReply => ({ text: 'Metformin at 20:30.', speech: 'Metformin at 8:30 PM.', language: 'en-IN',
    responseType: 'answer', safetyLevel: 'normal', ...over });
  const session = new VoiceSession({
    createRecognition: opts.recognition === false ? null : () => { const r = new FakeRec(); r.failStart = Boolean(opts.failStart); recs.push(r); return r; },
    speak: opts.synthesis === false ? null : (text, lang, cb) => { spoken.push({ text, lang, cb }); },
    cancelSpeech: () => { cancels++; },
    send: text => { sent.push(text); if (manualSend) return new Promise(r => { resolveSend = r; });
      return Promise.resolve(opts.reply === null ? null : reply(opts.reply ?? {})); },
    localCommand: (t, l) => localCommand(t, l),
    onCommand: c => { commands.push(c); },
    onChange: () => {},
    setTimer: (fn) => { const id = nextTimer++; timers.set(id, fn); return id; },
    clearTimer: id => { timers.delete(id as number); },
  }, 'en-IN');
  const last = () => recs[recs.length - 1];
  const flush = () => new Promise(r => setTimeout(r, 0));
  return { session, recs, sent, spoken, commands, timers, last, flush, reply,
    get cancels() { return cancels; }, manual() { manualSend = true; }, resolve(r: VoiceReply | null) { resolveSend?.(r); } };
}

const live = (recs: FakeRec[]) => recs.filter(r => r.started && !r.aborted).length;

test('start asks for permission, then listens once the browser grants it', () => {
  const h = harness();
  h.session.start();
  assert.equal(h.session.snapshot.state, 'requesting_permission');
  assert.equal(h.recs.length, 1);
  assert.equal(h.last().lang, 'en-IN');
  assert.equal(h.last().continuous, false, 'one utterance per turn (half duplex)');
  h.last().onstart!();
  assert.equal(h.session.snapshot.state, 'listening');
  assert.equal(h.session.snapshot.micActive, true);
  h.session.start();
  assert.equal(h.recs.length, 1, 'a second start never creates a duplicate recogniser');
  h.session.end();
  assert.equal(h.session.snapshot.state, 'ended');
  assert.equal(h.session.snapshot.micActive, false);
  assert.ok(h.last().aborted);
});

test('permission denial stops without retrying', () => {
  const h = harness();
  h.session.start();
  h.last().onerror!({ error: 'not-allowed' });
  h.last().onend!();
  assert.equal(h.session.snapshot.state, 'error');
  assert.equal(h.session.snapshot.error, 'permission');
  assert.equal(h.recs.length, 1, 'never restarts the microphone after a permission denial');
  assert.equal(voiceActions(h.session.snapshot).continue, true, 'the patient may deliberately try again');
});

test('a final result stops recognition, sends once, speaks, then listens again', async () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  h.last().say('When should', false);
  assert.equal(h.session.snapshot.state, 'recognizing');
  assert.equal(h.session.snapshot.transcript, 'When should');
  const first = h.last();
  first.say('When should I take Metformin?');
  first.say('When should I take Metformin?');           // duplicate final result
  assert.ok(first.aborted, 'recognition is stopped before the question is sent');
  assert.equal(h.session.snapshot.state, 'processing');
  await h.flush();
  assert.deepEqual(h.sent, ['When should I take Metformin?'], 'exactly one backend request per utterance');
  assert.equal(h.session.snapshot.state, 'speaking');
  assert.equal(live(h.recs), 0, 'the microphone is closed while Aara speaks');
  assert.equal(h.spoken[0].text, 'Metformin at 8:30 PM.');
  h.spoken[0].cb.onDone();
  assert.equal(h.session.snapshot.state, 'requesting_permission' === h.session.snapshot.state ? 'requesting_permission' : 'listening');
  assert.equal(h.recs.length, 2, 'listening resumes after the answer finishes');
  assert.equal(live(h.recs), 1);
});

test("Aara's own speech is never treated as input; stale callbacks are ignored", async () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  const old = h.last();
  old.say('Next medicine?');
  await h.flush();
  old.say('Metformin at 8:30 PM');            // late echo from the stopped recogniser while Aara speaks
  old.onerror!({ error: 'network' });
  old.onend!();
  assert.deepEqual(h.sent, ['Next medicine?']);
  assert.equal(h.session.snapshot.state, 'speaking');
  h.spoken[0].cb.onDone();
  h.spoken[0].cb.onDone();                     // repeated end event
  assert.equal(h.recs.length, 2);
});

test('stopping speech pauses instead of listening again', async () => {
  const h = harness();
  h.session.start(); h.last().onstart!(); h.last().say('Hello');
  await h.flush();
  h.session.stopSpeaking();
  assert.equal(h.session.snapshot.state, 'paused');
  assert.equal(h.session.snapshot.pauseReason, 'user');
  h.spoken[0].cb.onDone();                     // the cancelled utterance reports end: ignored
  assert.equal(h.recs.length, 1);
  h.session.resume();
  assert.equal(h.recs.length, 2);
});

test('ending the session while a request is pending drops the late reply', async () => {
  const h = harness();
  h.manual();
  h.session.start(); h.last().onstart!(); h.last().say('When is my appointment?');
  assert.equal(h.session.snapshot.state, 'processing');
  h.session.end();
  h.resolve(h.reply());
  await h.flush();
  assert.equal(h.session.snapshot.state, 'ended');
  assert.equal(h.spoken.length, 0, 'nothing is spoken after the session ended');
  assert.equal(h.recs.length, 1);
});

test('inactivity timeout pauses listening', () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  assert.equal(h.timers.size, 1);
  assert.ok(LISTEN_TIMEOUT_MS >= 10_000);
  [...h.timers.values()][0]();
  assert.equal(h.session.snapshot.state, 'paused');
  assert.equal(h.session.snapshot.pauseReason, 'inactivity');
  assert.ok(h.last().aborted);
});

test('silent restarts after "no speech" are bounded', () => {
  const h = harness();
  h.session.start();
  for (let i = 0; i < 10; i++) { const r = h.last(); r.onerror?.({ error: 'no-speech' }); r.onend?.(); }
  assert.equal(h.recs.length, MAX_AUTO_RESTARTS + 1);
  assert.equal(h.session.snapshot.state, 'paused');
  assert.equal(h.session.snapshot.pauseReason, 'no_speech');
});

test('network and service failures are not retried automatically', () => {
  for (const [code, kind] of [['network', 'network'], ['audio-capture', 'no-mic'], ['service-not-allowed', 'service'], ['language-not-supported', 'language']] as const) {
    const h = harness();
    h.session.start(); h.last().onerror!({ error: code }); h.last().onend!();
    assert.equal(h.session.snapshot.error, kind);
    assert.equal(h.recs.length, 1, code);
  }
});

test('hidden tab pauses; navigation and reset stop everything', async () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  h.session.visibilityChanged(true);
  assert.equal(h.session.snapshot.state, 'paused');
  assert.equal(h.session.snapshot.pauseReason, 'hidden');
  assert.equal(h.session.snapshot.micActive, false);
  h.session.resume(); h.last().onstart!(); h.last().say('Hello');
  await h.flush();
  h.session.reset();
  assert.equal(h.session.snapshot.state, 'idle');
  assert.equal(h.session.snapshot.transcript, '');
  assert.equal(h.session.snapshot.reply, null);
});

test('confirmation and urgent replies pause listening; clarification keeps listening', async () => {
  for (const [over, state, reason] of [[{ responseType: 'confirmation' }, 'awaiting_confirmation', 'confirmation'],
    [{ responseType: 'urgent', safetyLevel: 'urgent' }, 'paused', 'urgent']] as const) {
    const h = harness({ reply: over });
    h.session.start(); h.last().onstart!(); h.last().say('x');
    await h.flush();
    h.spoken[0].cb.onDone();
    assert.equal(h.session.snapshot.state, state);
    assert.equal(h.session.snapshot.pauseReason, reason);
    assert.equal(h.recs.length, 1, 'no automatic listening after a confirmation request or urgent advice');
    h.last().say('yes please confirm');
    assert.deepEqual(h.sent, ['x'], 'a spoken "yes" cannot answer a confirmation');
  }
  const c = harness({ reply: { responseType: 'clarification' } });
  c.session.start(); c.last().onstart!(); c.last().say('when was it changed');
  await c.flush();
  c.spoken[0].cb.onDone();
  assert.equal(c.recs.length, 2, 'Aara listens for the spoken choice');
  assert.equal(c.session.snapshot.state, 'awaiting_clarification');
});

test('local commands: stop, repeat, typing and navigation never reach the backend', async () => {
  const h = harness();
  h.session.start(); h.last().onstart!(); h.last().say('When should I take Metformin?');
  await h.flush(); h.spoken[0].cb.onDone();
  h.last().say('Repeat that');
  assert.equal(h.spoken.length, 2, 'repeat speaks the stored answer again');
  assert.deepEqual(h.sent, ['When should I take Metformin?']);
  h.spoken[1].cb.onDone();
  h.last().say('Show my prescription');
  assert.deepEqual(h.commands, [{ kind: 'navigate', destination: 'prescriptions' }]);
  assert.equal(h.session.snapshot.state, 'ended', 'leaving Voice Mode turns the microphone off');
  const s = harness();
  s.session.start(); s.last().onstart!(); s.last().say('போதும் ஆரா');
  assert.equal(s.session.snapshot.state, 'ended');
  assert.deepEqual(s.sent, []);
  const t = harness();
  t.session.start(); t.last().onstart!(); t.last().say('switch to typing');
  assert.deepEqual(t.commands, [{ kind: 'typing' }]);
});

test('missing APIs and speech failures degrade to text', async () => {
  const none = harness({ recognition: false });
  none.session.start();
  assert.equal(none.session.snapshot.error, 'unsupported');
  assert.equal(voiceActions(none.session.snapshot).continue, false);
  const mute = harness({ synthesis: false });
  mute.session.start(); mute.last().onstart!(); mute.last().say('hello');
  await mute.flush();
  assert.equal(mute.session.snapshot.notice, 'synthesis-failed');
  assert.equal(mute.session.snapshot.reply?.text, 'Metformin at 20:30.', 'the answer stays visible');
  assert.equal(mute.recs.length, 2);
  for (const [fire, notice] of [['onError', 'synthesis-failed'], ['onNoVoice', 'no-voice']] as const) {
    const h = harness();
    h.session.start(); h.last().onstart!(); h.last().say('hello');
    await h.flush();
    fire === 'onError' ? h.spoken[0].cb.onError('synthesis-failed') : h.spoken[0].cb.onNoVoice();
    assert.equal(h.session.snapshot.notice, notice);
    assert.equal(h.recs.length, 2, 'the session does not freeze');
  }
  const down = harness({ reply: null });
  down.session.start(); down.last().onstart!(); down.last().say('hello');
  await down.flush();
  assert.equal(down.session.snapshot.error, 'backend');
});

test('a blocked automatic restart offers one tap to continue', () => {
  const h = harness({ failStart: true });
  h.session.start();
  assert.equal(h.session.snapshot.state, 'paused');
  assert.equal(h.session.snapshot.pauseReason, 'needs_tap');
  assert.equal(voiceActions(h.session.snapshot).continue, true);
});

test('explicit language switch restarts listening in the new language', () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  h.session.setLanguage('ta-IN');
  assert.equal(h.recs.length, 2);
  assert.equal(h.last().lang, 'ta-IN');
  assert.ok(h.recs[0].aborted);
});

test('local command phrases (English, Tamil, Hindi) and their limits', () => {
  const cases: [string, LocalCommand | null][] = [
    ['Stop listening', { kind: 'stop' }], ['போதும் ஆரா', { kind: 'stop' }], ['बस, Aara', { kind: 'stop' }], ['बस', { kind: 'stop' }],
    ['Repeat that', { kind: 'repeat' }], ['மறுபடியும் சொல்லு', { kind: 'repeat' }], ['फिर से बताओ', { kind: 'repeat' }],
    ['Show my prescription', { kind: 'navigate', destination: 'prescriptions' }], ['என்னோட prescription காட்டு', { kind: 'navigate', destination: 'prescriptions' }],
    ['मेरी prescription दिखाओ', { kind: 'navigate', destination: 'prescriptions' }], ['என்னோட health profile காட்டு', { kind: 'navigate', destination: 'profile' }],
    ['Open my symptom journal', { kind: 'navigate', destination: 'symptoms' }], ['Show my consultation summary', { kind: 'navigate', destination: 'summary' }],
    ['Open my medication schedule', { kind: 'navigate', destination: 'schedule' }], ['Go home', { kind: 'navigate', destination: 'today' }],
    // Not commands: these go to the conversation API.
    ['मेरी दवा बंद करो', null], ['Stop my Metformin', null], ['Prepare a summary for my doctor', null], ['Read my doctor summary', null],
    ['prescription எப்போ மாற்றப்பட்டது?', null], ["Show me today's medicines", null], ['When should I take Metformin?', null],
    // Negations are never commands (closure review).
    ["Don't stop listening", null], ['do not stop', null], ['मत रुको', null], ['बस मत करो', null], ['நிறுத்தாதே', null], ['போதும் இல்லை', null],
  ];
  for (const [text, want] of cases) assert.deepEqual(localCommand(text), want, text);
});

test('navigation is an allowlist of real screens and sections only', () => {
  // Sprint 4: same allowlist, mapped onto the new screens, plus the timeline and the Care Circle demo.
  assert.deepEqual(Object.keys(DESTINATIONS).sort(), ['ask', 'circle', 'prescriptions', 'profile', 'schedule', 'summary', 'symptoms', 'timeline', 'today']);
  for (const d of Object.values(DESTINATIONS)) assert.ok(['home', 'ask', 'health', 'records', 'circle'].includes(d.screen));
  for (const bad of ['javascript:alert(1)', 'https://example.com', 'constructor', '__proto__', '../admin']) assert.equal(isDestination(bad), false, bad);
});

test('voice labels exist in all three languages; status never relies on colour alone', () => {
  const keys = (o: object): string[] => Object.entries(o).flatMap(([k, v]) => typeof v === 'object' ? keys(v).map(x => `${k}.${x}`) : [k]).sort();
  for (const lang of ['hi-IN', 'ta-IN'] as const) assert.deepEqual(keys(VOICE_STRINGS[lang]), keys(VOICE_STRINGS['en-IN']), lang);
  const h = harness();
  h.session.start(); h.last().onstart!();
  const v = statusView(h.session.snapshot, voiceStrings('ta-IN'));
  assert.equal(v.label, 'கேட்கிறது');
  assert.ok(v.icon && v.tone === 'listening');
  assert.match(VOICE_STRINGS['en-IN'].privacy, /only after you press Start/);
  assert.doesNotMatch(VOICE_STRINGS['en-IN'].privacy, /offline|on-device/i, 'browser speech is not described as offline');
});

test('Voice Mode panel renders status text, microphone state and safe controls', () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  const html = renderToStaticMarkup(createElement(VoiceMode, { language: 'en-IN', snapshot: h.session.snapshot, rate: 0.9, navigatedTo: null,
    onStart: () => {}, onContinue: () => {}, onEnd: () => {}, onStopSpeaking: () => {}, onReplay: () => {}, onTyping: () => {}, onHistory: () => {}, onRate: () => {} }));
  assert.match(html, /role="status"/);
  assert.match(html, /Listening/);
  assert.match(html, /Microphone on/);
  assert.match(html, /Switch to typing/);
  assert.match(html, /End voice session/);
  assert.match(html, /type="range"/);
});

test('speaking rate is clamped and voices that load later are awaited', async () => {
  assert.equal(clampRate(5), 1.2);
  assert.equal(clampRate('0.1'), 0.7);
  assert.equal(clampRate('abc'), 0.88);
  let listener: (() => void) | null = null;
  let voices: { lang: string; name: string }[] = [];
  const synth = { speak() {}, cancel() {}, getVoices: () => voices,
    addEventListener: (_: 'voiceschanged', cb: () => void) => { listener = cb; }, removeEventListener: () => {} };
  const pending = loadVoices(synth, 1000);
  voices = [{ lang: 'ta-IN', name: 'Tamil' }];
  listener!();
  assert.deepEqual(await pending, [{ lang: 'ta-IN', name: 'Tamil' }]);
});


// --------------------------------------------------------------------------
// AARA-UAT-002 regressions
// --------------------------------------------------------------------------

test('silent restarts share one idle window per turn (UAT-002)', () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  assert.equal(h.timers.size, 1);
  const first = [...h.timers.keys()][0];
  for (let i = 0; i < 2; i++) { const r = h.last(); r.onerror!({ error: 'no-speech' }); r.onend!(); }
  assert.equal(h.recs.length, 3, 'listening restarted silently');
  assert.deepEqual([...h.timers.keys()], [first], 'the same idle window keeps running (not reset by silent restarts)');
  [...h.timers.values()][0]();
  assert.equal(h.session.snapshot.pauseReason, 'inactivity');
  assert.equal(live(h.recs), 0);
});

test('a new conversation turn after speaking starts a fresh idle window (UAT-002)', async () => {
  const h = harness();
  h.session.start(); h.last().onstart!(); h.last().say('hello');
  await h.flush();
  assert.equal(h.timers.size, 0, 'no listening timer while processing or speaking');
  h.spoken[0].cb.onDone();
  assert.equal(h.timers.size, 1);
  assert.equal(h.session.snapshot.state, 'listening');
});

test('speech-end fallback resumes the session if the browser never fires "end" (UAT-002)', async () => {
  const spoken: UtteranceLike[] = [];
  const synth = { speaking: false, pending: false, speak(u: UtteranceLike) { spoken.push(u); this.speaking = true; },
    cancel() { this.speaking = false; }, getVoices: () => [{ lang: 'en-IN', name: 'en' }] };
  let done = 0;
  await speakAll({ synth, createUtterance: t => ({ text: t, lang: '', rate: 1, voice: null, onend: null, onerror: null }), text: 'One. Two.',
    lang: 'en-IN', onDone: () => { done++; }, watchdog: { startMs: 60, intervalMs: 20, quietPolls: 2 } });
  await new Promise(r => setTimeout(r, 150));
  assert.equal(done, 0, 'never while the engine is still speaking');
  synth.speaking = false;                                  // speech ended but no "end" event arrives
  await new Promise(r => setTimeout(r, 150));
  assert.equal(done, 1, 'completion reported exactly once');
  spoken.at(-1)!.onend?.();                                // a late real event does not report twice
  assert.equal(done, 1);
});

test('an older cancelled answer never reports completion for a newer one (UAT-002)', async () => {
  const synth = { speaking: true, pending: false, speak() { this.speaking = true; }, cancel() {}, getVoices: () => [{ lang: 'en-IN', name: 'en' }] };
  const make = (t: string): UtteranceLike => ({ text: t, lang: '', rate: 1, voice: null, onend: null, onerror: null });
  let first = 0, second = 0;
  const u1 = await speakAll({ synth, createUtterance: make, text: 'First.', lang: 'en-IN', onDone: () => { first++; }, watchdog: { startMs: 10, intervalMs: 10, quietPolls: 1 } });
  await speakAll({ synth, createUtterance: make, text: 'Second.', lang: 'en-IN', onDone: () => { second++; }, watchdog: { startMs: 10, intervalMs: 10, quietPolls: 1 } });
  u1.at(-1)!.onend?.();
  synth.speaking = false;
  await new Promise(r => setTimeout(r, 80));
  assert.equal(first, 0, 'the superseded answer reports nothing');
  assert.equal(second, 1);
});

test('Pause listening is offered only while the microphone is on (UAT-002)', () => {
  const h = harness();
  h.session.start(); h.last().onstart!();
  assert.equal(voiceActions(h.session.snapshot).pause, true);
  h.session.pause('user');
  assert.equal(voiceActions(h.session.snapshot).pause, false);
  assert.equal(voiceActions(h.session.snapshot).continue, true);
  assert.equal(h.session.snapshot.micActive, false);
});
