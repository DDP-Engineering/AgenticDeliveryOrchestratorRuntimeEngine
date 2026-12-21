"""Offline stand-in for ADORE's ChatGPT helper script in the executor image."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

STATE = "fake-state-0123456789"
AUTHORIZE = ("https://auth.openai.com/oauth/authorize?client_id=app_fake"
             "&redirect_uri=http%3A%2F%2Flocalhost%3A1455%2Fauth%2Fcallback&state=" + STATE)
USER_CODE = "ABCD-1234"
VERIFICATION = "https://auth.openai.com/codex/device"
CREDENTIAL = "openai-codex"
HOUR_MS = 3_600_000


def emit(value: dict) -> None:
    """Write one protocol line and flush it."""
    sys.stdout.write(json.dumps(value) + "\n")
    sys.stdout.flush()


def credential(number: int) -> dict:
    """A fake OAuth credential, rotation `number`, valid for one hour."""
    return {"type": "oauth", "access": f"fake-access-token-{number}",
            "refresh": f"fake-refresh-{number}",
            "expires": int(time.time() * 1000) + HOUR_MS, "clientId": "fake-client",
            "scopes": ["openid", "offline_access"]}


def write_auth(directory: Path, data: dict) -> None:
    """Replace auth.json with mode 0600."""
    path = directory / "auth.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def device_login(directory: Path, options) -> int:
    """Emulate `adore-chatgpt.mjs login --method device_code`: OpenAI is polled, no stdin."""
    if options.hang:
        time.sleep(600)
    if options.answer == "device-code-unavailable":
        emit({"event": "error", "code": options.answer})
        return 1
    emit({"event": "device_code", "user_code": USER_CODE, "verification_uri": VERIFICATION,
          "expires_in": 900})
    if options.hang_after:
        time.sleep(600)
    time.sleep(options.approve_after)
    if options.answer != "signed-in":
        emit({"event": "error", "code": options.answer})
        return 1
    write_auth(directory, {CREDENTIAL: credential(1)})
    emit({"event": "signed-in"})
    return 0


def login(directory: Path, options) -> int:
    """Emulate `adore-chatgpt.mjs login`."""
    if options.method == "device_code":
        return device_login(directory, options)
    if options.hang:
        time.sleep(600)
    emit({"event": "auth_url", "url": AUTHORIZE})
    line = "automatic-callback\n" if options.auto_complete else sys.stdin.readline()
    if options.record:
        Path(options.record).write_text(line, encoding="utf-8")
    if not line:
        emit({"event": "error", "code": "failed"})
        return 1
    if options.hang_after:
        time.sleep(600)
    if options.answer != "signed-in":
        emit({"event": "error", "code": options.answer})
        return 1
    write_auth(directory, {CREDENTIAL: credential(1)})
    emit({"event": "signed-in"})
    return 0


def token(directory: Path, options) -> int:
    """Emulate `adore-chatgpt.mjs token` under the credential lock."""
    if options.answer == "garbage":
        print("not json")
        return 0
    if options.answer != "signed-in":
        emit({"status": options.answer})
        return 1
    lock = directory / "auth.json.lock"
    deadline = time.monotonic() + 10
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            if time.monotonic() > deadline:
                emit({"status": "unavailable"})
                return 1
            time.sleep(0.02)
    try:
        data = json.loads((directory / "auth.json").read_text(encoding="utf-8"))
        current = data.get(CREDENTIAL)
        if not current:
            emit({"status": "not-signed-in"})
            return 1
        if current["expires"] - time.time() * 1000 < options.min_validity_seconds * 1000:
            if options.refuse:
                emit({"status": "sign-in-again"})
                return 1
            number = int(current["refresh"].rsplit("-", 1)[1]) + 1
            time.sleep(0.3)
            current = credential(number)
            write_auth(directory, {**data, CREDENTIAL: current})
    finally:
        lock.rmdir()
    emit({"status": "ok", "token": current["access"], "expires": current["expires"]})
    return 0


def main() -> int:
    """Parse the helper command and run it."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--answer", default="signed-in")
    parser.add_argument("--record", default="")
    parser.add_argument("--hang", action="store_true")
    parser.add_argument("--hang-after", action="store_true")
    parser.add_argument("--refuse", action="store_true")
    parser.add_argument("--auto-complete", action="store_true")
    parser.add_argument("--approve-after", type=float, default=0.2)
    parser.add_argument("--method", choices=("device_code", "browser"), default="device_code")
    parser.add_argument("command", choices=("login", "token"))
    parser.add_argument("--min-validity-seconds", type=int, default=0)
    options = parser.parse_args()
    directory = Path(options.dir)
    if not directory.is_dir() or os.environ.get("FAKE_HELPER_FAIL"):
        return 127
    return login(directory, options) if options.command == "login" else token(directory, options)


if __name__ == "__main__":
    sys.exit(main())
