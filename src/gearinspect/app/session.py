"""Who is using the program in this session (05L revision 2, user decision 2026-12-22).

This is NOT authentication or authorisation. The name is self-reported, exactly like the
name fields it replaces, and is only written into the audit trail of new records. The shared
password is a prototype gate chosen by the user ("admin"); it protects nothing and is not a
secret. Nothing here is stored on disk: closing the program forgets the user.
"""

from __future__ import annotations

import hmac
import unicodedata
from dataclasses import dataclass

PROTOTYPE_PASSWORD = "admin"  # shared prototype password (user decision); not a security control
NAME_MAX = 60


@dataclass(frozen=True, slots=True)
class User:
    first_name: str
    last_name: str

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class LoginError(ValueError):
    """``code`` is a translation key suffix: first_missing, last_missing, name_invalid, password."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def clean_name(text: str) -> str:
    """Trimmed, single-spaced; "" when nothing usable is left."""
    return " ".join(str(text or "").split())


def _valid(name: str) -> bool:
    return len(name) <= NAME_MAX and not any(unicodedata.category(c).startswith("C") for c in name)


def check_password(password: str) -> bool:
    return hmac.compare_digest(str(password or "").encode("utf-8"), PROTOTYPE_PASSWORD.encode("utf-8"))


def make_user(first_name: str, last_name: str, password: str) -> User:
    """Validated user, or ``LoginError`` (names are checked before the password)."""
    first, last = clean_name(first_name), clean_name(last_name)
    if not first:
        raise LoginError("first_missing")
    if not last:
        raise LoginError("last_missing")
    if not (_valid(first) and _valid(last)):
        raise LoginError("name_invalid")
    if not check_password(password):
        raise LoginError("password")
    return User(first, last)


class Session:
    """The signed-in user of this process (memory only)."""

    def __init__(self) -> None:
        self._user: User | None = None
        self._listeners: list = []

    @property
    def user(self) -> User | None:
        return self._user

    def author(self) -> str:
        """Name written into new audit records; "" when nobody is signed in."""
        return self._user.full_name if self._user else ""

    def sign_in(self, user: User) -> None:
        self._user = user
        self._notify()

    def sign_out(self) -> None:
        self._user = None
        self._notify()

    def subscribe(self, callback) -> None:  # type: ignore[no-untyped-def]
        self._listeners.append(callback)

    def unsubscribe(self, callback) -> None:  # type: ignore[no-untyped-def]
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback(self._user)
            except RuntimeError:  # a listener whose window was already deleted (Qt)
                self._listeners.remove(callback)


SESSION = Session()


def author() -> str:
    return SESSION.author()
