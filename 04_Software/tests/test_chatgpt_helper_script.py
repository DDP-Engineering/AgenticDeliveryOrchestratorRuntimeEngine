"""ADORE's ChatGPT helper script against a stub Pi package, offline."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "adore" / "executor" / "adore-chatgpt.mjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node is not installed")

_OAUTH = """export const openaiCodexOAuth = {
  async login(interaction) {
    const method = await interaction.prompt({type: "select", message: "method",
      options: [{id: "browser"}, {id: "device_code"}]});
    const mode = process.env.STUB_LOGIN || "approve";
    if (mode.startsWith("throw:")) throw new Error(mode.slice(6));
    if (method === "device_code") {
      interaction.notify({type: "device_code", userCode: "ABCD-1234",
        verificationUri: "https://auth.openai.com/codex/device", intervalSeconds: 5,
        expiresInSeconds: 900});
      return {type: "oauth", access: "a-device", refresh: "r-device", expires: 1, accountId: "x"};
    }
    interaction.notify({type: "auth_url", url: "https://auth.openai.com/oauth/authorize?state=s1"});
    const line = await interaction.prompt({type: "manual_code", message: "paste"});
    return {type: "oauth", access: "a-" + line, refresh: "r-browser", expires: 1, accountId: "x"};
  },
};
"""
_RESOLVE = """export async function refreshStoredOAuthCredential(storage, id, oauth, needs) {
  if (process.env.STUB_ERROR) {
    throw new Error(`OAuth refresh failed for ${id}`, {cause: new Error(process.env.STUB_ERROR)});
  }
  return {type: "oauth", access: "stub-access-token-refreshed", refresh: "r2",
          expires: Date.now() + 3600000};
}
"""
_STORAGE = """import { readFileSync, writeFileSync } from "node:fs";
export class AuthStorage {
  static create(path) {
    return {modify: async (id, fn) => {
      let data = {};
      try { data = JSON.parse(readFileSync(path, "utf-8")); } catch {}
      data[id] = await fn();
      writeFileSync(path, JSON.stringify(data));
    }};
  }
}
"""


def stub(root: Path) -> Path:
    """A stub pi-coding-agent package with a nested pi-ai."""
    package = root / "pi-coding-agent"
    ai = package / "node_modules" / "@earendil-works" / "pi-ai"
    for path, text in ((ai / "dist" / "auth" / "oauth" / "openai-codex.js", _OAUTH),
                       (ai / "dist" / "auth" / "resolve.js", _RESOLVE),
                       (package / "dist" / "core" / "auth-storage.js", _STORAGE)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    for directory in (package, ai):
        (directory / "package.json").write_bytes(b'{"type": "module"}\n')
    return package


def run(tmp_path: Path, *args: str, error: str = "", expires_in_ms: int = 60_000) -> dict:
    """Run the script's command against the stub and return its answer."""
    lines = run_lines(tmp_path, *args, error=error, expires_in_ms=expires_in_ms)
    assert len(lines) == 1, lines
    return lines[0]


def run_lines(tmp_path: Path, *args: str, error: str = "", expires_in_ms: int = 60_000,
              login: str = "", stdin: str = "") -> list[dict]:
    """Run the script's command against the stub and return every protocol line."""
    credential = tmp_path / "cred"
    credential.mkdir(exist_ok=True)
    (credential / "auth.json").write_bytes(json.dumps({"openai-codex": {
        "type": "oauth", "access": "stub-access-token-current", "refresh": "r1",
        "expires": int(time.time() * 1000) + expires_in_ms}}).encode("utf-8"))
    env = {**os.environ, "ADORE_PI_PACKAGE": str(stub(tmp_path)),
           "PI_CODING_AGENT_DIR": str(credential), "STUB_ERROR": error, "STUB_LOGIN": login}
    done = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True,  # noqa: S603
                          env=env, timeout=60, check=False, input=stdin)
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


