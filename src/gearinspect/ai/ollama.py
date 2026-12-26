"""Ollama client restricted to loopback (localhost). Configured servers use ``http_client``.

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
import re
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from .provider import AICancelled, AIError, AIProvider, AIStatus, ModelInfo
from .resources import available_memory_mb

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
MAX_RESPONSE_BYTES = 4_000_000
HEALTH_TIMEOUT_S = 3.0
MAX_ANSWER_TOKENS = 700  # 05K: num_predict; longer replies are cut and fall back (AI_ANSWER_TOO_LONG)
MEMORY_MARGIN_MB = 512  # 05K: free memory that must remain after the model is loaded
# 05K (build60): after an unload request the runtime answers at once, but the model's memory is given back
# to the system a few seconds later. A memory check in that time (the next question) saw too little free
# memory and refused (AI_LOW_MEMORY in 0.2 s). Within RELEASE_RECENT_S of an unload, a check that fails is
# repeated for at most MEMORY_SETTLE_S; the guard itself is unchanged.
MEMORY_SETTLE_S = 12.0
MEMORY_POLL_S = 0.5
RELEASE_RECENT_S = 60.0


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


# 05K: an unload request still running, per runtime and model. A new provider object is made for every
# question, so the next question must wait for it: a request that arrives while the runtime is unloading
# the model can fail (seen as AI_HTTP_ERROR after the first answer on the test PC, build58).
_PENDING_RELEASE: dict[tuple[str, int, str], threading.Thread] = {}
_PENDING_LOCK = threading.Lock()
_LAST_RELEASE: dict[tuple[str, int, str], float] = {}  # monotonic time of the last unload request
RELEASE_WAIT_S = 15.0
# Models this program loaded and has not unloaded yet. The chat and the search model take turns: when there
# is too little memory for one of them, the other one is unloaded first (cause of AI_LOW_MEMORY in build 85:
# the search model stayed loaded for two minutes while the chat model needed its memory).
_IN_USE: set[tuple[str, int, str]] = set()

# Runtime error texts that mean "not enough memory to load the model" (reported as AI_LOW_MEMORY)
_MEMORY_ERROR = re.compile(r"more system memory|out of memory|insufficient memory|not enough memory|"
                           r"unable to allocate|failed to allocate|cudaMalloc|memory.*(?:available|required)",
                           re.IGNORECASE)


# Runtime error texts about the request format: retried once with plain JSON mode and no "think"
_FORMAT_ERROR = re.compile(r"think|format|schema|grammar|json", re.IGNORECASE)


def _error_text(data: bytes) -> str:
    """The runtime's own error message ({"error": "..."}), shortened to one plain line (diagnostics)."""
    try:
        parsed = json.loads(data.decode("utf-8", "replace"))
        text = parsed.get("error") if isinstance(parsed, dict) else None
    except ValueError:
        text = None
    text = text if isinstance(text, str) else data.decode("utf-8", "replace")
    return re.sub(r"\s+", " ", text).strip()[:200]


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
        self.max_answer_tokens = MAX_ANSWER_TOKENS  # num_predict: short answers, bounded time
        self.memory_margin_mb = MEMORY_MARGIN_MB
        self.available_memory: Callable[[], float | None] = available_memory_mb
        self._installed_size: int | None = None
        self._model_window: tuple[str, int | None] | None = None  # P4: (model, its maximum context) once asked
        self.http_errors: list[str] = []  # 05K: every runtime error of this provider (diagnostics)
        self.memory_log: list[dict[str, Any]] = []  # 05K: every memory check before a call (diagnostics)
        self.calls: list[dict[str, Any]] = []  # 05K: the metrics of every chat call (diagnostics)
        self.format_fallbacks = 0  # 05K: answers requested again without the JSON schema

    # -- memory ----------------------------------------------------------------------------------
    def _loaded(self) -> bool | None:
        """Is the model in the runtime's memory now? None if unknown."""
        try:
            data = self._request("GET", "/api/ps", None, timeout=HEALTH_TIMEOUT_S)
        except AIError:
            return None
        names = {m.get("name") for m in data.get("models") or [] if isinstance(m, dict)}
        return self.model in names or f"{self.model}:latest" in names

    def check_memory(self) -> None:
        """Refuse to load the model when the computer lacks the memory (other programs would page).

        Needed: the model's size as installed plus a margin. A model already in memory is used as
        long as some memory is left. Unknown values never block. Shortly after this program asked the
        runtime to unload the model, a failing check is repeated for a few seconds (memory being given
        back); each check is recorded in ``memory_log``."""
        started = time.monotonic()
        released = self._last_release()
        others_released = False
        release_age = round(started - released, 1) if released is not None else None
        settling = release_age is not None and release_age < RELEASE_RECENT_S
        checks = 0
        while True:
            checks += 1
            free = self.available_memory()
            entry: dict[str, Any] = {"free_mb": round(free) if free is not None else None,
                                     "release_age_s": release_age, "checks": checks}
            if free is None:
                self.memory_log.append({**entry, "result": "UNKNOWN"})
                return
            loaded = self._loaded()
            entry["loaded"] = loaded
            if loaded:
                needed = self.memory_margin_mb / 2
            else:
                if self._installed_size is None:
                    try:
                        match = next((m for m in self.installed_models()
                                      if m.name in (self.model, f"{self.model}:latest")), None)
                    except AIError:
                        self.memory_log.append({**entry, "result": "UNKNOWN_SIZE"})
                        return
                    self._installed_size = match.size_bytes if match and match.size_bytes else 0
                needed = (self._installed_size / 1e6 + self.memory_margin_mb) if self._installed_size else 0.0
            entry["needed_mb"] = round(needed)
            waited = round(time.monotonic() - started, 1)
            entry["settle_wait_s"] = waited
            if free >= needed:
                self.memory_log.append({**entry, "result": "OK"})
                return
            if not others_released:
                others_released = True
                names = self._release_others()
                if names:
                    self.memory_log.append({**entry, "result": "UNLOADED_OTHER_MODEL", "models": names})
                    started, settling, release_age = time.monotonic(), True, 0.0
                    continue
            if not settling or waited >= MEMORY_SETTLE_S:
                self.memory_log.append({**entry, "result": "LOW_MEMORY"})
                detail = f"{free:.0f} MB free" + ("" if loaded else f", about {needed:.0f} MB needed")
                if settling:
                    detail += f" (after waiting {waited:.0f} s for the unloaded model's memory)"
                raise AIError("AI_LOW_MEMORY", detail)
            time.sleep(MEMORY_POLL_S)

    def _last_release(self) -> float | None:
        """Time of the last unload request to this runtime, for any model (they share the memory)."""
        times = [t for (host, port, _model), t in list(_LAST_RELEASE.items()) if (host, port) == self._key[:2]]
        return max(times, default=None)

    def _release_others(self) -> list[str]:
        """Unload the other models this program loaded in the same runtime; their names."""
        with _PENDING_LOCK:
            keys = [k for k in _IN_USE if k[:2] == self._key[:2] and k != self._key]
        for host, port, model in keys:
            other = OllamaProvider(self.endpoint, model)
            other.release(wait=True)
        return sorted(k[2] for k in keys)

    def release(self, *, wait: bool = False) -> threading.Thread | None:
        """Ask the runtime to drop the model from memory now (keep-alive 0). Errors are ignored.
        05K: sent in the background so that an answer is never held back by it (``wait`` for tests)."""
        def send() -> None:
            try:
                self._request("POST", "/api/generate", {"model": self.model, "keep_alive": 0},
                              timeout=HEALTH_TIMEOUT_S)
            except AIError:
                pass

        thread = threading.Thread(target=send, name="ai-release", daemon=True)
        with _PENDING_LOCK:
            _PENDING_RELEASE[self._key] = thread
            _LAST_RELEASE[self._key] = time.monotonic()
            _IN_USE.discard(self._key)
        thread.start()
        if wait:
            thread.join(HEALTH_TIMEOUT_S + 1)
        return thread

    @property
    def _key(self) -> tuple[str, int, str]:
        return (self.host, self.port, self.model)

    def wait_for_release(self) -> float:
        """Wait (bounded) until an earlier unload request for this model has finished; seconds waited."""
        with _PENDING_LOCK:
            thread = _PENDING_RELEASE.get(self._key)
        if thread is None or not thread.is_alive():
            return 0.0
        started = time.monotonic()
        thread.join(RELEASE_WAIT_S)
        with _PENDING_LOCK:
            if _PENDING_RELEASE.get(self._key) is thread and not thread.is_alive():
                del _PENDING_RELEASE[self._key]
        return round(time.monotonic() - started, 2)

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
            message = _error_text(outcome["data"])
            self.http_errors.append(f"{method} {path}: {outcome['status']} {message}"[:260])
            if _MEMORY_ERROR.search(message):
                raise AIError("AI_LOW_MEMORY", f"runtime: {message}")
            if outcome["status"] == 404 and "not found" in message.lower():
                raise AIError("AI_MODEL_NOT_INSTALLED", message)
            raise AIError("AI_HTTP_ERROR", f"{outcome['status']} {message}".strip())
        if len(outcome["data"]) > MAX_RESPONSE_BYTES:
            raise AIError("AI_RESPONSE_TOO_LARGE")
        try:
            parsed = json.loads(outcome["data"].decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise AIError("AI_INVALID_RESPONSE", "not JSON") from exc
        if not isinstance(parsed, dict):
            raise AIError("AI_INVALID_RESPONSE", "not an object")
        return parsed

    # -- 06C: text embeddings (knowledge search) -----------------------------------------------
    def embed(self, texts: list[str], *, timeout: float | None = None,
              cancel: Callable[[], bool] | None = None) -> list[list[float]]:
        """One vector per text from the local embedding model ``self.model`` (never a remote one)."""
        if not self.model:
            raise AIError("AI_MODEL_NOT_SET")
        if is_remote_model(self.model):
            raise AIError("AI_MODEL_REMOTE")
        self.wait_for_release()
        self.check_memory()
        with _PENDING_LOCK:
            _IN_USE.add(self._key)
        reply = self._request("POST", "/api/embed",
                              {"model": self.model, "input": texts, "truncate": True, "keep_alive": self.keep_alive},
                              timeout=timeout or self.timeout_s, cancel=cancel)
        vectors = reply.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts) or not all(
                isinstance(v, list) and v and all(isinstance(x, int | float) for x in v) for v in vectors):
            raise AIError("AI_INVALID_RESPONSE", "no embeddings")
        return vectors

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

    # -- context window (P4) ---------------------------------------------------------------------
    def model_max_context(self) -> int | None:
        """The model's own maximum context length as the runtime reports it (``/api/show``:
        ``model_info.<arch>.context_length``); None when not reported. Asked once per model."""
        if self._model_window is not None and self._model_window[0] == self.model:
            return self._model_window[1]
        found: int | None = None
        try:
            data = self._request("POST", "/api/show", {"model": self.model}, timeout=HEALTH_TIMEOUT_S)
        except AIError:
            return None  # not remembered: asked again with the next answer
        info = data.get("model_info") if isinstance(data, dict) else None
        if isinstance(info, dict):
            values = [v for k, v in info.items() if str(k).endswith(".context_length")
                      and isinstance(v, int) and not isinstance(v, bool) and v > 0]
            found = min(values) if values else None
        self._model_window = (self.model, found)
        return found

    def context_window(self) -> int:
        """The window the runtime will use: the configured size, never above the model's maximum."""
        found = self.model_max_context()
        return min(self.context_tokens, found) if found else self.context_tokens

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
        """One chat call; every call (answered or not) is added to ``calls`` for the diagnosis."""
        started, before, checks = time.monotonic(), self.last_metrics, len(self.memory_log)
        try:
            out = self._generate_json(system, prompt, schema, images=images, timeout=timeout, cancel=cancel)
        except AIError as exc:
            entry = dict(self.last_metrics) if self.last_metrics is not before else {}
            entry.update({"result": exc.code, "detail": str(exc)[:200],
                          "seconds": entry.get("seconds", round(time.monotonic() - started, 2)),
                          "memory": dict(self.memory_log[-1]) if len(self.memory_log) > checks else None})
            self.calls.append(entry)
            raise
        self.calls.append({**self.last_metrics, "result": "OK"})
        return out

    def _generate_json(self, system: str, prompt: str, schema: dict[str, Any], *,
                       images: tuple[bytes, ...] = (), timeout: float | None = None,
                       cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        if not self.model:
            raise AIError("AI_MODEL_NOT_SET")
        if is_remote_model(self.model):
            raise AIError("AI_MODEL_REMOTE")
        user: dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user["images"] = [base64.b64encode(i).decode("ascii") for i in images]
        waited = self.wait_for_release()
        try:
            self.check_memory()
        finally:
            if self.memory_log:
                self.memory_log[-1]["unload_wait_s"] = waited
        window = self.context_window()
        options: dict[str, Any] = {"temperature": 0, "seed": 1, "num_ctx": window,
                                   "num_predict": self.max_answer_tokens}
        if self.threads != "auto":
            options["num_thread"] = int(self.threads)
        body: dict[str, Any] = {
            "model": self.model, "stream": False, "format": schema, "keep_alive": self.keep_alive,
            "options": options, "think": False,  # 05K: no hidden reasoning (slow on a CPU, not shown anyway)
            "messages": [{"role": "system", "content": system}, user],
        }
        started = time.monotonic()
        format_fallback = False
        with _PENDING_LOCK:
            _IN_USE.add(self._key)
        try:
            reply = self._request("POST", "/api/chat", body, timeout=timeout or self.timeout_s, cancel=cancel)
        except AIError as exc:
            detail = str(exc).lower()
            if exc.code != "AI_HTTP_ERROR" or not (" 400" in detail or _FORMAT_ERROR.search(detail)):
                raise  # other errors are not retried (a second load attempt doubles the wait on a CPU)
            # Once more, plainer: without the thinking switch (unknown to some runtimes or models) and with
            # plain JSON mode instead of the schema (a schema the runtime cannot turn into a grammar). The
            # program checks the reply against the same rules either way.
            body.pop("think", None)
            body["format"] = "json"
            format_fallback = True
            self.format_fallbacks += 1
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
            "waited_for_unload_s": waited,
            "memory": dict(self.memory_log[-1]) if self.memory_log else None,
            "format": "json" if format_fallback else ("schema" if isinstance(schema, dict) else str(schema)),
            "format_fallback": format_fallback,
        }
        if isinstance(prompt_tokens, int) and isinstance(answer_tokens, int) \
                and prompt_tokens + answer_tokens >= window:
            # the runtime cut the input (or the answer) to fit the window: never use a reply built on
            # a truncated prompt (the system rules may be the part that was cut)
            raise AIError("AI_CONTEXT_FULL", f"{prompt_tokens}+{answer_tokens} >= {window}")
        if reply.get("done_reason") == "length":  # cut at num_predict: the JSON would be incomplete
            raise AIError("AI_ANSWER_TOO_LONG", str(answer_tokens))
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
