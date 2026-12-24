import {ApiError} from "./errors.ts";

export const diagnosisCategories=["project_code","ticket_unclear","environment","credentials","budget","integration_conflict","provider","adore_defect","unknown"] as const;
export const diagnosisConfidences=["low","medium","high"] as const;
export const diagnosisActions=["retry","raise_budget","edit_ticket","fix_environment","resolve_conflict","sign_in","contact_admin"] as const;
export const diagnosisReasons=["cancelled","timeout","image-missing","cli-missing","credential-missing","credential-invalid","sign-in-required","subscription-refused","usage-limit","model-unavailable","connection-failed","rate-limited","provider-error","invalid-response","runtime-error","invalid-answer","cleanup-unconfirmed"] as const;
export type DiagnosisCategory=typeof diagnosisCategories[number];
export type DiagnosisConfidence=typeof diagnosisConfidences[number];
export type DiagnosisAction=typeof diagnosisActions[number];
export type DiagnosisReason=typeof diagnosisReasons[number];
export type DiagnosisAnswer={category:DiagnosisCategory;confidence:DiagnosisConfidence;cause:string;evidence:string[];next_steps:{action:DiagnosisAction;text:string}[]};
/** `current` is false when the job was retried or failed again after this diagnosis. */
export type Diagnosis={failure:{at:string;code:string};created_at:string;model:string;current:boolean}&(
  {status:"requested"|"running";reason:"";answer:null}|
  {status:"completed";reason:"";answer:DiagnosisAnswer}|
  {status:"unavailable";reason:DiagnosisReason;answer:null});
export type DiagnosisView={can_start:boolean;diagnosis:Diagnosis|null};

export const invalid=():never=>{throw new ApiError("unexpected_response");};
export const object=(value:unknown):Record<string,unknown>=>value!==null&&typeof value==="object"&&!Array.isArray(value)?value as Record<string,unknown>:invalid();
export const text=(value:unknown)=>typeof value==="string"&&value.trim()!=="";
export const oneOf=(value:unknown,values:readonly string[])=>typeof value==="string"&&values.includes(value);
export const timestamp=(value:unknown)=>typeof value==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value)&&Number.isFinite(Date.parse(value));

function checkAnswer(value:unknown):void {
  const answer=object(value);
  if(!oneOf(answer.category,diagnosisCategories)||!oneOf(answer.confidence,diagnosisConfidences)||!text(answer.cause)||
    !Array.isArray(answer.evidence)||!answer.evidence.every(text)||!Array.isArray(answer.next_steps))invalid();
  for(const item of answer.next_steps as unknown[]){const step=object(item);if(!oneOf(step.action,diagnosisActions)||!text(step.text))invalid();}
}

/** Bind the answer to the requested job and refuse every other shape. */
export function readDiagnosis(value:unknown,project:string,run:string):DiagnosisView {
  const view=object(value);
  if(view.project_id!==project||view.run_id!==run||typeof view.can_start!=="boolean")invalid();
  if(view.diagnosis!==null){
    const row=object(view.diagnosis),failure=object(row.failure);
    if(!timestamp(failure.at)||!text(failure.code)||!timestamp(row.created_at)||typeof row.model!=="string"||typeof row.current!=="boolean")invalid();
    if(row.status==="completed")checkAnswer(row.answer);
    else if(!oneOf(row.status,["requested","running","unavailable"])||row.answer!==null)invalid();
    if(row.status==="unavailable"?!oneOf(row.reason,diagnosisReasons):row.reason!=="")invalid();
  }
  return {can_start:view.can_start as boolean,diagnosis:view.diagnosis as Diagnosis|null};
}

/** Whether the panel changes without a user action: a run is open, or the worker may start one. */
export function awaitsDiagnosis({can_start,diagnosis}:DiagnosisView):boolean {
  return diagnosis?.status==="requested"||diagnosis?.status==="running"||!diagnosis?.current&&can_start;
}
