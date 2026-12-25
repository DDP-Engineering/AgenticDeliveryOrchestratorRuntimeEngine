import type { Locale } from "./i18n";

/** The running build in /api/v1/about; the server sends it only after sign-in. */
export type Build =
  | { kind: "package"; commit: string; dirty: boolean }
  | { kind: "checkout" | "installation" | "unreadable"; commit: null; dirty: null };

const buildCopy: Record<Locale, Record<"checkout" | "installation" | "unreadable", string>> = {
  en: {
    checkout: "Source checkout",
    installation: "Commit unknown: installed without a package",
    unreadable: "Commit unknown: the package manifest is missing or damaged",
  },
  fr: {
    checkout: "Copie de travail des sources",
    installation: "Commit inconnu : installation sans paquet",
    unreadable: "Commit inconnu : le manifeste du paquet est absent ou endommagé",
  },
  de: {
    checkout: "Quellcode-Checkout",
    installation: "Commit unbekannt: ohne Paket installiert",
    unreadable: "Commit unbekannt: Das Paketmanifest fehlt oder ist beschädigt",
  },
  ro: {
    checkout: "Checkout din surse",
    installation: "Commit necunoscut: instalare fără pachet",
    unreadable: "Commit necunoscut: manifestul pachetului lipsește sau este deteriorat",
  },
};

/** The line under the version in About; "dirty" is Git's own word and stays untranslated. */
export function buildLabel(build: Build | undefined, locale: Locale): string {
  if (!build) return "";
  if (build.kind !== "package") return buildCopy[locale][build.kind];
  return `Commit ${build.commit.slice(0, 8)}${build.dirty ? ", dirty" : ""}`;
}
