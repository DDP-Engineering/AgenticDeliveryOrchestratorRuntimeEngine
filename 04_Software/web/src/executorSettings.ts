import type {Locale} from "./i18n";
import { workflowCopy } from "./workflowCopy.ts";
import {connectionCopy, thinkingCopy} from "./agentConnection.ts";

/** Pi is ADORE's only coding agent; these settings configure how it runs. */
export const agentSettingsCopy = {
 en:{model:"Model",variables:"Additional credential variables",authentication:"Authentication",connection:"AI connection",variableHelp:"Extra secret variables Pi receives besides the provider's own key variable. These are names, not values; most projects need none.",modelHelp:"The model within the provider, such as gpt-6.1-terra for OpenAI. There is no universal model default.",},
 ro:{model:"Model",variables:"Variabile de autentificare suplimentare",authentication:"Autentificare",connection:"Conexiune AI",variableHelp:"Variabile secrete suplimentare primite de Pi pe lângă variabila cheii furnizorului. Sunt nume, nu valori; majoritatea proiectelor nu au nevoie de ele.",modelHelp:"Modelul furnizorului, de exemplu gpt-6.1-terra pentru OpenAI. Nu există un model implicit universal.",},
 fr:{model:"Modèle",variables:"Variables d’identification supplémentaires",authentication:"Authentification",connection:"Connexion IA",variableHelp:"Variables secrètes supplémentaires reçues par Pi en plus de la variable de clé du fournisseur. Ce sont des noms, pas des valeurs ; la plupart des projets n’en ont pas besoin.",modelHelp:"Le modèle du fournisseur, par exemple gpt-6.1-terra pour OpenAI. Aucun modèle universel par défaut.",},
 de:{model:"Modell",variables:"Zusätzliche Zugangsdaten-Variablen",authentication:"Authentifizierung",connection:"KI-Verbindung",variableHelp:"Zusätzliche geheime Variablen, die Pi neben der Schlüsselvariable des Anbieters erhält. Dies sind Namen, keine Werte; die meisten Projekte brauchen keine.",modelHelp:"Das Modell des Anbieters, z. B. gpt-6.1-terra für OpenAI. Es gibt kein universelles Standardmodell.",},
};

