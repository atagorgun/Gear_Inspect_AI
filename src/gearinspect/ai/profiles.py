"""AI server profiles: where a model runs, how it is spoken to and what may be sent there.

A profile never contains a key: keys are kept by ``app.secret_store``. Profiles are stored in
``settings/ai_profiles.json`` and are created in the program (Settings > AI); nothing about a server is
built into the program except the public address of the two vendors a user can pick.

Three places a model can run, and the working mode that allows them:

- ``LOCAL``    this computer (loopback). Always allowed.
- ``INTERNAL`` a server the organisation named. Only that host is contacted. An internal address does not
               prove that data stays inside the organisation (a gateway may forward it); see docs/SECURITY.md.
- ``EXTERNAL`` a service outside the organisation. Off by default.

An administrator can forbid places or hosts with a policy file (``Policy``); a policy that cannot be read
forbids every server except this computer.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sys
import uuid
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .provider import AIError

LOCAL, INTERNAL, EXTERNAL = "LOCAL", "INTERNAL", "EXTERNAL"
PLACES = (LOCAL, INTERNAL, EXTERNAL)

# protocols with an implementation (ai/remote.py); others are refused with AI_PROTOCOL_UNSUPPORTED
ANTHROPIC, OPENAI_CHAT, OPENAI_RESPONSES, OLLAMA = "anthropic", "openai_chat", "openai_responses", "ollama"
PROTOCOLS = (ANTHROPIC, OPENAI_CHAT, OPENAI_RESPONSES, OLLAMA)

AUTH_NONE, AUTH_BEARER, AUTH_HEADER, AUTH_BASIC = "none", "bearer", "header", "basic"
AUTH_METHODS = (AUTH_NONE, AUTH_BEARER, AUTH_HEADER, AUTH_BASIC)

# what may be sent to the server (each level includes the ones before it)
SHARE_SUMMARY, SHARE_VALUES, SHARE_PASSAGES, SHARE_RECORDS = "summary", "values", "passages", "records"
SHARE_LEVELS = (SHARE_SUMMARY, SHARE_VALUES, SHARE_PASSAGES, SHARE_RECORDS)

CONTEXT_RANGE = (2048, 2_000_000)
ANSWER_RANGE = (256, 64_000)
TIMEOUT_RANGE = (5.0, 900.0)
PROFILES_FILE = Path("settings") / "ai_profiles.json"
POLICY_NAME = "ai_policy.json"

_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,64}$")
_SECRET_HEADER = re.compile(r"auth|token|key|secret|cookie|password|credential", re.IGNORECASE)
_RESERVED_HEADERS = {"host", "content-length", "content-type", "transfer-encoding", "connection"}


@dataclass(frozen=True, slots=True)
class Kind:
    """A starting point for a new profile; every field can be changed in the form."""

    key: str
    place: str
    protocol: str
    base_url: str = ""
    path: str = ""
    models_path: str = ""
    auth: str = AUTH_NONE
    auth_header: str = ""
    api_version: str = ""
    context_tokens: int = 32_000
    max_answer_tokens: int = 4000


# The addresses are the documented defaults of each program or vendor; no model name is preset.
KINDS: dict[str, Kind] = {k.key: k for k in (
    Kind("lm_studio", LOCAL, OPENAI_CHAT, "http://127.0.0.1:1234/v1", "/chat/completions", "/models",
         context_tokens=8192, max_answer_tokens=1500),
    Kind("llama_cpp", LOCAL, OPENAI_CHAT, "http://127.0.0.1:8080/v1", "/chat/completions", "/models",
         context_tokens=8192, max_answer_tokens=1500),
    Kind("corporate", INTERNAL, OPENAI_CHAT, "", "/chat/completions", "/models", AUTH_BEARER),
    Kind("openai_compatible", INTERNAL, OPENAI_CHAT, "", "/chat/completions", "/models", AUTH_BEARER),
    Kind("anthropic_compatible", INTERNAL, ANTHROPIC, "", "/v1/messages", "/v1/models", AUTH_HEADER, "x-api-key",
         "2023-06-01"),
    Kind("ollama_server", INTERNAL, OLLAMA, "", "/api/chat", "/api/tags", context_tokens=8192,
         max_answer_tokens=1500),
    Kind("anthropic", EXTERNAL, ANTHROPIC, "https://api.anthropic.com", "/v1/messages", "/v1/models", AUTH_HEADER,
         "x-api-key", "2026-10-21", 200_000, 8000),
    Kind("openai", EXTERNAL, OPENAI_RESPONSES, "https://api.openai.com/v1", "/responses", "/models", AUTH_BEARER,
         context_tokens=128_000, max_answer_tokens=8000),
)}

DEFAULT_PATHS = {ANTHROPIC: ("/v1/messages", "/v1/models"), OPENAI_CHAT: ("/chat/completions", "/models"),
                 OPENAI_RESPONSES: ("/responses", "/models"), OLLAMA: ("/api/chat", "/api/tags")}


@dataclass(frozen=True, slots=True)
class Profile:
    id: str
    name: str
    kind: str = "corporate"
    place: str = INTERNAL
    protocol: str = OPENAI_CHAT
    base_url: str = ""
    path: str = ""
    models_path: str = ""
    model: str = ""
    api_version: str = ""
    auth: str = AUTH_BEARER
    auth_header: str = ""
    auth_user: str = ""  # "basic" only
    headers: dict[str, str] = field(default_factory=dict)
    context_tokens: int = 32_000
    max_answer_tokens: int = 4000
    timeout_s: float = 120.0
    proxy: str = ""  # http://host:port of the organisation's proxy; never taken from the environment
    proxy_user: str = ""
    ca_file: str = ""  # PEM file of the organisation's certificate authority, added to the system's own
    allow_http: bool = False  # INTERNAL only: the server has no TLS (the key and the data travel unencrypted)
    sharing: str = SHARE_SUMMARY
    anonymize: bool = True
    preview: bool = True  # show what will be sent and ask before each question
    free_interpretation: bool = True  # the model may write its own (checked) assessment

    @property
    def host(self) -> str:
        return (urlsplit(self.base_url).hostname or "").lower()

    @property
    def port(self) -> int:
        parts = urlsplit(self.base_url)
        return parts.port or (443 if parts.scheme == "https" else 80)

    def shares(self, level: str) -> bool:
        return SHARE_LEVELS.index(level) <= SHARE_LEVELS.index(self.sharing)


def new_profile(kind: str, name: str = "") -> Profile:
    k = KINDS[kind]
    local, internal = k.place == LOCAL, k.place == INTERNAL
    return Profile(id=uuid.uuid4().hex[:12], name=name, kind=k.key, place=k.place, protocol=k.protocol,
                   base_url=k.base_url, path=k.path, models_path=k.models_path, api_version=k.api_version,
                   auth=k.auth, auth_header=k.auth_header, context_tokens=k.context_tokens,
                   max_answer_tokens=k.max_answer_tokens,
                   sharing=SHARE_RECORDS if local else (SHARE_VALUES if internal else SHARE_SUMMARY),
                   anonymize=not local, preview=not local)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check(profile: Profile) -> Profile:
    """The profile, cleaned; AIError with a stable code when it cannot be used."""
    p = replace(profile, name=profile.name.strip(), base_url=profile.base_url.strip().rstrip("/"),
                path=profile.path.strip(), models_path=profile.models_path.strip(), model=profile.model.strip(),
                api_version=profile.api_version.strip(), auth_header=profile.auth_header.strip(),
                proxy=profile.proxy.strip().rstrip("/"), ca_file=profile.ca_file.strip())
    if not p.name:
        raise AIError("AI_PROFILE_NAME_MISSING")
    if p.place not in PLACES or p.sharing not in SHARE_LEVELS:
        raise AIError("AI_PROFILE_INVALID", "place or sharing")
    if p.protocol not in PROTOCOLS:
        raise AIError("AI_PROTOCOL_UNSUPPORTED", p.protocol)
    if p.auth not in AUTH_METHODS:
        raise AIError("AI_AUTH_UNSUPPORTED", p.auth)
    try:
        parts = urlsplit(p.base_url)
        port = parts.port
    except ValueError as exc:
        raise AIError("AI_ADDRESS_INVALID") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password \
            or parts.query or parts.fragment or port == 0:
        raise AIError("AI_ADDRESS_INVALID")
    loopback = is_loopback(p.host)
    if p.place == LOCAL and not loopback:
        raise AIError("AI_ENDPOINT_NOT_LOCAL", "only 127.0.0.1, ::1 or localhost are allowed")
    if parts.scheme == "http" and not loopback and not (p.place == INTERNAL and p.allow_http):
        raise AIError("AI_HTTPS_REQUIRED")
    for path in (p.path, p.models_path):
        if path and (not path.startswith("/") or "\\" in path or re.search(r"[\s#]", path)):
            raise AIError("AI_PATH_INVALID")
    if not p.path:
        p = replace(p, path=DEFAULT_PATHS[p.protocol][0])
    if p.auth == AUTH_HEADER and not _HEADER_NAME.match(p.auth_header):
        raise AIError("AI_HEADER_INVALID", "auth header")
    for name, value in p.headers.items():
        if not _HEADER_NAME.match(name) or name.lower() in _RESERVED_HEADERS or re.search(r"[\r\n]", value):
            raise AIError("AI_HEADER_INVALID", name)
        if _SECRET_HEADER.search(name):  # would be written to the settings file as plain text
            raise AIError("AI_HEADER_SECRET", name)
    if p.proxy:
        proxy = urlsplit(p.proxy)
        if proxy.scheme != "http" or not proxy.hostname or proxy.username or proxy.password \
                or proxy.path not in ("", "/"):
            raise AIError("AI_PROXY_INVALID")
    if p.ca_file and not Path(p.ca_file).is_file():
        raise AIError("AI_CA_FILE_MISSING")
    if not CONTEXT_RANGE[0] <= p.context_tokens <= CONTEXT_RANGE[1]:
        raise AIError("AI_CONTEXT_INVALID")
    if not ANSWER_RANGE[0] <= p.max_answer_tokens <= ANSWER_RANGE[1] or p.max_answer_tokens * 2 > p.context_tokens:
        raise AIError("AI_ANSWER_LIMIT_INVALID")
    if not TIMEOUT_RANGE[0] <= p.timeout_s <= TIMEOUT_RANGE[1]:
        raise AIError("AI_TIMEOUT_OUT_OF_RANGE")
    return p


# -- storage -------------------------------------------------------------------------------------------
def _from_json(raw: Any) -> Profile | None:
    if not isinstance(raw, dict):
        return None
    defaults = Profile(id="", name="")
    values: dict[str, Any] = {}
    for f in fields(Profile):
        if f.name not in raw:
            continue
        value, default = raw[f.name], getattr(defaults, f.name)
        if isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if type(value) is not type(default):
            return None
        values[f.name] = value
    if not values.get("id") or not values.get("name"):
        return None
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in values.get("headers", {}).items()):
        return None
    return Profile(**values)


def load_profiles(data_root: Path) -> list[Profile]:
    try:
        raw = json.loads((Path(data_root) / PROFILES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = raw.get("profiles") if isinstance(raw, dict) else None
    return [p for p in map(_from_json, items if isinstance(items, list) else []) if p is not None]


def save_profiles(data_root: Path, profiles: list[Profile]) -> None:
    path = Path(data_root) / PROFILES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"format": 1, "profiles": [asdict(p) for p in profiles]}, indent=2,
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# -- the organisation's policy -------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Policy:
    """What an administrator allows. Without a policy file the user's own choices decide."""

    allow_internal: bool = True
    allow_external: bool = True
    allowed_hosts: tuple[str, ...] = ()  # empty: any host the user configures
    max_sharing: str = SHARE_RECORDS
    require_preview: bool = False
    require_anonymize: bool = False
    source: str = ""  # the file it came from
    broken: bool = False

    def apply(self, profile: Profile) -> Profile:
        """The profile as it may be used; AIError when the policy forbids it."""
        if profile.place == LOCAL:
            return profile
        if (profile.place == INTERNAL and not self.allow_internal) or \
                (profile.place == EXTERNAL and not self.allow_external):
            raise AIError("AI_POLICY_FORBIDS")
        if self.allowed_hosts and profile.host not in self.allowed_hosts:
            raise AIError("AI_POLICY_FORBIDS_HOST", profile.host)
        level = min(profile.sharing, self.max_sharing, key=SHARE_LEVELS.index)
        return replace(profile, sharing=level, preview=profile.preview or self.require_preview,
                       anonymize=profile.anonymize or self.require_anonymize)


