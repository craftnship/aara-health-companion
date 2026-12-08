import React, { useEffect, useState } from 'react';
import { LANGUAGES, type Lang } from './i18n';
import { formatIsoDate, localized } from './profileUi';
import { medSourceLabel, rxStrings } from './rxUi';
import { doseStatus, homeStrings, localName, type HomeData, type Reminder } from './homeUi';
import type { Screen } from './navUi';

type Props = {
  language: Lang; patientName: string; refreshKey: number; chatCount: number; formatTime: (clock: string) => string;
  onTalk: () => void; onType: () => void; onContinue: () => void; onConfirmDose: (medicineId: string) => void;
  onGo: (screen: Screen, section?: string | null) => void; onChangeLanguage: () => void; greeting: string; intro: string;
};

/** Home (Sprint 4): today's care from stored records, with one prominent way to talk to Aara. */
export function HomeScreen(p: Props) {
  const s = homeStrings(p.language);
  const rxs = rxStrings(p.language);
  const [data, setData] = useState<HomeData | null>(null);
  const [failed, setFailed] = useState(false);
  const load = () => fetch('/api/home').then(r => { if (!r.ok) throw new Error(); return r.json(); })
    .then((d: HomeData) => { setData(d); setFailed(false); }).catch(() => setFailed(true));
  useEffect(() => { void load(); }, [p.refreshKey]);

  const dismiss = (r: Reminder) => fetch(`/api/reminders/${encodeURIComponent(r.id)}/dismiss`, { method: 'POST' })
    .then(x => x.ok ? x.json() : Promise.reject()).then(setData).catch(() => setFailed(true));
  const time = (c?: string | null) => c ? p.formatTime(c) : s.timeNotRecorded;
  const langLabel = LANGUAGES.find(l => l.code === p.language)?.label ?? p.language;
  const c = data?.counts;
  const next = data?.nextTask;
  const nextText = !data ? '' : !next ? s.nothingNext
    : next.kind === 'dose' ? s.nextDose(`${next.name} ${next.strength ?? ''}`.trim(), time(next.time))
    : next.kind === 'confirm_earlier' ? s.nextConfirmEarlier(next.count)
    : next.kind === 'review' ? s.nextReview(next.title) : s.nextAppointment(formatIsoDate(next.date, p.language));
  const appt = data?.appointment;

  return <div className="homeScreen">
    <section className="intro homeIntro">
      <h1>{p.greeting}</h1><p>{p.intro}</p>
      <p className="langNow">{s.language}: <strong lang={p.language}>{langLabel}</strong>{' '}
        <button className="linkButton" onClick={p.onChangeLanguage}>{s.change}</button></p>
    </section>

    <section className="talkCard card" aria-labelledby="talk-title">
      <h2 id="talk-title">{s.talkTitle}</h2>
      <p>{s.talkSub}</p>
      <button className="talkPrimary" onClick={p.onTalk}>{s.talkVoice}</button>
      <div className="talkSecondary">
        <button onClick={p.onType}>{s.talkType}</button>
        {p.chatCount > 0 && <button onClick={p.onContinue}>{s.continueChat(p.chatCount)}</button>}
      </div>
    </section>

    {failed && <div className="error" role="alert">{s.loadError} <button className="smallButton" onClick={() => void load()}>{s.retry}</button></div>}
    {!data && !failed && <p className="loading" role="status">{s.loading}</p>}

    {data && c && <>
      <section className="card snapshot" aria-labelledby="today-title">
        <h2 id="today-title">{s.todayTitle}</h2>
        <div className="nextTask" role="status"><span className="label">{s.nextTitle}</span><strong>{nextText}</strong></div>
        <ul className="statRow">
          <li><strong>{c.medicines}</strong><span>{s.medicines(c.medicines).replace(String(c.medicines), '').trim()}</span></li>
          <li><strong>{c.scheduledDoses}</strong><span>{s.doses(c.scheduledDoses).replace(String(c.scheduledDoses), '').trim()}</span></li>
          <li><strong>✓ {c.confirmedDoses}</strong><span>{s.confirmed(c.confirmedDoses).replace(String(c.confirmedDoses), '').trim()}</span></li>
          <li><strong>○ {c.notYetConfirmed}</strong><span>{s.notYet(c.notYetConfirmed).replace(String(c.notYetConfirmed), '').trim()}</span></li>
        </ul>
        {c.scheduledDoses > 0 && <div className="progress">
          <progress value={c.confirmedDoses} max={c.scheduledDoses} aria-label={s.progress(c.confirmedDoses, c.scheduledDoses)} />
          <span>{s.progress(c.confirmedDoses, c.scheduledDoses)}</span></div>}
        {data.pendingReviews.length > 0 && <p><button className="linkButton" onClick={() => p.onGo('records')}>📄 {s.reviewsPending(data.pendingReviews.length)}</button></p>}
        <p className="muted small">{s.snapshotNote}</p>
      </section>

      <section className="card reminders" aria-labelledby="rem-title">
        <h2 id="rem-title">{s.remindersTitle}</h2>
        {data.reminders.length === 0 ? <p className="emptyState">{s.noReminders}</p> : <ul className="reminderList">{data.reminders.map(r => <li key={r.id} className={`reminder r-${r.kind}`}>
          <span className="rIcon" aria-hidden="true">{r.kind === 'dose' ? '💊' : r.kind === 'appointment' ? '📅' : '📄'}</span>
          <span className="rText">{r.kind === 'dose' ? s.reminderDose(`${r.name} ${r.strength ?? ''}`.trim(), time(r.time), r.state === 'time_passed')
            : r.kind === 'appointment' ? s.reminderAppt(r.daysAway ?? 0, formatIsoDate(r.date!, p.language)) : s.reminderReview(r.title ?? '')}</span>
          <button className="ghost smallButton" onClick={() => void dismiss(r)} aria-label={`${s.dismiss}: ${r.name ?? r.title ?? r.date ?? ''}`}>{s.dismiss}</button>
        </li>)}</ul>}
        <p className="muted small">{s.dismissNote}</p>
        <p className="muted small" role="note">{s.inAppOnly}</p>
      </section>

      <section id="medication-schedule" tabIndex={-1} className="card routine" aria-labelledby="routine-title">
        <h2 id="routine-title">{s.routineTitle}</h2>
        {data.doses.length === 0 ? <p className="emptyState">{s.routineEmpty}</p> : <ul className="medList">{data.doses.map(d => {
          const st = doseStatus(d, s);
          const instruction = localized(d as never, 'instruction', p.language) as string | null;
          return <li className="med" key={d.medicineId}>
            <div className="time">{time(d.time)}</div>
            <div className="medBody">
              <strong>{localName(d, p.language)} {d.strength}</strong>
              <small>{instruction || s.instructionsMissing}{d.dose ? ` · ${d.dose}` : ''}</small>
              <span className={'chip rx-' + (d.verification === 'patient_confirmed' ? 'patient_confirmed' : 'verified')}>{medSourceLabel(d.verification, rxs)}</span>
              <span className={`doseStatus tone-${st.tone}`}><span aria-hidden="true">{st.icon} </span>{st.label}{st.timing ? ` · ${st.timing}` : ''}</span>
            </div>
            {d.status !== 'confirmed' && d.complete && <button className="smallButton" onClick={() => p.onConfirmDose(d.medicineId)}
              aria-label={`${s.tookThis}: ${d.name}`}>{s.tookThis}</button>}
          </li>;
        })}</ul>}
      </section>

      <section className="card appointment" aria-labelledby="appt-title">
        <h2 id="appt-title">{s.apptTitle}</h2>
        {appt ? <>
          <p className="apptDate"><strong>{formatIsoDate(appt.date, p.language)}</strong> · {appt.time ?? s.timeNotRecorded}</p>
          <dl className="facts compact">
            {appt.doctor && <><dt>{s.doctor}</dt><dd>{appt.doctor}</dd></>}
            {appt.location && <><dt>{s.place}</dt><dd>{appt.location}</dd></>}
            {(localized(appt as never, 'purpose', p.language) as string | null) && <><dt>{s.purpose}</dt><dd>{localized(appt as never, 'purpose', p.language) as string}</dd></>}
          </dl></> : <p className="emptyState">{s.noAppt}</p>}
        <button className="smallButton" onClick={() => p.onGo('health', 'profile-appointments')}>{s.seeAppointments}</button>
      </section>

      <section className="card activity" aria-labelledby="act-title">
        <h2 id="act-title">{s.activityTitle}</h2>
        {data.activity.length === 0 ? <p className="emptyState">{s.noActivity}</p> : <ul className="activityList">{data.activity.map((a, i) => <li key={i}>
          <span className="chip">{s.dateTypes[a.dateType] ?? a.dateType} · {formatIsoDate(a.at.slice(0, 10), p.language)}</span>{' '}
          <strong>{s.kinds[a.kind] ?? a.kind}</strong>: <span lang="en">{a.title}</span>{a.detail ? <small lang="en"> ({a.detail})</small> : null}
          <small className="muted" lang="en"> — {a.source}</small></li>)}</ul>}
        <button className="smallButton" onClick={() => p.onGo('health', 'hm-timeline')}>{s.openTimeline}</button>
      </section>
    </>}

    <section className="card quick" aria-labelledby="quick-title">
      <h2 id="quick-title">{s.quickTitle}</h2>
      <div className="quickGrid">
        <button onClick={() => p.onGo('records')}>📄 {s.quickRx}</button>
        <button onClick={() => p.onGo('health', 'hm-symptoms')}>📝 {s.quickSymptoms}</button>
        <button onClick={() => p.onGo('health', 'hm-summary')}>📋 {s.quickSummary}</button>
        <button onClick={() => p.onGo('health', 'hm-timeline')}>🕑 {s.quickTimeline}</button>
        <button onClick={() => p.onGo('circle')}>👪 {s.quickCircle}</button>
      </div>
    </section>
  </div>;
}
