import {useCallback,useEffect,useId,useRef,useState} from "react";
import type {Locale} from "./i18n";
import type {Job} from "./jobModel";
import {diagnosisCopy} from "./diagnosisCopy";
import {awaitsDiagnosis,readDiagnosis,type DiagnosisAnswer,type DiagnosisView} from "./diagnosisModel";
import {describeError} from "./errors";
import {startVisiblePolling} from "./polling";

type Request=<T>(path:string,method?:string,body?:unknown,csrf?:string)=>Promise<T>;

/** The model's explanation of a failure. Every text of the model is untrusted and stays plain text. */
export function JobDiagnosis({job,locale,csrf,request}:{job:Job;locale:Locale;csrf:string;request:Request}) {
  const copy=diagnosisCopy[locale],title=useId();
  const [view,setView]=useState<DiagnosisView|null>(null);
  const [error,setError]=useState<unknown>(null),[busy,setBusy]=useState(false);
  // A refused request is explained as long as the diagnosis is as it was then.
  const [refused,setRefused]=useState<{cause:unknown;status?:string}|null>(null);
  // Counts requests and effects, so that an answer from before the last one is dropped.
  const revision=useRef(0);
  const {project_id:project,run_id:run}=job;
  const path=`/jobs/${encodeURIComponent(project)}/${encodeURIComponent(run)}/diagnosis`;
  const load=useCallback(async()=>{
    const current=revision.current;
    try{
      const next=readDiagnosis(await request(path),project,run);
      if(current===revision.current){setView(next);setError(null);}
      return next.diagnosis?.status;
    }catch(cause){if(current===revision.current)setError(cause);}
  },[path,project,run,request]);
  useEffect(()=>{revision.current++;void load();return()=>{revision.current++;};},[load,job.lifecycle,job.outcome,job.updated_at]);
  const waiting=error!==null||view!==null&&awaitsDiagnosis(view);
  useEffect(()=>waiting&&!busy?startVisiblePolling(()=>void load(),5000):undefined,[waiting,busy,load]);
  const start=async()=>{
    setBusy(true);setRefused(null);
    let failure:{cause:unknown}|null=null;
    try{await request(path,"POST",undefined,csrf);}catch(cause){failure={cause};}
    revision.current++;
    const status=await load();
    setRefused(failure&&{...failure,status});setBusy(false);
  };
  const row=view?.diagnosis??null;
  // A job without a failure or a diagnosis has nothing to show, so a failed read is no news there.
  const unread=row||job.lifecycle==="failed"?error:null;
  const problem=unread??(refused&&refused.status===row?.status?refused.cause:null);
  if(!row&&!view?.can_start&&!problem)return null;
  const date=(value:string)=>new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeStyle:"medium"}).format(new Date(value));
  const open=row?.status==="requested"||row?.status==="running";
  return <section className="job-diagnosis" aria-labelledby={title}>
    <h3 id={title}>{copy.title} <span className="diagnosis-origin">{copy.suggested}</span></h3>
    {!!problem&&<p role="alert">{describeError(locale,problem)}</p>}
    {row&&!row.current&&<p className="notice" role="note">{copy.earlier} {row.failure.code}, {date(row.failure.at)}</p>}
    {view&&!row&&<p>{copy.none}</p>}
    {row&&open&&<p role="status">{row.status==="running"?copy.running:copy.requested}</p>}
    {row?.status==="unavailable"&&<p role="status">{copy.unavailable} {copy.reasons[row.reason]}</p>}
    {row?.status==="completed"&&<Answer answer={row.answer} copy={copy}/>}
    {row&&!open&&<p className="field-hint">{copy.model}: <code>{row.model}</code> · {copy.time}: <time dateTime={row.created_at}>{date(row.created_at)}</time></p>}
    {view?.can_start&&<button className="ghost" disabled={busy} onClick={()=>void start()}>{copy.again}</button>}
  </section>;
}

function Answer({answer,copy}:{answer:DiagnosisAnswer;copy:typeof diagnosisCopy[Locale]}) {
  return <>
    <p className="field-hint">{copy.hint}</p>
    <dl className="job-summary">
      <div><dt>{copy.cause}</dt><dd className="diagnosis-text">{answer.cause}</dd></div>
      <div><dt>{copy.category}</dt><dd>{copy.categories[answer.category]}</dd></div>
      <div><dt>{copy.confidence}</dt><dd>{copy.confidences[answer.confidence]}</dd></div>
      {answer.evidence.length>0&&<div><dt>{copy.evidence}</dt><dd><ul>{answer.evidence.map((item,index)=><li key={index} className="diagnosis-text">{item}</li>)}</ul></dd></div>}
      {answer.next_steps.length>0&&<div><dt>{copy.steps}</dt><dd><ol>{answer.next_steps.map((step,index)=><li key={index} className="diagnosis-text"><strong>{copy.actions[step.action]}:</strong> {step.text}</li>)}</ol></dd></div>}
    </dl>
  </>;
}
