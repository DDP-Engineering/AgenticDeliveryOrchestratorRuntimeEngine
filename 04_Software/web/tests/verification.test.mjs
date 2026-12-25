import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {readVerification,verificationReasons} from "../src/verificationModel.ts";
import {verificationCopy} from "../src/verificationCopy.ts";
import {errorMessages} from "../src/errors.ts";
import {jobDetailsCopy} from "../src/jobDetailsCopy.ts";
import {messages} from "../src/i18n.ts";
import {instructionCopy} from "../src/instructionCopy.ts";
import {conversationCopy} from "../src/conversationCopy.ts";
import {implementationSettingLabel} from "../src/settingsCopy.ts";
import {settingHelp} from "../src/settingHelp.ts";
import {helpOutline,parseHelp} from "../src/help/markdown.ts";

const source=readFileSync(new URL("../../adore/verification.py",import.meta.url),"utf8");
const finding={severity:"blocking",file:"src/app.py",line:7,problem:"<b>x</b>",expected:"A check."};
const record={result:"changes_requested",reason:"",summary:"One case is missing.",findings:[finding,{...finding,severity:"note"}],follow_up:"correction",model:"review-model",round:0,at:"2026-12-24T10:00:00+00:00"};
const passed={...record,result:"pass",findings:[],follow_up:""};
const unfinished={...passed,result:"not_completed",reason:"timeout",summary:""};
const commit="c".repeat(40);
const view=(status,row=record)=>({project_id:"p",run_id:"r",verification:{status,commit,record:row}});
const read=value=>readVerification(value,"p","r");
const locales=["en","fr","de","ro"];

