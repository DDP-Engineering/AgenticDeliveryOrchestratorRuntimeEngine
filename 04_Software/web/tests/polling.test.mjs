import { test } from "node:test";
import assert from "node:assert/strict";
import { startVisiblePolling } from "../src/polling.ts";

/** Fake page: controllable visibility and manually advanced interval timers. */
function fakeEnv(visibility = "visible") {
  const listeners = new Set();
  const timers = new Map();
  let nextId = 1;
  const env = {
    document: {
      visibilityState: visibility,
      addEventListener: (type, listener) => { if (type === "visibilitychange") listeners.add(listener); },
      removeEventListener: (type, listener) => { if (type === "visibilitychange") listeners.delete(listener); },
    },
    setInterval: (handler, ms) => { const id = nextId++; timers.set(id, { handler, ms }); return id; },
    clearInterval: id => { timers.delete(id); },
  };
  return {
    env,
    listeners,
    timers,
    elapse: () => { for (const { handler } of [...timers.values()]) handler(); },
    setVisibility: value => { env.document.visibilityState = value; for (const listener of [...listeners]) listener(); },
  };
}

test("polls on the interval while visible", () => {
  const page = fakeEnv();
  let ticks = 0;
  startVisiblePolling(() => { ticks += 1; }, 15000, page.env);
  assert.equal(page.timers.size, 1);
  assert.equal([...page.timers.values()][0].ms, 15000);
  page.elapse(); page.elapse();
  assert.equal(ticks, 2);
});

test("sends nothing while hidden, refreshes at once when shown and resumes", () => {
  const page = fakeEnv();
  let ticks = 0;
  startVisiblePolling(() => { ticks += 1; }, 15000, page.env);
  page.setVisibility("hidden");
  assert.equal(page.timers.size, 0);
  page.elapse();
  assert.equal(ticks, 0);
  page.setVisibility("visible");
  assert.equal(ticks, 1);
  assert.equal(page.timers.size, 1);
  page.elapse();
  assert.equal(ticks, 2);
});

test("starting while hidden waits for visibility and repeated events do not double-poll", () => {
  const page = fakeEnv("hidden");
  let ticks = 0;
  startVisiblePolling(() => { ticks += 1; }, 5000, page.env);
  assert.equal(page.timers.size, 0);
  page.setVisibility("visible");
  page.setVisibility("visible");
  assert.equal(ticks, 2);
  assert.equal(page.timers.size, 1);
});

test("stop clears the timer and the visibility listener", () => {
  const page = fakeEnv();
  let ticks = 0;
  const stop = startVisiblePolling(() => { ticks += 1; }, 15000, page.env);
  stop();
  assert.equal(page.timers.size, 0);
  assert.equal(page.listeners.size, 0);
  page.setVisibility("visible");
  assert.equal(ticks, 0);
});


test("slow status reads finish before the next request and abort on cleanup", async () => {
  const { startStatusPolling } = await import("../src/polling.ts");
  const page = fakeEnv();
  const signals = [];
  let release;
  const stop = startStatusPolling(signal => {
    signals.push(signal);
    return new Promise(resolve => { release = resolve; });
  }, 2000, page.env);
  page.elapse(); page.elapse();
  assert.equal(signals.length, 1);
  release();
  await new Promise(resolve => setImmediate(resolve));
  page.elapse();
  assert.equal(signals.length, 2);
  stop();
  assert.ok(signals[1].aborted);
  release();
});

test("LAN command keys remain random v4 UUIDs without randomUUID", async () => {
  const { commandKey } = await import("../src/polling.ts");
  const provider = { getRandomValues: crypto.getRandomValues.bind(crypto) };
  const id = commandKey(provider);
  assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.notEqual(id, commandKey(provider));
  assert.throws(() => commandKey({}));
});
