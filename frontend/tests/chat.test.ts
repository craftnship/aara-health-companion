import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  CHAT_STRINGS, MAX_MESSAGES, applyResponse, chatBody, emptyChat, failRequest, readChatId, restoreChat, retryRequest, safeActions,
  startRequest, storeChatId, symptomActive, type ChatMessage, type ChatResponse,
} from '../src/chatUi.ts';
import { ChatPanel } from '../src/ChatPanel.tsx';

const CID = 'a'.repeat(32);
const resp = (over: Partial<ChatResponse> = {}): ChatResponse => ({
  conversation_id: CID, message_id: 'm1', intent: 'NEXT_MEDICATION', language: 'en-IN', answer: 'Metformin at 20:30.', speech: 'Metformin at 8:30 PM.',
  response_type: 'answer', referenced_records: [{ type: 'medication', id: 'metformin', label: 'Metformin 500 mg',
    details: { time: '20:30', verification: 'patient_confirmed', status: 'active', confirmedAt: null } }],
  suggested_actions: [{ id: 'x1', type: 'ask', label: 'When was that changed?', payload: { text: 'When was that changed?' } }],
  requires_confirmation: false, safety_level: 'normal', provider_used: 'local', fallback_used: false, symptom: null, ...over,
});

test('a sent message shows immediately with a thinking state, then the reply replaces it', () => {
  let s = startRequest(emptyChat, chatBody(null, 'en-IN', 'When is my next medicine?'));
  assert.deepEqual(s.messages.map(m => m.role), ['user', 'thinking']);
  s = applyResponse(s, resp());
  assert.deepEqual(s.messages.map(m => m.role), ['user', 'aara']);
  assert.equal(s.conversationId, CID);
  assert.equal(s.messages[1].speech, 'Metformin at 8:30 PM.');
});

test('follow-ups are sent with the same conversation id', () => {
  const s = applyResponse(startRequest(emptyChat, chatBody(null, 'en-IN', 'x')), resp());
  assert.deepEqual(chatBody(s.conversationId, 'hi-IN', 'वह कब बदली गई?'), { language: 'hi-IN', conversation_id: CID, message: 'वह कब बदली गई?' });
  assert.deepEqual(chatBody(CID, 'en-IN', undefined, 'confirm', 'act1'), { language: 'en-IN', conversation_id: CID, action: 'confirm', action_id: 'act1' });
});

test('a failed request becomes a retry card and retrying resends the same body', () => {
  const body = chatBody(CID, 'ta-IN', 'என் அடுத்த மாத்திரை எப்போ?');
  let s = failRequest(startRequest(emptyChat, body), body, '');
  const err = s.messages.at(-1)!;
  assert.equal(err.role, 'error');
  assert.deepEqual(s.messages.map(m => m.role), ['user', 'error'], 'the question is kept');
  const { state, body: again } = retryRequest(s, err.id);
  assert.deepEqual(again, body);
  assert.deepEqual(state.messages.map(m => m.role), ['user', 'thinking']);
  assert.equal(retryRequest(s, 'nope').body, null);
});

test('only allowlisted actions with valid payloads are rendered', () => {
  const actions = safeActions([
    { id: '1', type: 'ask', label: 'a', payload: { text: 'q' } }, { id: '2', type: 'navigate', label: 'n', payload: { target: 'admin' } },
    { id: '3', type: 'delete_records' as never, label: 'x', payload: {} }, { id: '4', type: 'navigate', label: 'p', payload: { target: 'profile' } },
    { id: '5', type: 'open_dose_confirmation', label: 'd', payload: {} }, { id: '6', type: 'ask', label: 'empty', payload: {} },
  ]);
  assert.deepEqual(actions.map(a => a.id), ['1', '4']);
});

test('confirming or dismissing resolves earlier confirmation cards', () => {
  let s = applyResponse(emptyChat, resp({ response_type: 'confirmation', requires_confirmation: true, message_id: 'c1',
    suggested_actions: [{ id: 'act1', type: 'record_concern', label: 'Save', payload: {} }] }));
  assert.equal(s.messages[0].resolved, undefined);
  s = applyResponse(s, resp({ message_id: 'c2', answer: 'Saved.' }), 'confirm');
  assert.equal(s.messages[0].resolved, true);
});

test('symptom conversation state follows the server and ends when it is no longer active', () => {
  let s = applyResponse(emptyChat, resp({ intent: 'LOG_SYMPTOM', response_type: 'question', symptom: { conversationId: 'c', status: 'active', questionType: 'onset' } }));
  assert.equal(symptomActive(s), true);
  s = applyResponse(s, resp({ message_id: 'm2' }));
  assert.equal(symptomActive(s), true, 'a side answer keeps the check active');
  s = applyResponse(s, resp({ message_id: 'm3', symptom: { conversationId: 'c', status: 'escalated', questionType: null } }));
  assert.equal(symptomActive(s), false);
});

test('transcript is bounded', () => {
  let s = emptyChat;
  for (let i = 0; i < 60; i++) s = applyResponse(startRequest(s, chatBody(CID, 'en-IN', `q${i}`)), resp({ message_id: `m${i}` }));
  assert.equal(s.messages.length, MAX_MESSAGES);
});

