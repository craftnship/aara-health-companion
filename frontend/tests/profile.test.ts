import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  ABOUT_FIELDS, ALLERGY_FIELDS, LIST_FIELDS, PROFILE_STRINGS, allergiesPayload, emptyForm, fromForm, localized, missingRequired,
  optionLabel, profileStrings, toForm,
} from '../src/profileUi.ts';
import { answerLabel } from '../src/conversationUi.ts';

const DEVANAGARI = /[ऀ-ॿ]/;
const TAMIL = /[஀-௿]/;
const condition = { id: 'cond-diabetes', name: 'Type 2 diabetes', name_ta: 'டைப் 2 நீரிழிவு நோய்', name_hi: 'टाइप 2 डायबिटीज़', diagnosedYear: null, notes: null };

test('the six required sections (plus notes) are labelled in all three languages', () => {
  const keys = ['about', 'conditions', 'allergies', 'treatments', 'doctors', 'appointments', 'notes'];
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) {
    assert.deepEqual(Object.keys(PROFILE_STRINGS[lang].sections).sort(), [...keys].sort(), lang);
  }
  assert.equal(profileStrings('en-IN').sections.about, 'About Me');
  assert.equal(profileStrings('en-IN').sections.appointments, 'Upcoming Appointments');
  assert.ok(DEVANAGARI.test(profileStrings('hi-IN').sections.conditions));
  assert.ok(TAMIL.test(profileStrings('ta-IN').sections.doctors));
});

test('every language has the same profile labels, and every field and option is labelled', () => {
  const en = PROFILE_STRINGS['en-IN'];
  const allFields = [...ABOUT_FIELDS, ...ALLERGY_FIELDS, ...Object.values(LIST_FIELDS).flat()];
  for (const lang of ['ta-IN', 'hi-IN', 'en-IN'] as const) {
    const s = PROFILE_STRINGS[lang];
    assert.deepEqual(Object.keys(s).sort(), Object.keys(en).sort(), lang);
    for (const f of allFields) {
      assert.ok(s.fields[f.key], `${lang} field ${f.key}`);
      for (const o of f.options ?? []) assert.ok(s.options[o], `${lang} option ${o}`);
    }
    assert.deepEqual(Object.keys(s.allergyStatus).sort(), ['known', 'none_known', 'unknown']);
  }
});

test('the record notice separates history from medical advice in every language', () => {
  assert.match(profileStrings('en-IN').notice, /or medical advice/);
  assert.match(profileStrings('hi-IN').notice, /चिकित्सा सलाह नहीं/);
  assert.match(profileStrings('ta-IN').notice, /மருத்துவ ஆலோசனையோ அல்ல/);
});

test('form conversion: blanks become "not recorded" (null), numbers parse, ids are kept', () => {
  const form = toForm(condition, LIST_FIELDS.conditions);
  assert.deepEqual(form, { name: 'Type 2 diabetes', diagnosedYear: '', notes: '', id: 'cond-diabetes' });
  const payload = fromForm({ ...form, diagnosedYear: ' 2015 ', notes: '   ' }, LIST_FIELDS.conditions);
  assert.deepEqual(payload, { id: 'cond-diabetes', name: 'Type 2 diabetes', diagnosedYear: 2015, notes: null });
  assert.ok(!('name_ta' in payload), 'translations are never sent from the form');
  assert.deepEqual(fromForm(toForm({ age: 67, dateOfBirth: null }, ABOUT_FIELDS), ABOUT_FIELDS).dateOfBirth, null);
});

test('new rows start empty except required selects, and required fields are checked', () => {
  assert.equal(emptyForm(LIST_FIELDS.treatments).kind, 'treatment');
  assert.equal(emptyForm(LIST_FIELDS.appointments).status, 'scheduled');
  assert.equal(emptyForm(ALLERGY_FIELDS).severity, '');
  assert.deepEqual(missingRequired(emptyForm(LIST_FIELDS.appointments), LIST_FIELDS.appointments), ['date']);
  assert.deepEqual(missingRequired({ text: '  ' }, LIST_FIELDS.notes), ['text']);
});

