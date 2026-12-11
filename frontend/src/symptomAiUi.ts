// EXPERIMENTAL symptom extraction (Cognitive Layer Phase 2): provenance badge, review card and synthetic scenario
// selector labels. Pure and unit tested with `node --test`. Everything here is shown only when the backend reports the
// local experimental mode as enabled; the hosted demo never enables it.
import type { Lang } from './i18n.ts';

export type Extraction = { provider: 'openai' | 'local' | 'local_fallback'; reason: string | null };
export type ReviewItem = { id: string; label: string; text: string; removable: boolean };
export type Scenario = { id: string; language: string; set: string; text: string; kind: 'symptom' | 'urgent' };
export type Badge = { label: string; tone: 'ai' | 'local' | 'fallback' };

type Strings = {
  openai: string; local: string; localUrgent: string; localNotScenario: string; localLimit: string;
  fallbackTimeout: string; fallbackUnavailable: string; thinking: string;
  reviewTitle: string; reviewHelp: string; keep: string; fixed: string; save: string; dontSave: string; removeAll: string;
  yes: string; no: string; scenariosTitle: string; scenariosNote: string; syntheticTag: string; urgentTag: string;
};

const en: Strings = {
  openai: 'OpenAI — Experimental extraction', local: 'Local rules', localUrgent: 'Local rules — urgent safety check (not sent)',
  localNotScenario: 'Local rules — not a bundled scenario (not sent)', localLimit: 'Local rules — request limit reached (not sent)',
  fallbackTimeout: 'Local fallback — Timeout', fallbackUnavailable: 'Local fallback — Provider unavailable',
  thinking: 'Checking safety locally, then extracting details (experimental)…',
  reviewTitle: 'Check what Aara noted from your words', keep: 'Keep',
  reviewHelp: 'Untick anything that is wrong. Nothing is saved until you choose “Save summary”. This is not a diagnosis.',
  fixed: 'This check is about this symptom', save: 'Save summary', dontSave: "Don't save", removeAll: 'Remove all extracted details',
  yes: 'Yes', no: 'No', scenariosTitle: 'Synthetic demo scenarios (experimental)',
  scenariosNote: 'Pre-written synthetic messages for the demonstration, sent as typed text (not speech recognition). Only these exact texts may be sent to OpenAI; urgent ones never are.',
  syntheticTag: 'Synthetic scenario', urgentTag: 'urgent — handled locally',
};
const hi: Strings = {
  openai: 'OpenAI — प्रायोगिक जानकारी निकालना', local: 'स्थानीय नियम', localUrgent: 'स्थानीय नियम — तुरंत सुरक्षा जाँच (भेजा नहीं गया)',
  localNotScenario: 'स्थानीय नियम — तैयार परिदृश्य नहीं (भेजा नहीं गया)', localLimit: 'स्थानीय नियम — अनुरोध सीमा पूरी (भेजा नहीं गया)',
  fallbackTimeout: 'स्थानीय विकल्प — समय समाप्त', fallbackUnavailable: 'स्थानीय विकल्प — सेवा उपलब्ध नहीं',
  thinking: 'पहले स्थानीय सुरक्षा जाँच, फिर जानकारी निकाली जा रही है (प्रायोगिक)…',
  reviewTitle: 'देखिए, आरा ने आपके शब्दों से क्या लिखा', keep: 'रखें',
  reviewHelp: 'जो ग़लत हो, उसका निशान हटा दीजिए। “सारांश सेव करें” चुनने तक कुछ भी सेव नहीं होता। यह निदान नहीं है।',
  fixed: 'यह जाँच इसी लक्षण के बारे में है', save: 'सारांश सेव करें', dontSave: 'सेव न करें', removeAll: 'निकाली गई सारी जानकारी हटाएँ',
  yes: 'हाँ', no: 'नहीं', scenariosTitle: 'कृत्रिम डेमो परिदृश्य (प्रायोगिक)',
  scenariosNote: 'डेमो के लिए पहले से लिखे कृत्रिम संदेश, टाइप किए गए पाठ की तरह भेजे जाते हैं (आवाज़ पहचान नहीं)। केवल यही सटीक पाठ OpenAI को भेजे जा सकते हैं; तुरंत वाले कभी नहीं।',
  syntheticTag: 'कृत्रिम परिदृश्य', urgentTag: 'तुरंत — स्थानीय रूप से संभाला गया',
};
const ta: Strings = {
  openai: 'OpenAI — சோதனை முறை விவரப் பிரித்தெடுப்பு', local: 'உள்ளூர் விதிகள்', localUrgent: 'உள்ளூர் விதிகள் — அவசர பாதுகாப்புச் சோதனை (அனுப்பப்படவில்லை)',
  localNotScenario: 'உள்ளூர் விதிகள் — தயார் சூழ்நிலை அல்ல (அனுப்பப்படவில்லை)', localLimit: 'உள்ளூர் விதிகள் — கோரிக்கை வரம்பு (அனுப்பப்படவில்லை)',
  fallbackTimeout: 'உள்ளூர் மாற்று — நேரம் முடிந்தது', fallbackUnavailable: 'உள்ளூர் மாற்று — சேவை கிடைக்கவில்லை',
  thinking: 'முதலில் உள்ளூர் பாதுகாப்புச் சோதனை, பிறகு விவரங்கள் பிரித்தெடுக்கப்படுகின்றன (சோதனை முறை)…',
  reviewTitle: 'உங்கள் வார்த்தைகளிலிருந்து ஆரா குறித்ததைச் சரிபாருங்கள்', keep: 'வைத்திரு',
  reviewHelp: 'தவறானதன் குறியை நீக்குங்கள். “சுருக்கத்தைச் சேமி” தேர்வு செய்யும் வரை எதுவும் சேமிக்கப்படாது. இது நோய் கண்டறிதல் அல்ல.',
  fixed: 'இந்தச் சோதனை இந்த அறிகுறியைப் பற்றியது', save: 'சுருக்கத்தைச் சேமி', dontSave: 'சேமிக்க வேண்டாம்', removeAll: 'பிரித்தெடுத்த எல்லா விவரங்களையும் நீக்கு',
  yes: 'ஆமா', no: 'இல்லை', scenariosTitle: 'செயற்கை டெமோ சூழ்நிலைகள் (சோதனை முறை)',
  scenariosNote: 'டெமோவுக்காக முன்பே எழுதிய செயற்கைச் செய்திகள், தட்டச்சு உரையாக அனுப்பப்படுகின்றன (குரல் அறிதல் அல்ல). இந்தச் சரியான உரைகள் மட்டுமே OpenAI-க்கு அனுப்பப்படலாம்; அவசரமானவை ஒருபோதும் இல்லை.',
  syntheticTag: 'செயற்கைச் சூழ்நிலை', urgentTag: 'அவசரம் — உள்ளூரில் கையாளப்பட்டது',
};
const STRINGS: Record<Lang, Strings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function symptomAiStrings(lang: string): Strings { return STRINGS[lang as Lang] ?? en; }

