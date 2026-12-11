// Ask Aara chat state and labels (pure; unit tested with `node --test`).
import type { Lang } from './i18n.ts';
import type { Extraction, ReviewItem } from './symptomAiUi.ts';

export type ActionType = 'ask' | 'navigate' | 'start_symptom_check' | 'record_concern' | 'open_dose_confirmation' | 'reset_conversation';
export type ChatAction = { id: string; type: ActionType; label: string; payload: Record<string, string> };
export type ChatRecord = { type: string; id: string; label: string; details: Record<string, string | null> };
export type SymptomInfo = { conversationId: string; status: string; questionType: string | null; summary?: { text: string } | null;
  conversation?: { summarySaved?: boolean; symptom?: string | null; safetyFlags?: string[]; stage?: string; status?: string;
    documentationReview?: ReviewItem[]; documentationExcluded?: string[]; documentationReviewed?: boolean } | null };
export type ChatResponse = {
  conversation_id: string; message_id: string; intent: string; language: string; answer: string; speech: string;
  response_type: 'answer' | 'clarification' | 'confirmation' | 'refusal' | 'urgent' | 'question' | 'error';
  referenced_records: ChatRecord[]; suggested_actions: ChatAction[]; requires_confirmation: boolean;
  safety_level: string; provider_used: string; fallback_used: boolean; symptom: SymptomInfo | null;
  extraction?: Extraction | null;   // experimental: the extraction path that actually ran (null when the experiment is off)
};
export type ChatBody = { message?: string; language: string; conversation_id: string | null; action?: string; action_id?: string };
export type ChatMessage = {
  id: string; role: 'user' | 'aara' | 'thinking' | 'error'; text: string; language: string; speech?: string;
  responseType?: ChatResponse['response_type']; safetyLevel?: string; records?: ChatRecord[]; actions?: ChatAction[];
  summaryText?: string; retry?: ChatBody; resolved?: boolean;
  extraction?: Extraction | null; synthetic?: boolean;
};
export type ChatState = { conversationId: string | null; messages: ChatMessage[]; symptom: SymptomInfo | null };

export const MAX_MESSAGES = 40;
export const STORAGE_KEY = 'aara.chat';
const ALLOWED: ActionType[] = ['ask', 'navigate', 'start_symptom_check', 'record_concern', 'open_dose_confirmation', 'reset_conversation'];
const NAV_TARGETS = ['today', 'prescriptions', 'profile'];

export const emptyChat: ChatState = { conversationId: null, messages: [], symptom: null };

let counter = 0;
const localId = (prefix: string) => `${prefix}-${Date.now().toString(36)}-${(counter++).toString(36)}`;

/** Defence in depth: only render actions the backend is allowed to send, with valid payloads. */
export function safeActions(actions: ChatAction[] | undefined): ChatAction[] {
  return (actions ?? []).filter(a => ALLOWED.includes(a.type)
    && (a.type !== 'navigate' || NAV_TARGETS.includes(a.payload?.target ?? ''))
    && (a.type !== 'ask' || Boolean(a.payload?.text))
    && (a.type !== 'open_dose_confirmation' || Boolean(a.payload?.medicine_id)));
}

export function chatBody(conversationId: string | null, language: string, message?: string, action?: string, actionId?: string): ChatBody {
  const body: ChatBody = { language, conversation_id: conversationId };
  if (message !== undefined) body.message = message;
  if (action) body.action = action;
  if (actionId) body.action_id = actionId;
  return body;
}

/** Show the patient's words immediately, plus a "thinking" placeholder for Aara's reply. */
export function startRequest(state: ChatState, body: ChatBody, synthetic = false): ChatState {
  const messages = state.messages.filter(m => m.role !== 'thinking');
  if (body.message) messages.push({ id: localId('u'), role: 'user', text: body.message, language: body.language, ...(synthetic ? { synthetic } : {}) });
  messages.push({ id: localId('t'), role: 'thinking', text: '', language: body.language });
  return { ...state, messages: messages.slice(-MAX_MESSAGES) };
}

export function applyResponse(state: ChatState, r: ChatResponse, sentAction?: string): ChatState {
  const messages = state.messages.filter(m => m.role !== 'thinking').map(m =>
    // Once the patient confirms or dismisses, earlier confirmation cards can no longer be pressed.
    (sentAction === 'confirm' || sentAction === 'dismiss') && m.responseType === 'confirmation' ? { ...m, resolved: true } : m);
  messages.push({
    id: r.message_id, role: 'aara', text: r.answer, speech: r.speech, language: r.language, responseType: r.response_type,
    safetyLevel: r.safety_level, records: r.referenced_records, actions: safeActions(r.suggested_actions),
    summaryText: r.symptom?.summary?.text, extraction: r.extraction ?? null,
  });
  const symptom = r.symptom ? r.symptom : state.symptom && state.symptom.status === 'active' && r.response_type !== 'error' ? state.symptom : null;
  return { conversationId: r.conversation_id, messages: messages.slice(-MAX_MESSAGES), symptom };
}

