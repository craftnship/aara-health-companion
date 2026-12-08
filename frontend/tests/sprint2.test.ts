import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { REVIEW_STRINGS, eventLabel, extractedHint, extractionMessage, kindLabels, reviewStrings } from '../src/rxReviewUi.ts';
import { MEMORY_STRINGS, copyText, emptySymptomForm, symptomPayload } from '../src/memoryUi.ts';
import { MAX_UPLOAD_BYTES, editPayload, rxStrings, validateFile } from '../src/rxUi.ts';
import { applyResponse, emptyChat, type ChatResponse } from '../src/chatUi.ts';
import { ChatPanel } from '../src/ChatPanel.tsx';
import { PrescriptionScreen } from '../src/PrescriptionScreen.tsx';
import { HealthMemory } from '../src/HealthMemory.tsx';

const LANGS = ['en-IN', 'hi-IN', 'ta-IN'] as const;
const JARGON = /gemini|provider|llm|\bmodel\b|fallback|\bapi\b|ocr engine/i;

function keysDeep(o: object, prefix = ''): string[] {
  return Object.entries(o).flatMap(([k, v]) => v && typeof v === 'object' && !Array.isArray(v) ? keysDeep(v, `${prefix}${k}.`) : [`${prefix}${k}`]).sort();
}

test('review and health-memory labels exist in all three languages without technical jargon', () => {
  for (const table of [REVIEW_STRINGS, MEMORY_STRINGS] as const) {
    const ref = keysDeep(table['en-IN']);
    for (const lang of LANGS) {
      assert.deepEqual(keysDeep(table[lang]), ref, lang);
      for (const v of Object.values(table[lang]).flatMap(x => typeof x === 'string' ? [x] : typeof x === 'object' ? Object.values(x) : [])) {
        if (typeof v === 'string') assert.doesNotMatch(v, JARGON, `${lang}: ${v}`);
      }
    }
  }
});

test('patient-confirmed is never described as medically approved', () => {
  for (const lang of LANGS) {
    const r = reviewStrings(lang);
    for (const v of [r.status.confirmed, r.sampleWarningBody, r.extractedNotice, rxStrings(lang).clinicianAckLabel]) {
      assert.doesNotMatch(v, /medically approved|clinically approved|doctor approved|verified by (?:a|your) (?:doctor|clinician)/i, v);
    }
  }
  assert.match(reviewStrings('en-IN').sampleWarningBody, /fictional/);
});

test('extraction messages are localised by reason and never claim handwriting recognition', () => {
  const x = { status: 'requires_manual_review' as const, method: 'none', reason: 'ocr_unavailable', message: 'server text', pageCount: null };
  assert.match(extractionMessage(x, reviewStrings('hi-IN'))!, /तस्वीरों से टेक्स्ट नहीं पढ़ सकती/);
  assert.equal(extractionMessage({ ...x, reason: 'new_reason' }, reviewStrings('en-IN')), 'server text', 'unknown reason falls back to the server text');
  assert.equal(extractionMessage({ ...x, reason: null }, reviewStrings('en-IN')), null);
  for (const lang of LANGS) for (const v of Object.values(reviewStrings(lang).reasons)) assert.doesNotMatch(v, /handwrit/i);
  assert.match(reviewStrings('en-IN').flags.no_explicit_time, /never turns “once daily” into a time/);
});

test('corrected values show what the document said; uncorrected values show nothing extra', () => {
  const s = reviewStrings('en-IN');
  const item = { extracted: { time: null, dose: '1 tablet', generic_name: null }, correctedFields: ['time', 'generic_name'] };
  assert.equal(extractedHint(item, 'time', s, 'Not recorded'), 'Document: Not recorded');
  assert.equal(extractedHint(item, 'dose', s, 'Not recorded'), null);
  assert.equal(extractedHint(item, 'genericName', s, 'Not recorded'), 'Document: Not recorded');
  assert.equal(extractedHint({ extracted: null, correctedFields: [] }, 'time', s, '-'), null, 'typed-in lines have no extracted values');
  assert.deepEqual(kindLabels(['changed_timing', 'unchanged', 'brand_new_kind'], s), ['Changed timing', 'Unchanged', 'brand_new_kind']);
  assert.equal(eventLabel({ kind: 'line_corrected', detail: { name: 'Pantoprazole' }, at: 't' }, s), 'Line corrected: Pantoprazole');
});

test('upload limit is 10 MB and corrections can carry dose, frequency and duration', () => {
  assert.equal(MAX_UPLOAD_BYTES, 10 * 1024 * 1024);
  assert.equal(validateFile({ name: 'rx.pdf', size: 9 * 1024 * 1024, type: 'application/pdf' }), null);
  assert.equal(validateFile({ name: 'rx.pdf', size: 10 * 1024 * 1024 + 1, type: 'application/pdf' }), 'size');
  assert.deepEqual(editPayload({ action: 'add', name: ' Vitamin D3 ', dose: '1 tablet', frequency: '', duration: '30 days' }),
    { action: 'add', name: 'Vitamin D3', dose: '1 tablet', frequency: null, duration: '30 days', targetMedicineId: null });
});

