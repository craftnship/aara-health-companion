import React from 'react';
import { canActivate } from './modal';
import type { Plan, RxStrings } from './rxUi';

export type ActivationDialogProps = {
  s: RxStrings; plan: Plan; synthetic: boolean; busy: boolean;
  reviewed: boolean; clinicianAcknowledged: boolean;
  onReviewed: (v: boolean) => void; onClinicianAcknowledged: (v: boolean) => void;
  onActivate: () => void; onCancel: () => void;
};

/** Body of the "apply schedule changes" dialog: warning, change summary, two acknowledgements, actions. */
export function ActivationDialog({ s, plan, synthetic, busy, reviewed, clinicianAcknowledged, onReviewed, onClinicianAcknowledged,
  onActivate, onCancel }: ActivationDialogProps) {
  const rows: [string, string][] = [
    [s.additions, plan.additions.map(a => a.after.name).join(', ')],
    [s.updates, plan.updates.map(u => `${u.before.name} (${u.changed.map(c => s.fields[c as 'name']).join(', ')})`).join('; ')],
    [s.discontinuations, plan.discontinuations.map(d => d.before.name).join(', ')],
    [s.unchanged, plan.unchanged.map(u => u.name).join(', ')],
  ];
  const ready = canActivate(reviewed, clinicianAcknowledged, busy);
  return <>
    <div className="modalBody">
      <h2 id="rx-dialog-title">{s.activateTitle}</h2>
      {synthetic && <div className="demoWarning" role="note"><strong>{s.demoWarningTitle}</strong><p>{s.demoWarningBody}</p></div>}
      <dl className="rxSummary">{rows.map(([label, value]) => <React.Fragment key={label}><dt>{label}</dt><dd>{value || s.none}</dd></React.Fragment>)}</dl>
      <p className="modalNote">{s.activateBody}</p>
      <fieldset className="acks">
        <label className="ack" htmlFor="ack-reviewed">
          <input id="ack-reviewed" type="checkbox" checked={reviewed} onChange={e => onReviewed(e.target.checked)} />
          <span>{s.ackLabel}</span>
        </label>
        <label className="ack" htmlFor="ack-clinician">
          <input id="ack-clinician" type="checkbox" checked={clinicianAcknowledged} onChange={e => onClinicianAcknowledged(e.target.checked)} />
          <span>{s.clinicianAckLabel}</span>
        </label>
      </fieldset>
    </div>
    <div className="modalActions">
      <button type="button" onClick={onCancel}>{s.cancel}</button>
      <button type="button" className="primary" disabled={!ready} aria-disabled={!ready} onClick={onActivate}>{s.activateConfirm}</button>
    </div>
  </>;
}
