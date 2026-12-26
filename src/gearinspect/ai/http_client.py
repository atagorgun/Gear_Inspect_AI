"""One JSON request to a server the user configured. No other code contacts a remote server.

- Certificates are always checked (system store plus the organisation's own CA file); there is no switch.
- Redirects are never followed: the data would go to an address nobody approved.
- Proxy settings come only from the profile, never from environment variables.
- The offline guard is opened for this one host, in this one thread, while the request runs.
- Error texts never contain the key; server texts are shortened and the key is removed from them.
"""

from __future__ import annotations

import base64
import http.client
import json
import re
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from gearinspect.app import offline_guard

from .provider import AICancelled, AIError

MAX_RESPONSE_BYTES = 8_000_000
RETRY_STATUS = frozenset({429, 503, 529})
MAX_RETRIES = 2
MAX_RETRY_WAIT_S = 20.0


class HttpStatusError(AIError):
    """The server answered with an error; ``status`` and the shortened ``message`` allow a plainer retry."""

    def __init__(self, code: str, status: int, message: str) -> None:
        super().__init__(code, f"{status} {message}".strip())
        self.status, self.message = status, message


def tls_context(ca_file: str = "") -> ssl.SSLContext:
    context = ssl.create_default_context()
    if ca_file:
        try:
            context.load_verify_locations(cafile=ca_file)
        except (OSError, ssl.SSLError) as exc:
            raise AIError("AI_CA_FILE_INVALID", type(exc).__name__) from exc
        # Python 3.13 also refuses certificates without some optional extensions, which private authorities
        # often leave out. Chain, name and dates are checked as before (the behaviour of Python 3.12).
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


