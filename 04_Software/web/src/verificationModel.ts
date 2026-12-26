import {invalid,object,oneOf,text,timestamp} from "./diagnosisModel.ts";

export const verificationReasons=["timeout","launch-budget","budget","changed","answers","environment","interrupted","invalid-answer","session-failed","subscription","sign-in","model","credential","rate-limit","network","provider"] as const;
export type VerificationReason=typeof verificationReasons[number];
export type VerificationFinding={severity:"blocking"|"note";file:string;line:number;problem:string;expected:string};
/** `round` counts the revisions made before this review; `follow_up` says what its request leads to. */
export type VerificationRecord={summary:string;findings:VerificationFinding[];model:string;round:number;at:string}&(
  {result:"pass";reason:"";follow_up:""}|{result:"changes_requested";reason:"";follow_up:"correction"|"round-limit"|"budget"}|
  {result:"not_completed";reason:VerificationReason;follow_up:""});
/** The server decides what a record still stands for; the page only shows it. */
export type Verification={commit:string}&(
  {status:"waiting"|"running"|"interrupted";record:null}|
  {status:"correcting"|"unchanged"|"switched-off"|"current"|"earlier";record:VerificationRecord});

function checkRecord(value:unknown):void {
  const row=object(value),findings=row.findings;
  if(typeof row.model!=="string"||!Number.isSafeInteger(row.round)||Number(row.round)<0||!timestamp(row.at)||!Array.isArray(findings))return invalid();
  if(!oneOf(row.follow_up,row.result==="changes_requested"?["correction","round-limit","budget"]:[""]))invalid();
  if(row.result==="not_completed"){
    if(!oneOf(row.reason,verificationReasons)||row.summary!==""||findings.length)invalid();
    return;
  }
  if(!oneOf(row.result,["pass","changes_requested"])||row.reason!==""||!text(row.summary))invalid();
  for(const item of findings as unknown[]){
    const finding=object(item);
    if(!oneOf(finding.severity,["blocking","note"])||!text(finding.file)||!Number.isSafeInteger(finding.line)||Number(finding.line)<1||
      !text(finding.problem)||!text(finding.expected))invalid();
  }
  if((row.result==="changes_requested")!==(findings as VerificationFinding[]).some(item=>item.severity==="blocking"))invalid();
}

/** Bind the answer to the requested job and refuse every other shape. */
export function readVerification(value:unknown,project:string,run:string):Verification|null {
  const view=object(value);
  if(view.project_id!==project||view.run_id!==run)invalid();
  if(view.verification===null)return null;
  const row=object(view.verification);
  if(!text(row.commit))invalid();
  if(oneOf(row.status,["waiting","running","interrupted"])){if(row.record!==null)invalid();}
  else{
    if(!oneOf(row.status,["correcting","unchanged","switched-off","current","earlier"]))invalid();
    checkRecord(row.record);
    if(oneOf(row.status,["correcting","unchanged","switched-off"])&&object(row.record).result!=="changes_requested")invalid();
  }
  return {status:row.status,commit:row.commit,record:row.record} as Verification;
}
