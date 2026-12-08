import React from 'react';
import { RATE_MAX, RATE_MIN } from './speech';
import { LANGUAGES } from './i18n';
import { statusView, voiceActions, voiceStrings } from './voiceUi';
import type { VoiceSnapshot } from './voiceSession';

type Props = {
  language: string; snapshot: VoiceSnapshot; rate: number; navigatedTo: string | null;
  onStart: () => void; onContinue: () => void; onEnd: () => void; onStopSpeaking: () => void; onReplay: () => void;
  onTyping: () => void; onHistory: () => void; onRate: (r: number) => void;
};

/** Dedicated, accessible Voice Mode panel (large controls, text status labels, no reliance on colour). */
export function VoiceMode(p: Props) {
  const v = voiceStrings(p.language);
  const st = statusView(p.snapshot, v);
  const can = voiceActions(p.snapshot);
  const langLabel = LANGUAGES.find(l => l.code === p.language)?.label ?? p.language;
  const primary = can.start ? { label: v.start, on: p.onStart } : can.continue ? { label: v.continue, on: p.onContinue } : null;
  return <section className="voiceMode card" aria-labelledby="voice-title" data-state={p.snapshot.state}>
    <div className="voiceHead">
      <h3 id="voice-title">{v.title} · Aara</h3>
      <span className="voiceLang">{v.language}: <strong lang={p.language}>{langLabel}</strong></span>
    </div>
    <p className="muted">{v.subtitle}</p>
    <div className={`voiceStatus tone-${st.tone}`} role="status" aria-live="polite" data-testid="voice-status">
      <span className="voiceIcon" aria-hidden="true">{st.icon}</span>
      <strong>{st.label}</strong>
      <span className={`micBadge ${p.snapshot.micActive ? 'on' : 'off'}`}>{p.snapshot.micActive ? `🎙 ${v.micOn}` : v.micOff}</span>
      {st.detail && <p className="voiceDetail">{st.detail}</p>}
      {p.snapshot.notice && <p className="voiceDetail">{v.notices[p.snapshot.notice]}</p>}
      {p.navigatedTo && <p className="voiceDetail">{v.navigated(p.navigatedTo)}</p>}
    </div>
    {primary && <button className="voicePrimary" onClick={primary.on}>{primary.label}</button>}
    {(p.snapshot.transcript || p.snapshot.pendingText) && <div className="voiceHeard"><span className="who">{v.heard}</span>
      <p lang={p.language} data-testid="voice-transcript">{p.snapshot.transcript || p.snapshot.pendingText}</p></div>}
    {p.snapshot.reply && <div className={`voiceAnswer ${p.snapshot.reply.responseType === 'urgent' ? 'urgent' : ''}`}>
      <span className="who">{v.answer}</span><p lang={p.snapshot.reply.language} data-testid="voice-answer">{p.snapshot.reply.text}</p></div>}
    <div className="voiceControls">
      {can.stopSpeaking && <button onClick={p.onStopSpeaking}>■ {v.stopSpeaking}</button>}
      {can.replay && <button onClick={p.onReplay}>▶ {v.replay}</button>}
      <button onClick={p.onTyping}>⌨ {v.typing}</button>
      <button onClick={p.onHistory}>☰ {v.history}</button>
      {can.end && <button className="ghost" onClick={p.onEnd}>{v.end}</button>}
    </div>
    <label className="field voiceRate"><span>{v.rate}</span>
      <span className="rateRow"><small>{v.slower}</small>
        <input type="range" min={RATE_MIN} max={RATE_MAX} step={0.05} value={p.rate} aria-label={v.rate}
          onChange={e => p.onRate(Number(e.target.value))} /><small>{v.faster}</small></span></label>
    <p className="voicePrivacy">{v.privacy}</p>
  </section>;
}
