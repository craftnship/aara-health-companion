// Display preferences (Sprint 4). Stored on this device only (localStorage); they contain no health information.
import type { Lang } from './i18n.ts';

export type TextSize = 'standard' | 'large';
export type DisplayPrefs = { textSize: TextSize; reduceMotion: boolean };
export const DEFAULT_PREFS: DisplayPrefs = { textSize: 'standard', reduceMotion: false };
export const PREFS_KEY = 'aara.display';

type StorageLike = { getItem(k: string): string | null; setItem(k: string, v: string): void };
const store = (): StorageLike | null => { try { return typeof localStorage === 'undefined' ? null : localStorage; } catch { return null; } };

/** Only the two allowlisted fields are read back; anything else in storage is ignored. */
export function readPrefs(s: StorageLike | null = store()): DisplayPrefs {
  try {
    const raw = JSON.parse(s?.getItem(PREFS_KEY) ?? 'null');
    return { textSize: raw?.textSize === 'large' ? 'large' : 'standard', reduceMotion: raw?.reduceMotion === true };
  } catch { return { ...DEFAULT_PREFS }; }
}
export function savePrefs(p: DisplayPrefs, s: StorageLike | null = store()): void {
  try { s?.setItem(PREFS_KEY, JSON.stringify({ textSize: p.textSize, reduceMotion: p.reduceMotion })); } catch { /* storage blocked: defaults apply */ }
}
/** Classes on <html>: large text scales every rem-based size; reduced motion turns transitions and smooth scrolling off. */
export function prefClasses(p: DisplayPrefs): string[] {
  return [p.textSize === 'large' ? 'text-large' : '', p.reduceMotion ? 'reduce-motion' : ''].filter(Boolean);
}

export type SettingsStrings = { open: string; title: string; textSize: string; standard: string; large: string; motion: string; motionHint: string;
  language: string; rate: string; slower: string; faster: string; stored: string; close: string; skip: string };
export const SETTINGS_STRINGS: Record<Lang, SettingsStrings> = {
  'en-IN': { open: '⚙ Display settings', title: 'Display settings', textSize: 'Text size', standard: 'Standard', large: 'Large', motion: 'Reduce motion',
    motionHint: 'Turns off animations and smooth scrolling. Your device setting is also respected.', language: 'Language', rate: 'Speaking speed',
    slower: 'Slower', faster: 'Faster', stored: 'Text size, motion and speaking speed are saved on this device only. Language is also saved with the synthetic patient’s profile. No health information is stored on this device.', close: 'Done', skip: 'Skip to main content' },
  'hi-IN': { open: '⚙ डिस्प्ले सेटिंग', title: 'डिस्प्ले सेटिंग', textSize: 'अक्षरों का आकार', standard: 'सामान्य', large: 'बड़ा', motion: 'हलचल कम करें',
    motionHint: 'एनिमेशन और धीमा स्क्रॉल बंद करता है। आपके डिवाइस की सेटिंग भी मानी जाती है।', language: 'भाषा', rate: 'बोलने की गति', slower: 'धीमा', faster: 'तेज़',
    stored: 'अक्षरों का आकार, हलचल और बोलने की गति सिर्फ़ इसी डिवाइस पर सेव होती हैं। भाषा नमूना मरीज़ की प्रोफ़ाइल में भी सेव होती है। इस डिवाइस पर कोई स्वास्थ्य जानकारी नहीं रखी जाती।', close: 'हो गया', skip: 'मुख्य सामग्री पर जाएँ' },
  'ta-IN': { open: '⚙ காட்சி அமைப்புகள்', title: 'காட்சி அமைப்புகள்', textSize: 'எழுத்து அளவு', standard: 'வழக்கமான', large: 'பெரிய', motion: 'அசைவைக் குறை',
    motionHint: 'அனிமேஷன்களையும் மெதுவான உருட்டலையும் அணைக்கிறது. உங்கள் சாதன அமைப்பும் மதிக்கப்படுகிறது.', language: 'மொழி', rate: 'பேசும் வேகம்',
    slower: 'மெதுவாக', faster: 'வேகமாக', stored: 'எழுத்து அளவு, அசைவு, பேசும் வேகம் இந்தச் சாதனத்தில் மட்டும் சேமிக்கப்படும். மொழி மாதிரி நோயாளியின் சுயவிவரத்திலும் சேமிக்கப்படும். இந்தச் சாதனத்தில் உடல்நலத் தகவல் எதுவும் சேமிக்கப்படாது.', close: 'முடிந்தது', skip: 'முதன்மை உள்ளடக்கத்துக்குச் செல்' },
};