test("the page knows exactly the reasons the server can save",()=>{
  const block=source.match(/^REASONS = \{([\s\S]*?)^\}/m);
  assert.deepEqual([...block[1].matchAll(/^ {4}"([^"]+)":/gm)].map(match=>match[1]),[...verificationReasons]);
});

test("a review is read only for its job and only in its checked shape",()=>{
  assert.equal(read({project_id:"p",run_id:"r",verification:null}),null);
  for(const status of ["waiting","running","interrupted"])assert.deepEqual(read(view(status,null)),{status,commit,record:null});
  for(const status of ["current","earlier","correcting","unchanged","switched-off"])assert.deepEqual(read(view(status)),{status,commit,record});
  for(const follow_up of ["correction","round-limit","budget"])assert.equal(read(view("current",{...record,follow_up})).record.follow_up,follow_up);
  assert.equal(read(view("current",unfinished)).record.reason,"timeout");
  assert.equal(read(view("current",passed)).record.result,"pass");
  const found=change=>view("current",{...record,findings:[{...finding,...change}]});
  for(const bad of [
    null,{},{...view("current"),project_id:"other"},{...view("current"),run_id:"other"},
    view("passed"),view("waiting"),view("running"),view("interrupted"),view("current",null),view("correcting",null),
    view("correcting",unfinished),view("correcting",passed),view("unchanged",passed),view("switched-off",passed),{...view("current"),verification:{status:"current",record}},
    view("current",{...record,follow_up:""}),view("current",{...record,follow_up:"merge"}),view("current",{...passed,follow_up:"correction"}),
    view("current",{...record,result:"approved"}),view("current",{...record,reason:"timeout"}),
    view("current",{...record,summary:""}),view("current",{...record,summary:{html:"x"}}),
    view("current",{...record,findings:{}}),view("current",{...record,findings:[]}),
    view("current",{...passed,findings:[finding]}),view("current",{...record,model:7}),
    view("current",{...record,round:-1}),view("current",{...record,round:1.5}),view("current",{...record,at:"yesterday"}),
    view("current",{...unfinished,reason:""}),
    view("current",{...unfinished,summary:"x"}),view("current",{...unfinished,findings:[finding]}),
    found({severity:"fatal"}),found({file:""}),found({line:0}),found({line:"7"}),found({problem:""}),found({expected:null}),
  ])assert.throws(()=>read(bad),JSON.stringify(bad));
});

test("every text exists in four languages and always limits what a verdict is worth",()=>{
  const texts=(value,path="")=>typeof value==="string"?[[path,value]]:Object.entries(value).flatMap(([key,item])=>texts(item,`${path}.${key}`));
  const english=texts(verificationCopy.en);
  const events=["verification-result","verification-commented"];
  for(const locale of locales){
    assert.ok(errorMessages[locale].verification_corrupt,locale);
    const own=texts(verificationCopy[locale]);
    assert.deepEqual(own.map(([path])=>path),english.map(([path])=>path));
    for(const [path,value] of own)assert.ok(value.trim(),`${locale}${path}`);
    assert.match(verificationCopy[locale].hint,/ADORE .*(tests|testele)/i,locale);
    assert.deepEqual(Object.keys(verificationCopy[locale].reasons).sort(),[...verificationReasons].sort());
    for(const name of [...events,"verification-start","revision-started","revision-refused"])assert.ok(jobDetailsCopy[locale].events[name],`${locale}:${name}`);
  }
  assert.ok(!/\bjob/i.test(JSON.stringify([verificationCopy.ro,events.map(name=>jobDetailsCopy.ro.events[name])])));
});

test("messages during a review and after the last session are explained in four languages",()=>{
  for(const locale of locales){
    for(const key of ["verifying","undelivered"])assert.ok(instructionCopy[locale][key].length>30,`${locale}:${key}`);
    if(locale!=="en")for(const key of ["verifying","undelivered"])assert.notEqual(instructionCopy[locale][key],instructionCopy.en[key]);
    assert.ok(conversationCopy[locale].verifier,locale);
  }
  assert.ok(!/\bjob/i.test(instructionCopy.ro.verifying+instructionCopy.ro.undelivered+conversationCopy.ro.verifier));
});

test("people read AI review and never a verification",()=>{
  const names={en:"AI review",fr:"Revue IA",de:"KI-Review",ro:"Review AI"};
  const old=/v[eé]rif|prüf/i;
  for(const locale of locales){
    const name=names[locale],events=jobDetailsCopy[locale].events;
    assert.equal(verificationCopy[locale].title,name);
    assert.equal(messages[locale].verifyStage,name);
    assert.equal(implementationSettingLabel("verifier.enabled",locale),name);
    const shown=[JSON.stringify(verificationCopy[locale]),errorMessages[locale].verification_corrupt,instructionCopy[locale].verifying,conversationCopy[locale].verifier,
      ...Object.keys(events).filter(name=>name.startsWith("verification-")).map(name=>events[name]),
      ...["enabled","model","thinking","timeout_seconds"].map(name=>implementationSettingLabel(`verifier.${name}`,locale))];
    for(const value of shown)assert.doesNotMatch(value,old,locale);
    const jobs=readFileSync(new URL(`../src/help/content/${locale}/jobs.md`,import.meta.url),"utf8");
    assert.ok(jobs.includes(`## ${name} {#verification}`),locale);
  }
});

test("the help explains the option, its cost, the choice of the model and the launch limit",()=>{
  const words={en:[/tokens/,/more launch\b/,/a model other than the one that implements/,/launch limit/],
    fr:[/jetons/,/lancement de plus/,/un autre modèle que celui qui réalise/,/limite de lancements/],
    de:[/Token/,/weiterer Start/,/ein anderes Modell als das, das/,/Limit der Starts/],
    ro:[/tokenuri/,/lansare în plus/,/alt model decât cel care face/,/limita de lansări/]};
  const promises={en:["one comment on the PR/MR","never closes, approves or merges","**Maximum revision rounds**"],fr:["un seul commentaire de la PR/MR","Il ne ferme, n’approuve et ne fusionne jamais","**Nombre maximal de tours de révision**"],
    de:["einen Kommentar an den PR/MR","schließt keinen PR/MR, gibt keinen frei","**Maximale Überarbeitungsrunden**"],ro:["un singur comentariu pe PR/MR","Nu închide, nu aprobă și nu integrează niciodată","**Numărul maxim de runde de revizie**"]};
  for(const locale of locales){
    const jobs=readFileSync(new URL(`../src/help/content/${locale}/jobs.md`,import.meta.url),"utf8"),copy=verificationCopy[locale];
    const part=id=>jobs.split(`{#${id}}`)[1].split(/^##/m)[0];
    assert.deepEqual(helpOutline(parseHelp(jobs)).map(item=>item.id).filter(id=>id.startsWith("ver")),["verification","verdict","verification-cost"]);
    const rules=part("verification");
    for(const text of ["AEGIS",...promises[locale]])assert.ok(rules.includes(text),`${locale}: ${text}`);
    const panel=part("verdict");
    for(const name of [copy.title,...[copy.waiting,copy.running].map(text=>text.split(/\s*:/)[0]),copy.results.pass,copy.results.changes_requested,copy.results.not_completed.replace(/\s*:$/,""),jobDetailsCopy[locale].details])
      assert.ok(panel.includes(`**${name}**`),`${locale}: ${name}`);
    const cost=part("verification-cost"),[tokens,launch,other,limit]=words[locale];
    for(const text of [tokens,launch,other])assert.match(cost,text,locale);
    for(const key of ["verifier.model","budgets.max_iterations"])assert.ok(cost.includes(`**${implementationSettingLabel(key,locale)}**`),`${locale}: ${key}`);
    assert.match(cost,/^\|.*\b3 .*\b7 .*\|$/m);
    assert.match(settingHelp("verifier.enabled",locale),limit);
    assert.match(settingHelp("verifier.model",locale),other);
    assert.ok(part("agent-sessions").includes(`**${messages[locale].verifyStage}**`),locale);
    for(const name of [instructionCopy[locale].queued])assert.ok(part("instructions").includes(`**${name}**`),`${locale}: ${name}`);
  }
});