@dataclass
class HttpClient:
    base_url: str
    headers: dict[str, str] = field(default_factory=dict)  # includes the key; never shown
    secrets: tuple[str, ...] = ()  # texts removed from every message
    proxy: str = ""
    proxy_auth: tuple[str, str] | None = None
    ca_file: str = ""

    def scrub(self, text: str) -> str:
        for secret in self.secrets:
            if secret:
                text = text.replace(secret, "***")
        text = re.sub(r"\b(?:sk|key|pat|eyJ)[-_A-Za-z0-9.]{12,}", "***", text)  # keys a server echoes partly
        return re.sub(r"\s+", " ", text).strip()[:240]

    def _connection(self, timeout: float) -> tuple[http.client.HTTPConnection, str, tuple[str, int]]:
        """(connection, prefix of the request path, the address that is really contacted)"""
        parts = urlsplit(self.base_url)
        secure = parts.scheme == "https"
        host, port = parts.hostname or "", parts.port or (443 if secure else 80)
        if not self.proxy:
            if secure:
                return (http.client.HTTPSConnection(host, port, timeout=timeout, context=tls_context(self.ca_file)),
                        parts.path, (host, port))
            return http.client.HTTPConnection(host, port, timeout=timeout), parts.path, (host, port)
        proxy = urlsplit(self.proxy)
        via = (proxy.hostname or "", proxy.port or 8080)
        if secure:
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                *via, timeout=timeout, context=tls_context(self.ca_file))
            conn.set_tunnel(host, port, headers=self._proxy_headers())
            return conn, parts.path, via
        return http.client.HTTPConnection(*via, timeout=timeout), self.base_url, via

    def _proxy_headers(self) -> dict[str, str]:
        if not self.proxy_auth:
            return {}
        token = base64.b64encode(":".join(self.proxy_auth).encode("utf-8")).decode("ascii")
        return {"Proxy-Authorization": f"Basic {token}"}

    def request(self, method: str, path: str, body: dict[str, Any] | None, *, timeout: float,
                cancel: Callable[[], bool] | None = None) -> dict[str, Any]:
        cancel = cancel or (lambda: False)
        deadline = time.monotonic() + timeout
        attempt = 0
        while True:
            status, headers, data = self._send(method, path, body, max(0.5, deadline - time.monotonic()), timeout,
                                               cancel)
            if status not in RETRY_STATUS or attempt >= MAX_RETRIES:
                break
            wait = _retry_after(headers, 2.0 * (attempt + 1))
            if wait > MAX_RETRY_WAIT_S or time.monotonic() + wait >= deadline:
                break
            attempt += 1
            until = time.monotonic() + wait
            while time.monotonic() < until:
                if cancel():
                    raise AICancelled
                time.sleep(0.1)
        return self._parse(status, headers, data)

    def _send(self, method: str, path: str, body: dict[str, Any] | None, left: float, timeout: float,
              cancel: Callable[[], bool]) -> tuple[int, dict[str, str], bytes]:
        conn, prefix, address = self._connection(left)
        outcome: dict[str, Any] = {}

        def worker() -> None:
            try:
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
                headers = {"Accept": "application/json", "User-Agent": "GearInspect", **self.headers}
                if payload is not None:
                    headers["Content-Type"] = "application/json"
                if self.proxy and prefix.startswith("http://"):
                    headers.update(self._proxy_headers())
                with offline_guard.permitted(*address):
                    conn.request(method, prefix + path, body=payload, headers=headers)
                    response = conn.getresponse()
                    data = response.read(MAX_RESPONSE_BYTES + 1)
                outcome["reply"] = (response.status, {k.lower(): v for k, v in response.getheaders()}, data)
            except Exception as exc:  # noqa: BLE001 - reported as a stable code below
                outcome["error"] = exc

        thread = threading.Thread(target=worker, name="gearinspect-ai-remote", daemon=True)
        thread.start()
        deadline = time.monotonic() + left
        try:
            while thread.is_alive():
                thread.join(0.05)
                if cancel():
                    raise AICancelled
                if time.monotonic() > deadline:
                    raise AIError("AI_TIMEOUT", f"{timeout:.0f} s")
        finally:
            conn.close()
        if "error" in outcome:
            raise self._failure(outcome["error"], timeout)
        return outcome["reply"]

    def _failure(self, exc: Exception, timeout: float) -> AIError:
        if isinstance(exc, offline_guard.NetworkBlockedError):
            return AIError("AI_ADDRESS_BLOCKED")
        if isinstance(exc, ssl.SSLCertVerificationError):
            return AIError("AI_CERTIFICATE_INVALID", self.scrub(exc.verify_message or ""))
        if isinstance(exc, ssl.SSLError):
            return AIError("AI_TLS_FAILED", self.scrub(str(exc.reason or "")))
        if isinstance(exc, TimeoutError):
            return AIError("AI_TIMEOUT", f"{timeout:.0f} s")
        if type(exc).__name__ == "gaierror":
            return AIError("AI_HOST_NOT_FOUND", urlsplit(self.proxy or self.base_url).hostname or "")
        if isinstance(exc, OSError) and "Tunnel connection failed" in str(exc):
            return AIError("AI_PROXY_AUTH" if "407" in str(exc) else "AI_PROXY_REFUSED", self.scrub(str(exc)))
        return AIError("AI_UNREACHABLE", type(exc).__name__)

    def _parse(self, status: int, headers: dict[str, str], data: bytes) -> dict[str, Any]:
        if 300 <= status < 400:
            target = urlsplit(headers.get("location", "")).hostname or ""
            raise AIError("AI_REDIRECT_REFUSED", self.scrub(target))
        if len(data) > MAX_RESPONSE_BYTES:
            raise AIError("AI_RESPONSE_TOO_LARGE")
        web_page = "html" in headers.get("content-type", "").lower() or data.lstrip()[:1] == b"<"
        try:
            parsed = json.loads(data.decode("utf-8")) if not web_page else None
        except (UnicodeDecodeError, ValueError):
            parsed = None
        if status >= 400:
            message = "" if web_page else self.scrub(error_text(parsed, data))
            raise HttpStatusError(_status_code(status, message), status, message)
        if web_page:  # a sign-in or chat page, not a programming interface
            raise AIError("AI_WEB_PAGE")
        if not isinstance(parsed, dict):
            raise AIError("AI_INVALID_RESPONSE", "not a JSON object")
        return parsed


def error_text(parsed: Any, data: bytes) -> str:
    if isinstance(parsed, dict):
        error = parsed.get("error", parsed.get("detail", parsed.get("message")))
        if isinstance(error, dict):
            error = error.get("message") or error.get("type")
        if error:
            return error if isinstance(error, str) else json.dumps(error)
    return data[:400].decode("utf-8", "replace")


def _status_code(status: int, message: str) -> str:
    if status == 404:
        return "AI_MODEL_NOT_FOUND" if "model" in message.lower() else "AI_PATH_NOT_FOUND"
    if status in RETRY_STATUS:
        return "AI_RATE_LIMIT" if status == 429 else "AI_SERVER_BUSY"
    known = {401: "AI_KEY_REJECTED", 402: "AI_QUOTA", 403: "AI_ACCESS_DENIED", 405: "AI_PATH_NOT_FOUND",
             407: "AI_PROXY_AUTH", 413: "AI_REQUEST_TOO_LARGE"}
    return known.get(status, "AI_SERVER_ERROR" if status >= 500 else "AI_REQUEST_REFUSED")


def _retry_after(headers: dict[str, str], default: float) -> float:
    try:
        return max(0.0, float(headers.get("retry-after", default)))
    except ValueError:
        return default
