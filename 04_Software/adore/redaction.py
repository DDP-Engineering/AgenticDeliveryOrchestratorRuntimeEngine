"""Mask credentials in free text before it is shown, saved or sent."""

import re

# The lookbehind starts a key only at the start of its word, and the possessive word is
# never tried again in shorter pieces: both keep long runs linear. A quote may be escaped,
# as in JSON inside JSON.
_SECRET = re.compile(
    r"(?i)((?<![\w.-])(?=[\w.-]*(?:token|password|secret|api[_-]?key|authorization))[\w.-]++"
    r"(?:\\*[\"'])?\s*[:=]\s*)"
    r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\+"[^"]*"|[^\s,;}]+)'''
)
# An Authorization value is usually "<scheme> <credential>": masking one word of it would
# keep the credential.
_AUTH = re.compile(
    r"(?i)(\b(?:Bearer|Basic)\s+"
    r"|authorization(?:\\*[\"'])?\s*[:=]\s*(?:\\*[\"'])?(?:token|digest|api-?key)\s+)\S+"
)
# A bounded scheme keeps runs such as "a.a.a." linear; real schemes are short.
_URL_CREDENTIAL = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]{0,31}://[^/\s:@]+:)[^@\s/]+(@)")
_FORGE_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|glpat-[A-Za-z0-9_-]{16,}"
    # Model provider keys share the "sk-" prefix and reach engine output bare.
    r"|sk-[A-Za-z0-9_-]{20,})"
    # A signed token (JWT), such as the ChatGPT access token of a job. Starting only at
    # the start of its word keeps long runs linear.
    r"|(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?"
)


def redact_text(value: str) -> str:
    """
    Mask credential values in free text.
    value: Text such as projected run evidence or engine output.
    Returns: Text with key=value, quoted, Bearer/Basic, URL, forge-token and signed-token (JWT)
                credentials masked.
    """
    value = _URL_CREDENTIAL.sub(r"\1[REDACTED]\2", value)
    value = _FORGE_TOKEN.sub("[REDACTED]", value)
    return _SECRET.sub(r"\1[REDACTED]", _AUTH.sub(r"\1[REDACTED]", value))