test('restore after refresh rebuilds the transcript from server memory', () => {
  const s = restoreChat({ conversation_id: CID, language: 'hi-IN', symptomConversationId: 'sym', pendingConfirmation: true, turns: [
    { role: 'user', text: 'साइड इफेक्ट?' },
    { role: 'aara', text: 'मैं सेव कर सकती हूँ।', responseType: 'confirmation', messageId: 'c1',
      actions: [{ id: 'act', type: 'record_concern', label: 'सेव', payload: {} }] },
  ] });
  assert.equal(s.conversationId, CID);
  assert.deepEqual(s.messages.map(m => [m.role, m.language]), [['user', 'hi-IN'], ['aara', 'hi-IN']]);
  assert.equal(s.messages[1].resolved, false, 'the still-pending confirmation can be answered');
  assert.equal(symptomActive(s), true);
  assert.equal(restoreChat(null), emptyChat);
});

test('chat id storage accepts only server-format ids and tolerates blocked storage', () => {
  const data: Record<string, string> = {};
  const store = { getItem: (k: string) => data[k] ?? null, setItem: (k: string, v: string) => { data[k] = v; }, removeItem: (k: string) => { delete data[k]; } };
  storeChatId(CID, store);
  assert.equal(readChatId(store), CID);
  data['aara.chat'] = '../../etc';
  assert.equal(readChatId(store), null);
  storeChatId(null, store);
  assert.equal(readChatId(store), null);
  const broken = { getItem: () => { throw new Error(); }, setItem: () => { throw new Error(); }, removeItem: () => { throw new Error(); } };
  assert.equal(readChatId(broken), null);
  assert.doesNotThrow(() => storeChatId(CID, broken));
});

test('labels exist in all three languages and avoid technical AI jargon', () => {
  const keys = Object.keys(CHAT_STRINGS['en-IN']).sort();
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) {
    assert.deepEqual(Object.keys(CHAT_STRINGS[lang]).sort(), keys, lang);
    for (const v of Object.values(CHAT_STRINGS[lang])) {
      assert.doesNotMatch(v, /gemini|provider|llm|\bmodel\b|\bAI\b|fallback|api/i, `${lang}: ${v}`);
    }
  }
});

// --------------------------------------------------------------------------
// Rendering
// --------------------------------------------------------------------------

const noop = () => {};
const render = (messages: ChatMessage[], busy = false, language = 'en-IN') => renderToStaticMarkup(createElement(ChatPanel, {
  language, messages, busy, youLabel: 'You', formatTime: (c: string) => c, onAsk: noop, onAction: noop, onNavigate: noop,
  onConfirmDose: noop, onRetry: noop, onReplay: noop,
}));

test('panel renders the thinking state, reference cards and follow-ups', () => {
  const s = applyResponse(startRequest(emptyChat, chatBody(null, 'en-IN', 'next?')), resp());
  const html = render(s.messages);
  assert.match(html, /class="bubble patient"/);
  assert.match(html, /Metformin 500 mg/);
  assert.match(html, /Patient-confirmed · not clinician-verified/);
  assert.match(html, /When was that changed\?/);
  const thinking = render(startRequest(emptyChat, chatBody(null, 'en-IN', 'x')).messages, true);
  assert.match(thinking, /role="status"/);
  assert.match(thinking, /Aara is thinking…/);
  assert.match(thinking, /aria-busy="true"/);
});

test('panel renders clarification, confirmation, urgent and retry states', () => {
  const clarify = render(applyResponse(emptyChat, resp({ response_type: 'clarification', answer: 'Which medicine do you mean?',
    suggested_actions: [{ id: 'a', type: 'ask', label: 'Amlodipine', payload: { text: 'Amlodipine' } }] })).messages);
  assert.match(clarify, /Choose one:/);
  assert.match(clarify, /Amlodipine/);
  const confirm = applyResponse(emptyChat, resp({ response_type: 'confirmation', requires_confirmation: true,
    suggested_actions: [{ id: 'k', type: 'record_concern', label: 'Save', payload: {} }] }));
  assert.match(render(confirm.messages), /Yes, save it/);
  assert.doesNotMatch(render(confirm.messages.map(m => ({ ...m, resolved: true }))), /Yes, save it/, 'no double confirmation');
  const urgent = render(applyResponse(emptyChat, resp({ response_type: 'urgent', safety_level: 'urgent', answer: 'Call 108 now.', suggested_actions: [] })).messages);
  assert.match(urgent, /class="bubble aara urgent"/);
  assert.match(urgent, /Urgent safety advice/);
  const body = chatBody(null, 'en-IN', 'x');
  const failed = render(failRequest(startRequest(emptyChat, body), body, '').messages);
  assert.match(failed, /role="alert"/);
  assert.match(failed, /Try again/);
});

test('panel is localised', () => {
  const hi = render(startRequest(emptyChat, chatBody(null, 'hi-IN', 'x')).messages, true, 'hi-IN');
  assert.match(hi, /आरा सोच रही है…/);
  assert.match(render([], false, 'ta-IN'), /உங்கள் மருந்துகள்/);
});

test('Ask Aara keeps voice input and uses the structured chat API', () => {
  const src = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8');
  assert.match(src, /fetch\('\/api\/chat'/);
  assert.match(src, /rec\.onresult=.*void ask\(recognized\)/, 'voice transcripts go through the same send path');
  assert.match(src, /rec\.lang=language/);
  assert.match(src, /void speak\(data\.speech\|\|data\.answer/, 'replies are spoken');
  assert.doesNotMatch(src, /\/api\/ask/, 'the new panel does not depend on the legacy endpoint');
});
