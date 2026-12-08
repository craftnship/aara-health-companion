// Application navigation (Sprint 4). Pure; unit tested with `node --test`.
import type { Lang } from './i18n.ts';

export type Screen = 'home' | 'ask' | 'health' | 'records' | 'circle';
export const SCREENS: Screen[] = ['home', 'ask', 'health', 'records', 'circle'];

export const NAV_LABELS: Record<Lang, Record<Screen, string>> = {
  'en-IN': { home: 'Home', ask: 'Ask Aara', health: 'My Health', records: 'Records', circle: 'Care Circle' },
  'hi-IN': { home: 'होम', ask: 'आरा से पूछें', health: 'मेरा स्वास्थ्य', records: 'रिकॉर्ड', circle: 'केयर सर्कल' },
  'ta-IN': { home: 'முகப்பு', ask: 'ஆராவிடம் கேள்', health: 'என் உடல்நலம்', records: 'பதிவுகள்', circle: 'பராமரிப்பு வட்டம்' },
};
export const NAV_ICONS: Record<Screen, string> = { home: '⌂', ask: '🎙', health: '♡', records: '📄', circle: '👪' };

export function navLabel(screen: Screen, lang: Lang): string { return (NAV_LABELS[lang] ?? NAV_LABELS['en-IN'])[screen]; }

/** Conversation actions from the backend still use its original screen names; map them onto the new structure. */
export function screenForTarget(target: string): Screen | null {
  return ({ today: 'home', prescriptions: 'records', profile: 'health' } as Record<string, Screen>)[target] ?? null;
}
