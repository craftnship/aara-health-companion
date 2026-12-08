import React, { useEffect, useState } from 'react';
import { LANGUAGES, type Lang } from './i18n';
import { HealthMemory } from './HealthMemory';
import {
  ABOUT_FIELDS, ALLERGY_FIELDS, LIST_FIELDS, allergiesPayload, emptyForm, formatIsoDate, fromForm, localized, missingRequired,
  optionLabel, profileStrings, toForm, type Field, type Form, type Item, type ListSection, type Profile, type ProfileResponse, type ProfileStrings,
} from './profileUi';

type Props = { language: Lang; conversationActive: boolean; onBackToConversation: () => void; onSaved: (data: ProfileResponse) => void };
type Editing = null | 'about' | 'allergies' | ListSection;

async function putSection(section: string, body: unknown): Promise<ProfileResponse> {
  const r = await fetch(`/api/profile/${section}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

function Value({ v, p }: { v: unknown; p: ProfileStrings }) {
  const empty = v === null || v === undefined || v === '';
  return <span className={empty ? 'notRecorded' : ''}>{empty ? p.notRecorded : String(v)}</span>;
}

function FieldInput({ field, value, onChange, p }: { field: Field; value: string; onChange: (v: string) => void; p: ProfileStrings }) {
  const label = `${p.fields[field.key] ?? field.key}${field.required ? ` (${p.required})` : ''}`;
  const common = { 'aria-label': label, value, onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => onChange(e.target.value) };
  return <label className="field"><span>{label}</span>
    {field.type === 'select'
      ? <select {...common}>{!field.required && <option value="">{p.notRecorded}</option>}{field.options!.map(o => <option key={o} value={o}>{optionLabel(p, o)}</option>)}</select>
      : field.type === 'textarea' ? <textarea rows={2} {...common} />
      : <input type={field.type} inputMode={field.type === 'number' ? 'numeric' : undefined} {...common} />}
  </label>;
}

function RowsEditor({ fields, rows, setRows, p }: { fields: Field[]; rows: Form[]; setRows: (r: Form[]) => void; p: ProfileStrings }) {
  return <div className="rows">
    {rows.map((row, i) => <div className="editRow" key={row.id ?? `new-${i}`}>
      {fields.map(f => <FieldInput key={f.key} field={f} value={row[f.key] ?? ''} p={p}
        onChange={v => setRows(rows.map((r, j) => j === i ? { ...r, [f.key]: v } : r))} />)}
      <button type="button" className="ghost" onClick={() => setRows(rows.filter((_, j) => j !== i))}>{p.remove}</button>
    </div>)}
    <button type="button" onClick={() => setRows([...rows, emptyForm(fields)])}>{p.add}</button>
  </div>;
}

export function ProfileScreen({ language, conversationActive, onBackToConversation, onSaved }: Props) {
  const p = profileStrings(language);
  const [data, setData] = useState<ProfileResponse | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [editing, setEditing] = useState<Editing>(null);
  const [form, setForm] = useState<Form>({});
  const [rows, setRows] = useState<Form[]>([]);
  const [allergyStatus, setAllergyStatus] = useState<Profile['allergies']['status']>('unknown');
  const [status, setStatus] = useState<'' | 'saving' | 'saved' | 'error'>('');
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetError, setResetError] = useState(false);

  useEffect(() => {
    fetch('/api/profile').then(r => { if (!r.ok) throw new Error(); return r.json(); }).then(setData).catch(() => setLoadError(true));
  }, []);

  if (loadError) return <section className="card profileCard"><p role="alert">{p.loadFailed}</p></section>;
  if (!data) return <section className="card profileCard"><p>{p.loading}</p></section>;
  const profile = data.profile;

  const start = (section: Editing) => {
    setStatus('');
    if (section === 'about') setForm(toForm(profile.about, ABOUT_FIELDS));
    else if (section === 'allergies') { setAllergyStatus(profile.allergies.status); setRows(profile.allergies.items.map(i => toForm(i, ALLERGY_FIELDS))); }
    else if (section) setRows(profile[section].map(i => toForm(i, LIST_FIELDS[section])));
    setEditing(section);
  };

  const save = async () => {
    if (!editing) return;
    const fields = editing === 'about' ? ABOUT_FIELDS : editing === 'allergies' ? ALLERGY_FIELDS : LIST_FIELDS[editing];
    const incomplete = editing === 'about' ? missingRequired(form, fields)
      : (editing !== 'allergies' || allergyStatus === 'known') ? rows.flatMap(r => missingRequired(r, fields)) : [];
    if (incomplete.length || (editing === 'allergies' && allergyStatus === 'known' && rows.length === 0)) { setStatus('error'); return; }
    const body = editing === 'about' ? fromForm(form, ABOUT_FIELDS)
      : editing === 'allergies' ? allergiesPayload(allergyStatus, rows)
      : { items: rows.map(r => fromForm(r, fields)) };
    setStatus('saving');
    try { const next = await putSection(editing, body); setData(next); onSaved(next); setEditing(null); setStatus('saved'); }
    catch { setStatus('error'); }
  };

  const editButtons = <div className="editActions">
    <button className="primary" onClick={() => void save()} disabled={status === 'saving'}>{status === 'saving' ? p.saving : p.save}</button>
    <button onClick={() => { setEditing(null); setStatus(''); }}>{p.cancel}</button>
    {status === 'error' && <span className="saveError" role="alert">{p.saveFailed}</span>}
  </div>;

  const header = (section: Exclude<Editing, null>) => <div className="profileHead">
    <h3>{p.sections[section]}</h3>
    {editing !== section && <button className="smallButton" onClick={() => start(section)} disabled={editing !== null}>{p.edit}</button>}
  </div>;

  const listView = (section: ListSection, render: (item: Item) => React.ReactNode) => <section className="card profileCard">
    {header(section)}
    {editing === section ? <>{<RowsEditor fields={LIST_FIELDS[section]} rows={rows} setRows={setRows} p={p} />}{editButtons}</>
      : profile[section].length ? <ul className="profileList">{profile[section].map(item => <li key={String(item.id)}>{render(item)}</li>)}</ul>
      : <p className="notRecorded">{p.noneRecorded}</p>}
  </section>;

  const languageName = LANGUAGES.find(l => l.code === data.preferredLanguage)?.label ?? data.preferredLanguage;
  const appointments = [...profile.appointments].sort((a, b) => String(a.date).localeCompare(String(b.date)));

  return <div className="profileScreen">
    {conversationActive && <div className="conversationBanner" role="status"><span>{p.conversationActive}</span>
      <button className="smallButton" onClick={onBackToConversation}>{p.backToConversation}</button></div>}
    <section className="intro"><p className="eyebrow">{data.synthetic && <span className="syntheticBadge">{p.synthetic}</span>}</p>
      <h1>{p.title}</h1><p>{p.subtitle}</p></section>
    <div className="profileNotice" role="note">{p.notice}</div>
    {status === 'saved' && <div className="savedNote" role="status">{p.saved}</div>}

    <section className="card profileCard">
      {header('about')}
      {editing === 'about' ? <>{<div className="rows"><div className="editRow">{ABOUT_FIELDS.map(f =>
          <FieldInput key={f.key} field={f} value={form[f.key] ?? ''} p={p} onChange={v => setForm({ ...form, [f.key]: v })} />)}</div></div>}{editButtons}</>
        : <dl className="facts">
          <dt>{p.fields.fullName}</dt><dd>{data.fullName} <small>({p.fullNameNote})</small></dd>
          <dt>{p.fields.preferredLanguage}</dt><dd>{languageName} <small>({p.languageNote})</small></dd>
          {ABOUT_FIELDS.map(f => <React.Fragment key={f.key}><dt>{p.fields[f.key]}</dt>
            <dd><Value p={p} v={f.type === 'select' ? optionLabel(p, profile.about[f.key]) || null
              : f.type === 'date' && profile.about[f.key] ? formatIsoDate(String(profile.about[f.key]), language) : profile.about[f.key]} /></dd></React.Fragment>)}
        </dl>}
    </section>

    {listView('conditions', c => <><strong>{localized(c, 'name', language)}</strong>
      {c.diagnosedYear ? <small> · {p.fields.diagnosedYear}: {String(c.diagnosedYear)}</small> : null}
      {c.notes ? <p>{String(c.notes)}</p> : null}</>)}

    <section className="card profileCard">
      {header('allergies')}
      {editing === 'allergies' ? <>
        <label className="field"><span>{p.fields.status}</span>
          <select value={allergyStatus} aria-label={p.fields.status}
            onChange={e => { const s = e.target.value as Profile['allergies']['status']; setAllergyStatus(s); if (s !== 'known') setRows([]); else if (!rows.length) setRows([emptyForm(ALLERGY_FIELDS)]); }}>
            {(['unknown', 'none_known', 'known'] as const).map(s => <option key={s} value={s}>{p.allergyStatus[s]}</option>)}
          </select></label>
        {allergyStatus === 'known' && <RowsEditor fields={ALLERGY_FIELDS} rows={rows} setRows={setRows} p={p} />}
        {editButtons}</>
        : <><p className={'allergyStatus ' + profile.allergies.status}>{p.allergyStatus[profile.allergies.status]}</p>
          {profile.allergies.items.length > 0 && <ul className="profileList">{profile.allergies.items.map(a => <li key={String(a.id)}>
            <strong>{String(a.substance)}</strong>{a.reaction ? <small> · {String(a.reaction)}</small> : null}
            {a.severity ? <small> · {optionLabel(p, a.severity)}</small> : null}</li>)}</ul>}</>}
    </section>

    {listView('treatments', t => <><strong>{localized(t, 'description', language)}</strong>
      <small> · {optionLabel(p, t.kind)}{t.date ? ` · ${String(t.date)}` : ''}{t.facility ? ` · ${String(t.facility)}` : ''}</small>
      {t.notes ? <p>{String(t.notes)}</p> : null}</>)}

    {listView('doctors', d => <><strong>{String(d.name)}</strong>{localized(d, 'specialty', language) ? <small> · {localized(d, 'specialty', language)}</small> : null}
      <dl className="facts compact">
        <dt>{p.fields.clinic}</dt><dd><Value p={p} v={d.clinic} /></dd>
        <dt>{p.fields.phone}</dt><dd><Value p={p} v={d.phone} /></dd>
        <dt>{p.fields.email}</dt><dd><Value p={p} v={d.email} /></dd>
      </dl></>)}

    <section className="card profileCard" id="profile-appointments" tabIndex={-1}>
      {header('appointments')}
      {editing === 'appointments' ? <>{<RowsEditor fields={LIST_FIELDS.appointments} rows={rows} setRows={setRows} p={p} />}{editButtons}</>
        : appointments.length ? <ul className="profileList">{appointments.map(a => <li key={String(a.id)} className={a.status !== 'scheduled' ? 'muted' : ''}>
          <strong>{formatIsoDate(String(a.date), language)}</strong> <small>· {optionLabel(p, a.status)}</small>
          <dl className="facts compact">
            <dt>{p.fields.time}</dt><dd><Value p={p} v={a.time} /></dd>
            <dt>{p.fields.doctor}</dt><dd><Value p={p} v={a.doctor} /></dd>
            <dt>{p.fields.purpose}</dt><dd><Value p={p} v={localized(a, 'purpose', language)} /></dd>
            <dt>{p.fields.location}</dt><dd><Value p={p} v={a.location} /></dd>
          </dl></li>)}</ul>
        : <p className="notRecorded">{p.noneRecorded}</p>}
    </section>

    {listView('notes', n => <><p>{String(n.text)}</p>{n.date ? <small>{formatIsoDate(String(n.date), language)}</small> : null}</>)}

    <HealthMemory language={language} />

    {/* Demo-only reset: always behind an explicit confirmation, and the server also requires {confirm: true}. */}
    <p className="profileFooter"><button className="ghost demoOnly" onClick={() => { setResetError(false); setConfirmReset(true); }}>{p.reset}</button></p>
    {confirmReset && <div className="overlay"><div className="modal" role="dialog" aria-modal="true" aria-labelledby="reset-title">
      <h2 id="reset-title">{p.resetTitle}</h2><p>{p.resetBody}</p>
      {resetError && <p className="saveError" role="alert">{p.resetFailed}</p>}
      <button className="primary" onClick={async () => {
        try {
          const r = await fetch('/api/profile/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }) });
          if (!r.ok) throw new Error();
          const next = await r.json(); setData(next); onSaved(next); setEditing(null); setConfirmReset(false);
        } catch { setResetError(true); }
      }}>{p.resetConfirm}</button>
      <button onClick={() => setConfirmReset(false)}>{p.cancel}</button>
    </div></div>}
  </div>;
}
