import React, { useEffect, useRef } from 'react';
import { chatStrings, safeActions, type ChatAction, type ChatMessage, type ChatRecord } from './chatUi';
import { extractionBadge, symptomAiStrings, type ReviewItem } from './symptomAiUi';

/** EXPERIMENTAL: the extracted details the patient reviews before the save question is answered. */
export type ReviewProps = { messageId: string; items: ReviewItem[]; excluded: string[] };

type Props = {
  language: string; messages: ChatMessage[]; busy: boolean; youLabel: string; formatTime: (clock: string) => string;
  onAsk: (text: string) => void; onAction: (action: 'start_symptom_check' | 'confirm' | 'dismiss', actionId?: string) => void;
  onNavigate: (target: 'today' | 'prescriptions' | 'profile') => void; onConfirmDose: (medicineId: string) => void;
  onRetry: (messageId: string) => void; onReplay: (text: string, lang: string) => void;
  experimental?: boolean; review?: ReviewProps | null;
  onToggleReview?: (id: string) => void; onExcludeAll?: () => void; onSaveAnswer?: (save: boolean) => void;
};

function ReviewCard({ r, p }: { r: ReviewProps; p: Props }) {
  const x = symptomAiStrings(p.language);
  return <div className="reviewCard" role="group" aria-labelledby="review-title" data-testid="review-card">
    <div className="label" id="review-title">{x.reviewTitle}</div>
    <p className="muted">{x.reviewHelp}</p>
    <ul>{r.items.map(i => <li key={i.id}>
      <label className={i.removable ? '' : 'fixed'}>
        <input type="checkbox" checked={!r.excluded.includes(i.id)} disabled={!i.removable || p.busy}
          onChange={() => p.onToggleReview?.(i.id)} aria-describedby={i.removable ? undefined : `fixed-${i.id}`} />
        <span className="reviewLabel">{i.label}:</span> <q lang={p.language}>{i.text}</q>
      </label>
      {!i.removable && <small className="muted" id={`fixed-${i.id}`}> ({x.fixed})</small>}
    </li>)}</ul>
    {r.items.some(i => i.removable) && <button className="ghost small" disabled={p.busy} onClick={() => p.onExcludeAll?.()}>{x.removeAll}</button>}
    <span className="confirmRow" role="group" aria-label={x.reviewTitle}>
      <button className="primary small" disabled={p.busy} onClick={() => p.onSaveAnswer?.(true)}>{x.save}</button>
      <button className="ghost small" disabled={p.busy} onClick={() => p.onSaveAnswer?.(false)}>{x.dontSave}</button>
    </span>
  </div>;
}

function RecordCard({ r, s, formatTime, language }: { r: ChatRecord; s: ReturnType<typeof chatStrings>; formatTime: (c: string) => string; language: string }) {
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
  if (r.type === 'medicine_reference') {
    const d = r.details;
    const url = d.url && /^https:\/\/dailymed\.nlm\.nih\.gov\//.test(d.url) ? d.url : null;   // only the curated source domain is linked
    return <div className="refCard reference" aria-label={`${s.reference}: ${d.medicine ?? ''}`}>
      <span className="refKind">📚 {s.reference}</span><strong>{d.medicine}</strong>
      <small>{r.label}{d.revised ? ` · ${s.revised} ${d.revised}` : ''}</small>
      <small className="muted">{d.market}{d.formulationNote ? ` ${d.formulationNote}` : ''}</small>
      {d.reactions && <div lang="en"><span className="muted">{s.reactions}:</span> {d.reactions}</div>}
      {d.warnings && <details lang="en"><summary>{s.warnings}</summary><ul>{d.warnings.split('; ').map(w => <li key={w}>{w}</li>)}</ul></details>}
      {language !== 'en-IN' && <small className="muted">{s.asPublished}</small>}
      {url && <a href={url} target="_blank" rel="noopener noreferrer">{s.openSource} ↗</a>}
      <small className="refNote">{s.notAboutYou}</small>
    </div>;
  }
  return null;
}

/** Bring the newest confirmation buttons (or urgent message) in the transcript fully into view, once layout has settled.
 *  Scroll margins keep it below the pinned Voice Mode dock and above the bottom navigation. Returns a cancel function. */
export function revealLatestSafety(delayMs = 60): () => void {
  const raf = typeof requestAnimationFrame === 'function' ? requestAnimationFrame : (f: () => void) => setTimeout(f, 16);
  let cancelled = false;
  const timer = setTimeout(() => raf(() => {
    if (cancelled || typeof document === 'undefined') return;
    const box = document.querySelector('.askChat');
    const bubbles = box?.querySelectorAll('.bubble.aara');
    const bubble = bubbles?.[bubbles.length - 1] as HTMLElement | undefined;
    if (!bubble || !(bubble.classList.contains('confirm') || bubble.classList.contains('urgent'))) return;
    const target = (bubble.querySelector('.confirmRow') as HTMLElement | null) ?? bubble;
    target.scrollIntoView?.({ block: 'nearest', behavior: 'auto' });
  }), delayMs);
  return () => { cancelled = true; clearTimeout(timer); };
}