/** The badge for the path that ACTUALLY ran. A fallback is never shown as an OpenAI success. */
export function extractionBadge(e: Extraction | null | undefined, lang: string): Badge | null {
  if (!e) return null;
  const s = symptomAiStrings(lang);
  if (e.provider === 'openai') return { label: s.openai, tone: 'ai' };
  if (e.provider === 'local_fallback') return { label: e.reason === 'timeout' ? s.fallbackTimeout : s.fallbackUnavailable, tone: 'fallback' };
  const label = e.reason === 'urgent_local' ? s.localUrgent : e.reason === 'not_bundled_scenario' ? s.localNotScenario
    : e.reason === 'local_rate_limit' ? s.localLimit : s.local;
  return { label, tone: 'local' };
}

/** Toggle one review item; the symptom the check is about can never be removed here. */
export function toggleExcluded(excluded: string[], items: ReviewItem[], id: string): string[] {
  const item = items.find(i => i.id === id);
  if (!item || !item.removable) return excluded;
  return excluded.includes(id) ? excluded.filter(x => x !== id) : [...excluded, id].sort();
}

export function excludeAll(items: ReviewItem[]): string[] {
  return items.filter(i => i.removable).map(i => i.id).sort();
}

/** Only bundled synthetic scenarios with a known kind are offered. */
export function safeScenarios(data: unknown): Scenario[] {
  const list = (data as { synthetic?: boolean; scenarios?: unknown })?.synthetic === true ? (data as { scenarios: unknown }).scenarios : null;
  return Array.isArray(list) ? (list as Scenario[]).filter(s => s && typeof s.text === 'string' && s.text.length > 0
    && s.text.length <= 400 && (s.kind === 'symptom' || s.kind === 'urgent')) : [];
}
