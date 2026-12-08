import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_UPLOAD_BYTES, RX_STRINGS, blockerText, contentTypeFor, editPayload, fileSize, medSourceLabel, rxStrings, uploadUrl, validateFile,
  type RxItem,
} from '../src/rxUi.ts';

const f = (name: string, size = 1000, type = '') => ({ name, size, type });

test('client-side file validation accepts only PDF, JPG and PNG up to 5 MB', () => {
  assert.equal(validateFile(null), 'none');
  for (const ok of [f('rx.pdf', 10, 'application/pdf'), f('scan.PNG', 10, 'image/png'), f('photo.jpeg', 10, 'image/jpeg'), f('photo.JPG', 10, '')]) {
    assert.equal(validateFile(ok), null, ok.name);
  }
  assert.equal(validateFile(f('rx.gif', 10, 'image/gif')), 'type');
  assert.equal(validateFile(f('rx.exe', 10, 'application/octet-stream')), 'type');
  assert.equal(validateFile(f('rx.pdf', 10, 'image/png')), 'type', 'extension and type must agree');
  assert.equal(validateFile(f('noextension', 10, 'application/pdf')), 'type');
  assert.equal(validateFile(f('rx.pdf', 0, 'application/pdf')), 'empty');
  assert.equal(validateFile(f('rx.pdf', MAX_UPLOAD_BYTES + 1, 'application/pdf')), 'size');
  assert.equal(validateFile(f('rx.pdf', MAX_UPLOAD_BYTES, 'application/pdf')), null);
});

test('upload request: content type fallback and safely encoded parameters', () => {
  assert.equal(contentTypeFor(f('photo.JPG')), 'image/jpeg');
  assert.equal(contentTypeFor(f('rx.pdf', 1, 'application/pdf')), 'application/pdf');
  const url = uploadUrl(f('../../etc/passwd.pdf'), { prescribedDate: '2026-11-27', clinicianName: '  ', clinicianRegistration: undefined });
  assert.equal(url, '/api/prescriptions/upload?filename=..%2F..%2Fetc%2Fpasswd.pdf&prescribedDate=2026-11-27');
});

test('corrections send blanks as "not recorded" and a new medicine has no target', () => {
  assert.deepEqual(editPayload({ action: 'add', targetMedicineId: 'metformin', name: ' Vitamin D3 ', strength: '', time: '09:00', instruction: '  ' }),
    { action: 'add', targetMedicineId: null, name: 'Vitamin D3', strength: null, time: '09:00', instruction: null });
  assert.deepEqual(editPayload({ action: 'update', targetMedicineId: 'metformin' }), { action: 'update', targetMedicineId: 'metformin' });
});

test('all three languages define the same prescription labels and blocker messages', () => {
  const en = RX_STRINGS['en-IN'];
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) {
    const s = RX_STRINGS[lang];
    assert.deepEqual(Object.keys(s).sort(), Object.keys(en).sort(), lang);
    assert.deepEqual(Object.keys(s.blockers).sort(), Object.keys(en.blockers).sort(), lang);
    assert.deepEqual(Object.keys(s.verification).sort(), ['clinician_verified', 'patient_confirmed', 'unverified']);
    for (const v of Object.values(s.uploadError)) assert.ok(v.length > 5);
  }
  assert.match(rxStrings('hi-IN').nav, /[ऀ-ॿ]/);
  assert.match(rxStrings('ta-IN').nav, /[஀-௿]/);
});

test('patient confirmation is never presented as clinician verification', () => {
  assert.match(rxStrings('en-IN').notice, /not clinician verification/);
  assert.match(rxStrings('hi-IN').notice, /डॉक्टर द्वारा सत्यापन नहीं/);
  assert.match(rxStrings('ta-IN').notice, /மருத்துவர் சரிபார்ப்பு அல்ல/);
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) {
    assert.notEqual(rxStrings(lang).verification.patient_confirmed, rxStrings(lang).verification.clinician_verified);
  }
  assert.match(rxStrings('en-IN').medPatientConfirmed, /not clinician-verified/);
  assert.match(rxStrings('hi-IN').medPatientConfirmed, /डॉक्टर द्वारा सत्यापित नहीं/);
  assert.match(rxStrings('ta-IN').medPatientConfirmed, /மருத்துவர் சரிபார்க்கவில்லை/);
  assert.equal(medSourceLabel('patient_confirmed', rxStrings('en-IN')), 'Patient-confirmed · not clinician-verified');
  assert.equal(medSourceLabel('synthetic_verified', rxStrings('en-IN')), 'Verified sample');
  assert.equal(medSourceLabel(undefined, rxStrings('en-IN')), 'Verified sample');
});

