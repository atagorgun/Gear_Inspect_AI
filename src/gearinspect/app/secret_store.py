"""API keys, kept by Windows Credential Manager (per Windows user, encrypted by the system). No Qt.

A key is never written to the settings, the database, a log, an export or a backup. Where the credential
manager is not available (other systems, or it refuses) a key is held in memory until the program closes.
Each key remembers the server it was given for: it is not handed out for another address, so a changed or
restored profile cannot send it elsewhere.
"""

from __future__ import annotations

import ctypes
import json
import sys
from typing import Any

PREFIX = "GearInspectAI/"
MAX_BLOB = 2560  # CRED_MAX_CREDENTIAL_BLOB_SIZE

_session: dict[str, str] = {}


class SecretError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Filetime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


class _Credential(ctypes.Structure):
    _fields_ = [("Flags", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TargetName", ctypes.c_wchar_p),
                ("Comment", ctypes.c_wchar_p), ("LastWritten", _Filetime),
                ("CredentialBlobSize", ctypes.c_uint32), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                ("Persist", ctypes.c_uint32), ("AttributeCount", ctypes.c_uint32), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", ctypes.c_wchar_p), ("UserName", ctypes.c_wchar_p)]


_GENERIC, _LOCAL_MACHINE = 1, 2


def _api() -> Any:
    if sys.platform != "win32":
        return None
    dll = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer = ctypes.POINTER(_Credential)
    dll.CredWriteW.argtypes, dll.CredWriteW.restype = [pointer, ctypes.c_uint32], ctypes.c_int
    dll.CredReadW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(pointer)]
    dll.CredReadW.restype = ctypes.c_int
    dll.CredDeleteW.argtypes, dll.CredDeleteW.restype = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32], \
        ctypes.c_int
    dll.CredFree.argtypes, dll.CredFree.restype = [ctypes.c_void_p], None
    return dll


def persistent() -> bool:
    """Are keys remembered after the program closes?"""
    return sys.platform == "win32"


def save(name: str, secret: str, *, host: str) -> bool:
    """Keep ``secret`` for ``host``. Returns whether it is remembered after the program closes."""
    secret = secret.strip()
    if not secret or any(ord(c) < 32 or ord(c) == 127 for c in secret):
        raise SecretError("SECRET_INVALID")
    text = json.dumps({"host": host.lower(), "secret": secret}, ensure_ascii=False)
    blob = text.encode("utf-8")
    dll = _api()
    if dll is not None:
        if len(blob) > MAX_BLOB:
            raise SecretError("SECRET_TOO_LONG")
        cred = _Credential(Type=_GENERIC, TargetName=PREFIX + name, CredentialBlobSize=len(blob),
                           CredentialBlob=ctypes.cast(ctypes.create_string_buffer(blob, len(blob)),
                                                      ctypes.POINTER(ctypes.c_char)),
                           Persist=_LOCAL_MACHINE, UserName="GearInspectAI")
        if dll.CredWriteW(ctypes.byref(cred), 0):
            _session.pop(name, None)
            return True
    _session[name] = text
    return False


def _read(name: str) -> str | None:
    if name in _session:
        return _session[name]
    dll = _api()
    if dll is None:
        return None
    found = ctypes.POINTER(_Credential)()
    if not dll.CredReadW(PREFIX + name, _GENERIC, 0, ctypes.byref(found)):
        return None
    try:
        size = found.contents.CredentialBlobSize
        return ctypes.string_at(found.contents.CredentialBlob, size).decode("utf-8", "replace")
    finally:
        dll.CredFree(found)


def load(name: str, *, host: str) -> str | None:
    """The key, or None when there is none. SecretError when it was given for another server."""
    text = _read(name)
    if text is None:
        return None
    try:
        data = json.loads(text)
        owner, secret = data["host"], data["secret"]
    except (ValueError, KeyError, TypeError):
        return None
    if owner != host.lower():
        raise SecretError("SECRET_FOR_OTHER_HOST")
    return secret


def exists(name: str) -> bool:
    return _read(name) is not None


def delete(name: str) -> None:
    _session.pop(name, None)
    dll = _api()
    if dll is not None:
        dll.CredDeleteW(PREFIX + name, _GENERIC, 0)
