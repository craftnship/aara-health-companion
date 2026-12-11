import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { RATE_DEFAULT, clampRate, speakAll, type UtteranceLike } from './speech';
import { VoiceMode } from './VoiceMode';
import { VoiceSession, type VoiceReply, type VoiceSnapshot } from './voiceSession';
import { DESTINATIONS, isDestination, localCommand } from './voiceCommands';
import { voiceStrings } from './voiceUi';
import { HomeScreen } from './HomeScreen';
import { ConfirmDoseDialog } from './ConfirmDoseDialog';
import { SettingsDialog } from './SettingsDialog';
import { CareCircle } from './CareCircle';
import { NAV_ICONS, SCREENS, navLabel, screenForTarget, type Screen } from './navUi';
import { SETTINGS_STRINGS, prefClasses, readPrefs, savePrefs, type DisplayPrefs } from './prefs';
import { deploymentInfo, optionalFeatureNotes } from './features';
import { classifySpeechError, isSilentSpeechError, speechDiagnostic, speechEnvironment } from './speechErrors';
import { ProfileScreen } from './ProfileScreen';
import { PrescriptionScreen } from './PrescriptionScreen';
import { medSourceLabel, rxStrings } from './rxUi';
import { formatIsoDate, localized, profileStrings, type Item, type ProfileResponse } from './profileUi';
import { LANGUAGES, instructionFor, patientName, readStoredLanguage, resolveLanguage, storeLanguage, strings, type Lang } from './i18n';
import { ChatPanel, revealLatestSafety } from './ChatPanel';
import { excludeAll, safeScenarios, symptomAiStrings, toggleExcluded, type Scenario } from './symptomAiUi';
import { applyResponse, chatBody, chatStrings, emptyChat, failRequest, readChatId, restoreChat, retryRequest, startRequest, storeChatId, symptomActive, type ChatBody, type ChatResponse, type ChatState } from './chatUi';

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
 const [screen,setScreen]=useState<Screen>('home');
 // Display preferences (device-only, no health data) and the dashboard refresh signal.
 const [prefs,setPrefs]=useState<DisplayPrefs>(()=>readPrefs());
 const [settingsOpen,setSettingsOpen]=useState(false);
 const [homeKey,setHomeKey]=useState(0);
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
 // Ask Aara: the transcript mirrors the server's bounded session memory (SQLite), restored after a refresh.
 const [chat,setChat]=useState<ChatState>(emptyChat);
 // Read the latest chat state from a ref so voice callbacks created in an earlier render never send a stale session id.
 const chatRef=useRef<ChatState>(emptyChat);
 chatRef.current=chat;
 const cs=chatStrings(language);
 // Feature-level status from the backend (only configured/not-configured flags and messages; never key values).
 const [optionalNotes,setOptionalNotes]=useState<string[]>([]);
 // Hosted public demo (e.g. Vercel): per-visitor temporary data and no uploads; reported by the server.
 const [deployment,setDeployment]=useState({hostedDemo:false,uploadsEnabled:true});
 // EXPERIMENTAL symptom extraction: only when the LOCAL backend reports it enabled (never on the hosted demo).
 const [symptomAi,setSymptomAi]=useState(false);
 const [scenarios,setScenarios]=useState<Scenario[]>([]);
 // Voice Mode (Sprint 3): an explicit, half-duplex voice session. The text chat stays available at all times.
 const [voiceOpen,setVoiceOpen]=useState(false);
 const [voiceSnap,setVoiceSnap]=useState<VoiceSnapshot|null>(null);
 const voiceRef=useRef<VoiceSession|null>(null);
 const [rate,setRate]=useState(()=>{try{return clampRate(localStorage.getItem('aara.speechRate')??RATE_DEFAULT);}catch{return RATE_DEFAULT;}});
 const rateRef=useRef(rate);rateRef.current=rate;
 const languageRef=useRef(language);languageRef.current=language;
 const [navigatedTo,setNavigatedTo]=useState<string|null>(null);
 const [pendingSection,setPendingSection]=useState<string|null>(null);
 const refresh=async()=>{
  const r=await fetch('/api/medications');if(!r.ok)throw new Error('Unable to load patient');
  const data:MedicinesResponse=await r.json();setRecord(data);setHomeKey(k=>k+1);
  if(!serverPreferenceApplied.current){serverPreferenceApplied.current=true;const lang=resolveLanguage(data.patient.language,readStoredLanguage());setLanguage(lang);storeLanguage(lang);}
 };
 useEffect(()=>{
  refresh().catch(e=>setError(String(e)));
  fetch('/api/profile').then(r=>r.ok?r.json():null).then((d:ProfileResponse|null)=>{if(d)setNextAppointment(d.nextAppointment);}).catch(()=>{});
  fetch('/api/features').then(r=>r.ok?r.json():null).then(d=>{setOptionalNotes(optionalFeatureNotes(d));setDeployment(deploymentInfo(d));
   const on=d?.symptomAi?.enabled===true&&!deploymentInfo(d).hostedDemo;setSymptomAi(on);
   if(on)fetch('/api/experimental/symptom-scenarios').then(r=>r.ok?r.json():null).then(x=>setScenarios(safeScenarios(x))).catch(()=>{});}).catch(()=>{});
  // Restore this tab's Ask Aara conversation (and any symptom check in it) after a page reload.
  const saved=readChatId();
  if(saved)fetch(`/api/chat/${saved}`).then(r=>r.ok?r.json():null).then(d=>{if(d){const restored=restoreChat(d);chatRef.current=restored;setChat(restored);}else storeChatId(null);}).catch(()=>{});
  return ()=>window.speechSynthesis?.cancel();
 },[]);
 useEffect(()=>{
  const root=document.documentElement;root.classList.remove('text-large','reduce-motion');
  prefClasses(prefs).forEach(c=>root.classList.add(c));savePrefs(prefs);
 },[prefs]);
 // Mobile bottom navigation: reserve exactly its measured height (it grows with large text, longer labels and safe areas).
 useEffect(()=>{
  const navEl=document.querySelector('.appNav');const root=document.documentElement;
  if(!navEl||typeof ResizeObserver==='undefined')return;
  const apply=()=>root.style.setProperty('--nav-space',`${Math.ceil(navEl.getBoundingClientRect().height)}px`);
  const ro=new ResizeObserver(apply);ro.observe(navEl);apply();
  return ()=>ro.disconnect();
 },[]);
 // Never keep listening in the background: a hidden tab pauses, leaving the page ends the voice session.
 useEffect(()=>{
  const onVis=()=>voiceRef.current?.visibilityChanged(document.hidden);
  const onHide=()=>voiceRef.current?.end();
  document.addEventListener('visibilitychange',onVis);window.addEventListener('pagehide',onHide);
  return ()=>{document.removeEventListener('visibilitychange',onVis);window.removeEventListener('pagehide',onHide);voiceRef.current?.end();};
 },[]);
 // Leaving the Today screen (where Voice Mode lives) ends the voice session; the conversation itself is kept.
 useEffect(()=>{if(screen!=='ask')voiceRef.current?.end();},[screen]);
 // AARA-UAT-002: when Voice Mode pauses for a confirmation or urgent advice, its dock grows; re-reveal the safety message after that.
 const voicePause=voiceSnap?.state==='awaiting_confirmation'?'confirm':voiceSnap?.state==='paused'&&voiceSnap.pauseReason==='urgent'?'urgent':null;
 useEffect(()=>{if(voicePause)return revealLatestSafety(120);},[voicePause]);   // leaving Ask Aara turns the microphone off
 useEffect(()=>{
  if(!pendingSection)return;
  const el=document.getElementById(pendingSection);
  if(el){el.scrollIntoView?.({block:'start'});(el as HTMLElement).focus?.();}
  setPendingSection(null);
 },[pendingSection,screen]);

 const stopSpeaking=()=>{window.speechSynthesis?.cancel();utterancesRef.current=[];setSpeaking(false);};
 // Speak the complete answer, always in the language the answer was given in.
 const speak=async(text:string,lang:string)=>{
  if(!('speechSynthesis' in window)){setError(strings(lang).noSynthesis);return;}
  setSpeaking(true);
  utterancesRef.current=await speakAll({
   synth:window.speechSynthesis as never,
   createUtterance:t=>new SpeechSynthesisUtterance(t) as never,
   text,lang,rate:rateRef.current,
   onMissingVoice:()=>{setError(strings(lang).noVoice);setSpeaking(false);},
   onError:e=>{setError(strings(lang).speechError(e));setSpeaking(false);},
   onDone:()=>{utterancesRef.current=[];setSpeaking(false);},
  });
 };
 // Send one Ask Aara turn (a message or an allowlisted action). Typing always works, even if voice fails.
 const send=async(body:ChatBody,started=false,speakReply=true,synthetic=false):Promise<ChatResponse|null>=>{
  setError('');setBusy(true);
  if(!started)setChat(c=>{const next=startRequest(c,body,synthetic);chatRef.current=next;return next;});
  try{
   const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(!r.ok)throw Error(String(r.status));
   const data:ChatResponse=await r.json();
   storeChatId(data.conversation_id);
   setChat(c=>{const next=applyResponse(c,data,body.action);chatRef.current=next;return next;});
   if(speakReply&&data.response_type!=='error')void speak(data.speech||data.answer,data.language||language);
   return data;
  }catch{setChat(c=>{const next=failRequest(c,body,'');chatRef.current=next;return next;});return null;}
  finally{setBusy(false);}
 };
 // ---- Voice Mode wiring: browser APIs are injected into the session controller (see voiceSession.ts).
 const voiceSession=()=>{
  if(voiceRef.current)return voiceRef.current;
  const w=window as SpeechWindow;const Speech=w.SpeechRecognition||w.webkitSpeechRecognition;
  const session=new VoiceSession({
   createRecognition:Speech?()=>new Speech() as never:null,
   speak:('speechSynthesis' in window)?(text,lang,cb)=>{
    setSpeaking(true);
    void speakAll({synth:window.speechSynthesis as never,createUtterance:t=>new SpeechSynthesisUtterance(t) as never,text,lang,rate:rateRef.current,
     onMissingVoice:()=>{setSpeaking(false);cb.onNoVoice();},
     onError:e=>{setSpeaking(false);cb.onError(e);},
     onDone:()=>{utterancesRef.current=[];setSpeaking(false);cb.onDone();},
    }).then(u=>{utterancesRef.current=u;});
   }:null,
   cancelSpeech:()=>{window.speechSynthesis?.cancel();utterancesRef.current=[];setSpeaking(false);},
   send:async text=>{
    const data=await send(chatBody(chatRef.current.conversationId,languageRef.current,text),false,false);
    return data?{text:data.answer,speech:data.speech||data.answer,language:data.language||languageRef.current,responseType:data.response_type,safetyLevel:data.safety_level} as VoiceReply:null;
   },
   localCommand,
   onCommand:cmd=>{
    if(cmd.kind==='typing'){setVoiceOpen(false);setTimeout(()=>questionInputRef.current?.focus(),0);return;}
    if(cmd.kind==='navigate'&&isDestination(cmd.destination)){
     const dest=DESTINATIONS[cmd.destination];
     setNavigatedTo(voiceStrings(languageRef.current).destinations[cmd.destination]);
     setScreen(dest.screen);setPendingSection(dest.section);
    }
   },
   onChange:snap=>setVoiceSnap(snap),
   setTimer:(fn,ms)=>window.setTimeout(fn,ms),
   clearTimer:id=>window.clearTimeout(id as number),
  },languageRef.current);
  voiceRef.current=session;
  return session;
 };
 const goTo=(target:Screen,section:string|null=null)=>{setScreen(target);setPendingSection(section);};
 const openVoice=()=>{stoppedByUserRef.current=true;recognition?.stop();setListening(false);setNavigatedTo(null);const s=voiceSession();setVoiceSnap(s.snapshot);setVoiceOpen(true);};
 const startVoice=()=>{setNavigatedTo(null);setError('');voiceSession().start();};
 const closeVoice=()=>{voiceRef.current?.end();setVoiceOpen(false);};
 const ask=async(value=question)=>{
  if(!value.trim())return;
  setQuestion('');
  await send(chatBody(chatRef.current.conversationId,language,value.trim()));
 };
 const chatAction=(action:string,actionId?:string)=>void send(chatBody(chatRef.current.conversationId,language,undefined,action,actionId));
 // EXPERIMENTAL: a bundled synthetic scenario goes through the normal pipeline as typed text, tagged as synthetic.
 const askScenario=(text:string)=>void send(chatBody(chatRef.current.conversationId,language,text),false,true,true);
 // EXPERIMENTAL review: the details the patient can untick before answering the save question.
 const reviewConv=chat.symptom?.status==='active'&&chat.symptom.conversation?.stage==='offer_summary'?chat.symptom.conversation:null;
 const lastAara=[...chat.messages].reverse().find(m=>m.role==='aara');
 const review=symptomAi&&reviewConv?.documentationReview?.length&&lastAara?{messageId:lastAara.id,items:reviewConv.documentationReview,excluded:reviewConv.documentationExcluded??[]}:null;
 const setExcluded=async(exclude:string[])=>{
  const cid=chat.symptom?.conversationId;if(!cid)return;
  setBusy(true);
  try{
   const r=await fetch(`/api/conversations/${cid}/documentation-review`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({exclude})});
   if(!r.ok)throw Error(String(r.status));
   const data=await r.json();
   setChat(c=>{const next=c.symptom?{...c,symptom:{...c.symptom,conversation:{...c.symptom.conversation,...data.conversation}}}:c;chatRef.current=next;return next;});
  }catch{setError(cs.failed);}finally{setBusy(false);}
 };
 const retry=(id:string)=>{const {state,body}=retryRequest(chatRef.current,id);if(!body)return;chatRef.current=state;setChat(state);void send({...body,conversation_id:chatRef.current.conversationId},true);};
 // New conversation: end any symptom check in progress, then forget this session's memory. Patient records are unchanged.
 const newConversation=async()=>{
  stopSpeaking();setError('');
  const id=chatRef.current.conversationId;
  try{
   if(id&&symptomActive(chatRef.current))await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(chatBody(id,language,undefined,'cancel_symptom_check'))});
   if(id)await fetch(`/api/chat/${id}/reset`,{method:'POST'});
  }catch{/* nothing to reset if the server is unreachable */}
  storeChatId(null);chatRef.current=emptyChat;setChat(emptyChat);
  voiceRef.current?.reset();
 };
 const active=symptomActive(chat);
 // Switching language keeps the patient record, schedule and conversation; it only changes how Aara listens and speaks.
 const changeLanguage=async(lang:Lang)=>{
  if(lang===language)return;
  stopSpeaking();recognition?.stop();setListening(false);setError('');
  setLanguage(lang);storeLanguage(lang);
  voiceRef.current?.setLanguage(lang);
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
  <a className="skipLink" href="#main">{SETTINGS_STRINGS[language].skip}</a>
  <header><div className="logo" aria-label="Aara">aara<span>.</span></div><span className="tag">{t.tag}</span>
   <button className="settingsButton" onClick={()=>setSettingsOpen(true)}>{SETTINGS_STRINGS[language].open}</button></header>
  <div className="demo">{t.demoBanner}</div>
  {deployment.hostedDemo&&<div className="publicDemo" role="note">{t.publicDemo}</div>}
  <nav className="screens appNav" aria-label="Aara">{SCREENS.map(s=><button key={s} aria-current={screen===s?'page':undefined}
   className={(screen===s?'selected ':'')+(s==='ask'?'navAsk':'')} onClick={()=>goTo(s)}><span className="navIcon" aria-hidden="true">{NAV_ICONS[s]}</span><span className="navText">{navLabel(s,language)}</span></button>)}</nav>
  <main id="main" tabIndex={-1}>
  {screen==='records'?<PrescriptionScreen language={language} onScheduleChanged={()=>{refresh().catch(e=>setError(String(e)));}} onOpenToday={()=>goTo('home')} uploadsEnabled={deployment.uploadsEnabled} onSpeak={(text,lang)=>void speak(text,lang)}/>
  :screen==='health'?<ProfileScreen language={language} conversationActive={active} onBackToConversation={()=>goTo('ask')} onSaved={d=>{setNextAppointment(d.nextAppointment);setHomeKey(k=>k+1);}}/>
  :screen==='circle'?<CareCircle language={language}/>
  :screen==='home'?<HomeScreen language={language} patientName={patientName(record?.patient,language)} refreshKey={homeKey} chatCount={chat.messages.length}
    formatTime={formatTime} greeting={t.greeting(patientName(record?.patient,language))} intro={t.introSub}
    onTalk={()=>{goTo('ask','ask-aara');openVoice();}} onType={()=>{goTo('ask');setTimeout(()=>questionInputRef.current?.focus(),0);}}
    onContinue={()=>goTo('ask','ask-aara')} onConfirmDose={id=>setConfirmation(id)} onGo={(target,section)=>goTo(target,section??null)}
    onChangeLanguage={()=>setSettingsOpen(true)}/>
  :<>
  <section className="voice card" id="ask-aara" tabIndex={-1}>
    <div className="label">{t.assistantLabel}</div><h2>{t.askHeading}</h2>
    <p>{t.askSub}</p>
    <div className="language" role="radiogroup" aria-label={t.languageLabel}>{LANGUAGES.map(l=><button key={l.code} role="radio" aria-checked={language===l.code} lang={l.code} className={language===l.code?'selected':''} onClick={()=>void changeLanguage(l.code)}>{l.label}</button>)}</div>
    {!voiceOpen&&<button className="mic" onClick={()=>{if(listening){stoppedByUserRef.current=true;recognition?.stop();setListening(false);}else startListening();}} aria-label={listening?t.stopListening:t.tapToSpeak}>{listening?t.stopListening:t.tapToSpeak}</button>}
    {!voiceOpen&&<button className="voiceOpen" onClick={openVoice}>{voiceStrings(language).open}</button>}
    {voiceOpen&&voiceSnap&&<VoiceMode language={language} snapshot={voiceSnap} rate={rate} navigatedTo={navigatedTo}
     onStart={startVoice} onContinue={()=>{setNavigatedTo(null);voiceRef.current?.resume();}} onPause={()=>voiceRef.current?.pause('user')} onEnd={closeVoice}
     onStopSpeaking={()=>voiceRef.current?.stopSpeaking()} onReplay={()=>voiceRef.current?.replay()}
     onTyping={()=>{closeVoice();setTimeout(()=>questionInputRef.current?.focus(),0);}}
     onHistory={()=>document.querySelector('.askChat')?.scrollIntoView?.({block:'start'})}
     onRate={r=>{const v=clampRate(r);setRate(v);try{localStorage.setItem('aara.speechRate',String(v));}catch{/* storage blocked */}}}/>}
    <p className="hint">{listening?t.listening:active?t.waiting:t.tryHint}</p>
    <form onSubmit={e=>{e.preventDefault();void ask();}}><input ref={questionInputRef} value={question} onChange={e=>setQuestion(e.target.value)} placeholder={active?t.placeholderAnswer:t.placeholderQuestion} aria-label={t.placeholderQuestion}/><button disabled={busy||!question.trim()} type="submit">{busy?t.thinking:active?t.answer:t.ask}</button></form>
    <div className="convControls">
     {!active&&<button onClick={()=>chatAction('start_symptom_check')} disabled={busy}>{t.startSymptom}</button>}
     {active&&<button onClick={()=>chatAction('repeat_question')} disabled={busy}>{t.repeatQuestion}</button>}
     {active&&<button onClick={()=>chatAction('cancel_symptom_check')} disabled={busy}>{t.cancel}</button>}
     {active&&<button onClick={()=>chatAction('save_symptom_summary')} disabled={busy}>{chat.symptom?.conversation?.summarySaved?t.updateSummary:t.saveSummary}</button>}
     {chat.messages.length>0&&<button className="ghost" onClick={()=>void newConversation()} disabled={busy}>{cs.newConversation}</button>}
     {speaking&&!voiceOpen&&<button className="ghost" onClick={stopSpeaking}>{t.stopSpeaking}</button>}
    </div>
    {symptomAi&&scenarios.length>0&&<details className="scenarioPicker" data-testid="scenario-picker">
     <summary>{symptomAiStrings(language).scenariosTitle}</summary>
     <p className="muted">{symptomAiStrings(language).scenariosNote}</p>
     <ul>{scenarios.map(sc=><li key={sc.id}><button className="chipButton" disabled={busy} data-scenario={sc.id}
      onClick={()=>askScenario(sc.text)}><span lang={sc.language==='mixed'?undefined:sc.language}>{sc.text}</span>
      {sc.kind==='urgent'&&<small className="muted"> · {symptomAiStrings(language).urgentTag}</small>}</button></li>)}</ul>
    </details>}
    <ChatPanel language={language} messages={chat.messages} busy={busy} youLabel={t.you} formatTime={formatTime}
     experimental={symptomAi} review={review||null}
     onToggleReview={id=>{if(review)void setExcluded(toggleExcluded(review.excluded,review.items,id));}}
     onExcludeAll={()=>{if(review)void setExcluded(excludeAll(review.items));}}
     onSaveAnswer={save=>void ask(save?symptomAiStrings(language).yes:symptomAiStrings(language).no)}
     onAsk={text=>void ask(text)} onAction={(a,id)=>chatAction(a,id)}
     onNavigate={target=>{const next=screenForTarget(target);if(next)goTo(next);}}
     onConfirmDose={id=>{if(record?.medications.some(m=>m.id===id&&!m.confirmed_at))setConfirmation(id);}}
     onRetry={retry} onReplay={(text,lang)=>void speak(text,lang)}/>
    {active&&<p className="chatNote">{t.chatNote}</p>}
  </section>
  {error&&<div className="error" role="alert">{error}</div>}
  </>}
  {screen!=='ask'&&error&&<div className="error" role="alert">{error}</div>}
  </main>
  {optionalNotes.length>0&&<div className="featureNotes" aria-label="Optional features" lang="en">{optionalNotes.map(n=><p key={n}>{n}</p>)}</div>}
  <footer>{t.footer}</footer>
  {confirmation&&<ConfirmDoseDialog title={t.confirmTitle} text={t.confirmText(record?.medications.find(x=>x.id===confirmation)?.name??'')}
   yes={t.confirmYes} cancel={t.confirmCancel} onYes={()=>void confirm(confirmation)} onCancel={()=>setConfirmation(null)}/>}
  {settingsOpen&&<SettingsDialog language={language} prefs={prefs} rate={rate} onPrefs={setPrefs} onLanguage={l=>void changeLanguage(l)}
   onRate={r=>{const v=clampRate(r);setRate(v);try{localStorage.setItem('aara.speechRate',String(v));}catch{/* storage blocked */}}} onClose={()=>setSettingsOpen(false)}/>}
 </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