/** A failed request leaves a retry card; typing still works. */
export function failRequest(state: ChatState, body: ChatBody, text: string): ChatState {
  const messages = state.messages.filter(m => m.role !== 'thinking');
  messages.push({ id: localId('e'), role: 'error', text, language: body.language, retry: body });
  return { ...state, messages: messages.slice(-MAX_MESSAGES) };
}

export function retryRequest(state: ChatState, errorId: string): { state: ChatState; body: ChatBody | null } {
  const failed = state.messages.find(m => m.id === errorId && m.role === 'error');
  if (!failed?.retry) return { state, body: null };
  const messages = state.messages.filter(m => m.id !== errorId);
  messages.push({ id: localId('t'), role: 'thinking', text: '', language: failed.retry.language });
  return { state: { ...state, messages }, body: failed.retry };
}

type Turn = { role: 'user' | 'aara'; text: string; language?: string; messageId?: string; speech?: string; responseType?: ChatResponse['response_type'];
  records?: ChatRecord[]; actions?: ChatAction[] };

/** Rebuild the transcript from the server's bounded session memory after a refresh. */
export function restoreChat(session: { conversation_id: string; language: string; turns: Turn[]; symptomConversationId: string | null;
  pendingConfirmation?: boolean } | null): ChatState {
  if (!session) return emptyChat;
  const lastConfirmation = [...session.turns].reverse().find(t => t.responseType === 'confirmation');
  const messages: ChatMessage[] = session.turns.map((t, i) => ({
    id: t.messageId ?? `r-${i}`, role: t.role, text: t.text, language: t.language ?? session.language, speech: t.speech,
    responseType: t.responseType, records: t.records ?? [], actions: safeActions(t.actions),
    resolved: t.responseType === 'confirmation' && (!session.pendingConfirmation || t !== lastConfirmation),
  }));
  const symptom = session.symptomConversationId ? { conversationId: session.symptomConversationId, status: 'active', questionType: null } : null;
  return { conversationId: session.conversation_id, messages: messages.slice(-MAX_MESSAGES), symptom };
}

export function symptomActive(state: ChatState): boolean {
  return state.symptom?.status === 'active';
}

type StorageLike = { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void };
function sessionStore(): StorageLike | null {
  try { return typeof sessionStorage === 'undefined' ? null : sessionStorage; } catch { return null; }
}
export function readChatId(storage: StorageLike | null = sessionStore()): string | null {
  try { const v = storage?.getItem(STORAGE_KEY) ?? null; return v && /^[0-9a-f]{32}$/.test(v) ? v : null; } catch { return null; }
}
export function storeChatId(id: string | null, storage: StorageLike | null = sessionStore()): void {
  try { if (id) storage?.setItem(STORAGE_KEY, id); else storage?.removeItem(STORAGE_KEY); } catch { /* storage blocked: memory lives on the server anyway */ }
}

// --------------------------------------------------------------------------
// Labels
// --------------------------------------------------------------------------

export type ChatStrings = {
  title: string; empty: string; thinking: string; failed: string; retry: string; newConversation: string;
  confirmYes: string; notNow: string; done: string; chooseOne: string; urgent: string; refusal: string;
  medicine: string; appointment: string; saved: string; change: string; prescription: string; replay: string;
  verified: string; patientConfirmed: string; stopped: string; takenToday: string; summaryTitle: string;
  reference: string; reactions: string; warnings: string; openSource: string; revised: string; notAboutYou: string; asPublished: string;
};

