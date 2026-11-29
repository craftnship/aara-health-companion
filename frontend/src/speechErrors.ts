// Browser speech-recognition error handling (unit tested with `node --test`).
//
// Web Speech recognition is provided by the BROWSER, not by Aara's backend: Chrome streams audio to
// Google's speech service. Error codes therefore describe the browser/service, and are mapped here to
// accurate, patient-friendly explanations. Diagnostics never include transcripts or patient data.

export type SpeechErrorKind = 'service-unavailable' | 'permission' | 'no-mic' | 'no-speech' | 'language' | 'cancelled' | 'other';

/** Standard SpeechRecognitionErrorEvent.error codes -> what actually happened. */
export function classifySpeechError(code: string): SpeechErrorKind {
  switch (code) {
    case 'network':               // the browser could not use its speech service (often unsupported in this browser)
    case 'service-not-allowed':   // the browser/OS does not allow its speech service here
      return 'service-unavailable';
    case 'not-allowed': return 'permission';
    case 'audio-capture': return 'no-mic';
    case 'no-speech': return 'no-speech';
    case 'language-not-supported': return 'language';
    case 'aborted': return 'cancelled';
    default: return 'other';
  }
}

export type SpeechEnvironment = {
  api: 'SpeechRecognition' | 'webkitSpeechRecognition' | null;
  secureContext: boolean;
  /** Best-effort hint: browsers that commonly expose the API without a working speech service. */
  likelyUnsupportedService: boolean;
};

type WindowLike = { SpeechRecognition?: unknown; webkitSpeechRecognition?: unknown; isSecureContext?: boolean;
  navigator?: { userAgent?: string; brave?: unknown } };

/** Brave, Electron apps (e.g. editor "simple browsers") and Android/in-app web views usually return "network". */
export function speechEnvironment(win: WindowLike): SpeechEnvironment {
  const ua = win.navigator?.userAgent ?? '';
  const embedded = /Electron\/|; wv\)|FBAN|FBAV|Instagram|Line\/|GSA\//.test(ua);
  return {
    api: win.SpeechRecognition ? 'SpeechRecognition' : win.webkitSpeechRecognition ? 'webkitSpeechRecognition' : null,
    secureContext: Boolean(win.isSecureContext),
    likelyUnsupportedService: embedded || Boolean(win.navigator?.brave),
  };
}

/** Development-only diagnostic record: error code and environment facts, never transcripts or health data. */
export function speechDiagnostic(code: string, lang: string, env: SpeechEnvironment) {
  return { event: 'speech-recognition-error', code, kind: classifySpeechError(code), lang, api: env.api,
    secureContext: env.secureContext, likelyUnsupportedService: env.likelyUnsupportedService };
}

/** Errors that should not be shown: the patient stopped listening themselves. */
export function isSilentSpeechError(code: string, stoppedByUser: boolean): boolean {
  return classifySpeechError(code) === 'cancelled' && stoppedByUser;
}
