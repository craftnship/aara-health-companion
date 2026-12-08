import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { HOME_STRINGS, doseStatus, homeStrings, localName, type Dose } from '../src/homeUi.ts';
import { NAV_LABELS, SCREENS, screenForTarget } from '../src/navUi.ts';
import { DEFAULT_PREFS, PREFS_KEY, SETTINGS_STRINGS, prefClasses, readPrefs, savePrefs } from '../src/prefs.ts';
import { CIRCLE_STRINGS, EMPTY_SELECTION, toggle } from '../src/CareCircle.tsx';
import { HomeScreen } from '../src/HomeScreen.tsx';
import { SettingsDialog } from '../src/SettingsDialog.tsx';
import { SUMMARY_SECTIONS, MEMORY_STRINGS } from '../src/memoryUi.ts';

const LANGS = ['en-IN', 'hi-IN', 'ta-IN'] as const;
const keys = (o: object): string[] => Object.entries(o).flatMap(([k, v]) => v && typeof v === 'object' ? keys(v).map(x => `${k}.${x}`) : [k]).sort();
const dose = (over: Partial<Dose> = {}): Dose => ({ medicineId: 'metformin', name: 'Metformin', strength: '500 mg', time: '13:00', instruction: 'After lunch',
  dose: null, verification: 'synthetic_verified', source: 'baseline', prescriptionId: null, status: 'not_yet_confirmed', confirmedAt: null,
  timeState: 'time_passed', complete: true, missing: [], ...over });

test('new labels exist in Tamil, Hindi and English', () => {
  for (const table of [HOME_STRINGS, SETTINGS_STRINGS, CIRCLE_STRINGS, NAV_LABELS] as const) {
    for (const lang of LANGS) assert.deepEqual(keys((table as Record<string, object>)[lang]), keys((table as Record<string, object>)['en-IN']), lang);
  }
  for (const lang of LANGS) assert.deepEqual(Object.keys(MEMORY_STRINGS[lang].sections).sort(), [...SUMMARY_SECTIONS].sort());
});

test('an unconfirmed dose is "not yet confirmed" even after its time — never missed', () => {
  for (const lang of LANGS) {
    const s = homeStrings(lang);
    const passed = doseStatus(dose(), s);
    assert.equal(passed.label, s.statusNotYet);
    assert.equal(passed.timing, s.timePassed);
    assert.equal(doseStatus(dose({ status: 'confirmed', confirmedAt: 'x' }), s).label, s.statusConfirmed);
    assert.equal(doseStatus(dose({ complete: false, missing: ['time'] }), s).label, s.statusIncomplete);
  }
  const en = JSON.stringify(HOME_STRINGS['en-IN'], (_k, v) => typeof v === 'function' ? v(2, '20:30', true) : v);
  assert.doesNotMatch(en.replace('is not counted as missed', ''), /\bmissed\b|untaken|adherence|score/i);
  assert.match(HOME_STRINGS['en-IN'].inAppOnly, /no push notifications, SMS or e-mail/);
  assert.match(HOME_STRINGS['en-IN'].dismissNote, /does not record a dose/);
});

test('display preferences keep only the allowlisted fields and tolerate bad storage', () => {
  const data: Record<string, string> = {};
  const store = { getItem: (k: string) => data[k] ?? null, setItem: (k: string, v: string) => { data[k] = v; } };
  assert.deepEqual(readPrefs(store), DEFAULT_PREFS);
  savePrefs({ textSize: 'large', reduceMotion: true }, store);
  assert.deepEqual(JSON.parse(data[PREFS_KEY]), { textSize: 'large', reduceMotion: true });
  data[PREFS_KEY] = JSON.stringify({ textSize: 'huge', reduceMotion: 'yes', medicines: ['Metformin'] });
  assert.deepEqual(readPrefs(store), DEFAULT_PREFS, 'unknown values and extra fields are ignored');
  data[PREFS_KEY] = '{not json';
  assert.deepEqual(readPrefs(store), DEFAULT_PREFS);
  assert.deepEqual(prefClasses({ textSize: 'large', reduceMotion: true }), ['text-large', 'reduce-motion']);
  assert.doesNotThrow(() => savePrefs(DEFAULT_PREFS, { getItem: () => null, setItem: () => { throw new Error('blocked'); } }));
  assert.match(SETTINGS_STRINGS['en-IN'].stored, /No health information is stored on this device/);
});

test('navigation covers five screens and maps conversation targets onto them', () => {
  assert.deepEqual(SCREENS, ['home', 'ask', 'health', 'records', 'circle']);
  assert.equal(screenForTarget('today'), 'home');
  assert.equal(screenForTarget('prescriptions'), 'records');
  assert.equal(screenForTarget('profile'), 'health');
  assert.equal(screenForTarget('javascript:alert(1)'), null);
});

test('Care Circle starts with nothing selected and toggles cleanly', () => {
  assert.deepEqual(EMPTY_SELECTION, { include: [], symptomIds: [], prescriptionIds: [] });
  assert.deepEqual(toggle(toggle([] as string[], 'schedule'), 'schedule'), []);
  for (const lang of LANGS) assert.match(CIRCLE_STRINGS[lang].badge, /\S/);
  assert.match(CIRCLE_STRINGS['en-IN'].notice, /no invitations, accounts, links or messages/);
});

test('Home renders the voice entry, quick access and a loading state before data arrives', () => {
  const html = renderToStaticMarkup(createElement(HomeScreen, { language: 'en-IN', patientName: 'Meenakshi', refreshKey: 0, chatCount: 2,
    formatTime: (c: string) => c, onTalk: () => {}, onType: () => {}, onContinue: () => {}, onConfirmDose: () => {}, onGo: () => {},
    onChangeLanguage: () => {}, greeting: 'Good day, Meenakshi!', intro: 'x' }));
  assert.match(html, /🎙 Talk to Aara/);
  assert.match(html, /Type a question instead/);
  assert.match(html, /Continue conversation \(2 messages\)/);
  assert.match(html, /role="status"[^>]*>Loading today/);
  for (const q of ['Prescriptions', 'Symptom journal', 'Consultation summary', 'Health timeline']) assert.ok(html.includes(q), q);
  assert.equal(localName({ name: 'Metformin', name_ta: null }, 'ta-IN'), 'Metformin', 'medicine names are kept as recorded');
});

test('settings dialog is a labelled modal with text size, language and speaking speed', () => {
  const html = renderToStaticMarkup(createElement(SettingsDialog, { language: 'hi-IN', prefs: DEFAULT_PREFS, rate: 0.9, onPrefs: () => {},
    onLanguage: () => {}, onRate: () => {}, onClose: () => {} }));
  assert.match(html, /role="dialog"/);
  assert.match(html, /aria-modal="true"/);
  assert.match(html, /aria-labelledby="settings-title"/);
  assert.match(html, /अक्षरों का आकार/);
  assert.match(html, /type="range"/);
});