@pytest.mark.parametrize(("error", "status"), [
    ('OpenAI OAuth token request failed (400): {"error":"invalid_grant"}', "sign-in-again"),
    ("OpenAI OAuth token request failed (401): unauthorized", "sign-in-again"),
    ("OpenAI OAuth token request failed (403): forbidden", "sign-in-again"),
    ("OpenAI OAuth token request failed (429): rate limited", "unavailable"),
    ("OpenAI OAuth token request failed (408): request timeout", "unavailable"),
    ("OpenAI OAuth token request failed (404): not found", "unavailable"),
    ("OpenAI OAuth token request failed (503): unavailable", "unavailable"),
    ("fetch failed", "unavailable"),
    ("subscription_sharing_user_not_eligible", "not-eligible"),
    ("something unexpected", "failed"),
])
def test_a_refused_refresh_is_reduced_to_one_cause(tmp_path, error, status):
    """Only a refused grant asks for a new sign-in; transient answers do not."""
    assert run(tmp_path, "token", "--min-validity-seconds", "600", error=error) == {
        "status": status}


def test_a_valid_token_needs_no_refresh_and_a_refresh_returns_the_new_one(tmp_path):
    """The stored token when it lasts long enough; otherwise Pi's refreshed one."""
    current = run(tmp_path, "token", "--min-validity-seconds", "600", expires_in_ms=3_000_000)
    assert current["status"] == "ok" and current["token"] == "stub-access-token-current"
    refreshed = run(tmp_path, "token", "--min-validity-seconds", "600")
    assert refreshed["status"] == "ok" and refreshed["token"] == "stub-access-token-refreshed"


@pytest.mark.parametrize("args", [["token"], ["token", "--min-validity-seconds", "0"],
                                  ["token", "--min-validity-seconds", "soon"]])
def test_a_bad_token_request_fails_closed(tmp_path, args):
    """Missing or invalid validity is refused without a token."""
    assert run(tmp_path, *args) == {"status": "failed"}


def stored(tmp_path: Path) -> dict:
    """The credential file the stub AuthStorage wrote."""
    return json.loads((tmp_path / "cred" / "auth.json").read_text(encoding="utf-8"))


def test_device_code_login_prints_the_code_and_stores_the_codex_credential(tmp_path):
    """The default method answers Pi's prompt itself and needs no stdin."""
    lines = run_lines(tmp_path, "login")
    assert lines == [{"event": "device_code", "user_code": "ABCD-1234",
                      "verification_uri": "https://auth.openai.com/codex/device",
                      "expires_in": 900}, {"event": "signed-in"}]
    assert stored(tmp_path)["openai-codex"]["access"] == "a-device"


def test_browser_login_prints_the_link_and_reads_the_pasted_line(tmp_path):
    """The browser fallback hands the pasted address to Pi's manual prompt."""
    lines = run_lines(tmp_path, "login", "--method", "browser", stdin="pasted\n")
    assert lines == [{"event": "auth_url",
                      "url": "https://auth.openai.com/oauth/authorize?state=s1"},
                     {"event": "signed-in"}]
    assert stored(tmp_path)["openai-codex"]["access"] == "a-pasted"


@pytest.mark.parametrize(("message", "code"), [
    ("OpenAI Codex device code login is not enabled for this server. Use browser login.",
     "device-code-unavailable"),
    ("Device flow timed out", "device-code-expired"),
    ("Device flow timed out after one or more slow_down responses.", "device-code-expired"),
    ("OpenAI Codex device auth failed with status 400: denied", "refused"),
    ("fetch failed", "unavailable"),
])
def test_a_failed_login_is_reduced_to_one_cause(tmp_path, message, code):
    """Device-code failures have their own causes; nothing is stored."""
    before = stored(tmp_path) if (tmp_path / "cred" / "auth.json").exists() else None
    lines = run_lines(tmp_path, "login", login="throw:" + message)
    assert lines == [{"event": "error", "code": code}]
    assert before is None or stored(tmp_path) == before


def test_an_unknown_login_method_fails_closed(tmp_path):
    """Only device_code and browser are accepted."""
    assert run_lines(tmp_path, "login", "--method", "magic") == [
        {"event": "error", "code": "failed"}]
