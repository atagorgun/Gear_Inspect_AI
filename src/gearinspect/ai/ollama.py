"""Ollama client restricted to loopback (localhost) - the only HTTP code in GearInspect.

* The endpoint must be ``http://127.0.0.1``, ``http://[::1]`` or
  ``http://localhost`` (any port); everything else is refused before a
  connection is made. The process-wide offline guard blocks other hosts too.
* Models served by a remote host (Ollama "cloud" models) are refused.
* No model is ever pulled/downloaded: only installed models are listed/used.
* Requests run in a helper thread so that cancel and timeout can abort them
  by closing the connection; the UI thread is never blocked.
"""

from __future__ import annotations

import base64
import http.client
import json
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from .provider import AICancelled, AIError, AIProvider, AIStatus, ModelInfo

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
MAX_RESPONSE_BYTES = 4_000_000
HEALTH_TIMEOUT_S = 3.0


def parse_endpoint(endpoint: str) -> tuple[str, int]:
    """(host, port) of a loopback http endpoint; AIError otherwise."""
    parts = urlsplit(endpoint.strip())
    if parts.scheme != "http":
        raise AIError("AI_ENDPOINT_NOT_LOCAL", "only http on this computer is allowed")
    host = (parts.hostname or "").lower()
    if host not in LOOPBACK_HOSTS:
        raise AIError("AI_ENDPOINT_NOT_LOCAL", "only 127.0.0.1, ::1 or localhost are allowed")
    if parts.username or parts.password or parts.path not in ("", "/") or parts.query or parts.fragment:
        raise AIError("AI_ENDPOINT_NOT_LOCAL", "endpoint must be scheme://host:port only")
    try:
        port = parts.port or 11434
    except ValueError as exc:
        raise AIError("AI_ENDPOINT_NOT_LOCAL", "invalid port") from exc
    return host, port


