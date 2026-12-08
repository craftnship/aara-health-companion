// Home dashboard (Sprint 4): types for /api/home and labels. Pure; unit tested with `node --test`.
// Every number shown comes from stored records. An unconfirmed dose is "not yet confirmed" — never "missed".
import type { Lang } from './i18n.ts';

export type Dose = { medicineId: string; name: string; name_ta?: string | null; name_hi?: string | null; strength: string | null; time: string | null;
  instruction: string | null; instruction_ta?: string | null; instruction_hi?: string | null; dose: string | null; verification: string;
  source: string; prescriptionId: string | null; status: 'confirmed' | 'not_yet_confirmed'; confirmedAt: string | null;
  timeState: 'upcoming' | 'time_passed' | 'unknown'; complete: boolean; missing: string[] };
export type NextTask = { kind: 'dose'; medicineId: string; name: string; strength: string | null; time: string }
  | { kind: 'confirm_earlier'; count: number } | { kind: 'review'; prescriptionId: string; title: string }
  | { kind: 'appointment'; date: string; time: string | null } | null;
export type Reminder = { id: string; kind: 'dose' | 'appointment' | 'review'; name?: string; strength?: string | null; time?: string | null;
  state?: string; date?: string; daysAway?: number; doctor?: string | null; title?: string; prescriptionId?: string; medicineId?: string };
export type Activity = { kind: string; at: string; dateType: string; title: string; detail: string | null; source: string; basis: string };
export type Appointment = { id: string; date: string; time: string | null; doctor?: string | null; purpose?: string | null; purpose_ta?: string | null;
  purpose_hi?: string | null; location?: string | null; status?: string } | null;
export type HomeData = {
  date: string; time: string; timezone: string;
  counts: { medicines: number; scheduledDoses: number; confirmedDoses: number; notYetConfirmed: number; incomplete: number };
  doses: Dose[]; nextTask: NextTask; appointment: Appointment; pendingReviews: { id: string; title: string; synthetic: boolean }[];
  activity: Activity[]; reminders: Reminder[]; dismissedToday: number; remindersNotice: string;
  patient: { name: string; name_ta?: string; name_hi?: string; language: string };
};

export type HomeStrings = {
  language: string; change: string; talkTitle: string; talkSub: string; talkVoice: string; talkType: string; continueChat: (n: number) => string;
  todayTitle: string; medicines: (n: number) => string; doses: (n: number) => string; confirmed: (n: number) => string; notYet: (n: number) => string;
  progress: (c: number, t: number) => string; snapshotNote: string; reviewsPending: (n: number) => string;
  nextTitle: string; nextDose: (what: string, time: string) => string; nextConfirmEarlier: (n: number) => string; nextReview: (t: string) => string;
  nextAppointment: (d: string) => string; nothingNext: string;
  routineTitle: string; routineEmpty: string; statusConfirmed: string; statusNotYet: string; statusIncomplete: string; scheduled: string;
  timePassed: string; upcoming: string; instructionsMissing: string; tookThis: string;
  apptTitle: string; noAppt: string; timeNotRecorded: string; seeAppointments: string; doctor: string; place: string; purpose: string;
  remindersTitle: string; noReminders: string; reminderDose: (what: string, time: string, passed: boolean) => string;
  reminderAppt: (days: number, date: string) => string; reminderReview: (t: string) => string; dismiss: string; dismissNote: string; inAppOnly: string;
  activityTitle: string; noActivity: string; kinds: Record<string, string>; dateTypes: Record<string, string>; openTimeline: string;
  quickTitle: string; quickRx: string; quickSymptoms: string; quickSummary: string; quickTimeline: string; quickCircle: string;
  loading: string; loadError: string; retry: string;
};

