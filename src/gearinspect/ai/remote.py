"""Clients for configured servers: Anthropic Messages, OpenAI Chat Completions and Responses, Ollama.

Each client turns one question into the server's own request form and returns the JSON object of the reply.
What a server supports is found out from its answers: when it refuses a field (structured output, sampling,
the name of the answer limit) the request is repeated without that field, and the refusal is remembered for
the profile. A missing feature therefore never stops the others. The program checks every reply itself.

Extension points: ``PROTOCOLS`` (a new request form) and ``AUTH`` (a new way to sign a request). Cloud
gateways with request signing (Amazon Bedrock, Azure with Entra ID) are not implemented and are refused.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from . import profiles
from .http_client import HttpClient, HttpStatusError
from .profiles import Profile
from .provider import AIError, AIProvider, AIStatus, ModelInfo

HEALTH_TIMEOUT_S = 15.0

# -- sign-in -------------------------------------------------------------------------------------------
AuthAdapter = Callable[[Profile, str], dict[str, str]]


def _need(secret: str) -> str:
    if not secret:
        raise AIError("AI_KEY_MISSING")
    return secret


AUTH: dict[str, AuthAdapter] = {
    profiles.AUTH_NONE: lambda _p, _s: {},
    profiles.AUTH_BEARER: lambda _p, s: {"Authorization": f"Bearer {_need(s)}"},
    profiles.AUTH_HEADER: lambda p, s: {p.auth_header: _need(s)},
    profiles.AUTH_BASIC: lambda p, s: {"Authorization": "Basic " + base64.b64encode(
        f"{p.auth_user}:{_need(s)}".encode()).decode("ascii")},
}

# refused request fields per profile and model, learned from the server's answers (this session only)
_REFUSED: dict[tuple[str, str, str], set[str]] = {}


# -- schemas -------------------------------------------------------------------------------------------
_KEPT = {"type", "properties", "required", "items", "enum", "const", "anyOf", "allOf", "description", "$ref",
         "$defs", "additionalProperties"}


def strict_schema(schema: Any) -> Any:
    """The schema without size limits (servers refuse them; the program checks them itself), closed objects."""
    if isinstance(schema, list):
        return [strict_schema(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("properties", "$defs"):
            out[key] = {k: strict_schema(v) for k, v in value.items()}
        elif key in _KEPT:
            out[key] = strict_schema(value) if key in ("items", "anyOf", "allOf") else copy.deepcopy(value)
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    return out


def parse_object(text: str) -> dict[str, Any]:
    """The JSON object in a reply (a server without structured output may add a code fence or a sentence)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    start = text.find("{")
    if start < 0:
        raise AIError("AI_INVALID_RESPONSE", "content is not JSON")
    try:
        data, _end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError as exc:
        raise AIError("AI_INVALID_RESPONSE", "content is not JSON") from exc
    if not isinstance(data, dict):
        raise AIError("AI_INVALID_RESPONSE", "content is not a JSON object")
    return data


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class RemoteProvider(AIProvider):
    """Common part: refusals, metrics, status. A protocol builds the body and reads the reply."""

    name = "remote"
    optional: tuple[str, ...] = ("schema",)  # request parts that can be left out when refused

    def __init__(self, profile: Profile, secret: str = "", proxy_secret: str = "") -> None:
        self.profile = profile
        self.model = profile.model
        self.endpoint = profile.base_url
        self.timeout_s = float(profile.timeout_s)
        self.context_tokens = profile.context_tokens
        self.max_answer_tokens = profile.max_answer_tokens
        self.keep_alive = ""  # nothing to unload
        self.free_interpretation = profile.free_interpretation
        self.last_metrics: dict[str, Any] = {}
        self.calls: list[dict[str, Any]] = []
        headers = {**profile.headers, **self.protocol_headers(), **AUTH[profile.auth](profile, secret)}
        proxy_auth = (profile.proxy_user, proxy_secret) if profile.proxy_user else None
        self.http = HttpClient(profile.base_url, headers, (secret, proxy_secret), profile.proxy, proxy_auth,
                               profile.ca_file)

    # -- what a protocol defines
    def protocol_headers(self) -> dict[str, str]:
        return {}

    def body(self, system: str, prompt: str, schema: dict[str, Any], images: tuple[bytes, ...],
             refused: set[str]) -> dict[str, Any]:
        raise NotImplementedError

    def read(self, reply: dict[str, Any]) -> tuple[str, int | None, int | None]:
        """(text, prompt tokens, answer tokens); AIError when the reply is cut or refused."""
        raise NotImplementedError

    # -- common
    @property
    def _refused(self) -> set[str]:
        return _REFUSED.setdefault((self.profile.id, self.profile.base_url, self.model), set())

    def shares(self, level: str) -> bool:
        return self.profile.shares(level)

    def _path(self, path: str) -> str:
        path = path.replace("{model}", self.model)
        if self.profile.api_version and self.profile.protocol in (profiles.OPENAI_CHAT, profiles.OPENAI_RESPONSES):
            path += ("&" if "?" in path else "?") + f"api-version={self.profile.api_version}"
        return path

    def _refusal(self, exc: HttpStatusError, refused: set[str]) -> str | None:
        """The part of the request the server does not know, when its error says so."""
        if exc.status not in (400, 422):
            return None
        text = exc.message.lower()
        words = {"schema": ("schema", "format", "output_config", "structured", "grammar"),
                 "temperature": ("temperature", "sampling"), "max_tokens": ("max_tokens", "max_completion_tokens"),
                 "store": ("store",)}
        for part in self.optional:
            if part not in refused and any(w in text for w in words[part]):
                return part
        # an error without a reason: plain JSON is the most common missing feature
        return "schema" if "schema" in self.optional and "schema" not in refused else None

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any], *,
                      images: tuple[bytes, ...] = (), timeout: float | None = None,
                      cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        if not self.model:
            raise AIError("AI_MODEL_NOT_SET")
        limit = timeout or self.timeout_s
        started = time.monotonic()
        entry: dict[str, Any] = {}
        try:
            refused = self._refused
            while True:
                text_schema = "schema" in refused
                rules = system if not text_schema else (
                    f"{system}\n\nReply with one JSON object only, no other text. It must match this JSON schema:\n"
                    + json.dumps(strict_schema(schema), ensure_ascii=False, separators=(",", ":")))
                left = limit - (time.monotonic() - started)
                if left <= 0:
                    raise AIError("AI_TIMEOUT", f"{limit:.0f} s")
                try:
                    reply = self.http.request("POST", self._path(self.profile.path),
                                              self.body(rules, prompt, schema, images, refused), timeout=left,
                                              cancel=cancel)
                    break
                except HttpStatusError as exc:
                    part = self._refusal(exc, refused)
                    if part is None:
                        raise
                    refused.add(part)
            seconds = round(time.monotonic() - started, 2)
            entry = {"seconds": seconds, "format": "json" if text_schema else "schema"}
            text, entry["prompt_tokens"], entry["answer_tokens"] = self.read(reply)
            tokens = entry["answer_tokens"]
            entry["answer_tokens_per_s"] = round(tokens / seconds, 1) if tokens and seconds else None
            self.last_metrics = entry
            data = parse_object(text)
        except AIError as exc:
            self.calls.append({"seconds": round(time.monotonic() - started, 2), **entry, "result": exc.code,
                               "detail": str(exc)[:200]})
            raise
        self.calls.append({**entry, "result": "OK"})
        return data

    # -- status
    def installed_models(self) -> tuple[ModelInfo, ...]:
        if not self.profile.models_path:
            return ()
        reply = self.http.request("GET", self._path(self.profile.models_path), None, timeout=HEALTH_TIMEOUT_S)
        return self.read_models(reply)

    def read_models(self, reply: dict[str, Any]) -> tuple[ModelInfo, ...]:
        items = reply.get("data")
        models = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            meta = item["meta"] if isinstance(item.get("meta"), dict) else {}
            context = next((n for n in (_int(item.get("max_input_tokens")), _int(item.get("max_model_len")),
                                        _int(item.get("context_length")), _int(item.get("context_window")),
                                        _int(meta.get("n_ctx")), _int(meta.get("n_ctx_train"))) if n), None)
            models.append(ModelInfo(name=item["id"], family=item.get("display_name")
                                    if isinstance(item.get("display_name"), str) else None,
                                    context_tokens=context, max_output_tokens=_int(item.get("max_tokens"))))
        return tuple(models)

    def health(self) -> AIStatus:
        """Reach the server and list its models. No question is sent."""
        started = time.monotonic()
        status = AIStatus(False, self.profile.name, self.endpoint, model=self.model or None)
        try:
            models = self.installed_models()
        except AIError as exc:
            if exc.code in ("AI_PATH_NOT_FOUND", "AI_MODEL_NOT_FOUND"):  # no list: the name is typed by hand
                return replace(status, available=bool(self.model),
                               reason="AI_NO_MODEL_LIST" if self.model else "AI_MODEL_NOT_SET")
            return replace(status, reason=exc.code)
        status = replace(status, models=models, seconds=round(time.monotonic() - started, 2))
        if not self.model:
            return replace(status, reason="AI_MODEL_NOT_SET")
        if models and self.model not in {m.name for m in models}:
            return replace(status, available=True, reason="AI_MODEL_NOT_LISTED")
        return replace(status, available=True, reason=None if models else "AI_NO_MODEL_LIST")

    def probe(self, cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        """A sample answer to a fixed sentence without any inspection data; what the server can do."""
        schema = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}
        data = self.generate_json("You test a connection. Reply only with JSON.",
                                  'Return {"reply": "Bağlantı çalışıyor"}.', schema, cancel=cancel)
        if not isinstance(data.get("reply"), str):
            raise AIError("AI_INVALID_RESPONSE", "no reply")
        return {**self.last_metrics, "reply": data["reply"][:200], "structured": "schema" not in self._refused}


