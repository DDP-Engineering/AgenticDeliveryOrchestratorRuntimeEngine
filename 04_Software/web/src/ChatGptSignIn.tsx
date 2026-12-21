import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import type { Locale } from "./i18n";
import { describeError } from "./errors";
import { chatgptCopy, codeExpiry, deviceOf, readChatGptStart, readChatGptView, type ChatGptActions, type ChatGptDevice,
  type ChatGptMethod, type ChatGptView } from "./chatgptCopy";
import { startVisiblePolling } from "./polling";

/**
 * The server's ChatGPT sign-in: status, OpenAI's one-time device code (default),
 * the browser link with a pasted redirect address (fallback), Cancel and
 * Disconnect. Codes, links and the pasted address live only in component
 * memory; the address is cleared after every attempt. A pending device code is
 * shown again when the panel remounts, from the server's status.
 */
export function ChatGptSignIn({ locale, read, start, complete, cancel, disconnect, setPollBlocked, hint }: ChatGptActions & {
  locale: Locale;
  setPollBlocked: (blocked: boolean) => void;
  /** Extra guidance under the help text (the enrollment step says signing in is optional). */
  hint?: string;
}) {
  const c = chatgptCopy[locale];
  const [view, setView] = useState<ChatGptView | null>(null);
  const [link, setLink] = useState("");
  const [device, setDevice] = useState<ChatGptDevice | null>(null);
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  // Each started attempt restarts the expiry window (a restart can follow minutes later).
  const [attempt, setAttempt] = useState(0);
  const waiting = (!!link || !!device) && !!view?.pending;
  // A device code needs no typing, so only the browser fallback holds the caller's polling.
  useLayoutEffect(() => { setPollBlocked(busy || waiting && !!link); }, [busy, waiting, link, setPollBlocked]);
  useLayoutEffect(() => () => setPollBlocked(false), [setPollBlocked]);
  const active = useRef(true);
  const acting = useRef(false);
  const readStatus = useRef(read);
  readStatus.current = read;
  const statusRead = useRef<Promise<ChatGptView> | null>(null);
  const latest = useRef<ChatGptView | null>(null);
  const codeField = useRef<HTMLInputElement>(null);
  const pageField = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLElement>(null);
  // Start, the browser fallback and Cancel remove the pressed button; focus then
  // moves to the first control of what replaced it instead of the page body.
  const moveFocus = useRef(false);
  useLayoutEffect(() => {
    if (!moveFocus.current || busy) return;
    moveFocus.current = false;
    const target = panel.current?.querySelector<HTMLElement>(
      ".chatgpt-device input, .chatgpt-browser a, .button-row button:not(:disabled)");
    (target ?? panel.current)?.focus();
  }, [busy, waiting, device, link]);
  // Every status read joins the same tracked request. Mutations wait for it so
  // an automatic completion cannot be followed by an obsolete manual one.
  const loadStatus = () => {
    if (statusRead.current) return statusRead.current;
    const request = readStatus.current().then(raw => {
      const next = readChatGptView(raw);
      latest.current = next;
      return next;
    }).finally(() => { if (statusRead.current === request) statusRead.current = null; });
    statusRead.current = request;
    return request;
  };
  const show = (next: ChatGptView) => {
    setView(next);
    if (!next.pending) { setLink(""); setDevice(null); setAddress(""); }
    else if (next.method === "device_code") setDevice(deviceOf(next));
  };

  useEffect(() => {
    active.current = true;
    void loadStatus().then(next => { if (active.current) show(next); })
      .catch(() => { if (active.current) setError(c.unreadable); });
    return () => { active.current = false; };
  }, []);

  useEffect(() => {
    if (!view?.pending) return;
    let current = true, reading = false;
    const refresh = async () => {
      if (reading || acting.current) return;
      reading = true;
      try {
        const next = await loadStatus();
        if (!current) return;
        show(next);
        if (!next.pending && next.status === "signed-in") { setNotice(c.signedIn); setError(""); }
      } catch (failure) {
        // A refused or expired device code ends the sign-in; the next read shows the stored status.
        if (current) setError(describeError(locale, failure));
      }
      finally { reading = false; }
    };
    const halt = startVisiblePolling(() => { void refresh(); }, 1000);
    const expiry = window.setTimeout(() => {
      halt(); setLink(""); setDevice(null); setAddress("");
      setView(previous => previous ? {...previous, pending: false} : previous);
    }, 960_000);
    return () => { current = false; halt(); window.clearTimeout(expiry); };
  }, [view?.pending, locale, attempt]);

  const act = async (work: () => Promise<unknown>, after: (raw: unknown) => void, completing = false) => {
    if (acting.current) return;
    acting.current = true;
    setPollBlocked(true);
    setBusy(true); setError(""); setNotice("");
    try {
      // A failed status read does not replace the mutation's own authority.
      await statusRead.current?.catch(() => undefined);
      const observed = latest.current;
      const raw = completing && observed?.status === "signed-in" && !observed.pending
        ? observed : await work();
      if (active.current) after(raw);
    }
    catch (failure) { if (active.current) setError(describeError(locale, failure)); }
    finally {
      // Keep mutations serialized through their authoritative status refresh.
      try {
        const next = await loadStatus();
        if (active.current) show(next);
      } catch { /* Preserve the mutation's own result if this refresh fails. */ }
      acting.current = false;
      if (active.current) setBusy(false);
    }
  };
  const begin = (method: ChatGptMethod) => act(() => start(method), raw => {
    const started = readChatGptStart(raw);
    moveFocus.current = true;
    setAttempt(value => value + 1);
    setAddress("");
    if (started.method === "browser") { setLink(started.authorize_url); setDevice(null); }
    else { setDevice(deviceOf(started)); setLink(""); }
  });
  // No <form>: the panel also sits inside the enrollment wizard's form.
  const submit = () => {
    const pasted = address.trim();
    if (!pasted) return;
    setAddress("");
    void act(() => complete(pasted), raw => { setView(readChatGptView(raw)); setLink(""); setNotice(c.signedIn); }, true);
  };
  const stop = () => act(cancel, raw => {
    moveFocus.current = true;
    setView(readChatGptView(raw)); setLink(""); setDevice(null);
  });
  const remove = () => act(disconnect, raw => { setView(readChatGptView(raw)); setLink(""); setNotice(c.disconnected); });
  /** Copy to the clipboard; where the browser refuses, select the text for a manual copy. */
  const copy = async (field: HTMLInputElement | null) => {
    if (!field) return;
    try { await navigator.clipboard.writeText(field.value); setNotice(c.copied); }
    catch { field.focus(); field.select(); }
  };
  /** Enter in a panel field never submits an enclosing form. */
  const enter = (event: KeyboardEvent<HTMLInputElement>, action?: () => void) => {
    if (event.key === "Enter") { event.preventDefault(); action?.(); }
  };
  const minutes = Math.max(1, Math.ceil((device?.expires_in ?? 0) / 60));
  return <section ref={panel} className="executor-credentials-embedded" id="chatgpt-sign-in" tabIndex={-1} aria-labelledby="chatgpt-sign-in-title">
    <h3 id="chatgpt-sign-in-title">{c.title}</h3>
    <p className="muted">{c.help}</p>
    {hint && <p className="field-hint">{hint}</p>}
    {view && <p>{c.status}: <strong data-chatgpt-status={view.status}>{c[view.status]}</strong></p>}
    {view?.status === "sign-in-again" && <p role="note" className="alert">{c.againHelp}</p>}
    {!waiting && <div className="button-row">
      <button className="primary" type="button" disabled={busy || !view} onClick={() => void begin("device_code")}>
        {view?.status === "not-signed-in" ? c.start : c.restart}</button>
      <button className="ghost" type="button" disabled={busy || !view} onClick={() => void begin("browser")}>{c.useBrowser}</button>
      <button className="ghost" type="button" disabled={busy || !view || view.status === "not-signed-in"}
        onClick={() => void remove()}>{c.disconnect}</button>
    </div>}
    {waiting && device && <div className="form-stack chatgpt-device"><fieldset disabled={busy}>
      <ol>
        <li>{c.deviceStep1}
          <div className="inline-field">
            <input ref={pageField} aria-label={c.pageField} readOnly value={device.verification_uri} onFocus={event => event.target.select()}
              onKeyDown={event => enter(event)} />
            <a className="ghost" href={device.verification_uri} target="_blank" rel="noopener noreferrer">{c.link}</a>
            <button className="ghost" type="button" onClick={() => void copy(pageField.current)}>{c.copyPage}</button>
          </div></li>
        <li>{c.deviceStep2}
          <div className="inline-field">
            <input ref={codeField} className="chatgpt-code" aria-label={c.code} readOnly value={device.user_code}
              onFocus={event => event.target.select()} onKeyDown={event => enter(event)} data-chatgpt-code="" />
            <button className="primary" type="button" onClick={() => void copy(codeField.current)}>{c.copyCode}</button>
          </div></li>
      </ol>
      <p aria-live="polite" className="chatgpt-waiting"><span className="spinner" aria-hidden="true" /> {c.waiting}</p>
      <p className="field-hint">{codeExpiry(locale, minutes)}</p>
      <div className="button-row">
        <button className="ghost" type="button" onClick={() => void begin("browser")}>{c.useBrowser}</button>
        <button className="ghost" type="button" onClick={() => void stop()}>{c.cancel}</button>
      </div>
    </fieldset></div>}
    {waiting && !device && <div className="form-stack chatgpt-browser"><fieldset disabled={busy}>
      <ol>
        <li>{c.step1} <a href={link} target="_blank" rel="noopener noreferrer">{c.link}</a></li>
        <li>{c.step2}</li>
      </ol>
      <p className="field-hint">{c.expires}</p>
      <label>{c.field}<input aria-label={c.field} type="text" value={address} autoComplete="off" spellCheck={false}
        maxLength={8192} placeholder="http://localhost:1455/auth/callback?…" onChange={event => setAddress(event.target.value)} onKeyDown={event => enter(event, submit)} /></label>
      <div className="button-row">
        <button className="primary" type="button" disabled={!address.trim()} onClick={submit}>{c.complete}</button>
        <button className="ghost" type="button" onClick={() => void stop()}>{c.cancel}</button>
      </div>
    </fieldset></div>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="alert">{error}</p>}
  </section>;
}
