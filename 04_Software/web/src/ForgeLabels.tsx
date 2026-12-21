import { azureCopy } from "./azureDevops";
import { useState } from "react";
import { ApiError, describeError } from "./errors";
import type { Locale } from "./i18n";

/** What creating the project's labels did in the repository. */
export type LabelReport = { mode?: "azure_on_attachment"; verified?: string[]; created: string[]; existing: string[]; failed: Array<{ name: string; reason: string }> };

const names = (value: unknown) => Array.isArray(value) && value.length <= 200 && value.every(item => typeof item === "string");

/** A well-formed label report from the server. */
export function validLabelReport(value: unknown): value is LabelReport {
  const item = value as Partial<LabelReport> | null;
  return !!item && (item.mode === undefined || item.mode === "azure_on_attachment" && names(item.verified)) && names(item.created) && names(item.existing) && Array.isArray(item.failed) && item.failed.length <= 200
    && item.failed.every(entry => !!entry && typeof entry.name === "string" && typeof entry.reason === "string");
}

export const forgeLabelsCopy: Record<Locale, {
  title: string; help: string; button: string; working: string; created: string; existing: string; failed: string;
  none: string; option: string; optionNote: string; result: string;
}> = {
  en: {
    title: "Repository labels", help: "Create in the repository the ADORE labels this project uses. Labels that already exist are kept unchanged.",
    button: "Create missing labels", working: "Creating labels…", created: "Created", existing: "Already in the repository", failed: "Not created",
    none: "none", option: "Create the ADORE labels in the repository (missing ones only)", optionNote: "This writes to the remote repository with the server's forge command-line account. You can also do it later in Settings → Repository.", result: "Labels in the repository",
  },
  fr: {
    title: "Étiquettes du dépôt", help: "Crée dans le dépôt les étiquettes ADORE utilisées par ce projet. Les étiquettes existantes restent inchangées.",
    button: "Créer les étiquettes manquantes", working: "Création des étiquettes…", created: "Créées", existing: "Déjà dans le dépôt", failed: "Non créées",
    none: "aucune", option: "Créer les étiquettes ADORE dans le dépôt (seulement les manquantes)", optionNote: "Cela écrit dans le dépôt distant avec le compte de l’outil en ligne de commande du serveur. Vous pouvez aussi le faire plus tard dans Paramètres → Dépôt.", result: "Étiquettes du dépôt",
  },
  de: {
    title: "Repository-Labels", help: "Legt im Repository die ADORE-Labels dieses Projekts an. Vorhandene Labels bleiben unverändert.",
    button: "Fehlende Labels anlegen", working: "Labels werden angelegt…", created: "Angelegt", existing: "Bereits im Repository", failed: "Nicht angelegt",
    none: "keine", option: "ADORE-Labels im Repository anlegen (nur fehlende)", optionNote: "Dies schreibt mit dem Konto des Forge-Kommandozeilenwerkzeugs des Servers in das entfernte Repository. Sie können es auch später unter Einstellungen → Repository tun.", result: "Labels im Repository",
  },
  ro: {
    title: "Etichetele repository-ului", help: "Creează în repository etichetele ADORE folosite de acest proiect. Etichetele existente rămân neschimbate.",
    button: "Creează etichetele lipsă", working: "Se creează etichetele…", created: "Create", existing: "Deja în repository", failed: "Necreate",
    none: "niciuna", option: "Creează etichetele ADORE în repository (doar cele lipsă)", optionNote: "Aceasta scrie în repository-ul remote cu contul instrumentului de linie de comandă al serverului. Poți face asta și mai târziu în Setări → Repository.", result: "Etichetele din repository",
  },
};

/** The created / existing / not created lists of a label report. */
export function LabelReportView({ report, locale }: { report: LabelReport; locale: Locale }) {
  const c = forgeLabelsCopy[locale];
  const list = (items: string[]) => items.length ? items.map(name => <span className="ticket-label" key={name}>{name}</span>) : <span className="muted">{c.none}</span>;
  if (report.mode === "azure_on_attachment") return <div role="status"><p>{azureCopy[locale].labels}</p><p>{azureCopy[locale].verified}</p>{list(report.verified ?? [])}</div>;
  return <dl className="label-report">
    <div><dt>{c.created} ({report.created.length})</dt><dd>{list(report.created)}</dd></div>
    <div><dt>{c.existing} ({report.existing.length})</dt><dd>{list(report.existing)}</dd></div>
    {report.failed.length > 0 && <div><dt>{c.failed} ({report.failed.length})</dt><dd><ul>{report.failed.map(item =>
      <li key={item.name}><span className="ticket-label">{item.name}</span> — {item.reason}</li>)}</ul></dd></div>}
  </dl>;
}

/** Settings → Repository: create the missing labels on demand and show the report. */
export function ForgeLabelsAction({ locale, run, disabled = false }: {
  locale: Locale; run: () => Promise<unknown>; disabled?: boolean;
}) {
  const c = forgeLabelsCopy[locale];
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<LabelReport | null>(null);
  const [error, setError] = useState<unknown>(null);
  const create = async () => {
    setBusy(true); setError(null); setReport(null);
    try {
      const value = await run();
      if (!validLabelReport(value)) throw new ApiError("unexpected_response");
      setReport(value);
    } catch (cause) { setError(cause); }
    finally { setBusy(false); }
  };
  return <section className="forge-labels" aria-labelledby="forge-labels-title">
    <h3 id="forge-labels-title">{c.title}</h3>
    <p className="muted">{c.help}</p>
    <button type="button" className="ghost" disabled={disabled || busy} onClick={() => void create()}>{busy ? c.working : c.button}</button>
    {error !== null && <p className="alert" role="alert">{describeError(locale, error)}</p>}
    {/* The live region stays on the page so screen readers announce the report when it arrives. */}
    <div role="status" className="label-report-status">{report && <LabelReportView report={report} locale={locale} />}</div>
  </section>;
}