class AnthropicProvider(RemoteProvider):
    name = "anthropic"
    optional = ("schema",)

    def protocol_headers(self) -> dict[str, str]:
        return {"anthropic-version": self.profile.api_version or "2023-06-01"}

    def body(self, system, prompt, schema, images, refused):  # type: ignore[no-untyped-def]
        content: list[dict[str, Any]] = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(i).decode("ascii")}} for i in images]
        content.append({"type": "text", "text": prompt})
        # no sampling fields: current models and API versions refuse them
        body: dict[str, Any] = {"model": self.model, "max_tokens": self.max_answer_tokens, "system": system,
                                "messages": [{"role": "user", "content": content}]}
        if "schema" not in refused:
            body["output_config"] = {"format": {"type": "json_schema", "schema": strict_schema(schema)}}
        return body

    def read(self, reply):  # type: ignore[no-untyped-def]
        usage = reply["usage"] if isinstance(reply.get("usage"), dict) else {}
        stop = reply.get("stop_reason")
        if stop == "refusal":
            raise AIError("AI_REFUSED")
        if stop == "max_tokens":
            raise AIError("AI_ANSWER_TOO_LONG", str(_int(usage.get("output_tokens"))))
        if stop in ("schema_enforcement_failed", "model_context_window_exceeded"):
            raise AIError("AI_INVALID_RESPONSE" if stop.startswith("schema") else "AI_CONTEXT_FULL", stop)
        blocks = reply.get("content")
        texts = [b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text"
                 and isinstance(b.get("text"), str)] if isinstance(blocks, list) else []
        if not texts:
            raise AIError("AI_INVALID_RESPONSE", "no text")
        parts = [_int(usage.get(k)) for k in ("input_tokens", "cache_read_input_tokens",
                                              "cache_creation_input_tokens")]
        prompt = sum(n for n in parts if n) if parts[0] is not None else None
        return texts[-1], prompt, _int(usage.get("output_tokens"))