/** The Ask Aara transcript: patient and Aara messages, reference cards, follow-ups, clarifications and confirmations. */
export function ChatPanel(p: Props) {
  const s = chatStrings(p.language);
  // AARA-UAT-002: keep the newest message visible by scrolling ONLY the transcript box. scrollIntoView() also scrolled the
  // whole page on every turn, pushing the Voice Mode controls off-screen.
  const boxRef = useRef<HTMLDivElement | null>(null);
  const last = p.messages[p.messages.length - 1];
  // Runs when a message is added AND when the "thinking" placeholder is replaced by the answer (same count, new last message).
  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const reduce = typeof matchMedia === 'function' && (matchMedia('(prefers-reduced-motion: reduce)').matches
      || document.documentElement.classList.contains('reduce-motion'));
    const safety = Boolean(last && last.role === 'aara' && (last.responseType === 'confirmation' || last.responseType === 'urgent'
      || p.review?.messageId === last.id));
    if (typeof box.scrollTo === 'function') box.scrollTo({ top: box.scrollHeight, behavior: reduce || safety ? 'auto' : 'smooth' });
    else box.scrollTop = box.scrollHeight;
    // A confirmation request or urgent safety advice must never sit out of sight: bring its buttons (or, for urgent advice,
    // the message) into view once. Scroll margins keep it below the pinned Voice Mode controls and above the bottom bar.
    if (!safety) return;
    return revealLatestSafety();
  }, [p.messages.length, last?.id, last?.role]);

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

  return <div className="chat askChat" aria-live="polite" aria-busy={p.busy} ref={boxRef}>
    {p.messages.length === 0 && <p className="chatEmpty">{s.empty}</p>}
    {p.messages.map(m => {
      if (m.role === 'user') return <div key={m.id} className="bubble patient"><span className="who">{p.youLabel}</span>
        {m.synthetic && <span className="provBadge synthetic" data-testid="synthetic-tag">{symptomAiStrings(p.language).syntheticTag}</span>}
        <p lang={m.language}>{m.text}</p></div>;
      if (m.role === 'thinking') return <div key={m.id} className="bubble aara thinking" role="status">
        <span className="dots" aria-hidden="true"><i /><i /><i /></span>
        <span>{p.experimental ? symptomAiStrings(p.language).thinking : s.thinking}</span></div>;
      if (m.role === 'error') return <div key={m.id} className="bubble aara errorBubble" role="alert">
        <p>{s.failed}</p><button className="chipButton" onClick={() => p.onRetry(m.id)}>↻ {s.retry}</button></div>;
      const kind = m.responseType === 'urgent' ? 'urgent' : m.responseType === 'refusal' ? 'refusal' : m.responseType === 'clarification' ? 'clarify'
        : m.responseType === 'confirmation' ? 'confirm' : '';
      const actions = safeActions(m.actions);
      const badge = extractionBadge(m.extraction, p.language);
      const review = p.review && p.review.messageId === m.id ? p.review : null;
      return <div key={m.id} className={'bubble aara ' + kind + (review && !kind ? ' confirm' : '')}>
        <span className="who">Aara{m.responseType === 'urgent' ? ` · ${s.urgent}` : m.responseType === 'refusal' ? ` · ${s.refusal}` : ''}</span>
        {badge && <span className={'provBadge ' + badge.tone} data-testid="extraction-badge" data-provider={m.extraction?.provider}>{badge.label}</span>}
        <p lang={m.language}>{m.text}</p>
        <button className="replayTurn" onClick={() => p.onReplay(m.speech || m.text, m.language)} aria-label={s.replay}>▶</button>
        {(m.records ?? []).some(r => ['medication', 'appointment', 'concern', 'prescription', 'medicine_reference'].includes(r.type)) &&
          <div className="refCards">{(m.records ?? []).map(r => <RecordCard key={`${r.type}:${r.id}`} r={r} s={s} formatTime={p.formatTime} language={p.language} />)}</div>}
        {m.summaryText && <div className="summaryCard"><div className="label">{s.summaryTitle}</div><pre>{m.summaryText}</pre></div>}
        {actions.length > 0 && <div className="followUps">{m.responseType === 'clarification' && <span className="muted">{s.chooseOne}</span>}
          {actions.map(a => actionButton(a, m))}</div>}
        {review && <ReviewCard r={review} p={p} />}
        {m.resolved && m.responseType === 'confirmation' && <span className="muted">{s.done}</span>}
      </div>;
    })}
  </div>;
}
