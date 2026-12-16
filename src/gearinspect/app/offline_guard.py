"""In-process network guard: GearInspect must never reach an external host.

This module is the only place that touches the ``socket`` module, and only to
BLOCK outgoing connections. Loopback (localhost) stays allowed for future
local-only components (docs/SECURITY.md); everything else raises
``NetworkBlockedError`` and is counted. It covers Python code only; it is a
safety net, not a firewall.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

_log = logging.getLogger(__name__)
_lock = threading.Lock()
# The real functions, captured once at import (before anything can wrap them).
_REAL: dict[str, Any] = dict(connect=socket.socket.connect, connect_ex=socket.socket.connect_ex,
                             create_connection=socket.create_connection, getaddrinfo=socket.getaddrinfo)
_installed = False
blocked_attempts: list[str] = []


class NetworkBlockedError(OSError):
    """An outgoing connection to a non-local host was attempted and blocked."""


def _is_local(host: Any) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip("[]").lower()
    if host in ("localhost", "", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _host_of(address: Any) -> Any:
    if isinstance(address, tuple) and address:
        return address[0]
    if isinstance(address, (str, bytes)):  # AF_UNIX path: local by definition
        return "localhost"
    return address


def _blocked(what: str) -> NetworkBlockedError:
    blocked_attempts.append(what)
    _log.error("blocked network access: %s", what)
    return NetworkBlockedError(f"network access blocked (offline application): {what}")


def install() -> None:
    """Block non-local connections for the rest of the process (idempotent)."""
    global _installed
    with _lock:
        if _installed:
            return
        _installed = True

        def guarded(name: str, original: Callable[..., Any]) -> Callable[..., Any]:
            def connect(self: socket.socket, address: Any, *args: Any, **kwargs: Any) -> Any:
                if not _is_local(_host_of(address)):
                    raise _blocked(f"{name} {address!r}")
                return original(self, address, *args, **kwargs)
            return connect

        def create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
            if not _is_local(_host_of(address)):
                raise _blocked(f"create_connection {address!r}")
            return _REAL["create_connection"](address, *args, **kwargs)

        def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
            if not _is_local(host):
                raise _blocked(f"getaddrinfo {host!r}")
            return _REAL["getaddrinfo"](host, *args, **kwargs)

        socket.socket.connect = guarded("connect", _REAL["connect"])  # type: ignore[method-assign]
        socket.socket.connect_ex = guarded("connect_ex", _REAL["connect_ex"])  # type: ignore[method-assign]
        socket.create_connection = create_connection  # type: ignore[assignment]
        socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]


def is_installed() -> bool:
    return _installed


def uninstall() -> None:
    global _installed
    with _lock:
        if not _installed:
            return
        socket.socket.connect = _REAL["connect"]  # type: ignore[method-assign]
        socket.socket.connect_ex = _REAL["connect_ex"]  # type: ignore[method-assign]
        socket.create_connection = _REAL["create_connection"]  # type: ignore[assignment]
        socket.getaddrinfo = _REAL["getaddrinfo"]  # type: ignore[assignment]
        _installed = False


@contextmanager
def guarded() -> Iterator[list[str]]:
    """Block for the duration of the block (used by tests and the self-test)."""
    was_installed = _installed
    install()
    start = len(blocked_attempts)
    attempts: list[str] = []
    try:
        yield attempts
    finally:
        attempts.extend(blocked_attempts[start:])
        if not was_installed:
            uninstall()
