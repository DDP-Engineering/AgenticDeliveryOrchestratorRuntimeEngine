import type { Locale } from "./i18n";

/** The server's ChatGPT sign-in as the API reports it. */
export type ChatGptStatus = "signed-in" | "not-signed-in" | "sign-in-again";
export type ChatGptMethod = "device_code" | "browser";
/** OpenAI's one-time code, the page where it is entered and its remaining seconds. */
export type ChatGptDevice = { user_code: string; verification_uri: string; expires_in: number };
export type ChatGptView = { status: ChatGptStatus; pending: boolean; method?: ChatGptMethod } & Partial<ChatGptDevice>;
export type ChatGptStart = ({ method: "device_code" } & ChatGptDevice)
  | { method: "browser"; authorize_url: string; expires_in: number };
/** The server-scoped sign-in routes the panel drives. */
export type ChatGptActions = {
  read: () => Promise<unknown>;
  start: (method: ChatGptMethod) => Promise<unknown>;
  complete: (redirectUrl: string) => Promise<unknown>;
  cancel: () => Promise<unknown>;
  disconnect: () => Promise<unknown>;
};

/** The only page where OpenAI accepts a ChatGPT device code (the server checks the same). */
export const DEVICE_PAGE = "https://auth.openai.com/codex/device";
const STATUSES = ["signed-in", "not-signed-in", "sign-in-again"];
const USER_CODE = /^[A-Za-z0-9]{2,16}(?:-[A-Za-z0-9]{2,16}){0,3}$/;

