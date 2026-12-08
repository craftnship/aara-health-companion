import { test } from 'node:test';
import { reviewStrings } from '../src/rxReviewUi.ts';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { deploymentInfo } from '../src/features.ts';
import { strings } from '../src/i18n.ts';
import { rxStrings } from '../src/rxUi.ts';
import { PrescriptionScreen } from '../src/PrescriptionScreen.tsx';

const hostedFeatures = { apiKeyRequired: false, features: {}, deployment: { hostedDemo: true, uploadsEnabled: false, storage: 'temporary-per-visitor',
  notice: 'Public demo', sessionTtlSeconds: 7200 } };

test('deployment info: hosted demo disables uploads; missing info keeps local/Docker behaviour', () => {
  assert.deepEqual(deploymentInfo(hostedFeatures), { hostedDemo: true, uploadsEnabled: false });
  assert.deepEqual(deploymentInfo({ apiKeyRequired: false, features: {} }), { hostedDemo: false, uploadsEnabled: true });
  assert.deepEqual(deploymentInfo(null), { hostedDemo: false, uploadsEnabled: true });
  // Fail safe: a hosted demo never enables uploads even if the flag were inconsistent.
  assert.equal(deploymentInfo({ ...hostedFeatures, deployment: { ...hostedFeatures.deployment, uploadsEnabled: true } }).uploadsEnabled, false);
});

test('public-demo banner warns against real health information in every language', () => {
  assert.match(strings('en-IN').publicDemo, /synthetic data only.*Do not enter real health information.*temporary/);
  assert.match(strings('hi-IN').publicDemo, /सिर्फ़ नमूना डेटा.*असली स्वास्थ्य जानकारी न डालें.*अस्थायी/);
  assert.match(strings('ta-IN').publicDemo, /மாதிரி தரவு மட்டும்.*உண்மையான உடல்நலத் தகவல்களை உள்ளிட வேண்டாம்.*தற்காலிகமானது/);
});

const render = (uploadsEnabled: boolean, language: 'en-IN' | 'hi-IN' | 'ta-IN' = 'en-IN') =>
  renderToStaticMarkup(createElement(PrescriptionScreen, { language, onScheduleChanged: () => {}, onOpenToday: () => {}, uploadsEnabled }));

test('the upload form is not offered on the public demo; the synthetic sample still is', () => {
  for (const lang of ['en-IN', 'hi-IN', 'ta-IN'] as const) {
    const s = rxStrings(lang);
    const hosted = render(false, lang);
    assert.ok(!hosted.includes('type="file"'), `${lang}: no file picker`);
    assert.ok(!hosted.includes(s.uploadTitle), `${lang}: no upload heading`);
    assert.ok(hosted.includes(s.uploadsDisabled), `${lang}: explains why`);
    assert.ok(hosted.includes(reviewStrings(lang).trySample), `${lang}: the synthetic sample prescription remains available`);
  }
  const local = render(true);
  assert.ok(local.includes('type="file"') && local.includes(rxStrings('en-IN').uploadTitle), 'Docker/local keeps uploads');
  assert.ok(!local.includes(rxStrings('en-IN').uploadsDisabled));
});