def policy_files() -> list[Path]:
    """Read in this order; every file that exists must allow a server (none can loosen another)."""
    found = []
    if os.environ.get("PROGRAMDATA"):
        found.append(Path(os.environ["PROGRAMDATA"]) / "GearInspectAI" / POLICY_NAME)
    if getattr(sys, "frozen", False):
        found.append(Path(sys.executable).resolve().parent / POLICY_NAME)
    return found


def _read_policy(path: Path) -> Policy | None:
    closed = Policy(False, False, source=str(path), broken=True)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return closed
    try:
        raw = json.loads(text)
        known = {f.name for f in fields(Policy)} - {"source", "broken"}
        if not isinstance(raw, dict) or set(raw) - known - {"comment"}:
            return closed
        for key in ("allow_internal", "allow_external", "require_preview", "require_anonymize"):
            if not isinstance(raw.get(key, True), bool):
                return closed
        hosts = raw.get("allowed_hosts", [])
        if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts) \
                or raw.get("max_sharing", SHARE_RECORDS) not in SHARE_LEVELS:
            return closed
    except ValueError:
        return closed
    values = {k: v for k, v in raw.items() if k in known and k != "allowed_hosts"}
    return Policy(**values, allowed_hosts=tuple(h.strip().lower() for h in hosts), source=str(path))


