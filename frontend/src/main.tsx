import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { speakAll, speechTextFor, type UtteranceLike } from './speech';
import { deploymentInfo, optionalFeatureNotes } from './features';
import { classifySpeechError, isSilentSpeechError, speechDiagnostic, speechEnvironment } from './speechErrors';
import { ProfileScreen } from './ProfileScreen';
import { PrescriptionScreen } from './PrescriptionScreen';
import { medSourceLabel, rxStrings } from './rxUi';
import { formatIsoDate, localized, profileStrings, type Item, type ProfileResponse } from './profileUi';
import { LANGUAGES, instructionFor, patientName, readStoredLanguage, resolveLanguage, storeLanguage, strings, type Lang } from './i18n';
import { answerLabel, applyAnswer, askBody, emptyView, isActive, restoreView, type Answer, type Conversation, type View } from './conversationUi';

type Medicine = { id:string; name:string; strength:string; time:string; instruction:string; instruction_ta?:string; instruction_hi?:string; verified:boolean; verification?:string; confirmed_at:string|null };
type MedicinesResponse = { patient:{ name:string; name_ta?:string; name_hi?:string; age:number; language:string }; medications:Medicine[]; date:string };
type RecognitionResult = { results: ArrayLike<ArrayLike<{transcript:string}>> };
type BrowserRecognition = { lang:string; onresult:((e:RecognitionResult)=>void)|null; onerror:((e:{error:string})=>void)|null; onend:(()=>void)|null; start:()=>void; stop:()=>void };
type SpeechWindow = Window & { SpeechRecognition?:new()=>BrowserRecognition; webkitSpeechRecognition?:new()=>BrowserRecognition };