class OpenAIChatProvider(RemoteProvider):
    name = "openai_chat"
    optional = ("schema", "max_tokens", "temperature")

    def body(self, system, prompt, schema, images, refused):  # type: ignore[no-untyped-def]
        content: Any = prompt
        if images:
            content = [{"type": "text", "text": prompt}, *(
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,"
                                                    + base64.b64encode(i).decode("ascii")}} for i in images)]
        limit = "max_completion_tokens" if "max_tokens" in refused else "max_tokens"
        body: dict[str, Any] = {"model": self.model, limit: self.max_answer_tokens, "stream": False,
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": content}]}
        if "temperature" not in refused:
            body["temperature"] = 0
        if "schema" not in refused:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "answer", "schema": strict_schema(schema)}}
        return body

    def read(self, reply):  # type: ignore[no-untyped-def]
        usage = reply["usage"] if isinstance(reply.get("usage"), dict) else {}
        choices = reply.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        message = choice["message"] if isinstance(choice.get("message"), dict) else {}
        if choice.get("finish_reason") == "length":
            raise AIError("AI_ANSWER_TOO_LONG", str(_int(usage.get("completion_tokens"))))
        if choice.get("finish_reason") == "content_filter" or message.get("refusal"):
            raise AIError("AI_REFUSED")
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
        if not isinstance(content, str):
            raise AIError("AI_INVALID_RESPONSE", "no message content")
        return content, _int(usage.get("prompt_tokens")), _int(usage.get("completion_tokens"))

    def embed(self, texts: list[str], *, timeout: float | None = None,
              cancel: Callable[[], bool] | None = None) -> list[list[float]]:
        """One vector per text (``/embeddings``); never for a service outside the organisation."""
        if self.profile.place == profiles.EXTERNAL or not self.shares(profiles.SHARE_PASSAGES):
            raise AIError("AI_SHARING_FORBIDS")
        reply = self.http.request("POST", self._path("/embeddings"), {"model": self.model, "input": texts},
                                  timeout=timeout or self.timeout_s, cancel=cancel)
        items = reply.get("data")
        if not isinstance(items, list) or len(items) != len(texts) or not all(isinstance(x, dict) for x in items):
            raise AIError("AI_INVALID_RESPONSE", "no embeddings")
        items = sorted(items, key=lambda x: x["index"] if isinstance(x.get("index"), int) else 0)
        return _vectors([x.get("embedding") for x in items])