def load_policy(files: list[Path] | None = None) -> Policy:
    merged = Policy()
    for path in policy_files() if files is None else files:
        p = _read_policy(path)
        if p is None:
            continue
        hosts = merged.allowed_hosts or p.allowed_hosts
        if merged.allowed_hosts and p.allowed_hosts:
            hosts = tuple(h for h in merged.allowed_hosts if h in p.allowed_hosts)
            if not hosts:
                hosts = ("-",)  # nothing in common: no host is allowed
        merged = Policy(merged.allow_internal and p.allow_internal, merged.allow_external and p.allow_external,
                        hosts, min(merged.max_sharing, p.max_sharing, key=SHARE_LEVELS.index),
                        merged.require_preview or p.require_preview,
                        merged.require_anonymize or p.require_anonymize, p.source, merged.broken or p.broken)
    return merged


def usable(profile: Profile, mode: str, policy: Policy) -> Profile:
    """The checked profile when the working mode and the policy allow it; AIError otherwise."""
    checked = check(profile)
    allowed = {LOCAL: (LOCAL,), INTERNAL: (LOCAL, INTERNAL), EXTERNAL: PLACES}.get(mode, (LOCAL,))
    if checked.place not in allowed:
        raise AIError("AI_MODE_FORBIDS", checked.place)
    return policy.apply(checked)
