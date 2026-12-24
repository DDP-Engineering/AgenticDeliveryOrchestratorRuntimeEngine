"""Explicit bounded model tests through Pi, ADORE's only coding agent."""

from pathlib import Path
import subprocess
from uuid import uuid4

from adore.branding import EXECUTOR_NAME
from adore.executor.one_shot import run_one_shot
from adore.executor.pi_rpc import TAIL_BYTES

LOCAL_TIMEOUT_SECONDS = 90
LOCAL_OUTPUT_BYTES = 1024 * 1024
#: Wall-clock bound of the Pi run inside the temporary container.
CONTAINER_TIMEOUT_SECONDS = 60
#: Wall-clock bound of one whole container probe (setup, run and cleanup).
PROBE_SECONDS = 90
REASONS = {
    "tool-call-failed",
    "ready",
    "timeout",
    "image-missing",
    "cli-missing",
    "credential-missing",
    "credential-invalid",
    "model-unavailable",
    "connection-failed",
    "rate-limited",
    "provider-error",
    "invalid-response",
    "runtime-error",
    "sign-in-required",
    "subscription-refused",
    "usage-limit",
}


def _shell_call_succeeded(event: dict, tool_nonce: str) -> bool:
    """
    Recognize one completed, successful Pi shell call that printed the tool nonce.
    event: One decoded JSON event.
    tool_nonce: Token the shell command had to print.
    Returns: True only for a successful bash tool_execution_end carrying the nonce.
    """
    result = event.get("result")
    content = result.get("content", []) if isinstance(result, dict) else []
    return (event.get("type") == "tool_execution_end"
            and event.get("toolName") in {"bash", "powershell"}
            and event.get("isError") is False
            and any(tool_nonce in str(p.get("text", "")) for p in content
                    if isinstance(p, dict)))


def _native_tool_response(output: str, tool_nonce: str, nonce: str) -> str:
    """
    Decide a local tool challenge: shell call first, then the exact final reply.
    output: Bounded, redacted JSON-lines event stream.
    tool_nonce: Token the shell command had to print.
    nonce: Unique expected final reply.
    Returns: ready, tool-call-failed or invalid-response.
    """
    from adore.util import strict_json_loads

    try:
        events = [strict_json_loads(line) for line in output.splitlines() if line.strip()]
        if not all(isinstance(event, dict) for event in events):
            return "invalid-response"
        if not any(_shell_call_succeeded(event, tool_nonce) for event in events):
            return "tool-call-failed"
        final = [e["message"] for e in events if e.get("type") == "message_end"
                 and isinstance(e.get("message"), dict)
                 and e["message"].get("role") == "assistant"]
        last = final[-1] if final else {}
        text = "".join(str(p.get("text", "")) for p in last.get("content", [])
                       if isinstance(p, dict) and p.get("type") == "text")
        replied, complete = text.strip() == nonce, last.get("stopReason") == "stop"
        return "ready" if replied and complete else "invalid-response"
    except (ValueError, TypeError, AttributeError, KeyError):
        return "invalid-response"


def _challenge() -> tuple[str, str, str]:
    """A fresh shell-then-reply challenge: (prompt, tool nonce, reply nonce)."""
    nonce = "ADORE_OK_" + uuid4().hex
    tool_nonce = "ADORE_TOOL_" + uuid4().hex
    prompt = ("Connection test. Run this shell command exactly once: echo " + tool_nonce
              + ". Then reply with exactly: " + nonce)
    return prompt, tool_nonce, nonce


def probe_model_connection(config, runner, env_file: Path, *,
                           popen=subprocess.Popen, chatgpt_dir: Path | None = None) -> dict:
    """
    Run one bounded challenge through the selected container/native target.
    `run_one_shot` owns the temporary environment, credentials, limits and
             cleanup; this test adds the challenge and checks the answer.
    config: Validated project snapshot.
    runner: Injectable external runtime boundary.
    env_file: Selected profile executor secret file.
    popen: Process factory of the streaming `exec -i` (tests inject a fake Pi).
    chatgpt_dir: The server's ChatGPT credential directory (default: ADORE home).
    Returns: Closed redacted executor/model/readiness/reason evidence.
    Raises IsolationError: Cleanup cannot be confirmed.
    """
    from adore.web.configuration import owned_cleanup

    prompt, tool_nonce, nonce = _challenge()
    local = config.execution.backend == "local"
    answer = run_one_shot(
        config, runner, env_file, prompt, name="adore-ai-test",
        timeout=LOCAL_TIMEOUT_SECONDS if local else CONTAINER_TIMEOUT_SECONDS,
        total_seconds=PROBE_SECONDS,
        output_bytes=LOCAL_OUTPUT_BYTES if local else TAIL_BYTES,
        popen=popen, chatgpt_dir=chatgpt_dir, cleanup=owned_cleanup)
    reason = answer.reason or _native_tool_response(answer.session.output, tool_nonce, nonce)
    return {"executor": EXECUTOR_NAME, "model": answer.model, "ready": reason == "ready",
            "reason": reason}
