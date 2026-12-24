import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {diagnosisActions,diagnosisCategories,diagnosisConfidences,diagnosisReasons,awaitsDiagnosis,readDiagnosis} from "../src/diagnosisModel.ts";
import {diagnosisCopy} from "../src/diagnosisCopy.ts";
import {errorMessages} from "../src/errors.ts";

const source=readFileSync(new URL("../../adore/diagnosis.py",import.meta.url),"utf8");
const answer={category:"budget",confidence:"high",cause:"<b>x</b>",evidence:["limit reached"],next_steps:[{action:"raise_budget",text:"Raise it"}]};
const row={status:"completed",reason:"",failure:{at:"2026-12-23T10:00:00Z",code:"BUDGET_EXHAUSTED"},created_at:"2026-12-23T10:01:00Z",model:"gpt",answer,current:true};
const view=(diagnosis,can_start=true)=>({project_id:"p",run_id:"r",can_start,diagnosis});

test("the page knows exactly the values the server can save",()=>{
  for(const [name,values] of [["CATEGORIES",diagnosisCategories],["CONFIDENCES",diagnosisConfidences],["ACTIONS",diagnosisActions],["REASONS",diagnosisReasons]]){
    const block=source.match(new RegExp(`^${name} = \\(([\\s\\S]*?)\\)`,"m"));
    assert.deepEqual([...block[1].matchAll(/"([^"]+)"/g)].map(match=>match[1]),[...values],name);
  }
});

test("a diagnosis is read only for its job and only in its checked shape",()=>{
  assert.equal(readDiagnosis(view(row),"p","r").diagnosis.answer.cause,"<b>x</b>");
  assert.deepEqual(readDiagnosis(view(null,false),"p","r"),{can_start:false,diagnosis:null});
  for(const status of ["requested","running"])
    assert.equal(readDiagnosis(view({...row,status,answer:null}),"p","r").diagnosis.status,status);
  assert.equal(readDiagnosis(view({...row,status:"unavailable",reason:"timeout",answer:null}),"p","r").diagnosis.reason,"timeout");
  for(const bad of [
    {...view(row),project_id:"other"},{...view(row),run_id:"other"},{...view(row),can_start:"yes"},
    view({...row,status:"done"}),view({...row,answer:null}),view({...row,status:"running"}),
    view({...row,status:"unavailable",reason:"other",answer:null}),view({...row,reason:"timeout"}),
    view({...row,created_at:"yesterday"}),view({...row,failure:{at:"now",code:"X"}}),
    view({...row,answer:{...answer,category:"other"}}),view({...row,answer:{...answer,confidence:"sure"}}),
    view({...row,answer:{...answer,cause:{html:"x"}}}),view({...row,answer:{...answer,evidence:[1]}}),
    view({...row,answer:{...answer,next_steps:[{action:"run",text:"rm"}]}}),
  ])assert.throws(()=>readDiagnosis(bad,"p","r"));
});

test("the page asks again only while something can still change",()=>{
  assert.equal(awaitsDiagnosis(view({...row,status:"running",answer:null},false)),true);
  assert.equal(awaitsDiagnosis(view({...row,status:"running",answer:null,current:false},false)),true,"its result is still to come");
  assert.equal(awaitsDiagnosis(view(row)),false);
  assert.equal(awaitsDiagnosis(view(null)),true,"the worker starts one soon after the failure");
  assert.equal(awaitsDiagnosis(view({...row,current:false})),true);
  assert.equal(awaitsDiagnosis(view(null,false)),false);
});

test("every refusal and every text exists in four languages",()=>{
  const refusals=[...source.matchAll(/DiagnosisRefused\("([a-z_]+)"\)/g)].map(match=>match[1]);
  assert.equal(refusals.length,3);
  const texts=(value,path="")=>typeof value==="string"?[[path,value]]:Object.entries(value).flatMap(([key,item])=>texts(item,`${path}.${key}`));
  const english=texts(diagnosisCopy.en);
  for(const locale of ["en","fr","de","ro"]){
    for(const code of [...refusals,"diagnosis_corrupt"])assert.ok(errorMessages[locale][code],`${locale}:${code}`);
    const own=texts(diagnosisCopy[locale]);
    assert.deepEqual(own.map(([path])=>path),english.map(([path])=>path));
    for(const [path,value] of own)assert.ok(value.trim(),`${locale}${path}`);
  }
  assert.ok(!/\bjob/i.test(JSON.stringify(diagnosisCopy.ro)));
});

test("the help says what is sent, what it is worth and how to start it without the worker",()=>{
  for(const locale of ["en","fr","de","ro"]){
    const page=readFileSync(new URL(`../src/help/content/${locale}/jobs.md`,import.meta.url),"utf8");
    const section=page.split("{#diagnosis}")[1].split("\n## ")[0];
    const copy=diagnosisCopy[locale];
    for(const expected of [`**${copy.again}**`,`**${copy.suggested}**`,"64 KiB","`adore --profile NAME diagnose RUN_ID`","\n> "])
      assert.ok(section.includes(expected),`${locale}: ${expected}`);
  }
});
