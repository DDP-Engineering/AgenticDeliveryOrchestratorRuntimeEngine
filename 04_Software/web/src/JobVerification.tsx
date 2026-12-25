import {useCallback,useEffect,useId,useRef,useState} from "react";
import type {Locale} from "./i18n";
import type {Job} from "./jobModel";
import {verificationCopy} from "./verificationCopy";
import {readVerification,type Verification,type VerificationFinding} from "./verificationModel";
import {ApiError,describeError} from "./errors";
import {startVisiblePolling} from "./polling";

type Request=<T>(path:string)=>Promise<T>;
type Copy=typeof verificationCopy[Locale];

/** A model's review of the version that the job published. Its texts are untrusted and stay plain text. */
export function JobVerification({job,locale,request}:{job:Job;locale:Locale;request:Request}) {
  const copy=verificationCopy[locale],title=useId();
  const [view,setView]=useState<Verification|null>(null),[error,setError]=useState<unknown>(null);
  // Counts effects, so that an answer from before the last change of the job is dropped.
  const revision=useRef(0);
  const {project_id:project,run_id:run}=job;
  const path=`/jobs/${encodeURIComponent(project)}/${encodeURIComponent(run)}/verification`;
  const load=useCallback(async()=>{
    const current=revision.current;
    try{
      const next=readVerification(await request(path),project,run);
      if(current===revision.current){setView(next);setError(null);}
    }catch(cause){if(current===revision.current)setError(cause);}
  },[path,project,run,request]);
  useEffect(()=>{revision.current++;void load();return()=>{revision.current++;};},[load,job.lifecycle,job.updated_at,job.timeline?.length]);
  // Without a result the state of the review can change while the job stays the same.
  const waiting=error!==null||view!==null&&view.record===null;
  useEffect(()=>waiting?startVisiblePolling(()=>void load(),5000):undefined,[waiting,load]);
  const code=error instanceof ApiError?error.code:"";
  const refused=code==="verification_corrupt"||code==="unexpected_response";
  const shown=refused?null:view;
  // Another failed read is no news for a job without a verification, and a job that changes is read again.
  const problem=refused||shown&&code!=="job_snapshot_changed"?error:null;
  if(!shown&&!problem)return null;
  return <section className="job-verification" aria-labelledby={title}>
    <h3 id={title}>{copy.title} <span className="diagnosis-origin">{copy.origin}</span></h3>
    {!!problem&&<p role="alert">{describeError(locale,problem)}</p>}
    {shown&&<Result view={shown} inReview={job.lifecycle==="in-review"} copy={copy} locale={locale}/>}
    <p className="field-hint">{copy.hint}</p>
  </section>;
}

function Result({view,inReview,copy,locale}:{view:Verification;inReview:boolean;copy:Copy;locale:Locale}) {
  const {status,record}=view;
  const commit=<div><dt>{copy.commit}</dt><dd><code>{view.commit}</code></dd></div>;
  if(!record)return <><p role="status">{status==="interrupted"?
    <><strong><span aria-hidden="true">– </span>{copy.results.not_completed}</strong> {copy.reasons.interrupted}</>:
    <><span aria-hidden="true">◷ </span>{copy[status]}</>}</p>
    <dl className="job-summary">{commit}</dl></>;
  // The announced correction is over once the job left its review; the reasons for none remain.
  const note=status!=="current"?copy.notes[status]:record.follow_up&&(inReview||record.follow_up!=="correction")?copy.followUps[record.follow_up]:"";
  const time=new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeStyle:"medium"}).format(new Date(record.at));
  const findings=(severity:VerificationFinding["severity"],label:string)=>{
    const rows=record.findings.filter(item=>item.severity===severity);
    return rows.length>0&&<><h4>{label} ({rows.length})</h4><ol className="verification-findings">{rows.map((item,index)=><li key={index}>
      <p className="diagnosis-text"><code>{item.file}</code>, {copy.line} {item.line}</p>
      <dl className="job-summary">
        <div><dt>{copy.problem}</dt><dd className="diagnosis-text">{item.problem}</dd></div>
        <div><dt>{copy.expected}</dt><dd className="diagnosis-text">{item.expected}</dd></div>
      </dl></li>)}</ol></>;
  };
  return <>
    {note&&<p className="notice" role="note">{note}</p>}
    <p role="status"><strong><span aria-hidden="true">{{pass:"✓",changes_requested:"!",not_completed:"–"}[record.result]} </span>
      {copy.results[record.result]}</strong>{record.result==="not_completed"&&` ${copy.reasons[record.reason]}`}</p>
    <dl className="job-summary">
      {commit}
      {record.summary&&<div><dt>{copy.summary}</dt><dd className="diagnosis-text">{record.summary}</dd></div>}
      {record.model&&<div><dt>{copy.model}</dt><dd><code>{record.model}</code></dd></div>}
      <div><dt>{copy.round}</dt><dd>{record.round}</dd></div>
      <div><dt>{copy.time}</dt><dd><time dateTime={record.at}>{time}</time></dd></div>
    </dl>
    {findings("blocking",copy.blocking)}
    {findings("note",copy.note)}
  </>;
}
