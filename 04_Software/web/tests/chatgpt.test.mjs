import { test } from "node:test";
import assert from "node:assert/strict";
import { chatgptCopy, codeExpiry, deviceOf, readChatGptStart, readChatGptView } from "../src/chatgptCopy.ts";
import { enrollmentCopy } from "../src/enrollmentCopy.ts";
import { errorMessages } from "../src/errors.ts";

const locales = ["en", "fr", "de", "ro"];
const codes = ["chatgpt_redirect_invalid", "chatgpt_state_mismatch", "chatgpt_sign_in_not_pending",
  "chatgpt_credential_unreadable", "chatgpt_not_eligible", "chatgpt_access_denied", "chatgpt_code_rejected",
  "chatgpt_sign_in_refused", "chatgpt_sign_in_unavailable", "chatgpt_helper_failed",
  "chatgpt_device_code_unavailable", "chatgpt_device_code_expired",
  "container_runtime_unavailable", "executor_image_unavailable"];

test("the sign-in panel has the same non-empty copy in every locale", () => {
  const keys = Object.keys(chatgptCopy.en).sort();
  for (const locale of locales) {
    assert.deepEqual(Object.keys(chatgptCopy[locale]).sort(), keys, locale);
    for (const key of keys) assert.ok(chatgptCopy[locale][key].trim(), `${locale}.${key}`);
  }
});

test("every refusal and failure has its own sentence in every locale", () => {
  for (const locale of locales) {
    const sentences = codes.map(code => errorMessages[locale][code]);
    assert.ok(sentences.every(text => typeof text === "string" && text.length > 20), locale);
    assert.equal(new Set(sentences).size, codes.length, locale);
  }
  assert.match(errorMessages.en.chatgpt_not_eligible, /cannot share/);
});

const PAGE = "https://auth.openai.com/codex/device";
const device = { user_code: "ABCD-1234", verification_uri: PAGE, expires_in: 900 };

test("status transport is exact and carries a pending device code", () => {
  assert.deepEqual(readChatGptView({ status: "sign-in-again", pending: false }), { status: "sign-in-again", pending: false });
  assert.equal(readChatGptView({ status: "not-signed-in", pending: true, method: "browser" }).method, "browser");
  const pending = readChatGptView({ status: "not-signed-in", pending: true, method: "device_code", ...device, expires_in: 0 });
  assert.deepEqual(deviceOf(pending), { ...device, expires_in: 0 });
  for (const bad of [null, {}, { status: "signed-in" }, { status: "maybe", pending: false },
    { status: "signed-in", pending: "no" }, { status: "signed-in", pending: false, token: "x" },
    { status: "signed-in", pending: false, method: "browser" },
    { status: "not-signed-in", pending: true, method: "device_code" },
    { status: "not-signed-in", pending: true, method: "device_code", ...device, verification_uri: "https://evil.example/device" },
    { status: "not-signed-in", pending: true, method: "device_code", ...device, user_code: "<b>" },
    { status: "not-signed-in", pending: true, method: "browser", ...device }]) {
    assert.throws(() => readChatGptView(bad), JSON.stringify(bad));
  }
});

test("start transport is a device code or a browser link, nothing else", () => {
  assert.deepEqual(deviceOf(readChatGptStart({ method: "device_code", ...device })), device);
  const link = "https://auth.openai.com/oauth/authorize?state=s";
  assert.equal(readChatGptStart({ method: "browser", authorize_url: link, expires_in: 900 }).authorize_url, link);
  for (const bad of [{ authorize_url: link, expires_in: 900 }, { method: "browser", authorize_url: "https://evil.example/authorize", expires_in: 900 },
    { method: "browser", authorize_url: link, expires_in: 0 }, { method: "browser", authorize_url: link, expires_in: 900, extra: 1 },
    { method: "device_code", ...device, expires_in: 0 }, { method: "device_code", ...device, expires_in: 901 },
    { method: "device_code", ...device, verification_uri: "http://auth.openai.com/codex/device" },
    { method: "device_code", ...device, authorize_url: link }, { method: "magic", ...device }]) {
    assert.throws(() => readChatGptStart(bad), JSON.stringify(bad));
  }
});

test("enrollment names six steps and the sign-in correction in every locale", () => {
  for (const locale of locales) {
    assert.equal(enrollmentCopy[locale].steps.length, 6, locale);
    assert.ok(enrollmentCopy[locale].checkHelp.executor_sign_in.length > 20, locale);
    assert.match(enrollmentCopy[locale].keyLater, /\{variable\}/, locale);
    assert.match(chatgptCopy[locale].codeExpires, /\{minutes\}/, locale);
  }
});

test("the device code expiry uses the singular in its last minute", () => {
  assert.equal(codeExpiry("en", 1), "The code is valid for 1 more minute.");
  assert.equal(codeExpiry("en", 14), "The code is valid for 14 more minutes.");
  for (const locale of ["en", "fr", "de", "ro"]) {
    assert.ok(!codeExpiry(locale, 1).includes("{minutes}"));
    assert.notEqual(codeExpiry(locale, 1), codeExpiry(locale, 2).replace("2", "1"), locale);
  }
});

test("the device page field has its own accessible name", () => {
  for (const copy of Object.values(chatgptCopy)) assert.notEqual(copy.pageField, copy.copyPage);
});
