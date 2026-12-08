import React, { useEffect, useRef, useState } from 'react';
import { ActivationDialog } from './ActivationDialog';
import { useDialog } from './modal';
import type { Lang } from './i18n';
import {
  ACCEPT_ATTR, blockerText, contentTypeFor, editPayload, fileSize, rxStrings, uploadUrl, validateFile,
  type Plan, type Prescription, type RxItem, type RxStrings, type Values,
} from './rxUi';
import { DETAIL_KEYS, eventLabel, extractedHint, extractionMessage, kindLabels, reviewStrings, type ReviewStrings } from './rxReviewUi';
import { formatIsoDate } from './profileUi';

type ActiveMed = { id: string; name: string; strength: string; time: string };
type Props = { language: Lang; onScheduleChanged: () => void; onOpenToday: () => void; uploadsEnabled?: boolean; onSpeak?: (text: string, lang: string) => void };
type Dialog = null | 'activate' | 'reject' | 'reset';
const EDIT_FIELDS = ['name', 'strength', 'time', 'instruction', 'dose', 'frequency', 'duration'] as const;

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  const body = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(typeof body?.detail === 'string' ? body.detail : String(r.status)), { status: r.status });
  return body as T;
}
const json = (method: string, body: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

function Chip({ kind, children }: { kind: string; children: React.ReactNode }) {
  return <span className={`chip rx-${kind}`}>{children}</span>;
}

function ValueLine({ v, s }: { v: Values; s: RxStrings }) {
  const part = (x: string | null | undefined) => x ?? <em className="notRecorded">{s.notRecorded}</em>;
  return <span>{part(v.name)} · {part(v.strength)} · {part(v.time)} · {part(v.instruction)}{v.dose ? ` · ${v.dose}` : ''}{v.frequency ? ` · ${v.frequency}` : ''}</span>;
}

export function PrescriptionScreen({ language, onScheduleChanged, onOpenToday, uploadsEnabled = true, onSpeak }: Props) {
  const s = rxStrings(language);
  const r2 = reviewStrings(language);
  const [list, setList] = useState<Prescription[] | null>(null);
  const [current, setCurrent] = useState<Prescription | null>(null);
  const [meds, setMeds] = useState<ActiveMed[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [ack, setAck] = useState(false);
  const [clinicianAck, setClinicianAck] = useState(false);
  const [notice, setNotice] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [meta, setMeta] = useState({ prescribedDate: '', clinicianName: '', clinicianRegistration: '' });
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [readout, setReadout] = useState('');
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const closeDialog = () => { setDialog(null); setAck(false); setClinicianAck(false); };
  useDialog(dialogRef, dialog !== null, closeDialog);

  const loadList = () => call<{ prescriptions: Prescription[] }>('/api/prescriptions').then(d => setList(d.prescriptions));
  const loadMeds = () => call<{ medications: ActiveMed[] }>('/api/medications').then(d => setMeds(d.medications));
  useEffect(() => { loadList().catch(() => setError(s.errorGeneric)); loadMeds().catch(() => {}); }, []);

  const run = async (fn: () => Promise<void>) => {
    setError(''); setBusy(true);
    try { await fn(); } catch (e) { setError((e as { status?: number }).status === 409 ? s.stale : s.errorGeneric); } finally { setBusy(false); }
  };
  const open = (id: string) => run(async () => { setNotice(''); setEditing(null); setReadout(''); setCurrent(await call<Prescription>(`/api/prescriptions/${id}`)); });
  const refreshCurrent = async () => { if (current) setCurrent(await call<Prescription>(`/api/prescriptions/${current.id}`)); };

  // The bundled synthetic PDF goes through the same server-side reading and review pipeline as an upload.
  const trySample = () => run(async () => {
    setProcessing(true);
    try { const d = await call<{ prescription: Prescription }>('/api/prescriptions/sample', { method: 'POST' }); setCurrent(d.prescription); await loadList(); }
    finally { setProcessing(false); }
  });
  const doUpload = async () => {
    const problem = validateFile(file);
    if (problem) { setError(s.uploadError[problem]); return; }
    setError(''); setBusy(true); setProcessing(true);
    try {
      const d = await call<{ prescription: Prescription }>(uploadUrl(file!, meta), { method: 'POST', headers: { 'Content-Type': contentTypeFor(file!) }, body: file });
      setFile(null); setMeta({ prescribedDate: '', clinicianName: '', clinicianRegistration: '' }); setCurrent(d.prescription); await loadList();
    } catch { setError(s.uploadError.server); } finally { setBusy(false); setProcessing(false); }
  };
  const decide = (item: RxItem, decision: string) => run(async () => {
    setCurrent(await call<Prescription>(`/api/prescriptions/${current!.id}/items/${item.id}`, json('PUT', { decision })));
  });
  const startEdit = (item: RxItem) => {
    setEditing(item.id);
    setForm({ action: item.action, targetMedicineId: item.targetMedicineId ?? '', name: item.name ?? '', strength: item.strength ?? '',
      time: item.time ?? '', instruction: item.instruction ?? '', dose: item.dose ?? '', frequency: item.frequency ?? '', duration: item.duration ?? '' });
  };
  const saveEdit = (itemId: string | null) => run(async () => {
    const url = itemId ? `/api/prescriptions/${current!.id}/items/${itemId}` : `/api/prescriptions/${current!.id}/items`;
    setCurrent(await call<Prescription>(url, json(itemId ? 'PUT' : 'POST', editPayload(form))));
    setEditing(null);
  });

  const activate = () => run(async () => {
    try {
      await call(`/api/prescriptions/${current!.id}/activate`, json('POST', { confirm: true, planToken: current!.plan!.planToken, acknowledgeClinicianConfirmation: clinicianAck }));
      setDialog(null); setAck(false); setClinicianAck(false); setNotice(s.activated); await refreshCurrent(); await loadList(); await loadMeds(); onScheduleChanged();
    } catch (e) { setDialog(null); setAck(false); setClinicianAck(false); await refreshCurrent(); throw e; }
  });
  const rejectRx = () => run(async () => {
    setCurrent(await call<Prescription>(`/api/prescriptions/${current!.id}/reject`, json('POST', { confirm: true }))); setDialog(null); await loadList();
  });
  const resetDemo = () => run(async () => {
    await call('/api/demo/reset-medications', json('POST', { confirm: true }));
    setDialog(null); setCurrent(null); setNotice(''); await loadList(); await loadMeds(); onScheduleChanged();
  });

  // Spoken assistance (Sprint 3): read-only text from the server, shown on screen and spoken. Never confirms anything.
  const readAloud = (kind: 'read' | 'changes' | 'fields') => run(async () => {
    const d = await call<{ text: string }>(`/api/prescriptions/${current!.id}/readout?language=${encodeURIComponent(language)}&kind=${kind}`);
    setReadout(d.text);
    onSpeak?.(d.text, language);
  });
  const medName = (id: string | null) => meds.find(m => m.id === id)?.name ?? id ?? '—';
  const fieldLabel = (k: string) => (k in s.fields ? s.fields[k as keyof RxStrings['fields']] : r2.fields[k as keyof ReviewStrings['fields']]);

  const itemEditor = (itemId: string | null) => <div className="editRow rxEditor">
    <label className="field"><span>{s.fields.action}</span>
      <select value={form.action ?? 'add'} onChange={e => setForm({ ...form, action: e.target.value })} aria-label={s.fields.action}>
        {(['add', 'update', 'discontinue'] as const).map(a => <option key={a} value={a}>{s.action[a]}</option>)}</select></label>
    {form.action !== 'add' && <label className="field"><span>{s.fields.target}</span>
      <select value={form.targetMedicineId ?? ''} onChange={e => setForm({ ...form, targetMedicineId: e.target.value })} aria-label={s.fields.target}>
        <option value="">{s.selectMedicine}</option>{meds.map(m => <option key={m.id} value={m.id}>{m.name} {m.strength}</option>)}</select></label>}
    {EDIT_FIELDS.map(k => <label className="field" key={k}><span>{fieldLabel(k)}</span>
      <input type={k === 'time' ? 'time' : 'text'} value={form[k] ?? ''} onChange={e => setForm({ ...form, [k]: e.target.value })} aria-label={fieldLabel(k)} /></label>)}
    <div className="editActions"><button className="primary" disabled={busy} onClick={() => void saveEdit(itemId)}>{s.save}</button>
      <button onClick={() => setEditing(null)}>{s.cancel}</button></div>
  </div>;

  const planPanel = (plan: Plan, items: RxItem[]) => <section className="card rxPlan" aria-labelledby="rx-plan-title">
    <h3 id="rx-plan-title">{s.planTitle}</h3>
    {(plan.classifications ?? []).length > 0 && <ul className="rxClasses" aria-label={s.planTitle}>{plan.classifications!.map(c =>
      <li key={c.itemId}><strong>{c.name ?? '—'}</strong> {kindLabels(c.kinds, r2).map(k => <Chip key={k} kind="class">{k}</Chip>)}</li>)}</ul>}
    {plan.blockers.length > 0 && <div className="rxBlockers" role="status"><strong>{s.blockersTitle}</strong>
      <ul>{plan.blockers.map((b, i) => <li key={i}>{blockerText(b, items, s)}</li>)}</ul></div>}
    <div className="rxPlanGrid">
      <div><h4>{s.additions}</h4>{plan.additions.length ? <ul>{plan.additions.map(a => <li key={a.itemId}><ValueLine v={a.after} s={s} /></li>)}</ul> : <p className="muted">{s.none}</p>}</div>
      <div><h4>{s.updates}</h4>{plan.updates.length ? <ul>{plan.updates.map(u => <li key={u.itemId}>
        <div><small>{s.before}:</small> <ValueLine v={u.before} s={s} /></div><div><small>{s.after}:</small> <ValueLine v={u.after} s={s} /></div>
        {(u.newlyRecorded ?? []).length > 0 && <small className="muted">{r2.newlyRecorded}: {u.newlyRecorded!.map(fieldLabel).join(', ')}</small>}</li>)}</ul>
        : <p className="muted">{s.none}</p>}</div>
      <div><h4>{s.discontinuations}</h4>{plan.discontinuations.length ? <ul>{plan.discontinuations.map(d => <li key={d.itemId}><ValueLine v={d.before} s={s} /></li>)}</ul>
        : <p className="muted">{s.none}</p>}</div>
      <div><h4>{s.unchanged}</h4><p className="muted">{s.unchangedHint}</p>{plan.unchanged.length ? <ul>{plan.unchanged.map(u => <li key={u.id}><ValueLine v={u} s={s} />
        {(plan.confirmedUnchanged ?? []).some(c => c.medicineId === u.id) && <small className="muted"> — {r2.sameAsSchedule}</small>}</li>)}</ul>
        : <p className="muted">{s.none}</p>}</div>
    </div>
    {plan.rejected.length > 0 && <p className="muted">{s.rejectedLines}: {plan.rejected.map(r => r.name ?? '—').join(', ')}</p>}
    <div className="editActions">
      <button className="primary" disabled={!plan.canActivate || busy} onClick={() => { setAck(false); setClinicianAck(false); setDialog('activate'); }}>{s.activate}</button>
      <button className="danger" disabled={busy} onClick={() => setDialog('reject')}>{s.rejectRx}</button>
    </div>
  </section>;

  const warning = (rx: Prescription) => rx.kind === 'sample'
    ? <div className="demoWarning" role="alert"><strong>{r2.sampleWarningTitle}</strong><p>{r2.sampleWarningBody}</p></div>
    : <div className="demoWarning" role="alert"><strong>{s.demoWarningTitle}</strong><p>{s.demoWarningBody}</p></div>;

  const fieldValue = (item: RxItem, k: 'name' | 'strength' | 'time' | 'instruction' | typeof DETAIL_KEYS[number]) => {
    const v = (item as unknown as Record<string, string | null | undefined>)[k];
    const hint = item.extracted ? extractedHint({ extracted: item.extracted, correctedFields: item.correctedFields ?? [] }, k, r2, s.notRecorded) : null;
    return <>{v ?? ((item.missing.includes(k)) ? <span className="missingBadge">{s.missing}</span> : <em className="notRecorded">{s.notRecorded}</em>)}
      {hint && <small className="corrected"> ({r2.correctedBadge} · {hint})</small>}</>;
  };

  const detail = (rx: Prescription) => <div className="rxDetail">
    <button className="ghost" onClick={() => { setCurrent(null); setNotice(''); void loadList(); }}>{s.back}</button>
    {rx.synthetic && warning(rx)}
    <section className="card">
      <div className="profileHead"><h3>{rx.title}</h3><span>
        {rx.synthetic && <Chip kind="demo">{s.demoBadge}</Chip>} <Chip kind={rx.status}>{s.status[rx.status]}</Chip> <Chip kind={rx.verification}>{s.verification[rx.verification]}</Chip>
        {rx.extraction?.status && <> <Chip kind={`x-${rx.extraction.status}`}>{r2.status[rx.extraction.status]}</Chip></>}</span></div>
      <dl className="facts">
        <dt>{s.prescribedDate}</dt><dd>{rx.prescribedDate ? formatIsoDate(rx.prescribedDate, language) : <em className="notRecorded">{s.notRecorded}</em>}</dd>
        <dt>{s.clinicianName}</dt><dd>{rx.clinicianName ?? <em className="notRecorded">{s.notRecorded}</em>}</dd>
        <dt>{s.clinicianRegistration}</dt><dd>{rx.clinicianRegistration ?? <em className="notRecorded">{s.notRecorded}</em>}</dd>
        <dt>{s.source}</dt><dd>{rx.file ? <a href={`/api/prescriptions/${rx.id}/file`} target="_blank" rel="noopener noreferrer">{r2.openDocument}: {rx.file.name} ({fileSize(rx.file.sizeBytes)})</a> : s.noDocument}</dd>
      </dl>
      {extractionMessage(rx.extraction, r2) && <p className="rxExtractionNote" role="status">{extractionMessage(rx.extraction, r2)}</p>}
      {rx.file && rx.file.contentType.startsWith('image/') && <img className="rxPreview" src={`/api/prescriptions/${rx.id}/file`} alt={r2.openDocument} />}
      {(rx.pages ?? []).length > 0 && <details className="rxText"><summary>{r2.documentText}</summary>
        {rx.pages!.map(pg => <div key={pg.page}><small>{r2.page(pg.page)}</small><pre lang="en">{pg.text}</pre></div>)}</details>}
      <p className="rxHelp">{s.verificationHelp}</p>
    </section>
    {notice && <div className="savedNote" role="status">{notice} <button className="smallButton" onClick={onOpenToday}>→</button></div>}
    <section className="card rxListen" aria-labelledby="rx-listen-title"><h3 id="rx-listen-title">{r2.readAloudTitle}</h3>
      <div className="editActions">
        <button disabled={busy} onClick={() => void readAloud('read')}>{r2.readAloud}</button>
        <button disabled={busy} onClick={() => void readAloud('changes')}>{r2.readChanges}</button>
        <button disabled={busy} onClick={() => void readAloud('fields')}>{r2.readFields}</button>
      </div>
      <p className="muted"><small>{r2.voiceCannotConfirm}</small></p>
      {readout && <p className="rxReadout" role="status" lang={language}>{readout}</p>}
    </section>

    <section className="card"><h3>{s.reviewTitle}</h3>
      {rx.extraction?.status === 'extracted' && rx.status === 'draft' && <p className="rxExtractionNote">{r2.extractedNotice}</p>}
      {(rx.items ?? []).length === 0 && <p className="muted">{s.addLineHint}</p>}
      <ul className="rxItems">{(rx.items ?? []).map(item => <li key={item.id} className={`rxItem decision-${item.decision}`}>
        <div className="rxItemHead"><Chip kind={item.action}>{s.action[item.action]}</Chip>
          {item.targetMedicineId && <small>{s.fields.target}: {medName(item.targetMedicineId)}</small>}
          <Chip kind={`d-${item.decision}`}>{s.decision[item.decision]}</Chip>
          {item.corrected && <small className="tag">{s.corrected}</small>}</div>
        {(item.openFlags ?? []).length > 0 && <ul className="rxFlags" role="status">{item.openFlags!.map(f => <li key={f}>⚠ {r2.flags[f] ?? f}</li>)}</ul>}
        {editing === item.id ? itemEditor(item.id) : <>
          <dl className="facts compact">{(['name', 'strength', 'time', 'instruction'] as const).map(k => <React.Fragment key={k}><dt>{s.fields[k]}</dt>
            <dd>{fieldValue(item, k)}</dd></React.Fragment>)}
            {DETAIL_KEYS.filter(k => (item as unknown as Record<string, unknown>)[k] != null || (item.correctedFields ?? []).includes(k)).map(k =>
              <React.Fragment key={k}><dt>{r2.fields[k]}</dt><dd>{fieldValue(item, k)}</dd></React.Fragment>)}
            <dt>{s.source}</dt><dd><small>{item.origin === 'patient_entered' ? s.patientEntered : item.origin === 'extracted' ? r2.fromDocument : s.demoCandidate}
              {item.sourcePage ? ` (${r2.page(item.sourcePage)})` : ''}: <q lang="en">{item.source}</q></small></dd></dl>
          {(item.flags ?? []).filter(f => !(item.openFlags ?? []).includes(f) && f === 'no_explicit_time').map(f => <p key={f} className="muted"><small>{r2.flags[f]}</small></p>)}
          {rx.status === 'draft' && <div className="editActions">
            {item.decision !== 'accepted' && <button className="primary" disabled={busy} onClick={() => void decide(item, 'accepted')} aria-label={`${s.accept}: ${item.name ?? ''}`}>{s.accept}</button>}
            {item.decision !== 'rejected' && <button className="danger" disabled={busy} onClick={() => void decide(item, 'rejected')} aria-label={`${s.reject}: ${item.name ?? ''}`}>{s.reject}</button>}
            {item.decision !== 'pending' && <button className="ghost" disabled={busy} onClick={() => void decide(item, 'pending')}>{s.undo}</button>}
            <button className="ghost" disabled={busy} onClick={() => startEdit(item)} aria-label={`${s.edit}: ${item.name ?? ''}`}>{s.edit}</button></div>}</>}
      </li>)}</ul>
      {rx.status === 'draft' && (editing === 'new' ? itemEditor(null)
        : <p><button disabled={busy} onClick={() => { setEditing('new'); setForm({ action: 'add', targetMedicineId: '', name: '', strength: '', time: '', instruction: '', dose: '', frequency: '', duration: '' }); }}>{s.addLine}</button>
          <br /><small className="muted">{s.addLineHint}</small></p>)}
    </section>
    {rx.status === 'draft' && rx.plan && planPanel(rx.plan, rx.items ?? [])}
    {(rx.events ?? []).length > 0 && <section className="card"><h3>{r2.reviewHistory}</h3>
      <ol className="rxEvents">{rx.events!.map((e, i) => <li key={i}><small>{new Date(e.at).toLocaleString(language, { dateStyle: 'medium', timeStyle: 'short' })}</small> {eventLabel(e, r2)}</li>)}</ol>
    </section>}
  </div>;

  const changes = (p: Prescription) => {
    const c = p.recordedChanges;
    if (!c) return null;
    const ids = [...c.added, ...c.updated, ...c.discontinued];
    return <small>{r2.recordedChanges}: {ids.length ? ids.map(medName).join(', ') : r2.noChangesRecorded}</small>;
  };

  return <div className="profileScreen rxScreen">
    <section className="intro"><h1>{s.title}</h1><p>{s.subtitle}</p></section>
    <div className="profileNotice" role="note">{s.notice}</div>
    {error && <div className="error" role="alert">{error}</div>}
    {processing && <div className="savedNote" role="status" aria-live="polite">{r2.processing}</div>}
    {current ? detail(current) : <>
      <section className="card rxStart">
        <div className="editActions"><button className="primary" disabled={busy} onClick={() => void trySample()}>{r2.trySample}</button></div>
        <p className="muted">{r2.trySampleHint}</p>
        {uploadsEnabled ? <>
        <h3>{s.uploadTitle}</h3>
          <div className="editRow">
            <label className="field"><span>{s.chooseFile}</span><input type="file" accept={ACCEPT_ATTR} aria-describedby="rx-file-hint"
              onChange={e => { setError(''); setFile(e.target.files?.[0] ?? null); }} /></label>
            <label className="field"><span>{s.prescribedDate} ({s.optional})</span><input type="date" value={meta.prescribedDate} onChange={e => setMeta({ ...meta, prescribedDate: e.target.value })} /></label>
            <label className="field"><span>{s.clinicianName} ({s.optional})</span><input value={meta.clinicianName} maxLength={120} onChange={e => setMeta({ ...meta, clinicianName: e.target.value })} /></label>
            <label className="field"><span>{s.clinicianRegistration} ({s.optional})</span><input value={meta.clinicianRegistration} maxLength={60} onChange={e => setMeta({ ...meta, clinicianRegistration: e.target.value })} /></label>
          </div>
          <p id="rx-file-hint" className="muted">{s.fileHint}</p>
          <div className="editActions"><button disabled={busy} onClick={() => void doUpload()}>{busy ? s.uploading : s.upload}</button></div>
        </> : <p className="uploadsDisabled" role="note">{s.uploadsDisabled}</p>}
      </section>
      <section className="card"><h3>{s.listTitle}</h3>
        {list === null ? null : list.length === 0 ? <p className="muted">{s.listEmpty}</p>
          : <ul className="profileList">{list.map(p => <li key={p.id} className="rxRow">
            <div><strong>{p.title}</strong> {p.synthetic && <Chip kind="demo">{s.demoBadge}</Chip>}<br />
              {p.synthetic && <><small className="demoListNote">{s.demoListNote}</small><br /></>}
              <small>{p.prescribedDate ? formatIsoDate(p.prescribedDate, language) : s.notRecorded}{p.clinicianName ? ` · ${p.clinicianName}` : ''}
                {' · '}{new Date(p.createdAt).toLocaleDateString(language, { dateStyle: 'medium' })}</small><br />
              <Chip kind={p.status}>{s.status[p.status]}</Chip> <Chip kind={p.verification}>{s.verification[p.verification]}</Chip>
              {p.extraction?.status && <> <Chip kind={`x-${p.extraction.status}`}>{r2.status[p.extraction.status]}</Chip></>}
              {changes(p) && <><br />{changes(p)}</>}</div>
            <button className="smallButton" onClick={() => void open(p.id)}>{s.open}</button></li>)}</ul>}
      </section>
    </>}
    <p className="profileFooter"><button className="ghost demoOnly" onClick={() => setDialog('reset')}>{s.resetDemo}</button></p>

    {dialog && <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget && !busy) closeDialog(); }}>
      <div className="modal modalScroll" role="dialog" aria-modal="true" aria-labelledby="rx-dialog-title" tabIndex={-1} ref={dialogRef}>
        {dialog === 'activate' && current?.plan && <ActivationDialog s={s} plan={current.plan} synthetic={current.synthetic} busy={busy}
          reviewed={ack} clinicianAcknowledged={clinicianAck} onReviewed={setAck} onClinicianAcknowledged={setClinicianAck}
          onActivate={() => void activate()} onCancel={closeDialog} />}
        {dialog === 'reject' && <><div className="modalBody"><h2 id="rx-dialog-title">{s.rejectTitle}</h2><p className="modalNote">{s.rejectBody}</p></div>
          <div className="modalActions"><button type="button" onClick={closeDialog}>{s.cancel}</button>
            <button type="button" className="primary" disabled={busy} onClick={() => void rejectRx()}>{s.rejectConfirm}</button></div></>}
        {dialog === 'reset' && <><div className="modalBody"><h2 id="rx-dialog-title">{s.resetTitle}</h2><p className="modalNote">{s.resetBody}</p></div>
          <div className="modalActions"><button type="button" onClick={closeDialog}>{s.cancel}</button>
            <button type="button" className="primary" disabled={busy} onClick={() => void resetDemo()}>{s.resetConfirm}</button></div></>}
      </div>
    </div>}
  </div>;
}
