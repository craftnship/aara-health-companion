// Voice Mode session controller (Sprint 3). Pure TypeScript with injected browser APIs, unit tested with `node --test`.
//
// Half-duplex by design: the microphone is never open while Aara speaks, so Aara's own voice cannot become patient
// input. One recognition instance at a time; one backend request per recognised utterance. Every callback carries a
// generation token, so late events from a stopped recogniser, an abandoned request or a cancelled utterance are ignored.
// Browser speech recognition may send audio to the browser vendor's speech service; it is not described as offline.

export type VoiceState = 'idle' | 'requesting_permission' | 'listening' | 'recognizing' | 'processing' | 'speaking'
  | 'awaiting_clarification' | 'awaiting_confirmation' | 'paused' | 'error' | 'ended';
export type PauseReason = 'confirmation' | 'urgent' | 'hidden' | 'inactivity' | 'user' | 'needs_tap' | 'no_speech' | null;
export type VoiceError = 'unsupported' | 'permission' | 'no-mic' | 'network' | 'service' | 'language' | 'backend' | 'other' | null;
export type VoiceNotice = 'no-voice' | 'synthesis-failed' | null;

export type RecognitionLike = {
  lang: string; continuous: boolean; interimResults: boolean; maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((e: { resultIndex?: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort?: () => void;
};
export type VoiceReply = { text: string; speech: string; language: string; responseType: string; safetyLevel: string };
export type LocalCommand = { kind: 'stop' } | { kind: 'repeat' } | { kind: 'typing' } | { kind: 'navigate'; destination: string };

export type VoiceDeps = {
  createRecognition: (() => RecognitionLike) | null;
  /** Speak text; must call exactly one of onDone / onError. `onNoVoice` means nothing will be spoken in that language. */
  speak: ((text: string, lang: string, cb: { onDone: () => void; onError: (code: string) => void; onNoVoice: () => void }) => void) | null;
  cancelSpeech: () => void;
  send: (text: string) => Promise<VoiceReply | null>;
  localCommand: (text: string, lang: string) => LocalCommand | null;
  onCommand: (cmd: LocalCommand) => void;
  onChange: (s: VoiceSnapshot) => void;
  setTimer: (fn: () => void, ms: number) => unknown;
  clearTimer: (id: unknown) => void;
};
export type VoiceSnapshot = {
  state: VoiceState; pauseReason: PauseReason; error: VoiceError; notice: VoiceNotice; language: string;
  transcript: string; reply: VoiceReply | null; micActive: boolean; pendingText: string | null;
};

// AARA-UAT-002: a patient often listens to the answer and thinks before speaking. Chrome ends a silent listening turn after
// roughly 5–8 s, so the session restarts silently a bounded number of times within one idle window per turn.
export const LISTEN_TIMEOUT_MS = 45_000;   // inactivity per conversation turn (not reset by silent restarts)
export const MAX_AUTO_RESTARTS = 4;        // bounded silent restarts after "no speech"
const ACTIVE: VoiceState[] = ['requesting_permission', 'listening', 'recognizing', 'processing', 'speaking', 'awaiting_clarification'];

export function errorKind(code: string): VoiceError | 'no-speech' | 'aborted' {
  switch (code) {
    case 'not-allowed': return 'permission';
    case 'service-not-allowed': return 'service';
    case 'audio-capture': return 'no-mic';
    case 'network': return 'network';
    case 'language-not-supported': return 'language';
    case 'no-speech': return 'no-speech';
    case 'aborted': return 'aborted';
    default: return 'other';
  }
}

export class VoiceSession {
  private s: VoiceSnapshot;
  private rec: RecognitionLike | null = null;
  private gen = 0;            // recognition generation
  private req = 0;            // backend request generation
  private say = 0;            // speech generation
  private timer: unknown = null;
  private restarts = 0;
  private turnState: VoiceState = 'listening';
  private permissionGranted = false;

  private d: VoiceDeps;

  constructor(deps: VoiceDeps, language: string) {
    this.d = deps;
    this.s = { state: 'idle', pauseReason: null, error: null, notice: null, language, transcript: '', reply: null, micActive: false, pendingText: null };
  }

  get snapshot(): VoiceSnapshot { return this.s; }
  get active(): boolean { return ACTIVE.includes(this.s.state); }

  private set(p: Partial<VoiceSnapshot>) { this.s = { ...this.s, ...p }; this.d.onChange(this.s); }

  setLanguage(lang: string) {
    // Recognition language is fixed per listening turn: an explicit switch restarts listening in the new language.
    const wasListening = this.s.state === 'listening' || this.s.state === 'recognizing' || this.s.state === 'awaiting_clarification';
    this.set({ language: lang });
    if (wasListening) { this.stopRecognition(); this.listen(); }
  }

  /** Explicit user action only (a button press). */
  start() {
    if (!this.d.createRecognition) { this.set({ state: 'error', error: 'unsupported', micActive: false }); return; }
    if (this.active) return;
    this.restarts = 0;
    this.set({ error: null, notice: null, pauseReason: null });
    this.listen();
  }

  /** One-tap "Continue speaking" after a pause (confirmation, urgent advice, inactivity, blocked restart, tab hidden). */
  resume() {
    if (this.s.state === 'ended') return;
    this.restarts = 0;
    this.set({ error: null, pauseReason: null });
    this.listen();
  }

  private listen(next: VoiceState = 'listening', freshTurn = true) {
    this.stopRecognition(freshTurn);                        // a silent restart keeps the current turn's idle window
    this.d.cancelSpeech();
    const token = ++this.gen;
    let rec: RecognitionLike;
    try { rec = this.d.createRecognition!(); } catch { this.set({ state: 'error', error: 'unsupported', micActive: false }); return; }
    rec.lang = this.s.language; rec.continuous = false; rec.interimResults = true; rec.maxAlternatives = 1;
    let finalHandled = false;
    let errored = false;
    rec.onstart = () => {
      if (token !== this.gen) return;
      this.permissionGranted = true;
      if (this.s.state === 'requesting_permission') this.set({ state: next });
    };
    rec.onresult = e => {
      if (token !== this.gen || finalHandled) return;
      const parts = Array.from(e.results);
      const text = parts.map(r => r[0]?.transcript ?? '').join(' ').replace(/\s+/g, ' ').trim();
      const isFinal = parts.length > 0 && parts.every(r => r.isFinal !== false);
      if (!text) return;
      if (!isFinal) { this.set({ state: 'recognizing', transcript: text }); this.armTimer(); return; }
      finalHandled = true;
      void this.handleFinal(text, token);
    };
    rec.onerror = e => {
      if (token !== this.gen) return;
      errored = true;
      this.onRecognitionError(e.error, token);
    };
    rec.onend = () => {
      if (token !== this.gen) return;
      this.rec = null;
      this.set({ micActive: false });
      // Ended without a result or an error (Chrome does this after silence): treat as no speech, bounded.
      if (!finalHandled && !errored && (this.s.state === 'listening' || this.s.state === 'recognizing' || this.s.state === 'requesting_permission' || this.s.state === 'awaiting_clarification')) {
        this.onRecognitionError('no-speech', token);
      }
    };
    this.rec = rec;
    this.turnState = next;
    this.set({ state: this.permissionGranted ? next : 'requesting_permission', micActive: true, transcript: '', pendingText: null });
    try { rec.start(); } catch {
      // Browsers may refuse a start() that is not directly triggered by a user gesture: offer one tap to continue.
      this.rec = null;
      this.set({ state: 'paused', pauseReason: 'needs_tap', micActive: false });
      return;
    }
    if (freshTurn || this.timer === null) this.armTimer();
  }

  /** One idle window per conversation turn. Silent restarts keep the same window, so listening can never run on unbounded. */
  private armTimer() {
    if (this.timer !== null) this.d.clearTimer(this.timer);
    this.timer = this.d.setTimer(() => {
      this.timer = null;
      if (!this.rec && this.s.state !== 'listening' && this.s.state !== 'recognizing' && this.s.state !== 'awaiting_clarification'
          && this.s.state !== 'requesting_permission') return;
      this.stopRecognition();
      this.set({ state: 'paused', pauseReason: 'inactivity', micActive: false });
    }, LISTEN_TIMEOUT_MS);
  }

  private onRecognitionError(code: string, token: number) {
    if (token !== this.gen) return;
    const kind = errorKind(code);
    this.stopRecognition(kind !== 'no-speech');
    if (kind === 'aborted') return;                         // we stopped it ourselves
    if (kind === 'no-speech') {
      if (this.restarts < MAX_AUTO_RESTARTS) { this.restarts++; this.listen(this.turnState, false); return; }
      this.clearIdle();
      this.set({ state: 'paused', pauseReason: 'no_speech', micActive: false });
      return;
    }
    // Permission, missing microphone, network/service and language problems are never retried automatically.
    this.set({ state: 'error', error: kind as VoiceError, micActive: false });
  }

  private async handleFinal(text: string, token: number) {
    if (token !== this.gen) return;
    this.stopRecognition();                                // recognition stops before anything is sent or spoken
    this.restarts = 0;
    this.set({ transcript: text });
    const cmd = this.d.localCommand(text, this.s.language);
    if (cmd) {
      if (cmd.kind === 'repeat' && this.s.reply) { this.speakReply(this.s.reply); return; }
      if (cmd.kind === 'repeat') { this.listen(); return; }
      if (cmd.kind === 'stop') { this.end(); return; }
      this.end();                                          // typing or navigation leaves Voice Mode: microphone off
      this.d.onCommand(cmd);
      return;
    }
    const reqId = ++this.req;
    this.set({ state: 'processing', pendingText: text });
    let reply: VoiceReply | null = null;
    try { reply = await this.d.send(text); } catch { reply = null; }
    if (reqId !== this.req || this.s.state === 'ended') return;   // ended or superseded while waiting: drop it
    if (!reply) { this.set({ state: 'error', error: 'backend', pendingText: null }); return; }
    this.set({ reply, pendingText: null });
    this.speakReply(reply);
  }

  private speakReply(reply: VoiceReply) {
    const token = ++this.say;
    if (!this.d.speak) { this.set({ notice: 'synthesis-failed' }); this.afterSpeech(reply); return; }
    this.set({ state: 'speaking', micActive: false });
    this.d.speak(reply.speech || reply.text, reply.language || this.s.language, {
      onDone: () => { if (token === this.say && this.s.state === 'speaking') this.afterSpeech(reply); },
      onError: () => { if (token === this.say && this.s.state === 'speaking') { this.set({ notice: 'synthesis-failed' }); this.afterSpeech(reply); } },
      onNoVoice: () => { if (token === this.say && this.s.state === 'speaking') { this.set({ notice: 'no-voice' }); this.afterSpeech(reply); } },
    });
  }

  private afterSpeech(reply: VoiceReply) {
    if (reply.responseType === 'confirmation') { this.set({ state: 'awaiting_confirmation', pauseReason: 'confirmation' }); return; }
    if (reply.responseType === 'urgent' || reply.safetyLevel === 'urgent') { this.set({ state: 'paused', pauseReason: 'urgent' }); return; }
    this.listen(reply.responseType === 'clarification' ? 'awaiting_clarification' : 'listening');
  }

  /** Replay the current answer (button). Listening resumes afterwards only under the same rules. */
  replay() {
    if (!this.s.reply || this.s.state === 'ended') return;
    this.stopRecognition();
    this.speakReply(this.s.reply);
  }

  /** Stop the spoken response now; the session waits for the patient instead of listening again. */
  stopSpeaking() {
    this.say++;
    this.d.cancelSpeech();
    if (this.s.state === 'speaking') this.set({ state: 'paused', pauseReason: 'user' });
  }

  pause(reason: PauseReason) {
    if (!this.active && this.s.state !== 'awaiting_confirmation') return;
    this.gen++; this.say++; this.req++;
    this.stopRecognition();
    this.d.cancelSpeech();
    this.set({ state: 'paused', pauseReason: reason, micActive: false, pendingText: null });
  }

  /** Tab hidden or the page is being left: never keep listening in the background. */
  visibilityChanged(hidden: boolean) { if (hidden) this.pause('hidden'); }

  /** End the session at any time, including while a request is pending (its reply is then ignored). */
  end() {
    this.gen++; this.say++; this.req++;
    this.stopRecognition();
    this.d.cancelSpeech();
    if (this.timer !== null) { this.d.clearTimer(this.timer); this.timer = null; }
    this.set({ state: 'ended', micActive: false, pauseReason: null, pendingText: null });
  }

  /** Conversation reset: end the session and forget what was heard and said. */
  reset() {
    this.end();
    this.set({ state: 'idle', transcript: '', reply: null, error: null, notice: null });
  }

  private clearIdle() {
    if (this.timer !== null) { this.d.clearTimer(this.timer); this.timer = null; }
  }

  private stopRecognition(clearIdle = true) {
    const rec = this.rec;
    this.rec = null;
    this.gen++;                                             // any late event from the old recogniser is now stale
    if (clearIdle) this.clearIdle();
    if (rec) { try { (rec.abort ?? rec.stop).call(rec); } catch { /* already stopped */ } }
    if (this.s.micActive) this.set({ micActive: false });
  }
}