export const chatgptCopy = {
  en: {
    title: "ChatGPT sign-in",
    help: "One ChatGPT Plus or Pro sign-in serves every project on this ADORE server that uses the ChatGPT subscription. It stays on the server; each stage receives only a short-lived access token.",
    status: "Status", "signed-in": "Signed in", "not-signed-in": "Not signed in", "sign-in-again": "Sign in again",
    againHelp: "The stored sign-in can no longer be refreshed. Sign in again; jobs fail until you do.",
    start: "Sign in with ChatGPT", restart: "Sign in again",
    deviceStep1: "On any device, open this page:",
    deviceStep2: "Enter this one-time code there and allow access with your ChatGPT Plus or Pro account:",
    code: "One-time code", copyCode: "Copy code", copyPage: "Copy address", copied: "Copied.",
    waiting: "Waiting for your approval on the ChatGPT page. This panel updates by itself.",
    codeExpires: "The code is valid for {minutes} more minutes.",
    codeExpiresOne: "The code is valid for 1 more minute.", pageField: "ChatGPT device page",
    useBrowser: "Use the browser link instead",
    step1: "Open this link in a browser on the ADORE server's computer or your own, and sign in with the ChatGPT account:",
    link: "Open the ChatGPT sign-in page",
    step2: "After signing in, the browser opens an address at localhost:1455 that may not load. Copy that full address from the address bar and paste it here.",
    expires: "The link is valid for 15 minutes.",
    field: "Redirect address", complete: "Complete sign-in", cancel: "Cancel",
    disconnect: "Disconnect ChatGPT", signedIn: "Signed in with ChatGPT.", disconnected: "ChatGPT disconnected.",
    unreadable: "The ChatGPT sign-in could not be read.",
    enrollmentHint: "Signing in is optional here: you can continue and sign in later in Settings → Agent and model → Authentication. Jobs of ChatGPT projects need the sign-in.",
  },
  ro: {
    title: "Autentificare ChatGPT",
    help: "O singură autentificare ChatGPT Plus sau Pro servește toate proiectele de pe acest server ADORE care folosesc abonamentul ChatGPT. Rămâne pe server; fiecare etapă primește doar un token de acces de scurtă durată.",
    status: "Stare", "signed-in": "Autentificat", "not-signed-in": "Neautentificat", "sign-in-again": "Autentifică-te din nou",
    againHelp: "Autentificarea salvată nu mai poate fi reîmprospătată. Autentifică-te din nou; lucrările eșuează până atunci.",
    start: "Autentificare cu ChatGPT", restart: "Autentifică-te din nou",
    deviceStep1: "Pe orice dispozitiv, deschide această pagină:",
    deviceStep2: "Introdu acolo acest cod unic și permite accesul cu contul tău ChatGPT Plus sau Pro:",
    code: "Cod unic", copyCode: "Copiază codul", copyPage: "Copiază adresa", copied: "Copiat.",
    waiting: "Se așteaptă aprobarea ta pe pagina ChatGPT. Acest panou se actualizează singur.",
    codeExpires: "Codul mai este valabil {minutes} minute.",
    codeExpiresOne: "Codul mai este valabil un minut.", pageField: "Pagina de dispozitiv ChatGPT",
    useBrowser: "Folosește în schimb linkul din browser",
    step1: "Deschide acest link într-un browser pe calculatorul serverului ADORE sau pe al tău și autentifică-te cu contul ChatGPT:",
    link: "Deschide pagina de autentificare ChatGPT",
    step2: "După autentificare, browserul deschide o adresă la localhost:1455 care poate să nu se încarce. Copiază adresa completă din bara de adrese și lipește-o aici.",
    expires: "Linkul este valabil 15 minute.",
    field: "Adresa de redirecționare", complete: "Finalizează autentificarea", cancel: "Anulează",
    disconnect: "Deconectează ChatGPT", signedIn: "Autentificat cu ChatGPT.", disconnected: "ChatGPT a fost deconectat.",
    unreadable: "Autentificarea ChatGPT nu a putut fi citită.",
    enrollmentHint: "Autentificarea este opțională aici: poți continua și te poți autentifica mai târziu în Setări → Agent și model → Autentificare. Lucrările proiectelor ChatGPT au nevoie de autentificare.",
  },
  fr: {
    title: "Connexion ChatGPT",
    help: "Une seule connexion ChatGPT Plus ou Pro sert tous les projets de ce serveur ADORE qui utilisent l’abonnement ChatGPT. Elle reste sur le serveur ; chaque étape ne reçoit qu’un jeton d’accès de courte durée.",
    status: "État", "signed-in": "Connecté", "not-signed-in": "Non connecté", "sign-in-again": "Reconnectez-vous",
    againHelp: "La connexion enregistrée ne peut plus être renouvelée. Reconnectez-vous ; les tâches échouent d’ici là.",
    start: "Se connecter avec ChatGPT", restart: "Se reconnecter",
    deviceStep1: "Sur n’importe quel appareil, ouvrez cette page :",
    deviceStep2: "Saisissez-y ce code à usage unique et autorisez l’accès avec votre compte ChatGPT Plus ou Pro :",
    code: "Code à usage unique", copyCode: "Copier le code", copyPage: "Copier l’adresse", copied: "Copié.",
    waiting: "En attente de votre autorisation sur la page ChatGPT. Ce panneau se met à jour tout seul.",
    codeExpires: "Le code reste valable encore {minutes} minutes.",
    codeExpiresOne: "Le code reste valable encore une minute.", pageField: "Page d’appareil ChatGPT",
    useBrowser: "Utiliser plutôt le lien dans le navigateur",
    step1: "Ouvrez ce lien dans un navigateur sur l’ordinateur du serveur ADORE ou sur le vôtre, et connectez-vous avec le compte ChatGPT :",
    link: "Ouvrir la page de connexion ChatGPT",
    step2: "Après la connexion, le navigateur ouvre une adresse localhost:1455 qui peut ne pas se charger. Copiez cette adresse complète depuis la barre d’adresse et collez-la ici.",
    expires: "Le lien est valable 15 minutes.",
    field: "Adresse de redirection", complete: "Terminer la connexion", cancel: "Annuler",
    disconnect: "Déconnecter ChatGPT", signedIn: "Connecté avec ChatGPT.", disconnected: "ChatGPT déconnecté.",
    unreadable: "La connexion ChatGPT n’a pas pu être lue.",
    enrollmentHint: "La connexion est facultative ici : vous pouvez continuer et vous connecter plus tard dans Paramètres → Agent et modèle → Authentification. Les tâches des projets ChatGPT ont besoin de la connexion.",
  },
  de: {
    title: "ChatGPT-Anmeldung",
    help: "Eine ChatGPT-Plus- oder -Pro-Anmeldung dient allen Projekten dieses ADORE-Servers, die das ChatGPT-Abonnement nutzen. Sie bleibt auf dem Server; jede Phase erhält nur ein kurzlebiges Zugriffstoken.",
    status: "Status", "signed-in": "Angemeldet", "not-signed-in": "Nicht angemeldet", "sign-in-again": "Erneut anmelden",
    againHelp: "Die gespeicherte Anmeldung kann nicht mehr erneuert werden. Melden Sie sich erneut an; bis dahin schlagen Aufträge fehl.",
    start: "Mit ChatGPT anmelden", restart: "Erneut anmelden",
    deviceStep1: "Öffnen Sie auf einem beliebigen Gerät diese Seite:",
    deviceStep2: "Geben Sie dort diesen Einmalcode ein und erlauben Sie den Zugriff mit Ihrem ChatGPT-Plus- oder -Pro-Konto:",
    code: "Einmalcode", copyCode: "Code kopieren", copyPage: "Adresse kopieren", copied: "Kopiert.",
    waiting: "Warten auf Ihre Freigabe auf der ChatGPT-Seite. Dieser Bereich aktualisiert sich selbst.",
    codeExpires: "Der Code ist noch {minutes} Minuten gültig.",
    codeExpiresOne: "Der Code ist noch eine Minute gültig.", pageField: "ChatGPT-Geräteseite",
    useBrowser: "Stattdessen den Browser-Link verwenden",
    step1: "Öffnen Sie diesen Link in einem Browser auf dem Rechner des ADORE-Servers oder Ihrem eigenen und melden Sie sich mit dem ChatGPT-Konto an:",
    link: "ChatGPT-Anmeldeseite öffnen",
    step2: "Nach der Anmeldung öffnet der Browser eine Adresse unter localhost:1455, die eventuell nicht lädt. Kopieren Sie diese vollständige Adresse aus der Adressleiste und fügen Sie sie hier ein.",
    expires: "Der Link ist 15 Minuten gültig.",
    field: "Weiterleitungsadresse", complete: "Anmeldung abschließen", cancel: "Abbrechen",
    disconnect: "ChatGPT trennen", signedIn: "Mit ChatGPT angemeldet.", disconnected: "ChatGPT getrennt.",
    unreadable: "Die ChatGPT-Anmeldung konnte nicht gelesen werden.",
    enrollmentHint: "Die Anmeldung ist hier optional: Sie können fortfahren und sich später unter Einstellungen → Agent und Modell → Authentifizierung anmelden. Aufträge von ChatGPT-Projekten benötigen die Anmeldung.",
  },
} satisfies Record<Locale, Record<string, string>>;