test('activation and reset dialogs explain what changes and what is kept', () => {
  assert.match(rxStrings('en-IN').activateBody, /past dose confirmations are kept/);
  assert.match(rxStrings('en-IN').activateBody, /not a doctor’s verification/);
  assert.match(rxStrings('en-IN').resetDemo, /^Demo only/);
  assert.match(rxStrings('en-IN').resetBody, /Dose confirmations, your health profile and symptom conversations are kept/);
  assert.match(rxStrings('hi-IN').resetDemo, /सिर्फ़ डेमो/);
  assert.match(rxStrings('ta-IN').resetDemo, /டெமோ மட்டும்/);
  assert.match(rxStrings('en-IN').unchangedHint, /stay in your schedule/);
});

test('blockers are shown in the selected language by code', () => {
  const items = [{ id: 'i1', name: 'Pantoprazole' } as RxItem];
  assert.equal(blockerText({ itemId: 'i1', code: 'missing', message: 'x' }, items, rxStrings('en-IN')),
    '“Pantoprazole” is missing details. Fill them in from the prescription, or reject the line.');
  assert.match(blockerText({ itemId: 'i1', code: 'duplicate', message: 'x' }, items, rxStrings('hi-IN')), /Pantoprazole.*पहले से/);
  assert.match(blockerText({ itemId: null, code: 'nothing_to_activate', message: 'x' }, items, rxStrings('ta-IN')), /நிராகரியுங்கள்/);
  assert.equal(blockerText({ itemId: null, code: 'brand_new', message: 'Server message' }, items, rxStrings('en-IN')), 'Server message');
});

test('file sizes are readable', () => {
  assert.equal(fileSize(500), '1 KB');
  assert.equal(fileSize(200 * 1024), '200 KB');
  assert.equal(fileSize(3.5 * 1024 * 1024), '3.5 MB');
});

test('synthetic demo warning names the demo changes and points to the prescribing clinician', () => {
  const checks = {
    'en-IN': [/Synthetic demo only/, /Metformin/, /Atorvastatin/, /not instructions or permission for any real person/, /prescribing clinician/],
    'hi-IN': [/सिर्फ़ नमूना डेमो/, /Metformin/, /Atorvastatin/, /असली व्यक्ति/, /पर्चा लिखने वाले डॉक्टर/],
    'ta-IN': [/மாதிரி டெமோ மட்டும்/, /Metformin/, /Atorvastatin/, /உண்மையான நபருக்கும்/, /மருந்துச்சீட்டு எழுதிய மருத்துவரிடம்/],
  } as const;
  for (const [lang, patterns] of Object.entries(checks)) {
    const s = rxStrings(lang as 'en-IN');
    const text = `${s.demoWarningTitle} ${s.demoWarningBody}`;
    for (const p of patterns) assert.match(text, p, `${lang} ${p}`);
    assert.ok(s.demoListNote.length > 10);
  }
});

test('the clinician acknowledgement says this is not clinical approval', () => {
  // Sprint 2: also states that confirming records the patient's own understanding, and is not clinician verification.
  assert.match(rxStrings('en-IN').clinicianAckLabel, /my own understanding.*not clinical approval or clinician verification.*prescribing clinician/);
  assert.match(rxStrings('hi-IN').clinicianAckLabel, /मेरी अपनी समझ.*डॉक्टर की मंज़ूरी या डॉक्टर द्वारा सत्यापन नहीं.*पर्चा लिखने वाले डॉक्टर/);
  assert.match(rxStrings('ta-IN').clinicianAckLabel, /என் சொந்தப் புரிதலை.*மருத்துவரின் ஒப்புதலோ சரிபார்ப்போ அல்ல.*மருந்துச்சீட்டு எழுதிய மருத்துவரிடம்/);
  for (const lang of ['en-IN', 'hi-IN', 'ta-IN'] as const) assert.doesNotMatch(rxStrings(lang).ackLabel, /^$/);
  assert.match(rxStrings('en-IN').ackLabel, /against the original prescription/);
});
