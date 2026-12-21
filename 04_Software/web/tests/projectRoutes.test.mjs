import { test } from "node:test";
import assert from "node:assert/strict";
import { postProjectRoute, SESSION_ENDED } from "../src/projectRoutes.ts";

function withResponses(status, body, run) {
  const events = [];
  const original = globalThis.fetch, originalWindow = globalThis.window;
  globalThis.window = { dispatchEvent: event => events.push(event.type) };
  globalThis.fetch = async () => new Response(body, { status, headers: { "content-type": "application/json" } });
  return run(events).finally(() => { globalThis.fetch = original; globalThis.window = originalWindow; });
}

const coded = (code, issues) => Object.assign(new Error(code), { code, issues });

test("an ended session in setup or import routes raises the shared sign-in signal", async () => {
  for (const [status, body] of [[401, JSON.stringify({ detail: { code: "authentication_required" } })], [401, "not json"]]) {
    await withResponses(status, body, async events => {
      await assert.rejects(postProjectRoute("setup-preview", {}, "token", coded), error => error.code === "authentication_required");
      assert.deepEqual(events, [SESSION_ENDED]);
    });
  }
});

test("other failures keep their code and findings without ending the session", async () => {
  const issues = [{ code: "invalid_request_field", field: "repo", remediation: "Supply it." }];
  await withResponses(422, JSON.stringify({ detail: { code: "invalid_request", issues } }), async events => {
    await assert.rejects(postProjectRoute("import/bundle", {}, "token", coded),
      error => error.code === "invalid_request" && error.issues.length === 1);
    assert.deepEqual(events, []);
  });
  await withResponses(200, JSON.stringify({ revision: "r" }), async () => {
    assert.deepEqual(await postProjectRoute("import-preview", {}, "token", coded), { revision: "r" });
  });
});
