import React, { useEffect, useRef } from 'react';
import { chatStrings, safeActions, type ChatAction, type ChatMessage, type ChatRecord } from './chatUi';

type Props = {
  language: string; messages: ChatMessage[]; busy: boolean; youLabel: string; formatTime: (clock: string) => string;
  onAsk: (text: string) => void; onAction: (action: 'start_symptom_check' | 'confirm' | 'dismiss', actionId?: string) => void;
  onNavigate: (target: 'today' | 'prescriptions' | 'profile') => void; onConfirmDose: (medicineId: string) => void;
  onRetry: (messageId: string) => void; onReplay: (text: string, lang: string) => void;
};

function RecordCard({ r, s, formatTime }: { r: ChatRecord; s: ReturnType<typeof chatStrings>; formatTime: (c: string) => string }) {
  if (r.type === 'medication') {
    const pc = r.details.verification === 'patient_confirmed';
    return <div className="refCard med" aria-label={`${s.medicine}: ${r.label}`}>
      <span className="refKind">💊 {s.medicine}</span><strong>{r.label}</strong>
      {r.details.time && <span className="refTime">{formatTime(r.details.time)}</span>}
      <span className={'chip ' + (pc ? 'rx-patient_confirmed' : 'rx-verified')}>{pc ? s.patientConfirmed : s.verified}</span>
      {r.details.status === 'discontinued' && <span className="chip rx-rejected">{s.stopped}</span>}
      {r.details.confirmedAt && <span className="refTaken">{s.takenToday}</span>}
    </div>;
  }
  if (r.type === 'appointment') return <div className="refCard"><span className="refKind">📅 {s.appointment}</span><strong>{r.label}</strong></div>;
  if (r.type === 'concern') return <div className="refCard saved"><span className="refKind">📝 {s.saved}</span><span>{r.label}</span></div>;
  if (r.type === 'prescription') return <div className="refCard"><span className="refKind">📄 {s.prescription}</span><strong>{r.label}</strong></div>;
  return null;
}

/** The Ask Aara transcript: patient and Aara messages, reference cards, follow-ups, clarifications and confirmations. */
export function ChatPanel(p: Props) {
  const s = chatStrings(p.language);
  const endRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => { endRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' }); }, [p.messages.length]);

  const actionButton = (a: ChatAction, m: ChatMessage) => {
    switch (a.type) {
      case 'ask': return <button key={a.id} className="chipButton" disabled={p.busy} onClick={() => p.onAsk(a.payload.text)}>{a.label}</button>;
      case 'navigate': return <button key={a.id} className="chipButton nav" onClick={() => p.onNavigate(a.payload.target as 'today')}>{a.label} →</button>;
      case 'open_dose_confirmation': return <button key={a.id} className="chipButton" onClick={() => p.onConfirmDose(a.payload.medicine_id)}>✓ {a.label}</button>;
      case 'start_symptom_check': return <button key={a.id} className="chipButton" disabled={p.busy} onClick={() => p.onAction('start_symptom_check')}>{a.label}</button>;
      case 'record_concern': return m.resolved ? null : <span key={a.id} className="confirmRow" role="group" aria-label={a.label}>
        <button className="primary small" disabled={p.busy} onClick={() => p.onAction('confirm', a.id)}>{s.confirmYes}</button>
        <button className="ghost small" disabled={p.busy} onClick={() => p.onAction('dismiss', a.id)}>{s.notNow}</button></span>;
      default: return null;
    }
  };

  return <div className="chat askChat" aria-live="polite" aria-busy={p.busy}>
    {p.messages.length === 0 && <p className="chatEmpty">{s.empty}</p>}
    {p.messages.map(m => {
      if (m.role === 'user') return <div key={m.id} className="bubble patient"><span className="who">{p.youLabel}</span><p lang={m.language}>{m.text}</p></div>;
      if (m.role === 'thinking') return <div key={m.id} className="bubble aara thinking" role="status">
        <span className="dots" aria-hidden="true"><i /><i /><i /></span><span>{s.thinking}</span></div>;
      if (m.role === 'error') return <div key={m.id} className="bubble aara errorBubble" role="alert">
        <p>{s.failed}</p><button className="chipButton" onClick={() => p.onRetry(m.id)}>↻ {s.retry}</button></div>;
      const kind = m.responseType === 'urgent' ? 'urgent' : m.responseType === 'refusal' ? 'refusal' : m.responseType === 'clarification' ? 'clarify'
        : m.responseType === 'confirmation' ? 'confirm' : '';
      const actions = safeActions(m.actions);
      return <div key={m.id} className={'bubble aara ' + kind}>
        <span className="who">Aara{m.responseType === 'urgent' ? ` · ${s.urgent}` : m.responseType === 'refusal' ? ` · ${s.refusal}` : ''}</span>
        <p lang={m.language}>{m.text}</p>
        <button className="replayTurn" onClick={() => p.onReplay(m.speech || m.text, m.language)} aria-label={s.replay}>▶</button>
        {(m.records ?? []).some(r => ['medication', 'appointment', 'concern', 'prescription'].includes(r.type)) &&
          <div className="refCards">{(m.records ?? []).map(r => <RecordCard key={`${r.type}:${r.id}`} r={r} s={s} formatTime={p.formatTime} />)}</div>}
        {m.summaryText && <div className="summaryCard"><div className="label">{s.summaryTitle}</div><pre>{m.summaryText}</pre></div>}
        {actions.length > 0 && <div className="followUps">{m.responseType === 'clarification' && <span className="muted">{s.chooseOne}</span>}
          {actions.map(a => actionButton(a, m))}</div>}
        {m.resolved && m.responseType === 'confirmation' && <span className="muted">{s.done}</span>}
      </div>;
    })}
    <div ref={endRef} />
  </div>;
}