function App(){
 const [record,setRecord]=useState<MedicinesResponse|null>(null);
 // Language: this device's last choice is used instantly; the patient's saved server preference wins once loaded.
 const [language,setLanguage]=useState<Lang>(()=>resolveLanguage(null,readStoredLanguage()));
 const t=strings(language);
 const serverPreferenceApplied=useRef(false);
 // Screens share this App state, so an active symptom conversation survives navigation.
 const [screen,setScreen]=useState<'today'|'prescriptions'|'profile'>('today');
 const [nextAppointment,setNextAppointment]=useState<Item|null|undefined>(undefined);
 const p=profileStrings(language);
 const rxs=rxStrings(language);
 const [question,setQuestion]=useState('');
 const [busy,setBusy]=useState(false);
 const [listening,setListening]=useState(false);
 const [error,setError]=useState('');
 const [confirmation,setConfirmation]=useState<string|null>(null);
 const [recognition,setRecognition]=useState<BrowserRecognition|null>(null);
 // Set when the patient taps Stop, so the browser's resulting "aborted" error is not shown as a failure.
 const stoppedByUserRef=useRef(false);
 const questionInputRef=useRef<HTMLInputElement|null>(null);
 const [speaking,setSpeaking]=useState(false);
 // Hold utterances until they finish so the browser cannot garbage-collect them mid-speech.
 const utterancesRef=useRef<UtteranceLike[]>([]);
 // Conversation state lives in SQLite on the backend; the browser only mirrors the latest copy.
 const [view,setView]=useState<View>(emptyView);
 const {conversation,summary,standalone:answer}=view;
 // Read the latest conversation from a ref so voice callbacks created in an earlier render never send a stale id.
 const conversationRef=useRef<Conversation|null>(null);
 conversationRef.current=conversation;
 const chatEndRef=useRef<HTMLDivElement|null>(null);
 // Feature-level status from the backend (only configured/not-configured flags and messages; never key values).
 const [optionalNotes,setOptionalNotes]=useState<string[]>([]);
 // Hosted public demo (e.g. Vercel): per-visitor temporary data and no uploads; reported by the server.
 const [deployment,setDeployment]=useState({hostedDemo:false,uploadsEnabled:true});
 const refresh=async()=>{
  const r=await fetch('/api/medications');if(!r.ok)throw new Error('Unable to load patient');
  const data:MedicinesResponse=await r.json();setRecord(data);
  if(!serverPreferenceApplied.current){serverPreferenceApplied.current=true;const lang=resolveLanguage(data.patient.language,readStoredLanguage());setLanguage(lang);storeLanguage(lang);}
 };
 useEffect(()=>{
  refresh().catch(e=>setError(String(e)));
  fetch('/api/profile').then(r=>r.ok?r.json():null).then((d:ProfileResponse|null)=>{if(d)setNextAppointment(d.nextAppointment);}).catch(()=>{});
  fetch('/api/features').then(r=>r.ok?r.json():null).then(d=>{setOptionalNotes(optionalFeatureNotes(d));setDeployment(deploymentInfo(d));}).catch(()=>{});
  // Restore an in-progress symptom conversation after a page reload.
  fetch('/api/conversations/active').then(r=>r.ok?r.json():null).then(d=>setView(v=>restoreView(v,d))).catch(()=>{});
  return ()=>window.speechSynthesis?.cancel();
 },[]);
 useEffect(()=>{chatEndRef.current?.scrollIntoView?.({behavior:'smooth',block:'nearest'});},[conversation?.turns.length]);
 const post=async(url:string,body:unknown):Promise<Answer>=>{
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(!r.ok){const detail=await r.json().catch(()=>null);throw Error(detail?.detail||'Assistant request failed');}
  return r.json();
 };
 const stopSpeaking=()=>{window.speechSynthesis?.cancel();utterancesRef.current=[];setSpeaking(false);};
 // Speak the complete answer, always in the language the answer was given in.
 const speak=async(text:string,lang:string)=>{
  if(!('speechSynthesis' in window)){setError(strings(lang).noSynthesis);return;}
  setSpeaking(true);
  utterancesRef.current=await speakAll({
   synth:window.speechSynthesis as never,
   createUtterance:t=>new SpeechSynthesisUtterance(t) as never,
   text,lang,
   onMissingVoice:()=>setError(strings(lang).noVoice),
   onError:e=>{setError(strings(lang).speechError(e));setSpeaking(false);},
   onDone:()=>{utterancesRef.current=[];setSpeaking(false);},
  });
 };
 // Apply any assistant response and speak Aara's turn in the selected language.
 const handle=(data:Answer)=>{
  // Update the ref immediately so the very next voice answer carries the new conversation id,
  // and use a functional update so a stale render's state can never overwrite the conversation.
  if(data.conversationId&&data.conversation)conversationRef.current=data.conversation;
  setView(v=>applyAnswer(v,data));
  void speak(speechTextFor(data),data.language||language);
 };
 const run=async(fn:()=>Promise<Answer>)=>{
  setError('');setBusy(true);
  try{handle(await fn());}catch(e){setError(String(e));}finally{setBusy(false);}
 };
 const ask=async(value=question)=>{
  if(!value.trim())return;
  setQuestion('');
  await run(()=>post('/api/ask',askBody(value,language,conversationRef.current)));
 };
 const startSymptomCheck=()=>{void run(()=>post('/api/conversations',{language}));};
 const repeatQuestion=()=>conversation&&void run(()=>post(`/api/conversations/${conversation.id}/repeat`,{language}));
 const cancelConversation=()=>conversation&&void run(()=>post(`/api/conversations/${conversation.id}/cancel`,{language}));
 const saveSummary=()=>conversation&&void run(()=>post(`/api/conversations/${conversation.id}/summary`,{language}));
 const resetDemo=async()=>{
  stopSpeaking();setError('');
  try{const r=await fetch('/api/demo/reset-conversations',{method:'POST'});if(!r.ok)throw Error('Could not reset demo');conversationRef.current=null;setView(emptyView);}
  catch(e){setError(String(e));}
 };
 const active=isActive(conversation);
 // Switching language keeps the patient record, schedule and conversation; it only changes how Aara listens and speaks.
 const changeLanguage=async(lang:Lang)=>{
  if(lang===language)return;
  stopSpeaking();recognition?.stop();setListening(false);setError('');
  setLanguage(lang);storeLanguage(lang);
  try{const r=await fetch('/api/patient/preferences',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({language:lang})});if(!r.ok)throw Error();}
  catch{setError(strings(lang).preferenceNotSaved);}
 };
 const startListening=()=>{
  const w=window as SpeechWindow;const Speech=w.SpeechRecognition||w.webkitSpeechRecognition;
  if(!Speech){setError(t.noRecognition);return;}
  setError('');stoppedByUserRef.current=false;const rec=new Speech();rec.lang=language;
  rec.onresult=(e)=>{const recognized=Array.from(e.results).map(x=>x[0]?.transcript||'').join(' ');setQuestion(recognized);void ask(recognized);};
  rec.onerror=(e)=>{
   setListening(false);
   const code=e.error, env=speechEnvironment(window as never);
   // Development diagnostics: the browser's exact error code and environment only (never transcripts or health data).
   if(import.meta.env.DEV)console.info('[aara speech]',speechDiagnostic(code,rec.lang,env));
   if(isSilentSpeechError(code,stoppedByUserRef.current))return;
   const s=strings(rec.lang);
   const hint=classifySpeechError(code)==='service-unavailable'&&env.likelyUnsupportedService?` ${s.speechServiceHint}`:'';
   setError(`${s.micError(code)}${hint} [${code}]`);
   questionInputRef.current?.focus();  // typed input stays the fallback
  };
  rec.onend=()=>setListening(false);
  setRecognition(rec);
  try{rec.start();setListening(true);}catch(e){setError(String(e));setListening(false);}
 };
 const confirm=async(id:string)=>{
   setError('');try{const r=await fetch('/api/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({medicine_id:id,explicitly_confirmed:true})});if(!r.ok)throw Error('Could not save confirmation');await refresh();setConfirmation(null);}catch(e){setError(String(e));}
 };
 const formatTime=(time:string)=>{const [h,m]=time.split(':').map(Number);return new Date(2020,0,1,h,m).toLocaleTimeString(language,{hour:'numeric',minute:'2-digit'});};
 return <div className="shell" lang={language}>
  <header><div className="logo">aara<span>.</span></div><span className="tag">{t.tag}</span></header>
  <div className="demo">{t.demoBanner}</div>
  {deployment.hostedDemo&&<div className="publicDemo" role="note">{t.publicDemo}</div>}
  <nav className="screens" aria-label="Aara">{(['today','prescriptions','profile'] as const).map(s=><button key={s} aria-current={screen===s?'page':undefined} className={screen===s?'selected':''} onClick={()=>setScreen(s)}>{s==='today'?p.navToday:s==='prescriptions'?rxs.nav:p.navProfile}</button>)}</nav>
  {screen==='prescriptions'?<PrescriptionScreen language={language} onScheduleChanged={()=>{refresh().catch(e=>setError(String(e)));}} onOpenToday={()=>setScreen('today')} uploadsEnabled={deployment.uploadsEnabled}/>
  :screen==='profile'?<ProfileScreen language={language} conversationActive={active} onBackToConversation={()=>setScreen('today')} onSaved={d=>setNextAppointment(d.nextAppointment)}/>:<>
  <section className="intro"><p className="eyebrow">{t.eyebrow}</p><h1>{t.greeting(patientName(record?.patient,language))}</h1><p>{t.introSub}</p></section>
  <section className="voice card">
    <div className="label">{t.assistantLabel}</div><h2>{t.askHeading}</h2>
    <p>{t.askSub}</p>
    <div className="language" role="radiogroup" aria-label={t.languageLabel}>{LANGUAGES.map(l=><button key={l.code} role="radio" aria-checked={language===l.code} lang={l.code} className={language===l.code?'selected':''} onClick={()=>void changeLanguage(l.code)}>{l.label}</button>)}</div>
    <button className="mic" onClick={()=>{if(listening){stoppedByUserRef.current=true;recognition?.stop();setListening(false);}else startListening();}} aria-label={listening?t.stopListening:t.tapToSpeak}>{listening?t.stopListening:t.tapToSpeak}</button>
    <p className="hint">{listening?t.listening:active?t.waiting:t.tryHint}</p>
    <form onSubmit={e=>{e.preventDefault();void ask();}}><input ref={questionInputRef} value={question} onChange={e=>setQuestion(e.target.value)} placeholder={active?t.placeholderAnswer:t.placeholderQuestion} aria-label={t.placeholderQuestion}/><button disabled={busy||!question.trim()} type="submit">{busy?t.thinking:active?t.answer:t.ask}</button></form>
    <div className="convControls">
     {!active&&<button onClick={startSymptomCheck} disabled={busy}>{t.startSymptom}</button>}
     {active&&<button onClick={repeatQuestion} disabled={busy}>{t.repeatQuestion}</button>}
     {active&&<button onClick={cancelConversation} disabled={busy}>{t.cancel}</button>}
     {conversation&&conversation.status!=='cancelled'&&(conversation.symptom||conversation.safetyFlags.length>0)&&<button onClick={saveSummary} disabled={busy}>{conversation.summarySaved?t.updateSummary:t.saveSummary}</button>}
     {conversation&&<button className="ghost" onClick={()=>void resetDemo()} disabled={busy}>{t.resetDemo}</button>}
     {speaking&&<button className="ghost" onClick={stopSpeaking}>{t.stopSpeaking}</button>}
    </div>
    {conversation&&<div className={'chat '+(conversation.status==='escalated'?'urgent':'')} aria-live="polite">
     <div className="chatHead"><span className="label">{t.symptomCheckLabel}</span><span className={'chip '+conversation.status}>{t.status[conversation.status]}</span></div>
     {conversation.turns.map((turn,i)=><div key={i} className={'bubble '+turn.role}>
      <span className="who">{turn.role==='aara'?'Aara':t.you}</span>
      <p lang={turn.language||language}>{turn.text}</p>
      {turn.role==='aara'&&<button className="replayTurn" onClick={()=>void speak(speechTextFor({reply:turn.text,speech:turn.speech}),turn.language||language)} aria-label={t.replayMessage}>▶</button>}
     </div>)}
     <div ref={chatEndRef}/>
     <p className="chatNote">{t.chatNote}</p>
    </div>}
    {summary&&<div className="summaryCard"><div className="label">{t.savedSummary}</div><pre>{summary.text}</pre></div>}
    {answer&&!answer.conversationId&&<div className={'response '+(answer.safety==='urgent'?'urgent':'')}><div className="label">{answerLabel(answer,language)}</div><p lang={answer.language||language}>{answer.reply}</p><div className="answerActions"><button onClick={()=>speaking?stopSpeaking():void speak(speechTextFor(answer),answer.language||language)} aria-label={speaking?t.stop:t.replay}>{speaking?t.stop:t.replay}</button><span>{t.verifiedNote}</span></div></div>}
  </section>
  {error&&<div className="error" role="alert">{error}</div>}
  <section><div className="sectionTitle"><h2>{t.scheduleTitle}</h2><span>{t.verifiedSample}</span></div>
   <div className="medList">{record?.medications.map(m=><div className="med card" key={m.id}><div className="time">{formatTime(m.time)}</div><div className="medBody"><strong>{m.name} {m.strength}</strong><small>{instructionFor(m,language)||rxs.notRecorded}</small><span className={'chip rx-'+(m.verification==='patient_confirmed'?'patient_confirmed':'verified')}>{medSourceLabel(m.verification,rxs)}</span><span className={'status '+(m.confirmed_at?'taken':'')}>{m.confirmed_at?t.patientConfirmed:t.awaitingConfirmation}</span></div>{!m.confirmed_at&&<button className="smallButton" onClick={()=>setConfirmation(m.id)}>{t.iTookThis}</button>}</div>)}</div>
  </section>
  <section className="care card"><div className="label">{t.followUpLabel}</div>
   {nextAppointment===undefined?null:nextAppointment?<><h3>{localized(nextAppointment,'purpose',language)??p.nextAppointment}</h3>
    <p>{formatIsoDate(String(nextAppointment.date),language)} · {nextAppointment.time?String(nextAppointment.time):`${p.fields.time}: ${p.notRecorded}`}{nextAppointment.doctor?` · ${String(nextAppointment.doctor)}`:''}</p></>
    :<p>{p.noUpcoming}</p>}
   <button className="smallButton" onClick={()=>setScreen('profile')}>{p.viewProfile}</button></section>
  </>}
  {optionalNotes.length>0&&<div className="featureNotes" aria-label="Optional features" lang="en">{optionalNotes.map(n=><p key={n}>{n}</p>)}</div>}
  <footer>{t.footer}</footer>
  {confirmation&&<div className="overlay"><div className="modal"><h2>{t.confirmTitle}</h2><p>{t.confirmText(record?.medications.find(x=>x.id===confirmation)?.name??'')}</p><button className="primary" onClick={()=>void confirm(confirmation)}>{t.confirmYes}</button><button onClick={()=>setConfirmation(null)}>{t.confirmCancel}</button></div></div>}
 </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
