import type {Locale} from "./i18n";
import type {Verification,VerificationReason,VerificationRecord} from "./verificationModel";

type Copy={
  title:string;origin:string;hint:string;
  running:string;results:Record<VerificationRecord["result"],string>;reasons:Record<VerificationReason|"interrupted",string>;
  notes:Record<Exclude<Verification["status"],"running"|"interrupted"|"current">,string>;
  summary:string;model:string;round:string;time:string;blocking:string;note:string;line:string;problem:string;expected:string;
};

/** Texts of the verification on the job page. */
export const verificationCopy:Record<Locale,Copy>={
  en:{
    title:"Model verification",origin:"Opinion of a model",
    hint:"The model can be wrong. ADORE ran no repository tests.",
    running:"Running: a second model compares the change with the ticket.",
    results:{pass:"Passed",changes_requested:"Changes requested",not_completed:"Not completed:"},
    notes:{
      correcting:"The agent is correcting the change now. This verdict led to the correction.",
      correction_stopped:"This verdict led to a correction that is not finished. The agent is not working on it now.",
      outdated:"This result is for an earlier candidate. It says nothing about the current one."},
    summary:"Summary",model:"Model",round:"Corrections before this result",time:"Time",
    blocking:"Blocking findings",note:"Notes",line:"line",problem:"Problem",expected:"Expected result",
    reasons:{
      "interrupted":"it was interrupted before its result was saved.",
      "timeout":"the time limit was reached.",
      "launch-budget":"the job has no launch left.",
      "budget":"the active time or cost limit of the job was reached.",
      "changed":"the candidate changed during the verification.",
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
    title:"Vérification par un modèle",origin:"Avis d’un modèle",
    hint:"Le modèle peut se tromper. ADORE n’a exécuté aucun des tests du dépôt.",
    running:"En cours : un second modèle compare la modification au ticket.",
    results:{pass:"Réussie",changes_requested:"Modifications demandées",not_completed:"Non terminée :"},
    notes:{
      correcting:"L’agent corrige la modification en ce moment. Ce verdict est à l’origine de la correction.",
      correction_stopped:"Ce verdict est à l’origine d’une correction inachevée. L’agent n’y travaille pas en ce moment.",
      outdated:"Ce résultat concerne un candidat précédent. Il ne dit rien du candidat actuel."},
    summary:"Résumé",model:"Modèle",round:"Corrections avant ce résultat",time:"Heure",
    blocking:"Constats bloquants",note:"Remarques",line:"ligne",problem:"Problème",expected:"Résultat attendu",
    reasons:{
      "interrupted":"elle a été interrompue avant l’enregistrement de son résultat.",
      "timeout":"la limite de temps est atteinte.",
      "launch-budget":"le travail n’a plus de lancement disponible.",
      "budget":"la limite de temps actif ou de coût du travail est atteinte.",
      "changed":"le candidat a changé pendant la vérification.",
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
    title:"Prüfung durch ein Modell",origin:"Meinung eines Modells",
    hint:"Das Modell kann sich irren. ADORE hat keine Repository-Tests ausgeführt.",
    running:"Läuft: Ein zweites Modell vergleicht die Änderung mit dem Ticket.",
    results:{pass:"Bestanden",changes_requested:"Änderungen verlangt",not_completed:"Nicht abgeschlossen:"},
    notes:{
      correcting:"Der Agent korrigiert die Änderung gerade. Dieses Urteil hat die Korrektur ausgelöst.",
      correction_stopped:"Dieses Urteil hat eine Korrektur ausgelöst, die nicht beendet ist. Der Agent arbeitet gerade nicht daran.",
      outdated:"Dieses Ergebnis gilt einem früheren Kandidaten. Es sagt nichts über den aktuellen."},
    summary:"Zusammenfassung",model:"Modell",round:"Korrekturen vor diesem Ergebnis",time:"Zeit",
    blocking:"Blockierende Befunde",note:"Hinweise",line:"Zeile",problem:"Problem",expected:"Erwartetes Ergebnis",
    reasons:{
      "interrupted":"Sie wurde unterbrochen, bevor ihr Ergebnis gespeichert war.",
      "timeout":"Das Zeitlimit ist erreicht.",
      "launch-budget":"Der Auftrag hat keinen Start mehr übrig.",
      "budget":"Das Limit für aktive Zeit oder Kosten des Auftrags ist erreicht.",
      "changed":"Der Kandidat hat sich während der Prüfung geändert.",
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
    title:"Verificare făcută de un model",origin:"Părerea unui model",
    hint:"Modelul poate greși. ADORE nu a rulat testele repository-ului.",
    running:"În curs: un al doilea model compară modificarea cu tichetul.",
    results:{pass:"Trecută",changes_requested:"Modificări cerute",not_completed:"Nefinalizată:"},
    notes:{
      correcting:"Agentul corectează acum modificarea. Acest verdict a dus la corectare.",
      correction_stopped:"Acest verdict a dus la o corectare care nu s-a încheiat. Agentul nu lucrează acum la ea.",
      outdated:"Acest rezultat este pentru un candidat anterior. Nu spune nimic despre cel actual."},
    summary:"Rezumat",model:"Model",round:"Corectări înainte de acest rezultat",time:"Ora",
    blocking:"Constatări blocante",note:"Observații",line:"linia",problem:"Problemă",expected:"Rezultat așteptat",
    reasons:{
      "interrupted":"a fost întreruptă înainte ca rezultatul ei să fie salvat.",
      "timeout":"s-a atins limita de timp.",
      "launch-budget":"lucrarea nu mai are nicio lansare disponibilă.",
      "budget":"s-a atins limita de timp activ sau de cost a lucrării.",
      "changed":"candidatul s-a schimbat în timpul verificării.",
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
