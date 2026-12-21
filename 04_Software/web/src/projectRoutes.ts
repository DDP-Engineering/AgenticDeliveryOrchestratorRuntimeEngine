import { completedConfiguration } from "./configurationTasks.ts";
import { ApiError } from "./errors.ts";

/** Window event raised whenever any request learns the browser session ended. */
export const SESSION_ENDED = "adore:session-ended";

/** Raise the shared signal when a coded API failure says the session ended. */
export function reportSessionEnd(code: string): void {
  if (code === "authentication_required" && typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_ENDED));
}

/**
 * POST one project setup or import route and return its JSON body.
 * A coded failure reports an ended session through `SESSION_ENDED` and is
 * thrown as `failure(code, issues)`, so a wizard or dialog keeps its findings;
 * a 401 without a readable body still counts as an ended session.
 */
export async function postProjectRoute<T = unknown>(path: string, body: unknown, csrf: string,
  failure: (code: string, issues: unknown) => Error, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api/v1/projects/" + path, { method: "POST", credentials: "same-origin", cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
  } catch { throw new ApiError("network_error"); }
  response = await completedConfiguration(response, signal);
  const unreadable = response.status === 401 ? "authentication_required" : "unexpected_response";
  const value = await response.json().catch(() => { reportSessionEnd(unreadable); throw new ApiError(unreadable); });
  if (!response.ok) {
    const code = value?.detail?.code;
    if (typeof code !== "string") { reportSessionEnd(unreadable); throw new ApiError(unreadable); }
    reportSessionEnd(code);
    throw failure(code, value.detail.issues);
  }
  return value as T;
}
