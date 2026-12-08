import React, { useRef } from 'react';
import { useDialog } from './modal';

type Props = { title: string; text: string; yes: string; cancel: string; onYes: () => void; onCancel: () => void };

/** Explicit dose confirmation (unchanged rule: a dose is recorded only by pressing Yes). Accessible dialog with focus trap. */
export function ConfirmDoseDialog(p: Props) {
  const ref = useRef<HTMLDivElement | null>(null);
  useDialog(ref, true, p.onCancel);
  return <div className="overlay">
    <div className="modal" role="dialog" aria-modal="true" aria-labelledby="dose-title" aria-describedby="dose-text" tabIndex={-1} ref={ref}>
      <h2 id="dose-title">{p.title}</h2><p id="dose-text">{p.text}</p>
      <button className="primary" onClick={p.onYes}>{p.yes}</button>
      <button onClick={p.onCancel}>{p.cancel}</button>
    </div>
  </div>;
}