class OpenAIResponsesProvider(RemoteProvider):
    name = "openai_responses"
    optional = ("schema", "store")

    def body(self, system, prompt, schema, images, refused):  # type: ignore[no-untyped-def]
        content: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
        content += [{"type": "input_image", "image_url": "data:image/png;base64,"
                     + base64.b64encode(i).decode("ascii")} for i in images]
        body: dict[str, Any] = {"model": self.model, "instructions": system,
                                "input": [{"role": "user", "content": content}],
                                "max_output_tokens": self.max_answer_tokens}
        if "store" not in refused:
            body["store"] = False
        if "schema" not in refused:
            body["text"] = {"format": {"type": "json_schema", "name": "answer", "strict": False,
                                       "schema": strict_schema(schema)}}
        return body

    def read(self, reply):  # type: ignore[no-untyped-def]
        usage = reply["usage"] if isinstance(reply.get("usage"), dict) else {}
        if reply.get("status") == "incomplete":
            detail = reply.get("incomplete_details")
            reason = detail.get("reason") if isinstance(detail, dict) else ""
            raise AIError("AI_REFUSED" if reason == "content_filter" else "AI_ANSWER_TOO_LONG", str(reason))
        texts = []
        for item in reply["output"] if isinstance(reply.get("output"), list) else []:
            for part in item.get("content") or [] if isinstance(item, dict) else []:
                if isinstance(part, dict) and part.get("type") == "refusal":
                    raise AIError("AI_REFUSED")
                if isinstance(part, dict) and part.get("type") == "output_text" and isinstance(part.get("text"), str):
                    texts.append(part["text"])
        if not texts:
            raise AIError("AI_INVALID_RESPONSE", "no text")
        return "".join(texts), _int(usage.get("input_tokens")), _int(usage.get("output_tokens"))