const en: ChatStrings = {
  title: 'Conversation', empty: 'Ask about your medicines, your health record, or how you feel.', thinking: 'Aara is thinking…',
  failed: "I couldn't reach Aara just now. Your question wasn't lost.", retry: 'Try again', newConversation: 'New conversation',
  confirmYes: 'Yes, save it', notNow: 'Not now', done: 'Done', chooseOne: 'Choose one:', urgent: 'Urgent safety advice',
  refusal: 'Aara can’t do this', medicine: 'Medicine', appointment: 'Appointment', saved: 'Saved for your clinician',
  change: 'Recorded change', prescription: 'Prescription', replay: 'Play this message', verified: 'Verified sample',
  patientConfirmed: 'Patient-confirmed · not clinician-verified', stopped: 'Stopped', takenToday: '✓ taken today', summaryTitle: 'Saved symptom summary', reference: 'Published medicine information', reactions: 'Commonly reported', warnings: 'Label warnings', openSource: 'Open the source label (DailyMed)', revised: 'Label revised', notAboutYou: 'General published information — not about you, and not proof that a medicine caused anything. Demonstration content pending clinical review.', asPublished: 'Shown in English, as published.',
};
const hi: ChatStrings = {
  title: 'बातचीत', empty: 'अपनी दवाइयों, स्वास्थ्य रिकॉर्ड या अपनी तबीयत के बारे में पूछिए।', thinking: 'आरा सोच रही है…',
  failed: 'अभी आरा तक नहीं पहुँच पाए। आपका सवाल खोया नहीं है।', retry: 'फिर से कोशिश करें', newConversation: 'नई बातचीत',
  confirmYes: 'हाँ, सेव करें', notNow: 'अभी नहीं', done: 'हो गया', chooseOne: 'एक चुनिए:', urgent: 'तुरंत सुरक्षा सलाह',
  refusal: 'आरा यह नहीं कर सकती', medicine: 'दवा', appointment: 'अपॉइंटमेंट', saved: 'डॉक्टर के लिए सेव किया गया',
  change: 'दर्ज बदलाव', prescription: 'पर्चा', replay: 'यह संदेश सुनें', verified: 'सत्यापित नमूना',
  patientConfirmed: 'मरीज़ द्वारा पुष्टि · डॉक्टर द्वारा सत्यापित नहीं', stopped: 'बंद', takenToday: '✓ आज ली गई', summaryTitle: 'सेव किया गया लक्षण सारांश', reference: 'प्रकाशित दवा जानकारी', reactions: 'आम तौर पर बताए गए', warnings: 'लेबल की चेतावनियाँ', openSource: 'स्रोत लेबल खोलें (DailyMed)', revised: 'लेबल संशोधन', notAboutYou: 'प्रकाशित सामान्य जानकारी — आपके बारे में नहीं, और इसका सबूत नहीं कि किसी दवा से कुछ हुआ। डॉक्टर की समीक्षा बाक़ी डेमो सामग्री।', asPublished: 'जैसे प्रकाशित है, अंग्रेज़ी में दिखाया गया।',
};
const ta: ChatStrings = {
  title: 'உரையாடல்', empty: 'உங்கள் மருந்துகள், உடல்நலப் பதிவு அல்லது உடல்நிலை பற்றி கேளுங்கள்.', thinking: 'ஆரா யோசிக்கிறது…',
  failed: 'இப்போது ஆராவை அடைய முடியவில்லை. உங்கள் கேள்வி இழக்கப்படவில்லை.', retry: 'மீண்டும் முயற்சி', newConversation: 'புதிய உரையாடல்',
  confirmYes: 'ஆம், சேமி', notNow: 'இப்போது வேண்டாம்', done: 'முடிந்தது', chooseOne: 'ஒன்றைத் தேர்ந்தெடுங்கள்:', urgent: 'அவசர பாதுகாப்பு ஆலோசனை',
  refusal: 'ஆராவால் இதைச் செய்ய முடியாது', medicine: 'மருந்து', appointment: 'சந்திப்பு', saved: 'மருத்துவருக்காகச் சேமிக்கப்பட்டது',
  change: 'பதிவான மாற்றம்', prescription: 'மருந்துச்சீட்டு', replay: 'இந்தச் செய்தியைக் கேள்', verified: 'சரிபார்க்கப்பட்ட மாதிரி',
  patientConfirmed: 'நோயாளி உறுதிப்படுத்தியது · மருத்துவர் சரிபார்க்கவில்லை', stopped: 'நிறுத்தப்பட்டது', takenToday: '✓ இன்று எடுத்தது', reference: 'வெளியிடப்பட்ட மருந்துத் தகவல்', reactions: 'பொதுவாகப் பதிவானவை', warnings: 'லேபிள் எச்சரிக்கைகள்', openSource: 'மூல லேபிளைத் திற (DailyMed)', revised: 'லேபிள் திருத்தம்', notAboutYou: 'வெளியிடப்பட்ட பொதுத் தகவல் — உங்களைப் பற்றியது அல்ல; ஒரு மருந்தால் ஏதோ நடந்தது என்பதற்கான ஆதாரமும் அல்ல. மருத்துவ மதிப்பாய்வுக்குக் காத்திருக்கும் டெமோ உள்ளடக்கம்.', asPublished: 'வெளியிடப்பட்டபடி ஆங்கிலத்தில் காட்டப்படுகிறது.',
  summaryTitle: 'சேமிக்கப்பட்ட அறிகுறி சுருக்கம்',
};
export const CHAT_STRINGS: Record<Lang, ChatStrings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function chatStrings(lang: string): ChatStrings { return CHAT_STRINGS[lang as Lang] ?? en; }
