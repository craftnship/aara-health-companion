// EXPERIMENTAL symptom extraction UI (Cognitive Layer Phase 2): provenance, review and scenario helpers.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { excludeAll, extractionBadge, safeScenarios, symptomAiStrings, toggleExcluded, type ReviewItem } from '../src/symptomAiUi.ts';
import { applyResponse, emptyChat, startRequest, type ChatResponse } from '../src/chatUi.ts';

const items: ReviewItem[] = [
  { id: 'reported:headache', label: 'Reported symptoms', text: 'सिरदर्द', removable: false },
  { id: 'severity', label: 'How the patient described it', text: 'हल्का', removable: true },
  { id: 'negated:vomiting', label: 'Said they do not have', text: 'उल्टी', removable: true },
];

test('the badge reflects the path that actually ran; a fallback is never labelled OpenAI', () => {
  assert.equal(extractionBadge({ provider: 'openai', reason: null }, 'en-IN')?.label, 'OpenAI — Experimental extraction');
  assert.equal(extractionBadge({ provider: 'local_fallback', reason: 'timeout' }, 'en-IN')?.label, 'Local fallback — Timeout');
  for (const reason of ['unavailable', 'rate_limited', 'invalid_response', 'model_not_found', null]) {
    const b = extractionBadge({ provider: 'local_fallback', reason }, 'en-IN');
    assert.equal(b?.tone, 'fallback');
    assert.ok(!b?.label.includes('OpenAI'));
  }
  assert.equal(extractionBadge({ provider: 'local', reason: 'urgent_local' }, 'en-IN')?.label, 'Local rules — urgent safety check (not sent)');
  assert.equal(extractionBadge({ provider: 'local', reason: 'not_bundled_scenario' }, 'en-IN')?.tone, 'local');
  assert.equal(extractionBadge(null, 'en-IN'), null);
  assert.equal(extractionBadge(undefined, 'en-IN'), null);
});

test('badges and review labels exist in Tamil, Hindi and English', () => {
  for (const lang of ['en-IN', 'hi-IN', 'ta-IN']) {
    const s = symptomAiStrings(lang);
    for (const v of Object.values(s)) assert.ok(v.length > 0);
    assert.ok(extractionBadge({ provider: 'local_fallback', reason: 'timeout' }, lang)!.label !== extractionBadge({ provider: 'openai', reason: null }, lang)!.label);
  }
});

test('review toggles never remove the symptom the check is about', () => {
  assert.deepEqual(toggleExcluded([], items, 'severity'), ['severity']);
  assert.deepEqual(toggleExcluded(['severity'], items, 'severity'), []);
  assert.deepEqual(toggleExcluded([], items, 'reported:headache'), []);
  assert.deepEqual(toggleExcluded([], items, 'made-up'), []);
  assert.deepEqual(excludeAll(items), ['negated:vomiting', 'severity']);
});

test('only bundled synthetic scenarios are offered', () => {
  assert.deepEqual(safeScenarios(null), []);
  assert.deepEqual(safeScenarios({ scenarios: [{ id: 'a', text: 'x', kind: 'symptom' }] }), []);   // not marked synthetic
  const ok = safeScenarios({ synthetic: true, scenarios: [
    { id: 'a', language: 'en', set: 'fixtures', text: 'I feel dizzy.', kind: 'symptom' },
    { id: 'b', language: 'en', set: 'fixtures', text: '', kind: 'symptom' },
    { id: 'c', language: 'en', set: 'fixtures', text: 'x', kind: 'diagnose' },
  ] });
  assert.deepEqual(ok.map(s => s.id), ['a']);
});

test('chat state keeps provenance per reply and tags synthetic scenarios', () => {
  const started = startRequest(emptyChat, { language: 'en-IN', conversation_id: null, message: 'I feel dizzy.' }, true);
  assert.equal(started.messages[0].synthetic, true);
  const r = { conversation_id: 'c'.repeat(32), message_id: 'm1', intent: 'log_symptom', language: 'en-IN', answer: 'When did it start?',
    speech: 'When did it start?', response_type: 'question', referenced_records: [], suggested_actions: [], requires_confirmation: false,
    safety_level: 'follow_up', provider_used: 'local', fallback_used: false, symptom: null,
    extraction: { provider: 'local_fallback', reason: 'timeout' } } as ChatResponse;
  const next = applyResponse(started, r);
  assert.deepEqual(next.messages.at(-1)?.extraction, { provider: 'local_fallback', reason: 'timeout' });
  const plain = startRequest(emptyChat, { language: 'en-IN', conversation_id: null, message: 'hello' });
  assert.equal(plain.messages[0].synthetic, undefined);
});
