import { test } from "node:test";
import assert from "node:assert/strict";
import { buildLabel } from "../src/buildInfo.ts";

const commit = "bd10d444256aadc7cdcd59003041ed6e012e80af";
const locales = ["en", "fr", "de", "ro"];
const without = kind => ({ kind, commit: null, dirty: null });

test("a package shows its short commit, and dirty in every language", () => {
  for (const locale of locales) {
    assert.equal(buildLabel({ kind: "package", commit, dirty: false }, locale), "Commit bd10d444");
    assert.equal(buildLabel({ kind: "package", commit, dirty: true }, locale), "Commit bd10d444, dirty");
  }
});

test("a build without a commit names its reason in every language", () => {
  assert.deepEqual(locales.map(locale => buildLabel(without("checkout"), locale)),
    ["Source checkout", "Copie de travail des sources", "Quellcode-Checkout", "Checkout din surse"]);
  for (const kind of ["installation", "unreadable"]) {
    const labels = locales.map(locale => buildLabel(without(kind), locale));
    assert.equal(new Set(labels).size, 4);
    for (const label of labels) assert.doesNotMatch(label, /undefined|null|Commit [0-9a-f]/);
  }
});

test("an answer without a build shows nothing", () => {
  assert.equal(buildLabel(undefined, "en"), "");
});