test('symptom journal payload keeps blanks as "not stated" and needs a symptom', () => {
  assert.equal(symptomPayload(emptySymptomForm), null);
  assert.deepEqual(symptomPayload({ ...emptySymptomForm, symptom: ' Headache ', duration: ' ', severity: 'mild', onsetDate: '2026-12-01' }),
    { symptom: 'Headache', severity: 'mild', onsetDate: '2026-12-01' });
});

test('copying the summary never throws when the clipboard is blocked', async () => {
  assert.equal(await copyText('x', undefined), false);
  assert.equal(await copyText('x', { writeText: () => Promise.reject(new Error('denied')) }), false);
  let got = '';
  assert.equal(await copyText('summary', { writeText: async (t: string) => { got = t; } }), true);
  assert.equal(got, 'summary');
});

test('timeline and urgent wording keep safety framing in every language', () => {
  for (const lang of LANGS) {
    const m = MEMORY_STRINGS[lang];
    assert.match(m.urgentBody, /108/);
    assert.ok(m.timelineNote.length > 40);
  }
  assert.match(MEMORY_STRINGS['en-IN'].timelineNote, /does not mean one caused the other/);
  assert.match(MEMORY_STRINGS['en-IN'].reviewBeforeSharing, /not a diagnosis and not clinician-verified/);
});

// --------------------------------------------------------------------------
// Rendering
// --------------------------------------------------------------------------

const noop = () => {};
const reply = (over: Partial<ChatResponse>): ChatResponse => ({
  conversation_id: 'a'.repeat(32), message_id: 'm1', intent: 'MEDICINE_INFORMATION', language: 'en-IN', answer: 'General information.', speech: '',
  response_type: 'confirmation', referenced_records: [], suggested_actions: [], requires_confirmation: false, safety_level: 'normal',
  provider_used: 'local', fallback_used: false, symptom: null, ...over,
});
const panel = (r: ChatResponse, language = 'en-IN') => renderToStaticMarkup(createElement(ChatPanel, {
  language, messages: applyResponse(emptyChat, r).messages, busy: false, youLabel: 'You', formatTime: (c: string) => c,
  onAsk: noop, onAction: noop, onNavigate: noop, onConfirmDose: noop, onRetry: noop, onReplay: noop,
}));
const ref = (url: string) => ({ type: 'medicine_reference', id: 'ref-metformin-ir-tablet', label: 'Metformin hydrochloride tablets — ScieGen',
  details: { medicine: 'Metformin', url, section: '6 Adverse Reactions', revised: '2026-08-21', market: 'United States (FDA label)',
    reactions: 'diarrhea; headache', warnings: 'lactic acidosis; vitamin B12', reviewStatus: 'demonstration reference content — pending clinical review' } });

test('medicine reference card shows the source link, revision and the not-about-you note', () => {
  const html = panel(reply({ referenced_records: [ref('https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=4e4c4ba9-65c6-4273-8f6b-2423ab521dad')] }));
  assert.match(html, /Published medicine information/);
  assert.match(html, /href="https:\/\/dailymed\.nlm\.nih\.gov\/dailymed\/drugInfo\.cfm\?setid=4e4c4ba9/);
  assert.match(html, /rel="noopener noreferrer"/);
  assert.match(html, /Label revised 2026-08-21/);
  assert.match(html, /not proof that a medicine caused anything/);
  assert.match(html, /lactic acidosis/);
  const hi = panel(reply({ language: 'hi-IN', referenced_records: [ref('https://dailymed.nlm.nih.gov/x')] }), 'hi-IN');
  assert.match(hi, /जैसे प्रकाशित है, अंग्रेज़ी में दिखाया गया/);
});

test('reference links are only rendered for the curated source domain', () => {
  for (const bad of ['javascript:alert(1)', 'https://evil.example/dailymed.nlm.nih.gov/', 'http://dailymed.nlm.nih.gov/']) {
    assert.doesNotMatch(panel(reply({ referenced_records: [ref(bad)] })), /<a /, bad);
  }
});

test('the patient never sees internal intent names (migrated from the removed conversationUi tests)', () => {
  for (const intent of ['UNKNOWN', 'MEDICINE_INFORMATION', 'LOG_SYMPTOM', 'URGENT_CONCERN']) {
    const html = panel(reply({ intent, response_type: 'answer' }));
    assert.doesNotMatch(html, /UNKNOWN|MEDICINE_INFORMATION|LOG_SYMPTOM|URGENT_CONCERN|unknown/);
  }
});

test('prescription screen offers the sample in hosted and local modes', () => {
  for (const uploadsEnabled of [true, false]) {
    const html = renderToStaticMarkup(createElement(PrescriptionScreen, { language: 'en-IN', onScheduleChanged: noop, onOpenToday: noop, uploadsEnabled }));
    assert.match(html, /Try sample prescription/);
    assert.match(html, /never sent to an external AI/);
  }
});

test('health memory renders its sections in the selected language', () => {
  const html = renderToStaticMarkup(createElement(HealthMemory, { language: 'ta-IN' }));
  for (const s of ['உடல்நல நினைவகம்', 'பதிவான அறிகுறிகள்', 'அறிகுறி மற்றும் மருந்து காலவரிசை', 'ஆலோசனைச் சுருக்கத்தைத் தயார் செய்']) assert.ok(html.includes(s), s);
});