/** Internet access for the agent and its web search, in four locales. */
export const internetCopy = {
 en:{internet:"Internet access for the agent",internetHelp:"Off (default): a container run reaches only the model provider; web search, page reading and downloads are unavailable. On: open network, web search and page reading, downloads with curl, npm or pip.",search:"Web search",searchHelp:"Search service used while internet access for the agent is on: exa (no key), brave or tavily (key saved in Agent and model) or none (no web search or page reading).",on:"On",off:"Off",internetWarning:"With internet access on, a malicious web page could try to make the agent send its API key or ChatGPT token out. Prefer limited, short-lived keys.",internetLocal:"Not enforced: this project runs Pi installed on the server, which reaches whatever the server reaches.",exa:"Exa (no key)",brave:"Brave (key needed)",tavily:"Tavily (key needed)",none:"None"},
 ro:{internet:"Acces la internet pentru agent",internetHelp:"Dezactivat (implicit): o rulare în container ajunge doar la furnizorul modelului; căutarea web, citirea paginilor și descărcările nu sunt disponibile. Activat: rețea deschisă, căutare web, citirea paginilor și descărcări cu curl, npm sau pip.",search:"Căutare web",searchHelp:"Serviciul de căutare folosit când accesul la internet al agentului este activat: exa (fără cheie), brave sau tavily (cheie salvată în Agent și model) sau none (fără căutare web sau citirea paginilor).",on:"Activat",off:"Dezactivat",internetWarning:"Cu accesul la internet activat, o pagină web rău intenționată ar putea încerca să facă agentul să trimită cheia API sau tokenul ChatGPT. Preferă chei limitate și de scurtă durată.",internetLocal:"Neaplicat: acest proiect rulează Pi instalat pe server, care ajunge oriunde ajunge serverul.",exa:"Exa (fără cheie)",brave:"Brave (necesită cheie)",tavily:"Tavily (necesită cheie)",none:"Niciuna"},
 fr:{internet:"Accès Internet de l’agent",internetHelp:"Désactivé (par défaut) : une exécution en conteneur n’atteint que le fournisseur du modèle ; recherche web, lecture de pages et téléchargements sont indisponibles. Activé : réseau ouvert, recherche web, lecture de pages et téléchargements avec curl, npm ou pip.",search:"Recherche web",searchHelp:"Service de recherche utilisé quand l’accès Internet de l’agent est activé : exa (sans clé), brave ou tavily (clé enregistrée dans Agent et modèle) ou none (ni recherche web ni lecture de pages).",on:"Activé",off:"Désactivé",internetWarning:"Avec l’accès Internet activé, une page web malveillante pourrait tenter de faire envoyer par l’agent sa clé API ou son jeton ChatGPT. Préférez des clés limitées et de courte durée.",internetLocal:"Non appliqué : ce projet exécute Pi installé sur le serveur, qui atteint tout ce que le serveur atteint.",exa:"Exa (sans clé)",brave:"Brave (clé requise)",tavily:"Tavily (clé requise)",none:"Aucune"},
 de:{internet:"Internetzugang für den Agenten",internetHelp:"Aus (Standard): Ein Containerlauf erreicht nur den Modellanbieter; Websuche, Seitenlesen und Downloads sind nicht verfügbar. An: offenes Netzwerk, Websuche, Seitenlesen und Downloads mit curl, npm oder pip.",search:"Websuche",searchHelp:"Suchdienst bei eingeschaltetem Internetzugang des Agenten: exa (ohne Schlüssel), brave oder tavily (Schlüssel unter Agent und Modell gespeichert) oder none (keine Websuche und kein Seitenlesen).",on:"An",off:"Aus",internetWarning:"Bei eingeschaltetem Internetzugang könnte eine bösartige Webseite versuchen, den Agenten seinen API-Schlüssel oder sein ChatGPT-Token versenden zu lassen. Verwenden Sie möglichst eingeschränkte, kurzlebige Schlüssel.",internetLocal:"Nicht durchgesetzt: Dieses Projekt führt das auf dem Server installierte Pi aus, das alles erreicht, was der Server erreicht.",exa:"Exa (ohne Schlüssel)",brave:"Brave (Schlüssel nötig)",tavily:"Tavily (Schlüssel nötig)",none:"Keine"},
};

/** Web search choices of `[executor.web] search`. */
export const WEB_SEARCH_CHOICES = ["exa", "brave", "tavily", "none"] as const;

/** An empty model or reasoning effort of a diagnosis or verification: the project's own is used. */
export const projectModelCopy = {
 en:{model:"The project's model",thinking:"The project's reasoning effort"},
 ro:{model:"Modelul proiectului",thinking:"Efortul de raționament al proiectului"},
 fr:{model:"Le modèle du projet",thinking:"L’effort de raisonnement du projet"},
 de:{model:"Das Modell des Projekts",thinking:"Der Denkaufwand des Projekts"},
};

/** The displayed value of a switch, the web search or an empty model choice, else null. */
export function agentValue(key:string,value:unknown,locale:Locale):string|null {
 if (key === "workflow.mode") return value === "auto" ? workflowCopy[locale].auto : value === "direct" ? workflowCopy[locale].direct : null;
 const c=internetCopy[locale];
 if (value==="" && (key==="diagnosis.model" || key==="verifier.model")) return projectModelCopy[locale].model;
 if (value==="" && (key==="diagnosis.thinking" || key==="verifier.thinking")) return projectModelCopy[locale].thinking;
 if (["executor.internet","diagnosis.enabled","verifier.enabled"].includes(key)) return value===true || value==="true" ? c.on : value===false || value==="false" ? c.off : null;
 if (key==="executor.web.search" && (WEB_SEARCH_CHOICES as readonly unknown[]).includes(value)) return c[value as typeof WEB_SEARCH_CHOICES[number]];
 return null;
}

