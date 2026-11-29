import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { classifySpeechError, isSilentSpeechError, speechDiagnostic, speechEnvironment } from '../src/speechErrors.ts';
import { strings } from '../src/i18n.ts';

const LANGS = ['ta-IN', 'hi-IN', 'en-IN'] as const;
const CHROME = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36';
const EDGE = CHROME + ' Edg/142.0.0.0';
const ELECTRON = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Code/1.106.0 Chrome/138.0.0.0 Electron/37.0.0 Safari/537.36';
const ANDROID_WEBVIEW = 'Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/142.0.0.0 Mobile Safari/537.36';
const INSTAGRAM = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Instagram 350.0';

test('browser speech error codes are classified by what actually happened', () => {
  assert.equal(classifySpeechError('network'), 'service-unavailable');
  assert.equal(classifySpeechError('service-not-allowed'), 'service-unavailable');
  assert.equal(classifySpeechError('not-allowed'), 'permission');
  assert.equal(classifySpeechError('audio-capture'), 'no-mic');
  assert.equal(classifySpeechError('no-speech'), 'no-speech');
  assert.equal(classifySpeechError('language-not-supported'), 'language');
  assert.equal(classifySpeechError('aborted'), 'cancelled');
  assert.equal(classifySpeechError('bad-grammar'), 'other');
});

test('"network" is explained as a browser speech-service limitation, not a missing internet connection', () => {
  const en = strings('en-IN').micError('network');
  assert.doesNotMatch(en, /needs an internet connection/i, 'the page itself loaded, so this was misleading');
  assert.match(en, /speech recognition service/);
  assert.match(en, /not a problem with Aara/);
  assert.match(en, /Brave, in-app or embedded browsers/);
  assert.match(en, /desktop Chrome or Edge/);
  assert.match(en, /type your question/);
  assert.doesNotMatch(strings('hi-IN').micError('network'), /इंटरनेट कनेक्शन चाहिए/);
  assert.match(strings('hi-IN').micError('network'), /आरा की गड़बड़ी नहीं.*Chrome या Edge/);
  assert.doesNotMatch(strings('ta-IN').micError('network'), /இணைய இணைப்பு தேவை/);
  assert.match(strings('ta-IN').micError('network'), /ஆராவின் பிழை அல்ல.*Chrome அல்லது Edge/);
});

test('every standard error code has its own message in Tamil, Hindi and English, and typing is always offered', () => {
  const codes = ['network', 'service-not-allowed', 'not-allowed', 'audio-capture', 'no-speech', 'language-not-supported'];
  const typing = { 'en-IN': /type/i, 'hi-IN': /लिख/, 'ta-IN': /தட்டச்சு/ };
  for (const lang of LANGS) {
    const fallback = strings(lang).micError('zz-unknown');
    assert.match(fallback, /zz-unknown/, `${lang}: unknown codes are shown, not hidden`);
    for (const code of codes) {
      const msg = strings(lang).micError(code);
      assert.notEqual(msg, fallback.replace('zz-unknown', code), `${lang}/${code} has a specific message`);
      assert.match(msg, typing[lang], `${lang}/${code} offers typing`);
    }
    assert.ok(strings(lang).speechServiceHint.length > 20);
  }
});

test('embedded or privacy browsers are flagged; desktop Chrome and Edge are not', () => {
  const env = (ua: string, extra: Record<string, unknown> = {}) =>
    speechEnvironment({ webkitSpeechRecognition: class {}, isSecureContext: true, navigator: { userAgent: ua, ...extra } });
  assert.equal(env(CHROME).likelyUnsupportedService, false);
  assert.equal(env(EDGE).likelyUnsupportedService, false);
  assert.equal(env(ELECTRON).likelyUnsupportedService, true, 'Electron apps, e.g. an editor\'s simple browser');
  assert.equal(env(ANDROID_WEBVIEW).likelyUnsupportedService, true);
  assert.equal(env(INSTAGRAM).likelyUnsupportedService, true);
  assert.equal(env(CHROME, { brave: {} }).likelyUnsupportedService, true, 'Brave identifies itself via navigator.brave');
  assert.equal(env(CHROME).api, 'webkitSpeechRecognition');
  assert.equal(speechEnvironment({ SpeechRecognition: class {}, navigator: {} }).api, 'SpeechRecognition');
  assert.equal(speechEnvironment({ navigator: {} }).api, null);
  assert.equal(speechEnvironment({ navigator: {} }).secureContext, false);
});

test('diagnostics carry only the error code and environment, never transcripts or patient data', () => {
  const d = speechDiagnostic('network', 'hi-IN', { api: 'webkitSpeechRecognition', secureContext: true, likelyUnsupportedService: false });
  assert.deepEqual(Object.keys(d).sort(), ['api', 'code', 'event', 'kind', 'lang', 'likelyUnsupportedService', 'secureContext']);
  assert.equal(d.code, 'network');
  assert.equal(d.kind, 'service-unavailable');
});

test('stopping the microphone yourself is not reported as an error', () => {
  assert.equal(isSilentSpeechError('aborted', true), true);
  assert.equal(isSilentSpeechError('aborted', false), false, 'an unexpected abort is still explained');
  assert.equal(isSilentSpeechError('network', true), false);
});

test('the app shows the exact code, logs diagnostics only in development, and falls back to typing', () => {
  const src = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8');
  assert.match(src, /if\(import\.meta\.env\.DEV\)console\.info\('\[aara speech\]',speechDiagnostic\(code,rec\.lang,env\)\)/);
  assert.doesNotMatch(src, /console\.(?:log|info|warn|error)\([^)]*(?:transcript|recognized|question)/, 'never logs what the patient said');
  assert.match(src, /setError\(`\$\{s\.micError\(code\)\}\$\{hint\} \[\$\{code\}\]`\)/);
  assert.match(src, /questionInputRef\.current\?\.focus\(\)/);
  assert.match(src, /stoppedByUserRef\.current=true;recognition\?\.stop\(\)/);
  assert.match(src, /rec\.lang=language/, 'recognition still uses the selected Tamil/Hindi/English locale');
});
