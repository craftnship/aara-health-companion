import { test } from 'node:test';
import assert from 'node:assert/strict';
import { answerLabel, applyAnswer, askBody, emptyView, restoreView, type Answer, type Conversation } from '../src/conversationUi.ts';

const OPEN = 'எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு';
const Q_ONSET = 'மீனாட்சி அம்மா, தலைசுற்றல் எப்போ ஆரம்பிச்சது? இப்போவும் தலைசுற்றுதா?';
const Q_RED = 'உங்களுக்கு நெஞ்சுவலி, மூச்சுத் திணறல், மயக்கம், பேசுவதில் சிரமம், அல்லது உடலின் ஒரு பக்கத்தில் பலவீனம் ஏதாவது இருக்கா?';

const conversation = (over: Partial<Conversation> = {}): Conversation => ({
  id: 'c1', symptom: 'dizziness', stage: 'ask_onset', status: 'active', safetyFlags: [], safetyLevel: 'follow_up', summarySaved: false,
  turns: [{ role: 'patient', text: OPEN, questionType: null, at: 't0' }, { role: 'aara', text: Q_ONSET, questionType: 'onset', at: 't1' }],
  ...over,
});

const symptomResponse = (conv = conversation()): Answer => ({
  intent: 'symptom_check', reply: conv.turns.at(-1)!.text, speech: conv.turns.at(-1)!.text, language: 'ta-IN', safety: 'follow_up',
  mode: 'no-key-demo', source: 'rule-based', conversationId: conv.id, conversationStatus: conv.status, questionType: 'onset',
  safetyLevel: 'follow_up', requiresUserResponse: true, conversation: conv, summary: null,
});

const unknownResponse: Answer = { intent: 'unknown', reply: 'மருந்து நேரத்தைப் பற்றி கேட்கலாம்...', language: 'ta-IN', safety: 'normal', mode: 'no-key-demo',
  source: 'x', conversationId: null, conversationStatus: null, questionType: null, safetyLevel: 'normal', requiresUserResponse: false };

const medicationResponse: Answer = { ...unknownResponse, intent: 'next_medication', reply: 'வணக்கம் மீனாட்சி அம்மா! இன்று...' };

test('symptom response activates the conversation and shows the question immediately (no stand-alone box)', () => {
  const view = applyAnswer({ ...emptyView, standalone: unknownResponse }, symptomResponse());
  assert.equal(view.conversation?.id, 'c1');
  assert.equal(view.conversation?.turns.at(-1)?.text, Q_ONSET);
  assert.equal(view.standalone, null, 'old "unknown" answer must be cleared');
});

test('chat history renders patient and Aara turns in order', () => {
  const view = applyAnswer(emptyView, symptomResponse());
  assert.deepEqual(view.conversation?.turns.map(t => t.role), ['patient', 'aara']);
});

test('follow-up input (voice or typed) is sent with the active conversation id', () => {
  const view = applyAnswer(emptyView, symptomResponse());
  assert.deepEqual(askBody('அரை மணி நேரமா', 'ta-IN', view.conversation), { text: 'அரை மணி நேரமா', language: 'ta-IN', conversationId: 'c1' });
});

test('no conversation id is sent once the conversation has ended', () => {
  for (const status of ['completed', 'escalated', 'cancelled'] as const) {
    assert.equal(askBody('hi', 'ta-IN', conversation({ status })).conversationId, null);
  }
  assert.equal(askBody('hi', 'ta-IN', null).conversationId, null);
});

test('next turn replaces the chat with the server copy', () => {
  let view = applyAnswer(emptyView, symptomResponse());
  const next = conversation({ stage: 'ask_red_flags', turns: [...view.conversation!.turns,
    { role: 'patient', text: 'அரை மணி நேரமா', questionType: null, at: 't2' }, { role: 'aara', text: Q_RED, questionType: 'red_flags', at: 't3' }] });
  view = applyAnswer(view, symptomResponse(next));
  assert.equal(view.conversation?.turns.length, 4);
  assert.equal(view.conversation?.turns.at(-1)?.text, Q_RED);
});

test('medication answer after a finished conversation shows as stand-alone without losing the chat', () => {
  const done = applyAnswer(emptyView, symptomResponse(conversation({ status: 'completed' })));
  const view = applyAnswer(done, medicationResponse);
  assert.equal(view.standalone?.intent, 'next_medication');
  assert.equal(view.conversation?.status, 'completed');
});

test('new conversation drops the previous conversation summary; same conversation keeps it', () => {
  const summary = { text: 'saved', createdAt: 't', safetyLevel: 'follow_up' };
  const withSummary = { ...emptyView, conversation: conversation(), summary };
  assert.equal(applyAnswer(withSummary, symptomResponse()).summary, summary);
  assert.equal(applyAnswer(withSummary, symptomResponse(conversation({ id: 'c2' }))).summary, null);
});

test('active conversation is restored after a page refresh', () => {
  const view = restoreView(emptyView, { conversation: conversation() });
  assert.equal(view.conversation?.id, 'c1');
  assert.equal(askBody('அரை மணி நேரமா', 'ta-IN', view.conversation).conversationId, 'c1');
  assert.equal(restoreView(emptyView, { conversation: null }), emptyView);
  assert.equal(restoreView(emptyView, null), emptyView);
});

test('restore does not overwrite a conversation started before the restore request finished', () => {
  const started = applyAnswer(emptyView, symptomResponse(conversation({ id: 'new' })));
  assert.equal(restoreView(started, { conversation: conversation({ id: 'old' }) }).conversation?.id, 'new');
});

test('patient never sees the internal "unknown" label', () => {
  assert.equal(answerLabel(unknownResponse), 'Aara · Health conversation');
  assert.ok(!/unknown/i.test(answerLabel(unknownResponse)));
  assert.equal(answerLabel(symptomResponse()), 'Aara · Health conversation');
  assert.equal(answerLabel(medicationResponse), 'Aara · Medicine schedule');
  assert.equal(answerLabel({ ...unknownResponse, intent: 'urgent', safety: 'urgent', safetyLevel: 'urgent' }), 'Aara · Urgent safety advice');
  for (const intent of ['unknown', 'symptom', 'symptom_check', 'confirm_request', 'medication_safety', 'something_new']) {
    assert.ok(!/unknown|_/.test(answerLabel({ ...unknownResponse, intent })), intent);
  }
});

test('chat-bubble replay speaks the stored speech-optimised text, falling back to the displayed text', async () => {
  const { speechTextFor } = await import('../src/speech.ts');
  const medTurn = { role: 'aara' as const, questionType: 'onset', at: 't',
    text: 'வணக்கம் மீனாட்சி அம்மா! ... Metformin 500 mg. அதை மதியம் 1 மணிக்கு (13:00) எடுத்துக்கொள்ள வேண்டும்.',
    speech: 'வணக்கம் மீனாட்சி அம்மா! ... Metformin 500 மில்லிகிராம். அதை மதியம் ஒரு மணிக்கு எடுத்துக்கொள்ள வேண்டும்.' };
  const spoken = speechTextFor({ reply: medTurn.text, speech: medTurn.speech });
  assert.ok(spoken.includes('மதியம் ஒரு மணிக்கு') && !/\d{1,2}:\d{2}/.test(spoken));
  assert.ok(spoken.includes('Metformin 500'));
  assert.equal(speechTextFor({ reply: Q_ONSET, speech: undefined }), Q_ONSET);
});
