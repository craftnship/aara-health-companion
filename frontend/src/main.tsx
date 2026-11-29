import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { speakAll, speechTextFor, type UtteranceLike } from './speech';
import { optionalFeatureNotes } from './features';
import { answerLabel, applyAnswer, askBody, emptyView, isActive, restoreView, type Answer, type Conversation, type View } from './conversationUi';

type Medicine = { id:string; name:string; strength:string; time:string; instruction:string; verified:boolean; confirmed_at:string|null };
type MedicinesResponse = { patient:{ name:string; age:number; language:string }; medications:Medicine[]; date:string };
type RecognitionResult = { results: ArrayLike<ArrayLike<{transcript:string}>> };
type BrowserRecognition = { lang:string; onresult:((e:RecognitionResult)=>void)|null; onerror:((e:{error:string})=>void)|null; onend:(()=>void)|null; start:()=>void; stop:()=>void };
type SpeechWindow = Window & { SpeechRecognition?:new()=>BrowserRecognition; webkitSpeechRecognition?:new()=>BrowserRecognition };

function App(){
 const [record,setRecord]=useState<MedicinesResponse|null>(null);
 const [language,setLanguage]=useState<'ta-IN'|'en-IN'>('ta-IN');
 const [question,setQuestion]=useState('');
 const [busy,setBusy]=useState(false);
 const [listening,setListening]=useState(false);
 const [error,setError]=useState('');
 const [confirmation,setConfirmation]=useState<string|null>(null);
 const [recognition,setRecognition]=useState<BrowserRecognition|null>(null);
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
 const refresh=async()=>{const r=await fetch('/api/medications');if(!r.ok)throw new Error('Unable to load patient');setRecord(await r.json());};
 useEffect(()=>{
  refresh().catch(e=>setError(String(e)));
  fetch('/api/features').then(r=>r.ok?r.json():null).then(d=>setOptionalNotes(optionalFeatureNotes(d))).catch(()=>{});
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
  if(!('speechSynthesis' in window)){setError('Audio output is not available in this browser. Read the transcript below.');return;}
  setSpeaking(true);
  utterancesRef.current=await speakAll({
   synth:window.speechSynthesis as never,
   createUtterance:t=>new SpeechSynthesisUtterance(t) as never,
   text,lang,
   onMissingVoice:()=>setError(`No ${lang.startsWith('ta')?'Tamil':'English'} voice was found. Speech quality depends on your device; the text answer is available.`),
   onError:e=>{setError(`Speech error: ${e}. The text answer is available.`);setSpeaking(false);},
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
 const statusLabel:Record<Conversation['status'],string>=language==='ta-IN'
  ?{active:'உரையாடல் நடக்கிறது',completed:'முடிந்தது',escalated:'அவசர உதவி தேவை',cancelled:'ரத்து செய்யப்பட்டது'}
  :{active:'In progress',completed:'Completed',escalated:'Emergency advised',cancelled:'Cancelled'};
 const startListening=()=>{
  const w=window as SpeechWindow;const Speech=w.SpeechRecognition||w.webkitSpeechRecognition;
  if(!Speech){setError('Speech recognition is not supported in this browser. Type your question instead, or try supported Chrome speech features.');return;}
  setError('');const rec=new Speech();rec.lang=language;
  rec.onresult=(e)=>{const recognized=Array.from(e.results).map(x=>x[0]?.transcript||'').join(' ');setQuestion(recognized);void ask(recognized);};
  rec.onerror=(e)=>{setError(`Microphone error: ${e.error}. You can type instead.`);setListening(false);};
  rec.onend=()=>setListening(false);
  setRecognition(rec);
  try{rec.start();setListening(true);}catch(e){setError(String(e));setListening(false);}
 };
 const confirm=async(id:string)=>{
   setError('');try{const r=await fetch('/api/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({medicine_id:id,explicitly_confirmed:true})});if(!r.ok)throw Error('Could not save confirmation');await refresh();setConfirmation(null);}catch(e){setError(String(e));}
 };
 const formatTime=(time:string)=>{const [h,m]=time.split(':').map(Number);return new Date(2020,0,1,h,m).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit'});};
 return <div className="shell">
  <header><div className="logo">aara<span>.</span></div><span className="tag">Care that listens</span></header>
  <div className="demo">SYNTHETIC PATIENT DEMO · Not medical advice</div>
  <section className="intro"><p className="eyebrow">வணக்கம் · Hello</p><h1>Good day, {record?.patient.name.split(' ')[0]||'Meenakshi'}!</h1><p>Your daily care, just a conversation away.</p></section>
  <section className="voice card">
    <div className="label">AARA VOICE ASSISTANT</div><h2>What would you like to ask?</h2>
    <p>Ask about your next medicine or tell Aara how you feel.</p>
    <div className="language"><button className={language==='ta-IN'?'selected':''} onClick={()=>setLanguage('ta-IN')}>தமிழ் · Tamil</button><button className={language==='en-IN'?'selected':''} onClick={()=>setLanguage('en-IN')}>English</button></div>
    <button className="mic" onClick={()=>{if(listening){recognition?.stop();setListening(false);}else startListening();}} aria-label={listening?'Stop listening':'Speak to Aara'}>{listening?'■ Stop listening':'🎙  Tap to speak'}</button>
    <p className="hint">{listening?'Listening… speak your answer': active?'Aara is waiting for your answer — tap to speak or type below.':'Try “என் அடுத்த மாத்திரை எப்போ?” or “எனக்கு லைட்டா தலை சுத்துற மாதிரி இருக்கு”'}</p>
    <form onSubmit={e=>{e.preventDefault();void ask();}}><input value={question} onChange={e=>setQuestion(e.target.value)} placeholder={active?'Type your answer…':'Or type your question…'} aria-label="Question"/><button disabled={busy||!question.trim()} type="submit">{busy?'Thinking…':active?'Answer':'Ask'}</button></form>
    <div className="convControls">
     {!active&&<button onClick={startSymptomCheck} disabled={busy}>🩺 Start symptom check</button>}
     {active&&<button onClick={repeatQuestion} disabled={busy}>↻ Repeat question</button>}
     {active&&<button onClick={cancelConversation} disabled={busy}>✕ Cancel</button>}
     {conversation&&conversation.status!=='cancelled'&&(conversation.symptom||conversation.safetyFlags.length>0)&&<button onClick={saveSummary} disabled={busy}>💾 {conversation.summarySaved?'Update summary':'Save summary'}</button>}
     {conversation&&<button className="ghost" onClick={()=>void resetDemo()} disabled={busy}>Reset demo conversation</button>}
     {speaking&&<button className="ghost" onClick={stopSpeaking}>■ Stop speaking</button>}
    </div>
    {conversation&&<div className={'chat '+(conversation.status==='escalated'?'urgent':'')} aria-live="polite">
     <div className="chatHead"><span className="label">SYMPTOM CHECK · RULE-BASED DEMO</span><span className={'chip '+conversation.status}>{statusLabel[conversation.status]}</span></div>
     {conversation.turns.map((t,i)=><div key={i} className={'bubble '+t.role}>
      <span className="who">{t.role==='aara'?'Aara':'You'}</span>
      <p lang={language}>{t.text}</p>
      {t.role==='aara'&&<button className="replayTurn" onClick={()=>void speak(speechTextFor({reply:t.text,speech:t.speech}),language)} aria-label="Replay this message">▶</button>}
     </div>)}
     <div ref={chatEndRef}/>
     <p className="chatNote">Predefined rules only — not a clinically validated triage system. Aara does not diagnose or change medicines.</p>
    </div>}
    {summary&&<div className="summaryCard"><div className="label">SAVED SYMPTOM SUMMARY</div><pre lang={language}>{summary.text}</pre></div>}
    {answer&&!answer.conversationId&&<div className={'response '+(answer.safety==='urgent'?'urgent':'')}><div className="label">{answerLabel(answer)}</div><p lang={answer.language||language}>{answer.reply}</p><div className="answerActions"><button onClick={()=>speaking?stopSpeaking():void speak(speechTextFor(answer),answer.language||language)} aria-label={speaking?'Stop speaking':'Replay full answer'}>{speaking?'■ Stop':'▶ Replay'}</button><span>Verified demo data / scripted safety response</span></div></div>}
  </section>
  {error&&<div className="error" role="alert">{error}</div>}
  <section><div className="sectionTitle"><h2>Today's medication schedule</h2><span>Verified sample</span></div>
   <div className="medList">{record?.medications.map(m=><div className="med card" key={m.id}><div className="time">{formatTime(m.time)}</div><div className="medBody"><strong>{m.name} {m.strength}</strong><small>{m.instruction}</small><span className={'status '+(m.confirmed_at?'taken':'')}>{m.confirmed_at?'✓ Patient confirmed':'Awaiting confirmation'}</span></div>{!m.confirmed_at&&<button className="smallButton" onClick={()=>setConfirmation(m.id)}>I took this</button>}</div>)}</div>
  </section>
  <section className="care card"><div className="label">NEXT FOLLOW-UP · DEMO</div><h3>Diabetes consultation</h3><p>3 December 2026 · Confirm details with your doctor</p></section>
  {optionalNotes.length>0&&<div className="featureNotes" aria-label="Optional features">{optionalNotes.map(n=><p key={n}>{n}</p>)}</div>}
  <footer>Aara cannot diagnose, prescribe or change your treatment. For concerning symptoms, contact a qualified clinician. For emergencies, seek immediate medical help.</footer>
  {confirmation&&<div className="overlay"><div className="modal"><h2>Confirm medicine taken?</h2><p>You are recording that you personally took <strong>{record?.medications.find(x=>x.id===confirmation)?.name}</strong> today. Confirm only if you are certain.</p><button className="primary" onClick={()=>void confirm(confirmation)}>Yes, I took it</button><button onClick={()=>setConfirmation(null)}>Cancel / Not sure</button></div></div>}
 </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
