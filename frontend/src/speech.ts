// Speech-synthesis helpers kept free of React so they can be unit tested with `node --test`.

export type VoiceLike = { lang: string; name: string };

export type UtteranceLike = {
  text: string;
  lang: string;
  rate: number;
  voice: unknown;
  onend: (() => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
};

export type SynthLike = {
  speak: (u: UtteranceLike) => void;
  cancel: () => void;
  speaking?: boolean;
  pending?: boolean;
  getVoices: () => VoiceLike[];
  addEventListener?: (type: 'voiceschanged', cb: () => void) => void;
  removeEventListener?: (type: 'voiceschanged', cb: () => void) => void;
};

/** Text Aara should say aloud: the backend's spoken form when present, else the displayed reply. */
export function speechTextFor(answer: { reply: string; speech?: string | null }): string {
  return (answer.speech && answer.speech.trim()) || answer.reply;
}

/**
 * Split text into sentence-sized chunks so long responses are spoken in full.
 * Chrome silently stops a single utterance after roughly 15 seconds, which cut
 * off the end of longer answers (including the verified-source sentence).
 * Every character of the input is preserved across the returned chunks.
 */
export function splitForSpeech(text: string, maxLength = 160): string[] {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (!clean) return [];
  // Split only on sentence punctuation followed by a space, so "2.5 mg" or "08:00" stay intact.
  const sentences = clean.split(/(?<=[.!?।])\s+/);
  const chunks: string[] = [];
  for (const raw of sentences) {
    const sentence = raw.trim();
    if (!sentence) continue;
    if (sentence.length <= maxLength) { chunks.push(sentence); continue; }
    // Over-long sentence: break on commas/semicolons, then on spaces as a last resort.
    let current = '';
    for (const part of sentence.split(/(?<=[,;])\s+|\s+/)) {
      const next = current ? `${current} ${part}` : part;
      if (next.length > maxLength && current) { chunks.push(current); current = part; }
      else current = next;
    }
    if (current) chunks.push(current);
  }
  return chunks;
}

/** Exact language match first (ta-IN), then same base language (ta-*). */
export function pickVoice<V extends VoiceLike>(voices: V[], lang: string): V | undefined {
  const wanted = lang.toLowerCase().replace('_', '-');
  const base = wanted.split('-')[0];
  return voices.find(v => v.lang.toLowerCase().replace('_', '-') === wanted)
    ?? voices.find(v => v.lang.toLowerCase().replace('_', '-').split('-')[0] === base);
}

/** Voices load asynchronously in Chrome; wait briefly for them instead of assuming none exist. */
export function loadVoices(synth: SynthLike, timeoutMs = 1500): Promise<VoiceLike[]> {
  const existing = synth.getVoices();
  if (existing.length || !synth.addEventListener) return Promise.resolve(existing);
  return new Promise(resolve => {
    const done = () => {
      clearTimeout(timer);
      synth.removeEventListener?.('voiceschanged', done);
      resolve(synth.getVoices());
    };
    const timer = setTimeout(done, timeoutMs);
    synth.addEventListener!('voiceschanged', done);
  });
}

export const RATE_MIN = 0.7, RATE_MAX = 1.2, RATE_DEFAULT = 0.88;
/** Speech rate chosen by the patient, kept within a comfortable range (invalid values fall back to the default). */
export function clampRate(value: unknown): number {
  const n = typeof value === 'string' ? Number(value) : typeof value === 'number' ? value : NaN;
  return Number.isFinite(n) ? Math.min(RATE_MAX, Math.max(RATE_MIN, n)) : RATE_DEFAULT;
}

export type SpeakOptions = {
  synth: SynthLike;
  createUtterance: (text: string) => UtteranceLike;
  text: string;
  lang: string;
  rate?: number;
  onMissingVoice?: () => void;
  onError?: (error: string) => void;
  onDone?: () => void;
  /** Speech-end fallback timing (tests may shorten it). */
  watchdog?: { startMs: number; intervalMs: number; quietPolls: number };
};

// Only the most recent speakAll() may report completion: an older, cancelled answer must never mark a newer one finished.
let speechGeneration = 0;

/**
 * Speak the complete text as a queue of utterances. Returns the utterances; the caller
 * should keep a reference until speech ends so Chrome does not garbage-collect them
 * mid-sentence (another cause of truncated speech).
 */
export async function speakAll(opts: SpeakOptions): Promise<UtteranceLike[]> {
  const { synth, createUtterance, text, lang } = opts;
  const rate = clampRate(opts.rate ?? RATE_DEFAULT);
  synth.cancel();
  const voice = pickVoice(await loadVoices(synth), lang);
  if (!voice) {
    // Sprint 3: never read Tamil or Hindi with an unrelated default voice; the answer stays visible as text instead.
    opts.onMissingVoice?.();
    return [];
  }
  const gen = ++speechGeneration;
  let finished = false;
  let timer: ReturnType<typeof setInterval> | null = null;
  const finish = () => {
    if (finished) return;
    finished = true;
    if (timer !== null) clearInterval(timer);
    if (gen === speechGeneration) opts.onDone?.();
  };
  const chunks = splitForSpeech(text);
  const utterances = chunks.map((chunk, i) => {
    const u = createUtterance(chunk);
    u.lang = lang;
    u.rate = rate;
    if (voice) u.voice = voice;
    u.onerror = e => { if (e.error !== 'interrupted' && e.error !== 'canceled') opts.onError?.(e.error ?? 'unknown'); };
    if (i === chunks.length - 1) u.onend = finish;
    return u;
  });
  // A speak() issued in the same tick as cancel() is sometimes dropped by Chrome.
  await new Promise(r => setTimeout(r, 50));
  utterances.forEach(u => synth.speak(u));
  if (!utterances.length) { finish(); return utterances; }
  // AARA-UAT-002 fallback: some Chrome builds occasionally never fire the final utterance's "end" event, which would leave a
  // voice session stuck in "Speaking". When the engine itself reports that nothing is speaking or queued for a short,
  // sustained period, treat the answer as finished. Never fires while speech is still in progress.
  if (typeof synth.speaking === 'boolean') {
    const w = opts.watchdog ?? { startMs: 1200, intervalMs: 300, quietPolls: 3 };
    const started = Date.now();
    let quiet = 0;
    timer = setInterval(() => {
      if (finished || gen !== speechGeneration) { if (timer !== null) clearInterval(timer); return; }
      quiet = synth.speaking || synth.pending ? 0 : quiet + 1;
      if (quiet >= w.quietPolls && Date.now() - started >= w.startMs) finish();
    }, w.intervalMs);
  }
  return utterances;
}