/** Whether a project's configuration needs a Brave or Tavily key (internet on). */
export function searchKeyNeeded(config:Record<string, unknown>):boolean {
 const executor=config.executor as {internet?:unknown; web?:{search?:unknown}}|undefined;
 return executor?.internet===true && ["brave","tavily"].includes(String(executor.web?.search));
}

/** Names-only list, including retained custom names; server verifies provider/forge scope. */
export function validCredentialNames(value:unknown):value is string[] {
 return Array.isArray(value) && value.length<=32 && value.every(v=>typeof v==="string" && /^[A-Z][A-Z0-9_]{0,63}$/.test(v)) && new Set(value).size===value.length;
}

/** Labels of the Agent and model settings. */
export function executorSettingLabel(key:string,locale:Locale):string|null {
 if (key==="container.build_definition") return {
   en: "Docker build definition", fr: "Définition de build Docker",
   de: "Docker-Build-Definition", ro: "Definiție de build Docker",
 }[locale];
 if (key==="container.system_packages") return systemPackageCopy[locale].label;
 const c=agentSettingsCopy[locale], connection=connectionCopy[locale];
 if (key==="executor.env_keys") return c.variables;
 if (key==="executor.model") return c.model;
 if (key==="executor.thinking") return thinkingCopy[locale].label;
 if (key==="executor.provider") return connection.provider;
 if (key==="executor.endpoint.base_url") return connection.baseUrl;
 if (key==="executor.endpoint.api") return connection.api;
 if (key==="executor.connection") return c.connection;
 if (key==="executor.internet") return internetCopy[locale].internet;
 if (key==="executor.web.search") return internetCopy[locale].search;
 return null;
}

/** Row help of the Agent and model settings. */
export function executorSettingHelp(key:string,locale:Locale):string|null {
 if (key==="container.system_packages") return systemPackageCopy[locale].help;
 const c=agentSettingsCopy[locale], connection=connectionCopy[locale];
 if (key==="executor.env_keys") return c.variableHelp;
 if (key==="executor.model") return c.modelHelp;
 if (key==="executor.provider" || key==="executor.connection") return connection.providerHelp;
 if (key==="executor.endpoint.base_url") return connection.baseUrlHelp;
 if (key==="executor.endpoint.api") return connection.apiHelp;
 if (key==="executor.internet") return internetCopy[locale].internetHelp;
 if (key==="executor.web.search") return internetCopy[locale].searchHelp;
 return null;
}


export const credentialEditorCopy = {
 en:{add:"Add credential variable",choose:"Choose a variable…",selected:"Selected variables",remove:"Remove"},
 ro:{add:"Adaugă o variabilă de autentificare",choose:"Alege o variabilă…",selected:"Variabile selectate",remove:"Elimină"},
 fr:{add:"Ajouter une variable d’identification",choose:"Choisir une variable…",selected:"Variables sélectionnées",remove:"Supprimer"},
 de:{add:"Zugangsdaten-Variable hinzufügen",choose:"Variable auswählen…",selected:"Ausgewählte Variablen",remove:"Entfernen"},
};

export const systemPackageCopy = {
 en:{label:"Allow agent environment administration",help:"The agent can use sudo to install dependencies and configure its container. Network access is separate. Start a fresh job after changing this permission."},
 fr:{label:"Autoriser l’administration de l’environnement par l’agent",help:"L’agent peut utiliser sudo pour installer les dépendances et configurer son conteneur. L’accès réseau est distinct. Lancez une nouvelle tâche après modification."},
 de:{label:"Umgebungsverwaltung durch den Agenten erlauben",help:"Der Agent darf mit sudo Abhängigkeiten installieren und seinen Container einrichten. Netzwerkzugriff bleibt getrennt. Nach Änderungen einen neuen Auftrag starten."},
 ro:{label:"Permite agentului administrarea mediului",help:"Agentul poate folosi sudo pentru a instala dependențe și a configura containerul. Accesul la rețea este separat. Porniți o lucrare nouă după schimbarea permisiunii."},
};

/** Read a complete draft for an existing agent without inventing provider/model defaults. */
