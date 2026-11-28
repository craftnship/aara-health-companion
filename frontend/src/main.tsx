import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { speakAll, speechTextFor, type UtteranceLike } from './speech';

type Medicine = { id:string; name:string; strength:string; time:string; instruction:string; verified:boolean; confirmed_at:string|null };
type MedicinesResponse = { patient:{ name:string; age:number; language:string }; medications:Medicine[]; date:string };
type Answer = { intent:string; reply:string; speech?:string; language:string; safety:string; mode:string; source:string };
type RecognitionResult = { results: ArrayLike<ArrayLike<{transcript:string}>> };
type BrowserRecognition = { lang:string; onresult:((e:RecognitionResult)=>void)|null; onerror:((e:{error:string})=>void)|null; onend:(()=>void)|null; start:()=>void; stop:()=>void };
type SpeechWindow = Window & { SpeechRecognition?:new()=>BrowserRecognition; webkitSpeechRecognition?:new()=>BrowserRecognition };

function App(){
 const [record,setRecord]=useState<MedicinesResponse|null>(null);
 const [language,setLanguage]=useState<'ta-IN'|'en-IN'>('ta-IN');
 const [question,setQuestion]=useState('');
 const [answer,setAnswer]=useState<Answer|null>(null);
 const [busy,setBusy]=useState(false);
 const [listening,setListening]=useState(false);
 const [error,setError]=useState('');
 const [confirmation,setConfirmation]=useState<string|null>(null);
 const [recognition,setRecognition]=useState<BrowserRecognition|null>(null);
 const [speaking,setSpeaking]=useState(false);
 // Hold utterances until they finish so the browser cannot garbage-collect them mid-speech.
 const utterancesRef=useRef<UtteranceLike[]>([]);
 const refresh=async()=>{const r=await fetch('/api/medications');if(!r.ok)throw new Error('Unable to load patient');setRecord(await r.json());};
 useEffect(()=>{refresh().catch(e=>setError(String(e)));return ()=>window.speechSynthesis?.cancel();},[]);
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
 const ask=async(value=question)=>{
  if(!value.trim())return;
  setError('');setBusy(true);setAnswer(null);
  try {const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:value,language})});if(!r.ok)throw Error('Assistant request failed');const data:Answer=await r.json();setAnswer(data);void speak(speechTextFor(data),data.language||language);}
  catch(e){setError(String(e));}finally{setBusy(false);}
 };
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
    <p className="hint">{listening?'Listening… speak your question': 'Try “என் அடுத்த மாத்திரை எப்போ?”'}</p>
    <form onSubmit={e=>{e.preventDefault();void ask();}}><input value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Or type your question…" aria-label="Question"/><button disabled={busy||!question.trim()} type="submit">{busy?'Thinking…':'Ask'}</button></form>
    {answer&&<div className={'response '+(answer.safety==='urgent'?'urgent':'')}><div className="label">AARA · {answer.intent.replaceAll('_',' ')}</div><p lang={answer.language||language}>{answer.reply}</p><div className="answerActions"><button onClick={()=>speaking?stopSpeaking():void speak(speechTextFor(answer),answer.language||language)} aria-label={speaking?'Stop speaking':'Replay full answer'}>{speaking?'■ Stop':'▶ Replay'}</button><span>Verified demo data / scripted safety response</span></div></div>}
  </section>
  {error&&<div className="error" role="alert">{error}</div>}
  <section><div className="sectionTitle"><h2>Today's medication schedule</h2><span>Verified sample</span></div>
   <div className="medList">{record?.medications.map(m=><div className="med card" key={m.id}><div className="time">{formatTime(m.time)}</div><div className="medBody"><strong>{m.name} {m.strength}</strong><small>{m.instruction}</small><span className={'status '+(m.confirmed_at?'taken':'')}>{m.confirmed_at?'✓ Patient confirmed':'Awaiting confirmation'}</span></div>{!m.confirmed_at&&<button className="smallButton" onClick={()=>setConfirmation(m.id)}>I took this</button>}</div>)}</div>
  </section>
  <section className="care card"><div className="label">NEXT FOLLOW-UP · DEMO</div><h3>Diabetes consultation</h3><p>3 December 2026 · Confirm details with your doctor</p></section>
  <footer>Aara cannot diagnose, prescribe or change your treatment. For concerning symptoms, contact a qualified clinician. For emergencies, seek immediate medical help.</footer>
  {confirmation&&<div className="overlay"><div className="modal"><h2>Confirm medicine taken?</h2><p>You are recording that you personally took <strong>{record?.medications.find(x=>x.id===confirmation)?.name}</strong> today. Confirm only if you are certain.</p><button className="primary" onClick={()=>void confirm(confirmation)}>Yes, I took it</button><button onClick={()=>setConfirmation(null)}>Cancel / Not sure</button></div></div>}
 </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