const en: HomeStrings = {
  language: 'Language', change: 'Change', talkTitle: 'Talk to Aara',
  talkSub: 'Ask about your medicines or tell Aara how you feel. The microphone starts only when you press Start talking.',
  talkVoice: '🎙 Talk to Aara', talkType: '⌨ Type a question instead', continueChat: n => `Continue conversation (${n} messages)`,
  todayTitle: "Today's care", medicines: n => `${n} ${n === 1 ? 'medicine' : 'medicines'}`, doses: n => `${n} scheduled ${n === 1 ? 'dose' : 'doses'} today`,
  confirmed: n => `${n} confirmed by you`, notYet: n => `${n} not yet confirmed`, progress: (c, t) => `${c} of ${t} doses confirmed`,
  snapshotNote: 'From your recorded schedule and the doses you confirmed. A dose that is not confirmed is not counted as missed.',
  reviewsPending: n => `${n} prescription${n === 1 ? '' : 's'} waiting for your review`,
  nextTitle: 'Next', nextDose: (w, t) => `${w} at ${t}`, nextConfirmEarlier: n => `${n} earlier ${n === 1 ? 'dose is' : 'doses are'} not yet confirmed`,
  nextReview: t => `Review “${t}”`, nextAppointment: d => `Appointment on ${d}`, nothingNext: 'Nothing else is scheduled for today.',
  routineTitle: 'Medication routine', routineEmpty: 'No medicines are recorded in your schedule.', statusConfirmed: 'Confirmed',
  statusNotYet: 'Not yet confirmed', statusIncomplete: 'Information incomplete', scheduled: 'Scheduled', timePassed: 'Time has passed',
  upcoming: 'Coming up', instructionsMissing: 'Instructions not recorded', tookThis: 'I took this',
  apptTitle: 'Upcoming appointment', noAppt: 'No upcoming appointment is recorded.', timeNotRecorded: 'Time not recorded',
  seeAppointments: 'See all appointments', doctor: 'Doctor', place: 'Place', purpose: 'Purpose',
  remindersTitle: 'Reminders', noReminders: 'No reminders right now.',
  reminderDose: (w, t, p) => p ? `${w} was scheduled for ${t} — not yet confirmed.` : `${w} is scheduled for ${t}.`,
  reminderAppt: (d, date) => d === 0 ? `Appointment today (${date}).` : d === 1 ? `Appointment tomorrow (${date}).` : `Appointment in ${d} days (${date}).`,
  reminderReview: t => `“${t}” is waiting for your review.`, dismiss: 'Dismiss',
  dismissNote: 'Dismissing hides a reminder for today. It does not record a dose — use “I took this” for that.',
  inAppOnly: 'Reminders appear only inside Aara while it is open. There are no push notifications, SMS or e-mail, and Aara does not monitor you when it is closed.',
  activityTitle: 'Recent health activity', noActivity: 'Nothing recorded yet.',
  kinds: { prescription_confirmed: 'Prescription confirmed by you', medication_updated: 'Medicine record updated', medication_added: 'Medicine added',
    medication_stopped: 'Medicine stopped', symptom_recorded: 'Symptom recorded', concern_recorded: 'Question saved for your clinician' },
  dateTypes: { recorded_date: 'Recorded', recorded_change_date: 'Change recorded' }, openTimeline: 'Open the full timeline',
  quickTitle: 'Quick access', quickRx: 'Prescriptions', quickSymptoms: 'Symptom journal', quickSummary: 'Consultation summary',
  quickTimeline: 'Health timeline', quickCircle: 'Care Circle (demo)', loading: 'Loading today’s care…', loadError: 'Could not load today’s care.', retry: 'Try again',
};
const hi: HomeStrings = {
  language: 'भाषा', change: 'बदलें', talkTitle: 'आरा से बात करें',
  talkSub: 'अपनी दवाइयों के बारे में पूछिए या बताइए कि आप कैसा महसूस कर रही हैं। माइक्रोफ़ोन तभी चालू होता है जब आप “बोलना शुरू करें” दबाती हैं।',
  talkVoice: '🎙 आरा से बात करें', talkType: '⌨ इसके बजाय टाइप करें', continueChat: n => `बातचीत जारी रखें (${n} संदेश)`,
  todayTitle: 'आज की देखभाल', medicines: n => `${n} दवाइयाँ`, doses: n => `आज ${n} तय खुराक`, confirmed: n => `${n} की आपने पुष्टि की`,
  notYet: n => `${n} की अभी पुष्टि नहीं`, progress: (c, t) => `${t} में से ${c} खुराक की पुष्टि हुई`,
  snapshotNote: 'यह आपकी दर्ज दवा-सूची और आपकी पुष्टि की गई खुराक से है। जिस खुराक की पुष्टि नहीं हुई, उसे छूटी हुई नहीं माना जाता।',
  reviewsPending: n => `${n} पर्चे आपकी जाँच का इंतज़ार कर रहे हैं`,
  nextTitle: 'अगला', nextDose: (w, t) => `${w}, ${t} बजे`, nextConfirmEarlier: n => `पहले की ${n} खुराक की अभी पुष्टि नहीं हुई`,
  nextReview: t => `“${t}” जाँचें`, nextAppointment: d => `${d} को अपॉइंटमेंट`, nothingNext: 'आज के लिए और कुछ तय नहीं है।',
  routineTitle: 'दवा की दिनचर्या', routineEmpty: 'आपकी सूची में कोई दवा दर्ज नहीं है।', statusConfirmed: 'पुष्टि हुई', statusNotYet: 'अभी पुष्टि नहीं',
  statusIncomplete: 'जानकारी अधूरी', scheduled: 'तय', timePassed: 'समय निकल गया', upcoming: 'आने वाली', instructionsMissing: 'निर्देश दर्ज नहीं', tookThis: 'मैंने ले ली',
  apptTitle: 'आने वाली अपॉइंटमेंट', noAppt: 'कोई आने वाली अपॉइंटमेंट दर्ज नहीं है।', timeNotRecorded: 'समय दर्ज नहीं', seeAppointments: 'सभी अपॉइंटमेंट देखें',
  doctor: 'डॉक्टर', place: 'जगह', purpose: 'कारण',
  remindersTitle: 'याद-दहानी', noReminders: 'अभी कोई याद-दहानी नहीं।',
  reminderDose: (w, t, p) => p ? `${w} ${t} बजे के लिए तय थी — अभी पुष्टि नहीं हुई।` : `${w} ${t} बजे के लिए तय है।`,
  reminderAppt: (d, date) => d === 0 ? `आज अपॉइंटमेंट है (${date})।` : d === 1 ? `कल अपॉइंटमेंट है (${date})।` : `${d} दिन बाद अपॉइंटमेंट है (${date})।`,
  reminderReview: t => `“${t}” आपकी जाँच का इंतज़ार कर रहा है।`, dismiss: 'हटाएँ',
  dismissNote: 'हटाने से याद-दहानी सिर्फ़ आज के लिए छिपती है। इससे खुराक दर्ज नहीं होती — उसके लिए “मैंने ले ली” दबाइए।',
  inAppOnly: 'याद-दहानी सिर्फ़ आरा खुली होने पर ऐप के अंदर दिखती है। कोई पुश नोटिफ़िकेशन, SMS या ई-मेल नहीं है, और आरा बंद होने पर आपकी निगरानी नहीं करती।',
  activityTitle: 'हाल की स्वास्थ्य गतिविधि', noActivity: 'अभी कुछ दर्ज नहीं।',
  kinds: { prescription_confirmed: 'आपने पर्चे की पुष्टि की', medication_updated: 'दवा रिकॉर्ड बदला', medication_added: 'दवा जोड़ी गई', medication_stopped: 'दवा बंद',
    symptom_recorded: 'लक्षण दर्ज', concern_recorded: 'डॉक्टर के लिए सवाल सेव' },
  dateTypes: { recorded_date: 'दर्ज', recorded_change_date: 'बदलाव दर्ज' }, openTimeline: 'पूरी समयरेखा खोलें',
  quickTitle: 'जल्दी पहुँचें', quickRx: 'पर्चे', quickSymptoms: 'लक्षण डायरी', quickSummary: 'परामर्श सारांश', quickTimeline: 'स्वास्थ्य समयरेखा',
  quickCircle: 'केयर सर्कल (डेमो)', loading: 'आज की देखभाल लोड हो रही है…', loadError: 'आज की देखभाल लोड नहीं हो सकी।', retry: 'फिर कोशिश करें',
};
const ta: HomeStrings = {
  language: 'மொழி', change: 'மாற்று', talkTitle: 'ஆராவிடம் பேசுங்கள்',
  talkSub: 'உங்கள் மருந்துகள் பற்றிக் கேளுங்கள் அல்லது உங்கள் உடல்நிலையைச் சொல்லுங்கள். “பேசத் தொடங்கு” அழுத்திய பிறகே மைக்ரோஃபோன் இயங்கும்.',
  talkVoice: '🎙 ஆராவிடம் பேசு', talkType: '⌨ பதிலாக தட்டச்சு செய்', continueChat: n => `உரையாடலைத் தொடரு (${n} செய்திகள்)`,
  todayTitle: 'இன்றைய பராமரிப்பு', medicines: n => `${n} மருந்துகள்`, doses: n => `இன்று ${n} திட்டமிட்ட அளவுகள்`, confirmed: n => `${n} நீங்கள் உறுதிப்படுத்தியவை`,
  notYet: n => `${n} இன்னும் உறுதிப்படுத்தவில்லை`, progress: (c, t) => `${t}-இல் ${c} அளவுகள் உறுதிப்படுத்தப்பட்டன`,
  snapshotNote: 'இது உங்கள் பதிவான அட்டவணையிலிருந்தும் நீங்கள் உறுதிப்படுத்திய அளவுகளிலிருந்தும் வருகிறது. உறுதிப்படுத்தாத அளவு தவறியதாகக் கணக்கிடப்படாது.',
  reviewsPending: n => `${n} மருந்துச்சீட்டுகள் உங்கள் சரிபார்ப்புக்குக் காத்திருக்கின்றன`,
  nextTitle: 'அடுத்து', nextDose: (w, t) => `${w}, ${t}`, nextConfirmEarlier: n => `முன்பு இருந்த ${n} அளவுகள் இன்னும் உறுதிப்படுத்தப்படவில்லை`,
  nextReview: t => `“${t}” சரிபார்க்கவும்`, nextAppointment: d => `${d} அன்று சந்திப்பு`, nothingNext: 'இன்றைக்கு வேறு எதுவும் திட்டமிடப்படவில்லை.',
  routineTitle: 'மருந்து அட்டவணை', routineEmpty: 'உங்கள் அட்டவணையில் எந்த மருந்தும் பதிவாகவில்லை.', statusConfirmed: 'உறுதிப்படுத்தப்பட்டது',
  statusNotYet: 'இன்னும் உறுதிப்படுத்தவில்லை', statusIncomplete: 'தகவல் முழுமையில்லை', scheduled: 'திட்டமிடப்பட்டது', timePassed: 'நேரம் கடந்துவிட்டது',
  upcoming: 'வரவிருக்கிறது', instructionsMissing: 'வழிமுறைகள் பதிவாகவில்லை', tookThis: 'எடுத்தேன்',
  apptTitle: 'வரவிருக்கும் சந்திப்பு', noAppt: 'வரவிருக்கும் சந்திப்பு எதுவும் பதிவாகவில்லை.', timeNotRecorded: 'நேரம் பதிவாகவில்லை',
  seeAppointments: 'எல்லா சந்திப்புகளையும் பார்', doctor: 'மருத்துவர்', place: 'இடம்', purpose: 'காரணம்',
  remindersTitle: 'நினைவூட்டல்கள்', noReminders: 'இப்போது நினைவூட்டல்கள் இல்லை.',
  reminderDose: (w, t, p) => p ? `${w} ${t}-க்குத் திட்டமிடப்பட்டிருந்தது — இன்னும் உறுதிப்படுத்தவில்லை.` : `${w} ${t}-க்குத் திட்டமிடப்பட்டுள்ளது.`,
  reminderAppt: (d, date) => d === 0 ? `இன்று சந்திப்பு (${date}).` : d === 1 ? `நாளை சந்திப்பு (${date}).` : `${d} நாட்களில் சந்திப்பு (${date}).`,
  reminderReview: t => `“${t}” உங்கள் சரிபார்ப்புக்குக் காத்திருக்கிறது.`, dismiss: 'மறை',
  dismissNote: 'மறைத்தால் நினைவூட்டல் இன்றைக்கு மட்டும் மறையும். அது அளவைப் பதிவு செய்யாது — அதற்கு “எடுத்தேன்” அழுத்துங்கள்.',
  inAppOnly: 'நினைவூட்டல்கள் ஆரா திறந்திருக்கும்போது செயலிக்குள் மட்டுமே தெரியும். புஷ் அறிவிப்பு, SMS, மின்னஞ்சல் எதுவும் இல்லை; ஆரா மூடியிருக்கும்போது உங்களைக் கண்காணிக்காது.',
  activityTitle: 'சமீபத்திய உடல்நலச் செயல்பாடு', noActivity: 'இன்னும் எதுவும் பதிவாகவில்லை.',
  kinds: { prescription_confirmed: 'நீங்கள் உறுதிப்படுத்திய மருந்துச்சீட்டு', medication_updated: 'மருந்துப் பதிவு மாறியது', medication_added: 'மருந்து சேர்க்கப்பட்டது',
    medication_stopped: 'மருந்து நிறுத்தப்பட்டது', symptom_recorded: 'அறிகுறி பதிவானது', concern_recorded: 'மருத்துவருக்கான கேள்வி சேமிக்கப்பட்டது' },
  dateTypes: { recorded_date: 'பதிவு', recorded_change_date: 'மாற்றம் பதிவு' }, openTimeline: 'முழுக் காலவரிசையைத் திற',
  quickTitle: 'விரைவு அணுகல்', quickRx: 'மருந்துச்சீட்டுகள்', quickSymptoms: 'அறிகுறிப் பதிவு', quickSummary: 'ஆலோசனைச் சுருக்கம்', quickTimeline: 'உடல்நலக் காலவரிசை',
  quickCircle: 'பராமரிப்பு வட்டம் (டெமோ)', loading: 'இன்றைய பராமரிப்பு ஏற்றப்படுகிறது…', loadError: 'இன்றைய பராமரிப்பை ஏற்ற முடியவில்லை.', retry: 'மீண்டும் முயலு',
};
export const HOME_STRINGS: Record<Lang, HomeStrings> = { 'en-IN': en, 'hi-IN': hi, 'ta-IN': ta };
export function homeStrings(lang: Lang): HomeStrings { return HOME_STRINGS[lang] ?? en; }

/** The status label for one dose: confirmation comes first; a passed time is only "time has passed", never "missed". */
export function doseStatus(d: Dose, s: HomeStrings): { label: string; icon: string; tone: 'done' | 'pending' | 'incomplete'; timing: string | null } {
  if (!d.complete) return { label: s.statusIncomplete, icon: '!', tone: 'incomplete', timing: null };
  if (d.status === 'confirmed') return { label: s.statusConfirmed, icon: '✓', tone: 'done', timing: null };
  return { label: s.statusNotYet, icon: '○', tone: 'pending', timing: d.timeState === 'time_passed' ? s.timePassed : d.timeState === 'upcoming' ? s.upcoming : null };
}

export function localName(x: { name: string; name_ta?: string | null; name_hi?: string | null }, lang: string): string {
  return (lang === 'ta-IN' ? x.name_ta : lang === 'hi-IN' ? x.name_hi : null) || x.name;
}
