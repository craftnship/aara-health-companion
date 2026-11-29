// Pure conversation-state helpers for the Aara UI (unit tested with `node --test`).
import { strings } from './i18n.ts';

export type Turn = { role: 'patient' | 'aara'; text: string; speech?: string; questionType: string | null; at: string; language?: string | null };
export type ConversationStatus = 'active' | 'completed' | 'escalated' | 'cancelled';
export type Conversation = {
  id: string; symptom: string | null; stage: string; status: ConversationStatus;
  safetyFlags: string[]; safetyLevel: string; turns: Turn[]; summarySaved: boolean;
};
export type Summary = { text: string; createdAt: string; safetyLevel: string };
export type Answer = {
  intent: string; reply: string; speech?: string; language: string; safety: string; mode: string; source: string;
  conversationId?: string | null; conversationStatus?: string | null; questionType?: string | null;
  safetyLevel?: string; requiresUserResponse?: boolean; conversation?: Conversation; summary?: Summary | null;
};
export type View = { conversation: Conversation | null; summary: Summary | null; standalone: Answer | null };

export const emptyView: View = { conversation: null, summary: null, standalone: null };

/** Patient-facing label for a response. Internal intent names such as "unknown" are never shown. */
export function answerLabel(answer: Pick<Answer, 'intent' | 'conversationId' | 'safetyLevel' | 'safety'>, lang = 'en-IN'): string {
  const l = strings(lang).labels;
  if (answer.safetyLevel === 'urgent' || answer.safety === 'urgent' || answer.intent === 'urgent') return l.urgent;
  if (answer.conversationId) return l.health;
  switch (answer.intent) {
    case 'next_medication': return l.medicine;
    case 'medication_list': return l.list;
    case 'confirm_request': return l.dose;
    case 'medication_safety': return l.safety;
    default: return answer.intent.startsWith('profile_') ? l.profile : l.health;
  }
}

export function isActive(conversation: Conversation | null): conversation is Conversation {
  return conversation?.status === 'active';
}

/** Body for POST /api/ask: an active conversation's id is always attached so replies keep their context. */
export function askBody(text: string, language: string, conversation: Conversation | null) {
  return { text, language, conversationId: isActive(conversation) ? conversation.id : null };
}

/**
 * Apply an /api/ask (or conversation control) response to the view.
 * Conversation responses replace the chat with the server's copy and hide any old stand-alone answer;
 * stand-alone answers (e.g. medication) keep a finished conversation visible above them.
 */
export function applyAnswer(view: View, data: Answer): View {
  if (data.conversationId && data.conversation) {
    const sameConversation = view.conversation?.id === data.conversation.id;
    return {
      conversation: data.conversation,
      summary: data.summary ?? (sameConversation ? view.summary : null),
      standalone: null,
    };
  }
  return { ...view, standalone: data };
}

/** Restore after a page refresh from GET /api/conversations/active. */
export function restoreView(view: View, active: { conversation: Conversation | null } | null): View {
  if (!active?.conversation || view.conversation) return view;
  return { ...view, conversation: active.conversation };
}