class OllamaServerProvider(RemoteProvider):
    """Ollama's own protocol on a server of the organisation (this computer uses ``ai/ollama.py``)."""

    name = "ollama_server"
    optional = ("schema",)

    def body(self, system, prompt, schema, images, refused):  # type: ignore[no-untyped-def]
        user: dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(i).decode("ascii") for i in images]
        return {"model": self.model, "stream": False, "format": "json" if "schema" in refused else schema,
                "options": {"temperature": 0, "seed": 1, "num_ctx": self.context_tokens,
                            "num_predict": self.max_answer_tokens},
                "messages": [{"role": "system", "content": system}, user]}

    def read(self, reply):  # type: ignore[no-untyped-def]
        prompt, answer = _int(reply.get("prompt_eval_count")), _int(reply.get("eval_count"))
        if prompt and answer and prompt + answer >= self.context_tokens:
            raise AIError("AI_CONTEXT_FULL", f"{prompt}+{answer} >= {self.context_tokens}")
        if reply.get("done_reason") == "length":
            raise AIError("AI_ANSWER_TOO_LONG", str(answer))
        message = reply.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise AIError("AI_INVALID_RESPONSE", "no message content")
        return content, prompt, answer

    def read_models(self, reply: dict[str, Any]) -> tuple[ModelInfo, ...]:
        items = reply.get("models")
        return tuple(ModelInfo(name=m["name"], size_bytes=_int(m.get("size")), digest=m.get("digest"))
                     for m in (items if isinstance(items, list) else [])
                     if isinstance(m, dict) and isinstance(m.get("name"), str))

    def embed(self, texts: list[str], *, timeout: float | None = None,
              cancel: Callable[[], bool] | None = None) -> list[list[float]]:
        if self.profile.place == profiles.EXTERNAL or not self.shares(profiles.SHARE_PASSAGES):
            raise AIError("AI_SHARING_FORBIDS")
        reply = self.http.request("POST", "/api/embed", {"model": self.model, "input": texts, "truncate": True},
                                  timeout=timeout or self.timeout_s, cancel=cancel)
        vectors = reply.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise AIError("AI_INVALID_RESPONSE", "no embeddings")
        return _vectors(vectors)


def _vectors(vectors: list[Any]) -> list[list[float]]:
    if not all(isinstance(v, list) and v and all(isinstance(x, int | float) for x in v) for v in vectors):
        raise AIError("AI_INVALID_RESPONSE", "no embeddings")
    return vectors


PROTOCOLS: dict[str, type[RemoteProvider]] = {
    profiles.ANTHROPIC: AnthropicProvider, profiles.OPENAI_CHAT: OpenAIChatProvider,
    profiles.OPENAI_RESPONSES: OpenAIResponsesProvider, profiles.OLLAMA: OllamaServerProvider}


def build(profile: Profile, secret: str = "", proxy_secret: str = "") -> RemoteProvider:
    """The client of a checked profile (``profiles.usable``)."""
    if profile.protocol not in PROTOCOLS:
        raise AIError("AI_PROTOCOL_UNSUPPORTED", profile.protocol)
    if profile.auth not in AUTH:
        raise AIError("AI_AUTH_UNSUPPORTED", profile.auth)
    return PROTOCOLS[profile.protocol](profile, secret, proxy_secret)
