/** Fence even a transport that ignores cancellation; late fulfillment is never published. */
export async function readUntilAbort<T>(read: Promise<T>, signal: AbortSignal): Promise<T> {
  let onAbort = () => {};
  const cancelled = new Promise<never>((_, reject) => {
    onAbort = () => reject(new DOMException("Read cancelled", "AbortError"));
    if (signal.aborted) onAbort();
    else signal.addEventListener("abort", onAbort, { once: true });
  });
  try { return await Promise.race([cancelled, read]); }
  finally { signal.removeEventListener("abort", onAbort); }
}

export type PollEnv = {
  document: { visibilityState: string; addEventListener(type: string, listener: () => void): void; removeEventListener(type: string, listener: () => void): void };
  setInterval(handler: () => void, ms: number): number;
  clearInterval(id: number): void;
};

const browserEnv = (): PollEnv => ({
  document,
  setInterval: (handler, ms) => window.setInterval(handler, ms),
  clearInterval: id => window.clearInterval(id),
});

/**
 * Repeat `tick` every `intervalMs` while the page is visible.
 * Hiding the page stops the timer; showing it again runs `tick` at once and
 * restarts the interval. Returns a function that stops polling.
 */
export function startVisiblePolling(tick: () => void, intervalMs: number, env: PollEnv = browserEnv()): () => void {
  let timer: number | null = null;
  const start = () => { if (timer === null) timer = env.setInterval(tick, intervalMs); };
  const halt = () => { if (timer !== null) { env.clearInterval(timer); timer = null; } };
  const onVisibility = () => {
    if (env.document.visibilityState === "visible") { tick(); start(); }
    else halt();
  };
  env.document.addEventListener("visibilitychange", onVisibility);
  if (env.document.visibilityState === "visible") start();
  return () => { env.document.removeEventListener("visibilitychange", onVisibility); halt(); };
}


/** Skip ticks while a read is pending. Scope disposal cancels the transport. */
export function startStatusPolling(read: (signal: AbortSignal) => Promise<void>, intervalMs: number,
  env: PollEnv = browserEnv()): () => void {
  let pending: AbortController | null = null;
  const tick = async () => {
    if (pending) return;
    pending = new AbortController();
    const deadline = setTimeout(() => pending?.abort(), 30000);
    try { await read(pending.signal); }
    finally { clearTimeout(deadline); pending = null; }
  };
  void tick();
  const stop = startVisiblePolling(() => void tick(), intervalMs, env);
  return () => { stop(); pending?.abort(); };
}

/** Secure random command identifier also on LAN origins without randomUUID. */
export function commandKey(provider: Crypto = crypto): string {
  if (provider.randomUUID) return provider.randomUUID();
  const bytes = provider.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return Array.from(bytes, (byte, i) =>
    ([4, 6, 8, 10].includes(i) ? "-" : "") + byte.toString(16).padStart(2, "0")).join("");
}
