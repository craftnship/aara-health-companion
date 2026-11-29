import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createElement, isValidElement, type ReactElement, type ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { ActivationDialog, type ActivationDialogProps } from '../src/ActivationDialog.tsx';
import { canActivate, dialogKeyAction, trapFocusIndex } from '../src/modal.ts';
import { rxStrings, type Plan } from '../src/rxUi.ts';

const css = readFileSync(new URL('../src/style.css', import.meta.url), 'utf8');
const screenSource = readFileSync(new URL('../src/PrescriptionScreen.tsx', import.meta.url), 'utf8');

const v = (name: string, strength = '5 mg', time: string | null = '08:00') => ({ name, strength, time, instruction: null });
const plan = (extra = 0): Plan => ({
  additions: [{ itemId: 'a', after: v('Vitamin D3', '1000 IU', '09:00') },
    ...Array.from({ length: extra }, (_, i) => ({ itemId: `x${i}`, after: v(`Synthetic medicine ${i}`) }))],
  updates: [{ itemId: 'u', medicineId: 'metformin', before: v('Metformin', '500 mg', '13:00'), after: v('Metformin', '500 mg', '20:30'), changed: ['time', 'instruction'] }],
  discontinuations: [{ itemId: 'd', medicineId: 'atorvastatin', before: v('Atorvastatin', '10 mg', '20:00') }],
  rejected: [], unchanged: [{ id: 'amlodipine', ...v('Amlodipine') }], blockers: [], planToken: 't', canActivate: true,
});

function props(over: Partial<ActivationDialogProps> = {}): ActivationDialogProps {
  return { s: rxStrings('en-IN'), plan: plan(), synthetic: true, busy: false, reviewed: false, clinicianAcknowledged: false,
    onReviewed: () => {}, onClinicianAcknowledged: () => {}, onActivate: () => {}, onCancel: () => {}, ...over };
}
const render = (p: ActivationDialogProps) => renderToStaticMarkup(createElement(ActivationDialog, p));

/** Walk the rendered React element tree (function components are called) to reach real handlers. */
function collect(node: ReactNode, out: ReactElement<Record<string, unknown>>[] = []): ReactElement<Record<string, unknown>>[] {
  if (Array.isArray(node)) { node.forEach(n => collect(n, out)); return out; }
  if (!isValidElement(node)) return out;
  const el = node as ReactElement<Record<string, unknown>>;
  if (typeof el.type === 'function') return collect((el.type as (p: unknown) => ReactNode)(el.props), out);
  out.push(el);
  collect(el.props.children as ReactNode, out);
  return out;
}
const inputs = (p: ActivationDialogProps) => collect(createElement(ActivationDialog, p)).filter(e => e.type === 'input');
const buttons = (p: ActivationDialogProps) => collect(createElement(ActivationDialog, p)).filter(e => e.type === 'button');

test('both acknowledgement checkboxes render as real labelled checkbox inputs', () => {
  const html = render(props());
  assert.equal((html.match(/type="checkbox"/g) ?? []).length, 2);
  for (const [id, text] of [['ack-reviewed', rxStrings('en-IN').ackLabel], ['ack-clinician', rxStrings('en-IN').clinicianAckLabel]]) {
    const label = new RegExp(`<label class="ack" for="${id}"><input id="${id}" type="checkbox"[^>]*/><span>${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}</span></label>`);
    assert.match(html, label, `${id}: input is inside its <label for>, so clicking the text toggles it`);
  }
});

test('each checkbox toggles independently through its own handler', () => {
  const calls: string[] = [];
  const p = props({ onReviewed: c => calls.push(`reviewed:${c}`), onClinicianAcknowledged: c => calls.push(`clinician:${c}`) });
  const [reviewed, clinician] = inputs(p);
  assert.equal(reviewed.props.id, 'ack-reviewed');
  assert.equal(clinician.props.id, 'ack-clinician');
  (clinician.props.onChange as (e: unknown) => void)({ target: { checked: true } });
  assert.deepEqual(calls, ['clinician:true'], 'ticking one does not tick the other');
  (reviewed.props.onChange as (e: unknown) => void)({ target: { checked: true } });
  (reviewed.props.onChange as (e: unknown) => void)({ target: { checked: false } });
  assert.deepEqual(calls, ['clinician:true', 'reviewed:true', 'reviewed:false']);
  assert.equal(inputs(props({ reviewed: true })).find(i => i.props.id === 'ack-reviewed')!.props.checked, true);
  assert.equal(inputs(props({ reviewed: true })).find(i => i.props.id === 'ack-clinician')!.props.checked, false);
});

test('Activate stays disabled until both acknowledgements are ticked', () => {
  const activateBtn = (p: ActivationDialogProps) => buttons(p).find(b => b.props.className === 'primary')!;
  for (const [reviewed, clinicianAcknowledged] of [[false, false], [true, false], [false, true]] as const) {
    assert.equal(activateBtn(props({ reviewed, clinicianAcknowledged })).props.disabled, true, `${reviewed}/${clinicianAcknowledged}`);
  }
  assert.equal(activateBtn(props({ reviewed: true, clinicianAcknowledged: true })).props.disabled, false);
  assert.equal(activateBtn(props({ reviewed: true, clinicianAcknowledged: true, busy: true })).props.disabled, true, 'disabled while saving');
  assert.equal(canActivate(true, true, false), true);
  assert.equal(canActivate(true, false, false), false);
  const enabled = render(props({ reviewed: true, clinicianAcknowledged: true }));
  assert.ok(!/<button[^>]*class="primary"[^>]*\sdisabled=""/.test(enabled), 'rendered without the disabled attribute');
  assert.match(render(props()), /<button[^>]*class="primary"[^>]*\sdisabled=""/, 'rendered disabled by default');
});