/** How long the device code stays valid, in whole minutes, with the singular for the last one. */
export function codeExpiry(locale: Locale, minutes: number): string {
  const copy = chatgptCopy[locale];
  return minutes === 1 ? copy.codeExpiresOne : copy.codeExpires.replace("{minutes}", String(minutes));
}

const validDevice = (item: Partial<ChatGptDevice>, minimum: number): boolean =>
  typeof item.user_code === "string" && USER_CODE.test(item.user_code) && item.verification_uri === DEVICE_PAGE
  && Number.isInteger(item.expires_in) && item.expires_in! >= minimum && item.expires_in! <= 900;

/** The exact status transport; anything else is unreadable. */
export function readChatGptView(value: unknown): ChatGptView {
  const item = value as ChatGptView;
  if (!item || typeof item !== "object" || !STATUSES.includes(item.status) || typeof item.pending !== "boolean") {
    throw new Error("invalid ChatGPT status");
  }
  const keys = Object.keys(item).sort().join();
  const valid = keys === "pending,status"
    || item.pending && keys === "method,pending,status" && item.method === "browser"
    || item.pending && keys === "expires_in,method,pending,status,user_code,verification_uri"
      && item.method === "device_code" && validDevice(item, 0);
  if (!valid) throw new Error("invalid ChatGPT status");
  return item;
}

/** The exact start transport: OpenAI's device code, or the authorization link of the browser fallback. */
export function readChatGptStart(value: unknown): ChatGptStart {
  const item = value as ChatGptStart & { authorize_url?: unknown };
  const keys = item && typeof item === "object" ? Object.keys(item).sort().join() : "";
  const valid = item?.method === "device_code"
    ? keys === "expires_in,method,user_code,verification_uri" && validDevice(item, 1)
    : item?.method === "browser" && keys === "authorize_url,expires_in,method"
      && typeof item.authorize_url === "string" && item.authorize_url.startsWith("https://auth.openai.com/")
      && item.authorize_url.length <= 8192 && Number.isInteger(item.expires_in) && item.expires_in > 0;
  if (!valid) throw new Error("invalid ChatGPT sign-in start");
  return item;
}

/** The device code a view or start carries, if any. */
export function deviceOf(value: ChatGptView | ChatGptStart): ChatGptDevice | null {
  return value.method === "device_code" && typeof value.user_code === "string"
    ? { user_code: value.user_code, verification_uri: value.verification_uri!, expires_in: value.expires_in! } : null;
}
