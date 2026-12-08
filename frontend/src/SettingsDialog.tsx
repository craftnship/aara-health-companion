import React, { useRef } from 'react';
import { LANGUAGES, type Lang } from './i18n';
import { useDialog } from './modal';
import { RATE_MAX, RATE_MIN } from './speech';
import { SETTINGS_STRINGS, type DisplayPrefs } from './prefs';

type Props = { language: Lang; prefs: DisplayPrefs; rate: number; onPrefs: (p: DisplayPrefs) => void; onLanguage: (l: Lang) => void;
  onRate: (r: number) => void; onClose: () => void };

/** Accessible settings dialog: focus is trapped inside and Escape closes it (shared useDialog helper). */
export function SettingsDialog(p: Props) {
  const s = SETTINGS_STRINGS[p.language];
  const ref = useRef<HTMLDivElement | null>(null);
  useDialog(ref, true, p.onClose);
  return <div className="overlay" onMouseDown={e => { if (e.target === e.currentTarget) p.onClose(); }}>
    <div className="modal modalScroll settingsDialog" role="dialog" aria-modal="true" aria-labelledby="settings-title" tabIndex={-1} ref={ref}>
      <div className="modalBody">
        <h2 id="settings-title">{s.title}</h2>
        <fieldset><legend>{s.textSize}</legend>
          {(['standard', 'large'] as const).map(size => <label key={size} className="choice">
            <input type="radio" name="text-size" checked={p.prefs.textSize === size} onChange={() => p.onPrefs({ ...p.prefs, textSize: size })} />
            <span className={size === 'large' ? 'sampleLarge' : ''}>{size === 'large' ? s.large : s.standard}</span></label>)}
        </fieldset>
        <fieldset><legend>{s.language}</legend>
          {LANGUAGES.map(l => <label key={l.code} className="choice"><input type="radio" name="settings-language" checked={p.language === l.code}
            onChange={() => p.onLanguage(l.code)} /><span lang={l.code}>{l.label}</span></label>)}
        </fieldset>
        <label className="choice"><input type="checkbox" checked={p.prefs.reduceMotion} onChange={e => p.onPrefs({ ...p.prefs, reduceMotion: e.target.checked })} />
          <span>{s.motion}</span></label>
        <p className="muted small">{s.motionHint}</p>
        <label className="field"><span>{s.rate}</span>
          <span className="rateRow"><small>{s.slower}</small><input type="range" min={RATE_MIN} max={RATE_MAX} step={0.05} value={p.rate} aria-label={s.rate}
            onChange={e => p.onRate(Number(e.target.value))} /><small>{s.faster}</small></span></label>
        <p className="muted small">{s.stored}</p>
      </div>
      <div className="modalActions"><button type="button" className="primary" onClick={p.onClose}>{s.close}</button></div>
    </div>
  </div>;
}