test('allergy payload keeps unknown and no-known-allergies distinct and never sends stray items', () => {
  const rows = [{ substance: 'Penicillin', reaction: 'Rash', severity: '' }];
  assert.deepEqual(allergiesPayload('unknown', rows), { status: 'unknown', items: [] });
  assert.deepEqual(allergiesPayload('none_known', rows), { status: 'none_known', items: [] });
  assert.deepEqual(allergiesPayload('known', rows), { status: 'known', items: [{ substance: 'Penicillin', reaction: 'Rash', severity: null }] });
});

test('recorded translations are shown per language, otherwise the value as recorded', () => {
  assert.equal(localized(condition, 'name', 'ta-IN'), 'டைப் 2 நீரிழிவு நோய்');
  assert.equal(localized(condition, 'name', 'hi-IN'), 'टाइप 2 डायबिटीज़');
  assert.equal(localized(condition, 'name', 'en-IN'), 'Type 2 diabetes');
  assert.equal(localized({ name: 'Glaucoma', name_hi: null }, 'name', 'hi-IN'), 'Glaucoma');
  assert.equal(localized({ purpose: null }, 'purpose', 'en-IN'), null, 'missing stays missing (shown as "not recorded")');
});

test('option labels and profile answer label are localised', () => {
  assert.equal(optionLabel(profileStrings('hi-IN'), 'hospitalization'), 'अस्पताल में भर्ती');
  assert.equal(optionLabel(profileStrings('en-IN'), 'something-new'), 'something-new');
  const base = { conversationId: null, safety: 'normal', safetyLevel: 'normal' };
  assert.equal(answerLabel({ ...base, intent: 'profile_appointments' }, 'en-IN'), 'Aara · Health record');
  assert.equal(answerLabel({ ...base, intent: 'profile_conditions' }, 'hi-IN'), 'आरा · स्वास्थ्य रिकॉर्ड');
  assert.equal(answerLabel({ ...base, intent: 'profile_conditions', conversationId: 'c1' }, 'en-IN'), 'Aara · Health conversation',
    'inside an active conversation the label stays the conversation one');
});

test('demo-only reset is labelled and its confirmation explains what is replaced and what is kept', () => {
  const checks = {
    'en-IN': { demo: /Demo only/, replaced: /edited profile data will be replaced/, unknown: /Unknown/, kept: /Medicine confirmations and symptom conversations will not change/ },
    'hi-IN': { demo: /सिर्फ़ डेमो/, replaced: /बदली हुई सारी प्रोफ़ाइल जानकारी/, unknown: /अज्ञात/, kept: /दवाई की पुष्टियाँ और लक्षण बातचीत नहीं बदलेंगी/ },
    'ta-IN': { demo: /டெமோ மட்டும்/, replaced: /திருத்திய அனைத்து சுயவிவரத் தகவல்களும்/, unknown: /தெரியவில்லை/, kept: /மருந்து உறுதிப்படுத்தல்களும் அறிகுறி உரையாடல்களும் மாறாது/ },
  } as const;
  for (const [lang, c] of Object.entries(checks)) {
    const s = profileStrings(lang as 'en-IN');
    assert.match(s.reset, c.demo, lang);
    assert.match(s.resetTitle, c.demo, lang);
    assert.match(s.resetBody, c.replaced, lang);
    assert.match(s.resetBody, c.unknown, lang);
    assert.match(s.resetBody, c.kept, lang);
    assert.ok(s.resetConfirm && s.resetFailed);
  }
});

test('profile notice says patient-recorded and not clinician-verified in every language', () => {
  assert.match(profileStrings('en-IN').notice, /Patient-recorded.*not clinician-verified/);
  assert.match(profileStrings('hi-IN').notice, /मरीज़ द्वारा दर्ज.*डॉक्टर द्वारा सत्यापित जानकारी/);
  assert.match(profileStrings('ta-IN').notice, /நோயாளி பதிவு செய்த.*மருத்துவரால் சரிபார்க்கப்பட்ட/);
});
