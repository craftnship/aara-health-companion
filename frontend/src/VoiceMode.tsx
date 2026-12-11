import React, { useEffect, useRef, useState } from 'react';
import { RATE_MAX, RATE_MIN } from './speech';
import { LANGUAGES } from './i18n';
import { statusView, voiceActions, voiceStrings } from './voiceUi';
import type { VoiceSnapshot } from './voiceSession';

type Props = {
  language: string; snapshot: VoiceSnapshot; rate: number; navigatedTo: string | null;
  onStart: () => void; onContinue: () => void; onPause: () => void; onEnd: () => void; onStopSpeaking: () => void; onReplay: () => void;
  onTyping: () => void; onHistory: () => void; onRate: (r: number) => void;
};

/** Dedicated, accessible Voice Mode (large controls, text status labels, no reliance on colour).
 *  AARA-UAT-002: the status and every control live in a compact dock that stays pinned at the top of Ask Aara while the
 *  conversation scrolls, so the patient never has to scroll to find the microphone controls between turns. */
export function VoiceMode(p: Props) {
  const v = voiceStrings(p.language);
  const st = statusView(p.snapshot, v);
  const can = voiceActions(p.snapshot);
  const langLabel = LANGUAGES.find(l => l.code === p.language)?.label ?? p.language;
  const primary = can.start ? { label: v.start, on: p.onStart } : can.continue ? { label: v.continue, on: p.onContinue } : null;
  const dockRef = useRef<HTMLDivElement | null>(null);
  // AARA-UAT-003: during a safety hold (pending confirmation or urgent advice) the dock becomes compact so it never covers
  // the confirmation buttons or the urgent guidance: status + microphone state, Continue and End stay; on narrow or short
  // screens the secondary controls fold behind "More options" (CSS decides when they fold; nothing safety-related folds).
  const reply = p.snapshot.reply;
  const urgent = Boolean(reply && (reply.responseType === 'urgent' || reply.safetyLevel === 'urgent') && p.snapshot.state === 'paused');
  const hold = p.snapshot.state === 'awaiting_confirmation' || (p.snapshot.state === 'paused' && p.snapshot.pauseReason === 'urgent') || urgent;
  const [more, setMore] = useState(false);
  useEffect(() => { if (!hold) setMore(false); }, [hold]);
  // Publish the dock height so "Conversation history" and other in-page jumps land below the pinned dock.
  useEffect(() => {
    const el = dockRef.current; const root = document.documentElement;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const apply = () => root.style.setProperty('--dock-space', `${Math.ceil(el.getBoundingClientRect().height) + 12}px`);
    const ro = new ResizeObserver(apply); ro.observe(el); apply();
    return () => { ro.disconnect(); root.style.removeProperty('--dock-space'); };
  }, []);
  // When Voice Mode opens, bring the dock to the top once so it is pinned with every control on screen (on phones the bottom
  // navigation would otherwise cover its last row). The page is not moved again during the conversation.
  useEffect(() => {
    const el = dockRef.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top;
    if (top > 8 || top < 0) el.scrollIntoView?.({ block: 'start' });
  }, []);
  return <>
    <div className={`voiceDock${hold ? ' hold' : ''}${urgent ? ' urgentHold' : ''}${more ? ' moreOpen' : ''}`} ref={dockRef} role="region" aria-label={`${v.title} · Aara`}>
      <div className="voiceHead">
        <h3 id="voice-title">{v.title} · Aara</h3>
        <span className="voiceLang">{v.language}: <strong lang={p.language}>{langLabel}</strong></span>
      </div>
      <div className={`voiceStatus tone-${st.tone}`} role="status" aria-live="polite" data-testid="voice-status">
        <span className="voiceIcon" aria-hidden="true">{st.icon}</span>
        <strong>{st.label}</strong>
        <span className={`micBadge ${p.snapshot.micActive ? 'on' : 'off'}`}>{p.snapshot.micActive ? `🎙 ${v.micOn}` : v.micOff}</span>
        {st.detail && <p className="voiceDetail">{st.detail}</p>}
        {p.snapshot.notice && <p className="voiceDetail">{v.notices[p.snapshot.notice]}</p>}
        {p.navigatedTo && <p className="voiceDetail">{v.navigated(p.navigatedTo)}</p>}
      </div>
      {primary && !hold && <button className="voicePrimary" onClick={primary.on}>{primary.label}</button>}
      {hold && <div className="voiceHoldRow">
        {primary && <button className="voicePrimary" onClick={primary.on}>{primary.label}</button>}
        <button className="voiceMore" aria-expanded={more} aria-controls="voice-secondary" aria-label={`${more ? v.fewer : v.more}: ${v.replay}, ${v.typing}, ${v.history}`}
          onClick={() => setMore(m => !m)}>{more ? `▴ ${v.fewer}` : `▾ ${v.more}`}</button>
        {can.end && <button className="ghost voiceEnd" onClick={p.onEnd}>{v.end}</button>}
      </div>}
      {/* Urgent safety guidance is repeated inside the pinned dock so it can never be covered or scrolled out of sight. */}
      {urgent && reply && <p className="voiceUrgent" role="alert" tabIndex={0} lang={reply.language} data-testid="voice-urgent">{reply.text}</p>}
      <div className="voiceControls" id="voice-secondary">
        {can.pause && <button onClick={p.onPause}>⏸ {v.pauseListening}</button>}
        {can.stopSpeaking && <button onClick={p.onStopSpeaking}>■ {v.stopSpeaking}</button>}
        {can.replay && <button onClick={p.onReplay}>▶ {v.replay}</button>}
        <button onClick={p.onTyping}>⌨ {v.typing}</button>
        <button onClick={p.onHistory}>☰ {v.history}</button>
        {can.end && !hold && <button className="ghost" onClick={p.onEnd}>{v.end}</button>}
      </div>
    </div>
    <section className="voiceMode card" aria-labelledby="voice-title" data-state={p.snapshot.state}>
      <p className="muted">{v.subtitle}</p>
      {(p.snapshot.transcript || p.snapshot.pendingText) && <div className="voiceHeard"><span className="who">{v.heard}</span>
        <p lang={p.language} data-testid="voice-transcript">{p.snapshot.transcript || p.snapshot.pendingText}</p></div>}
      {p.snapshot.reply && <div className={`voiceAnswer ${p.snapshot.reply.responseType === 'urgent' ? 'urgent' : ''}`}>
        <span className="who">{v.answer}</span><p lang={p.snapshot.reply.language} data-testid="voice-answer">{p.snapshot.reply.text}</p></div>}
      <label className="field voiceRate"><span>{v.rate}</span>
        <span className="rateRow"><small>{v.slower}</small>
          <input type="range" min={RATE_MIN} max={RATE_MAX} step={0.05} value={p.rate} aria-label={v.rate}
            onChange={e => p.onRate(Number(e.target.value))} /><small>{v.faster}</small></span></label>
      <p className="voicePrivacy">{v.privacy}</p>
    </section>
  </>;
}