def is_remote_model(name: str, entry: dict[str, Any] | None = None) -> bool:
    """Ollama cloud models carry a remote host or a ``cloud`` tag; never used."""
    tag = name.rsplit(":", 1)[-1].lower() if ":" in name else ""
    if tag == "cloud" or tag.endswith("-cloud"):
        return True
    return bool(entry and (entry.get("remote_host") or entry.get("remote_model")))


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(self, endpoint: str, model: str, *, timeout_s: float = 120.0, keep_alive: str = "5m",
                 context_tokens: int = 4096, threads: str = "auto") -> None:
        self.host, self.port = parse_endpoint(endpoint)
        self.endpoint = endpoint
        self.model = model.strip()
        self.timeout_s = float(timeout_s)
        self.keep_alive = keep_alive
        self.context_tokens = int(context_tokens)
        self.threads = threads
        self.last_metrics: dict[str, Any] = {}  # token counts and durations of the last answer

    # -- HTTP --------------------------------------------------------------------------------
    def _request(self, method: str, path: str, body: dict[str, Any] | None, *, timeout: float,
                 cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        cancel = cancel or (lambda: False)
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        outcome: dict[str, Any] = {}

        def worker() -> None:
            try:
                payload = json.dumps(body).encode("utf-8") if body is not None else None
                headers = {"Content-Type": "application/json"} if payload is not None else {}
                conn.request(method, path, body=payload, headers=headers)
                response = conn.getresponse()
                data = response.read(MAX_RESPONSE_BYTES + 1)
                outcome["status"], outcome["data"] = response.status, data
            except Exception as exc:  # noqa: BLE001 - reported as a stable code below
                outcome["error"] = exc

        thread = threading.Thread(target=worker, name="gearinspect-ai-request", daemon=True)
        thread.start()
        deadline = time.monotonic() + timeout
        try:
            while thread.is_alive():
                thread.join(0.1)
                if cancel():
                    raise AICancelled
                if time.monotonic() > deadline:
                    raise AIError("AI_TIMEOUT", f"{timeout:.0f} s")
        finally:
            conn.close()  # also aborts a request still in progress
        if "error" in outcome:
            exc = outcome["error"]
            code = "AI_TIMEOUT" if isinstance(exc, TimeoutError) else "AI_UNREACHABLE"
            raise AIError(code, type(exc).__name__)
        if outcome["status"] != 200:
            raise AIError("AI_HTTP_ERROR", str(outcome["status"]))
        if len(outcome["data"]) > MAX_RESPONSE_BYTES:
            raise AIError("AI_RESPONSE_TOO_LARGE")
        try:
            parsed = json.loads(outcome["data"].decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise AIError("AI_INVALID_RESPONSE", "not JSON") from exc
        if not isinstance(parsed, dict):
            raise AIError("AI_INVALID_RESPONSE", "not an object")
        return parsed

    # -- contract -----------------------------------------------------------------------------
    def installed_models(self) -> tuple[ModelInfo, ...]:
        tags = self._request("GET", "/api/tags", None, timeout=HEALTH_TIMEOUT_S)
        models = []
        for entry in tags.get("models") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                continue
            details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
            models.append(ModelInfo(
                name=entry["name"], size_bytes=entry.get("size") if isinstance(entry.get("size"), int) else None,
                digest=entry.get("digest") if isinstance(entry.get("digest"), str) else None,
                family=details.get("family"), parameter_size=details.get("parameter_size"),
                quantization=details.get("quantization_level"),
                remote=is_remote_model(entry["name"], entry)))
        return tuple(models)

    def health(self) -> AIStatus:
        try:
            version = self._request("GET", "/api/version", None, timeout=HEALTH_TIMEOUT_S).get("version")
            models = self.installed_models()
        except AIError as exc:
            return AIStatus(False, self.name, self.endpoint, model=self.model or None, reason=exc.code)
        status = AIStatus(False, self.name, self.endpoint, str(version) if version else None,
                          self.model or None, models)
        if not self.model:
            return _with_reason(status, "AI_MODEL_NOT_SET")
        if is_remote_model(self.model):
            return _with_reason(status, "AI_MODEL_REMOTE")
        match = next((m for m in models if m.name == self.model or m.name == f"{self.model}:latest"), None)
        if match is None:
            return _with_reason(status, "AI_MODEL_NOT_INSTALLED")
        if match.remote:
            return _with_reason(status, "AI_MODEL_REMOTE")
        return AIStatus(True, self.name, self.endpoint, status.version, self.model, models)

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any], *,
                      images: tuple[bytes, ...] = (), timeout: float | None = None,
                      cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        if not self.model:
            raise AIError("AI_MODEL_NOT_SET")
        if is_remote_model(self.model):
            raise AIError("AI_MODEL_REMOTE")
        user: dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(i).decode("ascii") for i in images]
        options: dict[str, Any] = {"temperature": 0, "seed": 1, "num_ctx": self.context_tokens}
        if self.threads != "auto":
            options["num_thread"] = int(self.threads)
        body: dict[str, Any] = {
            "model": self.model, "stream": False, "format": schema, "keep_alive": self.keep_alive,
            "options": options, "think": False,  # 05K: no hidden reasoning (slow on a CPU, not shown anyway)
            "messages": [{"role": "system", "content": system}, user],
        }
        started = time.monotonic()
        try:
            reply = self._request("POST", "/api/chat", body, timeout=timeout or self.timeout_s, cancel=cancel)
        except AIError as exc:
            if exc.code != "AI_HTTP_ERROR" or str(exc) != "AI_HTTP_ERROR: 400":
                raise
            body.pop("think")  # a runtime or model without the thinking switch: same request without it
            reply = self._request("POST", "/api/chat", body,
                                  timeout=max(1.0, (timeout or self.timeout_s) - (time.monotonic() - started)),
                                  cancel=cancel)
        prompt_tokens = reply.get("prompt_eval_count")
        answer_tokens = reply.get("eval_count")
        self.last_metrics = {
            "prompt_tokens": prompt_tokens if isinstance(prompt_tokens, int) else None,
            "answer_tokens": answer_tokens if isinstance(answer_tokens, int) else None,
            "seconds": round(time.monotonic() - started, 2),
            "load_s": round(reply["load_duration"] / 1e9, 2) if isinstance(reply.get("load_duration"), int) else None,
            "answer_tokens_per_s": (round(answer_tokens / (reply["eval_duration"] / 1e9), 1)
                                    if isinstance(answer_tokens, int) and isinstance(reply.get("eval_duration"), int)
                                    and reply["eval_duration"] > 0 else None),
        }
        if isinstance(prompt_tokens, int) and isinstance(answer_tokens, int) \
                and prompt_tokens + answer_tokens >= self.context_tokens:
            # the runtime cut the input (or the answer) to fit the window: never use a reply built on
            # a truncated prompt (the system rules may be the part that was cut)
            raise AIError("AI_CONTEXT_FULL", f"{prompt_tokens}+{answer_tokens} >= {self.context_tokens}")
        message = reply.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise AIError("AI_INVALID_RESPONSE", "no message content")
        try:
            data = json.loads(content)
        except ValueError as exc:
            raise AIError("AI_INVALID_RESPONSE", "content is not JSON") from exc
        if not isinstance(data, dict):
            raise AIError("AI_INVALID_RESPONSE", "content is not a JSON object")
        return data


def _with_reason(status: AIStatus, reason: str) -> AIStatus:
    return AIStatus(False, status.provider, status.endpoint, status.version, status.model, status.models, reason)
