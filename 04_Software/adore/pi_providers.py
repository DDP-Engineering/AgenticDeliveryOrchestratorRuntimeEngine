"""Pi providers, models, key variables and the endpoint models.json."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit

from adore.setting_rules import ENDPOINT_MAX_LENGTH

CATALOG_PATH = Path(__file__).with_name("pi_catalog.json")
CHATGPT = "chatgpt"
CUSTOM = "custom"
#: Pi provider id ADORE gives an OpenAI-compatible endpoint in models.json.
ENDPOINT_PROVIDER = "adore-endpoint"
#: Credential variable of an endpoint key (optional).
ENDPOINT_KEY_VARIABLE = "ADORE_ENDPOINT_API_KEY"
#: Pi provider a ChatGPT subscription runs as, and the host it calls.
CHATGPT_PI_PROVIDER = "openai-codex"
CHATGPT_HOST = "chatgpt.com"
#: Launch variable holding a ChatGPT run's short-lived access token.
CHATGPT_TOKEN_VARIABLE = "OPENAI_API_KEY"
#: Literal key Pi sends to an endpoint that needs none.
ENDPOINT_NO_KEY = "adore-no-key"
#: Pi API types an endpoint may speak (Pi docs/models-configuration.md).
ENDPOINT_APIS = ("openai-completions", "openai-responses", "anthropic-messages",
                 "google-generative-ai")
DEFAULT_ENDPOINT_API = ENDPOINT_APIS[0]
#: One model id: no whitespace, quotes or control characters (OpenRouter
#: aliases start with `~`, local servers use `:` tags and `/` paths).
MODEL_ID_RE = re.compile(r"[A-Za-z0-9~][A-Za-z0-9._:/@+~-]{0,199}")
_PROVIDER_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_VARIABLE_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
_HOST_RE = re.compile(r"(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
                      r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
MAX_PROVIDER_HOSTS = 8
#: Web search choices of `[executor.web] search` and the key variable each needs.
THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")
WEB_SEARCH_CHOICES = ("exa", "brave", "tavily", "none")
SEARCH_KEY_VARIABLES = {"brave": "BRAVE_API_KEY", "tavily": "TAVILY_API_KEY"}


class CatalogError(ValueError):
    """The shipped provider catalog is missing or malformed."""


def _validated(value: Any) -> dict:
    """
    Check the catalog's exact shape.
    value: Parsed catalog JSON.
    Returns: The catalog.
    Raises CatalogError: On any deviation.
    """
    if not isinstance(value, dict) or set(value) != {"pi_version", "providers", "chatgpt_models"}:
        raise CatalogError("catalog keys")
    if not isinstance(value["pi_version"], str) or not _VERSION_RE.fullmatch(value["pi_version"]):
        raise CatalogError("catalog version")
    providers = value["providers"]
    if not isinstance(providers, list) or not providers:
        raise CatalogError("catalog providers")
    seen: set[str] = set()
    for item in providers:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "name", "variable", "models", "hosts", "thinking"}
            or not isinstance(item["id"], str)
            or not _PROVIDER_ID_RE.fullmatch(item["id"])
            or item["id"] in seen
            or item["id"] in (CHATGPT, CUSTOM, ENDPOINT_PROVIDER)
            or not isinstance(item["name"], str)
            or not 0 < len(item["name"]) <= 80
            or not isinstance(item["variable"], str)
            or not _VARIABLE_RE.fullmatch(item["variable"])
            or not isinstance(item["models"], list)
            or not item["models"]
            or not all(
                isinstance(model, str) and MODEL_ID_RE.fullmatch(model) for model in item["models"]
            )
            or not isinstance(item["thinking"], dict)
            or not set(item["thinking"]).issubset(item["models"])
            or not all(
                isinstance(levels, list)
                and levels
                and all(isinstance(level, str) and level in THINKING_LEVELS for level in levels)
                and len(set(levels)) == len(levels)
                for levels in item["thinking"].values()
            )
            or not isinstance(item["hosts"], list)
            or not 0 < len(item["hosts"]) <= MAX_PROVIDER_HOSTS
            or not all(isinstance(host, str) and _HOST_RE.fullmatch(host) for host in item["hosts"])
        ):
            raise CatalogError("catalog provider")
        seen.add(item["id"])
    models = value["chatgpt_models"]
    if (not isinstance(models, list) or not models or len(set(models)) != len(models)
            or not all(isinstance(model, str) and MODEL_ID_RE.fullmatch(model)
                       for model in models)):
        raise CatalogError("catalog chatgpt models")
    return value


@lru_cache(maxsize=1)
def catalog() -> dict:
    """
    The shipped Pi provider catalog, validated once.
    Returns: `{"pi_version": str, "providers": [{"id", "name", "variable", "models", "hosts"}],
                "chatgpt_models": [str]}`.
    Raises CatalogError: When the file is missing or malformed.
    """
    try:
        return _validated(json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as exc:
        raise CatalogError(f"Pi provider catalog unreadable: {exc}") from exc


def thinking_levels(provider: str, model: str) -> list[str]:
    """
    Return proven Pi levels for an exact provider and model, or none.
    The catalog carries no thinking data for Pi's openai-codex provider, so
                a listed ChatGPT model uses the levels of the same model id
                under Pi's `openai` provider.
    """
    if not isinstance(provider, str) or not isinstance(model, str):
        return []
    if provider == CUSTOM:
        return ["off"]
    if provider == CHATGPT:
        if model not in catalog()["chatgpt_models"]:
            return []
        provider = "openai"
    return api_key_providers().get(provider, {}).get("thinking", {}).get(model, [])


def api_key_providers() -> dict[str, dict]:
    """
    Pi's API-key providers by id.
    Returns: Provider id -> catalog entry.
    """
    return {item["id"]: item for item in catalog()["providers"]}


def provider_ids() -> tuple[str, ...]:
    """
    Every accepted `[executor] provider` value.
    Returns: The catalog ids, then `chatgpt` and `custom`.
    """
    return (*api_key_providers(), CHATGPT, CUSTOM)


def key_variables() -> frozenset[str]:
    """
    Every credential variable a provider choice can name.
    Returns: The catalog variables, the endpoint key and the web search keys.
    """
    return frozenset({item["variable"] for item in catalog()["providers"]}
                     | {ENDPOINT_KEY_VARIABLE, *SEARCH_KEY_VARIABLES.values()})


def credential_variable(provider: str) -> str | None:
    """
    The environment variable Pi reads this provider's key from.
    provider: `[executor] provider` value.
    Returns: The variable; None for `chatgpt` (a sign-in, not a key) and
                for an unknown provider.
    """
    if provider == CUSTOM:
        return ENDPOINT_KEY_VARIABLE
    entry = api_key_providers().get(provider)
    return entry["variable"] if entry else None


def credential_required(provider: str) -> bool:
    """
    Whether a run cannot start without a credential.
    provider: `[executor] provider` value.
    Returns: True for API-key providers and `chatgpt`; an endpoint key is optional.
    """
    return provider != CUSTOM


def pi_provider(provider: str) -> str:
    """
    The provider id Pi is started with (`--provider`).
    provider: `[executor] provider` value.
    Returns: `openai-codex` for chatgpt, `adore-endpoint` for custom, else the id.
    """
    return {CHATGPT: CHATGPT_PI_PROVIDER, CUSTOM: ENDPOINT_PROVIDER}.get(provider, provider)


def valid_endpoint_url(value: object) -> bool:
    """
    The one rule for an OpenAI-compatible endpoint address.
    Shared by configuration validation, the web connection edit and
                the CLI wizard: http or https, a host, a valid port, at most 2048
                characters, no user name, password, query or fragment (a key is
                a credential, never part of the address), and no whitespace,
                control characters, quotes or backslashes (the value is written
                into TOML text).
    value: Candidate base URL.
    Returns: True when the address is acceptable.
    """
    if (not isinstance(value, str) or not value or len(value) > ENDPOINT_MAX_LENGTH
            or any(ord(char) <= 32 or ord(char) == 127 or char in "\"\\?#" for char in value)):
        return False
    try:
        url = urlsplit(value)
        url.port  # noqa: B018 - raises ValueError for an invalid port
    except ValueError:
        return False
    return (url.scheme in ("http", "https") and bool(url.hostname)
            and url.username is None and url.password is None)


def search_key_variable(executor, backend: str = "container") -> str | None:
    """
    The web search key a run needs.
    Both managed backends can load the web tools when selected.
    executor: `ExecutorConfig`.
    backend: `[execution] backend`.
    Returns: BRAVE_API_KEY or TAVILY_API_KEY for an internet-on run
                searching with Brave or Tavily; None otherwise (Exa needs no key).
    """
    if executor.internet is not True or backend not in {"container", "local"}:
        return None
    return SEARCH_KEY_VARIABLES.get(getattr(executor.web, "search", None))


def credential_variables(executor, backend: str = "container") -> list[str]:
    """
    The credentials an administrator saves for a project.
    executor: `ExecutorConfig`.
    backend: `[execution] backend`.
    Returns: The provider's key variable, then the web search key, when needed.
    """
    return [name for name in (credential_variable(executor.provider),
                              search_key_variable(executor, backend)) if name]


def secret_names(executor, backend: str = "container") -> list[str]:
    """
    Names of the secrets a Pi launch receives.
    executor: `ExecutorConfig`.
    backend: `[execution] backend`.
    Returns: Sorted `env_keys` plus the provider's and the web search's variable.
    """
    return sorted(set(executor.env_keys) | set(credential_variables(executor, backend)))


def provider_hosts(executor) -> list[str]:
    """
    The hosts Pi reaches for the configured provider.
    A catalog provider uses the hosts of Pi's own base URLs; a
                ChatGPT subscription runs as Pi provider openai-codex on
                chatgpt.com (the token refresh runs elsewhere); an endpoint is
                its URL's host.
    executor: `ExecutorConfig` (validated).
    Returns: Host names or IP addresses; empty for an unknown provider.
    """
    if executor.provider == CHATGPT:
        return [CHATGPT_HOST]
    if executor.provider == CUSTOM:
        host = urlsplit(executor.endpoint.base_url).hostname
        return [host] if host else []
    entry = api_key_providers().get(pi_provider(executor.provider))
    return list(entry["hosts"]) if entry else []


def models_json(executor, has_key: bool) -> dict | None:
    """
    Pi's models.json for an OpenAI-compatible endpoint or a ChatGPT run.
    Pi's openai-codex provider takes no key variable of its own, so a
                ChatGPT run names the launch's short-lived token variable as
                the provider's key; the document never holds the token.
    executor: `ExecutorConfig` (validated).
    has_key: Whether ADORE_ENDPOINT_API_KEY holds a value for the run.
    Returns: The document for `provider = "custom"` or `"chatgpt"`, else None.
    """
    if executor.provider == CHATGPT:
        return {"providers": {CHATGPT_PI_PROVIDER: {"apiKey": f"${CHATGPT_TOKEN_VARIABLE}"}}}
    if executor.provider != CUSTOM:
        return None
    return {"providers": {ENDPOINT_PROVIDER: {
        "baseUrl": executor.endpoint.base_url,
        "api": executor.endpoint.api,
        "apiKey": f"${ENDPOINT_KEY_VARIABLE}" if has_key else ENDPOINT_NO_KEY,
        "models": [{"id": executor.model}],
    }}}


def models_for(document: dict | None, model: str) -> dict | None:
    """
    The same models.json for a session that uses another model.
    Only an endpoint document lists its models, so only that one changes.
    document: `models_json` of the project, or None.
    model: Model id the session is started with.
    Returns: A document that declares `model`; the argument stays unchanged.
    """
    providers = (document or {}).get("providers", {})
    if ENDPOINT_PROVIDER not in providers:
        return document
    endpoint = {**providers[ENDPOINT_PROVIDER], "models": [{"id": model}]}
    return {**document, "providers": {**providers, ENDPOINT_PROVIDER: endpoint}}


def public_catalog() -> dict:
    """
    The provider choices the web interface offers.
    Returns: Pi version, API-key providers, and the chatgpt/custom entries.
    """
    data = catalog()
    return {"pi_version": data["pi_version"], "providers": data["providers"],
            "chatgpt": {"id": CHATGPT, "models": data["chatgpt_models"]}, "custom": {
                "id": CUSTOM, "variable": ENDPOINT_KEY_VARIABLE, "apis": list(ENDPOINT_APIS)}}
