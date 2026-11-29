import { test } from 'node:test';
import assert from 'node:assert/strict';
import { optionalFeatureNotes } from '../src/features.ts';

const response = {
  apiKeyRequired: false,
  features: {
    medication_schedule: { available: true, requiresCredentials: false, message: 'built in' },
    ai_language_assistant: { available: false, optional: true, requiresCredentials: true, credentialsConfigured: false,
      label: 'Optional AI language assistant', message: 'Not configured (GEMINI_API_KEY not set). This is optional.' },
  },
};

test('shows a clear note only for optional features that are unavailable', () => {
  assert.deepEqual(optionalFeatureNotes(response), ['Optional AI language assistant: Not configured (GEMINI_API_KEY not set). This is optional.']);
});

test('built-in features produce no notes and missing data is handled', () => {
  assert.deepEqual(optionalFeatureNotes({ apiKeyRequired: false, features: { medication_schedule: response.features.medication_schedule } }), []);
  assert.deepEqual(optionalFeatureNotes(null), []);
});