test('Cancel is always available and calls the cancel handler', () => {
  let cancelled = 0;
  const cancel = buttons(props({ onCancel: () => { cancelled++; } })).find(b => b.props.className !== 'primary')!;
  assert.equal(cancel.props.disabled, undefined);
  (cancel.props.onClick as () => void)();
  assert.equal(cancelled, 1);
});

test('long dialog content stays scrollable within the viewport with actions reachable', () => {
  const html = render(props({ plan: plan(40) }));
  assert.ok(html.includes('Synthetic medicine 39'), 'all content is rendered, not truncated');
  assert.ok(html.indexOf('class="modalBody"') < html.indexOf('class="modalActions"'), 'actions follow the scrollable body');
  const modal = css.match(/\n\.modal\{([^}]*)\}/)![1];
  assert.match(modal, /max-height:calc\(100dvh - 32px\)/, 'bounded by the visible viewport (dvh)');
  assert.match(modal, /max-height:calc\(100vh - 32px\)/, 'with a vh fallback for older browsers');
  assert.match(modal, /overflow-y:auto/);
  assert.match(modal, /overscroll-behavior:contain/);
  const actions = css.match(/\n\.modalActions\{([^}]*)\}/)![1];
  assert.match(actions, /position:sticky/);
  assert.match(actions, /bottom:0/);
  assert.match(css, /\.modalScroll\{[^}]*scroll-padding-bottom:/, 'focused controls are not hidden behind the sticky bar');
});

test('regression: the text-box input rule can no longer collapse checkboxes', () => {
  assert.ok(!/\ninput\{/.test(css), 'no bare input{} rule applying flex:1/min-width:0 to every input');
  assert.match(css, /\ninput:not\(\[type=checkbox\]\):not\(\[type=radio\]\)\{\s*flex:1;\s*min-width:0;/);
  const box = css.match(/\.ack input\[type=checkbox\]\{([^}]*)\}/)![1];
  assert.match(box, /flex:0 0 auto/);
  assert.match(box, /width:22px/);
  assert.match(box, /height:22px/);
  assert.match(css, /\.ack input\[type=checkbox\]:focus-visible\{[^}]*outline:3px/, 'visible keyboard focus');
});

test('keyboard: Tab is trapped inside the dialog, Escape closes it, focus starts on the dialog', () => {
  assert.equal(dialogKeyAction('Escape'), 'close');
  assert.equal(dialogKeyAction('Tab'), 'trap');
  assert.equal(dialogKeyAction('ArrowDown'), null, 'arrow keys scroll the focused dialog');
  assert.equal(trapFocusIndex(3, 4, false), 0, 'Tab on the last control wraps to the first');
  assert.equal(trapFocusIndex(0, 4, true), 3, 'Shift+Tab on the first wraps to the last');
  assert.equal(trapFocusIndex(-1, 4, false), 0);
  assert.equal(trapFocusIndex(-1, 4, true), 3);
  assert.equal(trapFocusIndex(0, 0, false), -1);
  assert.match(screenSource, /role="dialog" aria-modal="true" aria-labelledby="rx-dialog-title" tabIndex=\{-1\} ref=\{dialogRef\}/);
  assert.match(screenSource, /useDialog\(dialogRef, dialog !== null, closeDialog\)/);
  const html = render(props());
  assert.equal((html.match(/<button type="button"/g) ?? []).length, 2, 'native buttons are keyboard operable');
  assert.ok(html.indexOf('ack-reviewed') < html.indexOf('ack-clinician') && html.indexOf('ack-clinician') < html.indexOf(rxStrings('en-IN').activateConfirm),
    'tab order: first acknowledgement, second, then the actions');
});

test('heading, warning and both acknowledgements in Tamil, Hindi and English', () => {
  const headings = { 'en-IN': 'Apply these changes to your medication schedule?', 'hi-IN': 'क्या ये बदलाव अपनी दवा-सूची में लागू करें?',
    'ta-IN': 'இந்த மாற்றங்களை உங்கள் மருந்து அட்டவணையில் பயன்படுத்தவா?' } as const;
  for (const [lang, heading] of Object.entries(headings)) {
    const s = rxStrings(lang as 'en-IN');
    const html = render(props({ s }));
    assert.ok(html.includes(`<h2 id="rx-dialog-title">${heading}</h2>`), lang);
    assert.ok(html.includes(s.demoWarningTitle) && html.includes(s.ackLabel) && html.includes(s.clinicianAckLabel), lang);
    assert.ok(html.includes(s.activateConfirm) && html.includes(s.cancel), lang);
    assert.equal((html.match(/type="checkbox"/g) ?? []).length, 2, lang);
  }
});

test('the synthetic-demo warning is shown first for the demo and omitted for real uploads', () => {
  const s = rxStrings('en-IN');
  const demo = render(props());
  assert.ok(demo.indexOf(s.demoWarningTitle) < demo.indexOf('class="rxSummary"'), 'warning comes before the change summary');
  assert.ok(!render(props({ synthetic: false })).includes(s.demoWarningTitle));
});
