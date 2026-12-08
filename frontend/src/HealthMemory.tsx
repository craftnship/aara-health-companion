import React, { useEffect, useState } from 'react';
import type { Lang } from './i18n';
import { formatIsoDate } from './profileUi';
import type { Prescription } from './rxUi';
import {
  SEVERITIES, SUMMARY_SECTIONS, copyText, emptySymptomForm, memoryStrings, symptomPayload, type SummarySection, type SymptomEntry, type SymptomForm, type Timeline,
} from './memoryUi';

type Summary = { text: string; disclaimer: string; generatedAt: string };

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

/** Health Profile additions: prescription updates, the symptom journal, a factual timeline and the consultation summary. */
export function HealthMemory({ language }: { language: Lang }) {
  const m = memoryStrings(language);
  const [rxs, setRxs] = useState<Prescription[]>([]);
  const [symptoms, setSymptoms] = useState<SymptomEntry[]>([]);
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<SymptomForm>(emptySymptomForm);
  const [status, setStatus] = useState('');
  const [urgent, setUrgent] = useState(false);
  const [error, setError] = useState('');
  const [summary, setSummary] = useState<Summary | null>(null);
  const [sections, setSections] = useState<SummarySection[]>([...SUMMARY_SECTIONS]);
  const [copyState, setCopyState] = useState('');
  const [confirmReset, setConfirmReset] = useState(false);

  const load = async () => {
    const [p, s, t] = await Promise.all([getJson<{ prescriptions: Prescription[] }>('/api/prescriptions'),
      getJson<{ entries: SymptomEntry[] }>('/api/symptoms'), getJson<Timeline>('/api/timeline')]);
    setRxs(p.prescriptions.filter(x => x.status === 'activated')); setSymptoms(s.entries); setTimeline(t);
  };
  useEffect(() => { load().catch(() => setError(m.error)); }, []);

  const saveSymptom = async () => {
    const body = symptomPayload(form);
    if (!body) { setStatus(m.needSymptom); return; }
    setError(''); setStatus('');
    try {
      const r = await getJson<{ urgent: unknown }>('/api/symptoms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      setUrgent(Boolean(r.urgent)); setStatus(m.saved); setAdding(false); setForm(emptySymptomForm); await load();
    } catch { setError(m.error); }
  };
  // Patient-reviewed copy (S4-12): the server builds exactly the chosen sections; all are chosen by default (the full summary).
  const preview = (chosen: SummarySection[]) => getJson<Summary>('/api/consultation-summary/preview',
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ include: chosen }) });
  const choose = async (next: SummarySection[]) => {
    setSections(next); setCopyState('');
    if (summary) { try { setSummary(await preview(next)); } catch { setError(m.error); } }
  };
  const prepare = async () => {
    setError(''); setCopyState('');
    try { setSummary(await preview(sections)); } catch { setError(m.error); }
  };

  const field = (k: 'symptom' | 'onsetText' | 'duration' | 'notes', max: number) =>
    <label className="field"><span>{m.fields[k]}</span><input value={form[k]} maxLength={max} aria-label={m.fields[k]}
      onChange={e => setForm({ ...form, [k]: e.target.value })} /></label>;

  return <div className="healthMemory">
    <h2 className="sectionHeading">{m.title}</h2>
    <p className="muted">{m.subtitle}</p>
    {error && <div className="error" role="alert">{error}</div>}

    <section className="card profileCard" aria-labelledby="hm-rx"><h3 id="hm-rx">{m.rxUpdates}</h3>
      {rxs.length === 0 ? <p className="notRecorded">{m.rxUpdatesEmpty}</p> : <ul className="profileList">{rxs.map(p => <li key={p.id}>
        <strong>{p.title}</strong>{p.prescribedDate ? <small> · {formatIsoDate(p.prescribedDate, language)}</small> : null}<br />
        <small>{m.confirmedOn(p.activatedAt ? formatIsoDate(p.activatedAt.slice(0, 10), language) : '—')}</small>
        {p.recordedChanges && <><br /><small>{m.changed((p.recordedChangeNames ?? []).join(', ') || '—')}</small></>}
      </li>)}</ul>}
    </section>

    <section className="card profileCard" aria-labelledby="hm-symptoms"><div className="profileHead"><h3 id="hm-symptoms">{m.symptomsTitle}</h3>
      {!adding && <button className="smallButton" onClick={() => { setAdding(true); setStatus(''); setUrgent(false); }}>{m.addSymptom}</button>}</div>
      {urgent && <div className="error urgentNote" role="alert"><strong>{m.urgentTitle}</strong><p>{m.urgentBody}</p></div>}
      {status && <p className="savedNote" role="status">{status}</p>}
      {adding && <div className="editRow">
        {field('symptom', 80)}
        <label className="field"><span>{m.fields.onsetDate}</span><input type="date" value={form.onsetDate} aria-label={m.fields.onsetDate}
          onChange={e => setForm({ ...form, onsetDate: e.target.value })} /></label>
        {field('onsetText', 120)}{field('duration', 60)}
        <label className="field"><span>{m.fields.severity}</span><select value={form.severity} aria-label={m.fields.severity}
          onChange={e => setForm({ ...form, severity: e.target.value as SymptomForm['severity'] })}>
          {SEVERITIES.map(s => <option key={s} value={s}>{m.severity[s]}</option>)}</select></label>
        {field('notes', 500)}
        <div className="editActions"><button className="primary" onClick={() => void saveSymptom()}>{m.save}</button>
          <button onClick={() => { setAdding(false); setForm(emptySymptomForm); }}>{m.cancel}</button></div>
      </div>}
      {symptoms.length === 0 ? <p className="notRecorded">{m.symptomsEmpty}</p> : <ul className="profileList">{symptoms.map(e => <li key={e.id}>
        <strong>{e.symptom}</strong> <small>· {formatIsoDate(e.createdAt.slice(0, 10), language)} · {e.source === 'conversation' ? m.fromConversation : m.patientReported}</small>
        <dl className="facts compact">
          <dt>{m.fields.onsetDate}</dt><dd>{e.onsetDate ? formatIsoDate(e.onsetDate, language) : e.onsetText ?? m.severity.not_stated}</dd>
          <dt>{m.fields.duration}</dt><dd>{e.duration ?? m.severity.not_stated}</dd>
          <dt>{m.fields.severity}</dt><dd>{m.severity[e.severity]}</dd>
          {e.notes ? <><dt>{m.fields.notes}</dt><dd>{e.notes}</dd></> : null}
        </dl></li>)}</ul>}
    </section>

    <section className="card profileCard" aria-labelledby="hm-timeline"><h3 id="hm-timeline">{m.timelineTitle}</h3>
      <p className="muted">{m.timelineNote}</p>
      {!timeline || timeline.events.length === 0 ? <p className="notRecorded">{m.timelineEmpty}</p>
        : <ol className="timeline">{timeline.events.map((ev, i) => <li key={i} className={`tl-${ev.kind}`}>
          <span className="tlDate">{formatIsoDate(ev.date, language)}</span> <span className="chip">{m.dateTypes[ev.dateType] ?? ev.dateType}</span>
          <span lang="en"> {ev.text}</span>{ev.source ? <small className="muted" lang="en"> — {ev.source}</small> : null}</li>)}</ol>}
      {timeline && timeline.undatedMedicines.length > 0 && <p className="muted"><small>{m.undated}: {timeline.undatedMedicines.map(u => `${u.medicine} ${u.strength}`).join(', ')}</small></p>}
      {language !== 'en-IN' && <p className="muted"><small>{m.englishNote}</small></p>}
    </section>

    <section className="card profileCard" aria-labelledby="hm-summary"><div className="profileHead"><h3 id="hm-summary">{m.summaryTitle}</h3>
      <button className="primary small" onClick={() => void prepare()}>{m.prepareSummary}</button></div>
      {summary && <fieldset className="summarySections noPrint"><legend>{m.chooseSections}</legend>
        <div className="sectionChoices">{SUMMARY_SECTIONS.map(k => <label key={k} className="choice"><input type="checkbox" checked={sections.includes(k)}
          onChange={() => void choose(sections.includes(k) ? sections.filter(x => x !== k) : SUMMARY_SECTIONS.filter(x => x === k || sections.includes(x)))} />
          <span>{m.sections[k]}</span></label>)}</div>
        <div className="editActions"><button className="ghost smallButton" onClick={() => void choose([...SUMMARY_SECTIONS])}>{m.selectAll}</button>
          <button className="ghost smallButton" onClick={() => void choose([])}>{m.selectNone}</button></div>
        <p className="muted small">{m.sectionsHint}</p></fieldset>}
      {summary && <div className="printArea consultSummary">
        <p className="reviewNote" role="note">{m.reviewBeforeSharing}</p>
        <pre lang="en" aria-label={m.summaryTitle}>{summary.text}</pre>
        <div className="editActions noPrint">
          <button className="primary" onClick={() => window.print()}>{m.print}</button>
          <button onClick={async () => setCopyState((await copyText(summary.text, navigator.clipboard)) ? m.copied : m.copyFailed)}>{m.copy}</button>
          <button className="ghost" onClick={() => setSummary(null)}>{m.close}</button>
          {copyState && <span role="status" className="muted">{copyState}</span>}
        </div>
      </div>}
    </section>

    {/* Demo only: a clean synthetic session for a repeatable demonstration (server also requires {confirm: true}). */}
    <p className="profileFooter"><button className="ghost demoOnly" onClick={() => setConfirmReset(true)}>{m.resetAll}</button></p>
    {confirmReset && <div className="overlay"><div className="modal" role="dialog" aria-modal="true" aria-labelledby="reset-all-title">
      <h2 id="reset-all-title">{m.resetAllTitle}</h2><p>{m.resetAllBody}</p>
      <button className="primary" onClick={async () => {
        try {
          await getJson('/api/demo/reset-all', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }) });
          try { sessionStorage.removeItem('aara.chat'); } catch { /* storage blocked */ }
          window.location.reload();
        } catch { setError(m.error); setConfirmReset(false); }
      }}>{m.resetAllConfirm}</button>
      <button onClick={() => setConfirmReset(false)}>{m.cancel}</button>
    </div></div>}
  </div>;
}
