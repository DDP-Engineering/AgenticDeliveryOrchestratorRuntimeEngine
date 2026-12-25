import type {Locale} from "./i18n";
import type {VerificationReason,VerificationRecord} from "./verificationModel";

type Copy={
  title:string;origin:string;hint:string;
  waiting:string;running:string;results:Record<VerificationRecord["result"],string>;reasons:Record<VerificationReason,string>;
  notes:Record<"correcting"|"unchanged"|"switched-off"|"earlier",string>;followUps:Record<Exclude<VerificationRecord["follow_up"],"">,string>;
  commit:string;summary:string;model:string;round:string;time:string;blocking:string;note:string;line:string;problem:string;expected:string;
};

/** Texts of the AI review on the job page. */
export const verificationCopy:Record<Locale,Copy>={
  en:{
    title:"AI review",origin:"Opinion of a model",
    hint:"The model can be wrong. ADORE ran no repository tests.",
    waiting:"Waiting: the AI review starts when ADORE has a free place for it.",
    running:"Running: a second model compares the PR/MR with the ticket.",
    results:{pass:"Passed",changes_requested:"Changes requested",not_completed:"Not completed:"},
    notes:{
      correcting:"The agent is working on these findings now, on the same PR/MR.",
      unchanged:"A revision round has worked on these findings and left this version as it is. It is not reviewed again.",
      "switched-off":"There is no automatic correction while the AI review is switched off for this project.",
      earlier:"This result is for an earlier version of the PR/MR. It says nothing about the current one."},
    followUps:{
      "correction":"The agent corrects this next, on the same PR/MR. The new version is reviewed again.",
      "round-limit":"There is no automatic correction: the job has made its last revision round. To continue, raise Maximum revision rounds and add the revision label to the PR/MR.",
      "budget":"There is no automatic correction: the launch, time or cost budget of the job is too small for one."},
    commit:"Reviewed commit",summary:"Summary",model:"Model",round:"Revision rounds before this review",time:"Time",
    blocking:"Blocking findings",note:"Notes",line:"line",problem:"Problem",expected:"Expected result",
    reasons:{
      "interrupted":"it was interrupted before its result was saved.",
      "timeout":"the time limit was reached.",
      "launch-budget":"the job has no launch left.",
      "budget":"the active time or cost limit of the job was reached.",
      "changed":"the job's files are no longer the published version.",
      "environment":"the environment of the job could not start.",
      "invalid-answer":"the model gave no valid verdict.",
      "session-failed":"the session failed.",
      "subscription":"the provider refused the subscription.",
      "sign-in":"the provider refused the sign-in.",
      "model":"the provider does not offer the selected model.",
      "credential":"the provider refused the key.",
      "rate-limit":"the usage limit of the provider was reached.",
      "network":"the provider could not be reached.",
      "provider":"the provider reported an error."},
  },
  fr:{
    title:"Revue IA",origin:"Avis d’un modèle",
    hint:"Le modèle peut se tromper. ADORE n’a exécuté aucun des tests du dépôt.",
    waiting:"En attente : la revue IA commence dès qu’ADORE a une place libre.",
    running:"En cours : un second modèle compare la PR/MR au ticket.",
    results:{pass:"Réussie",changes_requested:"Modifications demandées",not_completed:"Non terminée :"},
    notes:{
      correcting:"L’agent traite ces constats en ce moment, sur la même PR/MR.",
      unchanged:"Un tour de révision a traité ces constats et laissé cette version telle quelle. Elle n’est pas examinée à nouveau.",
      "switched-off":"Pas de correction automatique tant que la revue IA est désactivée pour ce projet.",
      earlier:"Ce résultat concerne une version précédente de la PR/MR. Il ne dit rien de la version actuelle."},
    followUps:{
      "correction":"L’agent corrige ensuite ces points sur la même PR/MR. La nouvelle version passe à son tour par la revue IA.",
      "round-limit":"Pas de correction automatique : le travail a fait son dernier tour de révision. Pour continuer, augmentez le nombre maximal de tours de révision et ajoutez l’étiquette de révision à la PR/MR.",
      "budget":"Pas de correction automatique : le budget de lancements, de temps ou de coût du travail est trop faible."},
    commit:"Commit examiné",summary:"Résumé",model:"Modèle",round:"Tours de révision avant cette revue",time:"Heure",
    blocking:"Constats bloquants",note:"Remarques",line:"ligne",problem:"Problème",expected:"Résultat attendu",
    reasons:{
      "interrupted":"elle a été interrompue avant l’enregistrement de son résultat.",
      "timeout":"la limite de temps est atteinte.",
      "launch-budget":"le travail n’a plus de lancement disponible.",
      "budget":"la limite de temps actif ou de coût du travail est atteinte.",
      "changed":"les fichiers du travail ne sont plus la version publiée.",
      "environment":"l’environnement du travail n’a pas pu démarrer.",
      "invalid-answer":"le modèle n’a donné aucun verdict valable.",
      "session-failed":"la session a échoué.",
      "subscription":"le fournisseur a refusé l’abonnement.",
      "sign-in":"le fournisseur a refusé la connexion.",
      "model":"le fournisseur ne propose pas le modèle choisi.",
      "credential":"le fournisseur a refusé la clé.",
      "rate-limit":"la limite d’utilisation du fournisseur est atteinte.",
      "network":"le fournisseur est injoignable.",
      "provider":"le fournisseur a signalé une erreur."},
  },
  de:{
    title:"KI-Review",origin:"Meinung eines Modells",
    hint:"Das Modell kann sich irren. ADORE hat keine Repository-Tests ausgeführt.",
    waiting:"Wartet: Das KI-Review beginnt, sobald ADORE einen freien Platz dafür hat.",
    running:"Läuft: Ein zweites Modell vergleicht den PR/MR mit dem Ticket.",
    results:{pass:"Bestanden",changes_requested:"Änderungen verlangt",not_completed:"Nicht abgeschlossen:"},
    notes:{
      correcting:"Der Agent arbeitet gerade an diesen Befunden, am selben PR/MR.",
      unchanged:"Eine Überarbeitungsrunde hat diese Befunde bearbeitet und diese Version unverändert gelassen. Sie wird nicht erneut bewertet.",
      "switched-off":"Es gibt keine automatische Korrektur, solange das KI-Review für dieses Projekt ausgeschaltet ist.",
      earlier:"Dieses Ergebnis gilt einer früheren Version des PR/MR. Es sagt nichts über die aktuelle."},
    followUps:{
      "correction":"Der Agent korrigiert das als Nächstes am selben PR/MR. Die neue Version durchläuft das KI-Review erneut.",
      "round-limit":"Es gibt keine automatische Korrektur: Der Auftrag hat seine letzte Überarbeitungsrunde gemacht. Erhöhen Sie die maximalen Überarbeitungsrunden und setzen Sie das Überarbeitungslabel am PR/MR, um fortzufahren.",
      "budget":"Es gibt keine automatische Korrektur: Das Budget des Auftrags für Starts, Zeit oder Kosten reicht dafür nicht."},
    commit:"Bewerteter Commit",summary:"Zusammenfassung",model:"Modell",round:"Überarbeitungsrunden vor diesem Review",time:"Zeit",
    blocking:"Blockierende Befunde",note:"Hinweise",line:"Zeile",problem:"Problem",expected:"Erwartetes Ergebnis",
    reasons:{
      "interrupted":"Es wurde unterbrochen, bevor sein Ergebnis gespeichert war.",
      "timeout":"Das Zeitlimit ist erreicht.",
      "launch-budget":"Der Auftrag hat keinen Start mehr übrig.",
      "budget":"Das Limit für aktive Zeit oder Kosten des Auftrags ist erreicht.",
      "changed":"Die Dateien des Auftrags sind nicht mehr die veröffentlichte Version.",
      "environment":"Die Umgebung des Auftrags konnte nicht starten.",
      "invalid-answer":"Das Modell gab kein gültiges Urteil.",
      "session-failed":"Die Sitzung ist fehlgeschlagen.",
      "subscription":"Der Anbieter hat das Abonnement abgelehnt.",
      "sign-in":"Der Anbieter hat die Anmeldung abgelehnt.",
      "model":"Der Anbieter bietet das gewählte Modell nicht an.",
      "credential":"Der Anbieter hat den Schlüssel abgelehnt.",
      "rate-limit":"Das Nutzungslimit des Anbieters ist erreicht.",
      "network":"Der Anbieter ist nicht erreichbar.",
      "provider":"Der Anbieter hat einen Fehler gemeldet."},
  },
  ro:{
    title:"Review AI",origin:"Părerea unui model",
    hint:"Modelul poate greși. ADORE nu a rulat testele repository-ului.",
    waiting:"În așteptare: review-ul AI începe când ADORE are un loc liber.",
    running:"În curs: un al doilea model compară PR/MR-ul cu tichetul.",
    results:{pass:"Trecut",changes_requested:"Modificări cerute",not_completed:"Nefinalizat:"},
    notes:{
      correcting:"Agentul lucrează acum la aceste constatări, pe același PR/MR.",
      unchanged:"O rundă de revizie a lucrat la aceste constatări și a lăsat versiunea neschimbată. Aceasta nu mai trece printr-un review.",
      "switched-off":"Nu urmează o corectare automată cât timp review-ul AI este dezactivat pentru acest proiect.",
      earlier:"Acest rezultat este pentru o versiune anterioară a PR/MR-ului. Nu spune nimic despre cea actuală."},
    followUps:{
      "correction":"Urmează ca agentul să corecteze aceste probleme pe același PR/MR. Versiunea nouă trece din nou prin review-ul AI.",
      "round-limit":"Nu urmează o corectare automată: lucrarea a făcut ultima rundă de revizie. Ca să continui, mărește numărul maxim de runde de revizie și adaugă eticheta de revizie pe PR/MR.",
      "budget":"Nu urmează o corectare automată: bugetul de lansări, timp sau cost al lucrării este prea mic."},
    commit:"Commitul analizat",summary:"Rezumat",model:"Model",round:"Runde de revizie înainte de acest review",time:"Ora",
    blocking:"Constatări blocante",note:"Observații",line:"linia",problem:"Problemă",expected:"Rezultat așteptat",
    reasons:{
      "interrupted":"a fost întrerupt înainte ca rezultatul lui să fie salvat.",
      "timeout":"s-a atins limita de timp.",
      "launch-budget":"lucrarea nu mai are nicio lansare disponibilă.",
      "budget":"s-a atins limita de timp activ sau de cost a lucrării.",
      "changed":"fișierele lucrării nu mai sunt versiunea publicată.",
      "environment":"mediul lucrării nu a putut porni.",
      "invalid-answer":"modelul nu a dat un verdict valid.",
      "session-failed":"sesiunea a eșuat.",
      "subscription":"furnizorul a refuzat abonamentul.",
      "sign-in":"furnizorul a refuzat autentificarea.",
      "model":"furnizorul nu oferă modelul ales.",
      "credential":"furnizorul a refuzat cheia.",
      "rate-limit":"s-a atins limita de utilizare a furnizorului.",
      "network":"furnizorul nu a putut fi contactat.",
      "provider":"furnizorul a raportat o eroare."},
  },
};
