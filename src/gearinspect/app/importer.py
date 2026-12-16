"""Immutable, content-addressed storage of imported originals (docs/DATABASE.md).

* Stored path is derived from the SHA-256 only: ``documents/ab/<sha256>.pdf``;
  the untrusted original file name is kept as metadata text only.
* Files are written to a staging file and atomically moved into place.
* An existing identical file is reused (file dedup is not part dedup).
* Originals are never modified or deleted by the application.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from enum import StrEnum
from pathlib import Path

MAX_FILE_BYTES = 100 * 1024 * 1024


class ImportErrorCode(StrEnum):
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    FILE_UNREADABLE = "FILE_UNREADABLE"
    STORED_FILE_MISMATCH = "STORED_FILE_MISMATCH"


class DocumentImportError(Exception):
    def __init__(self, code: ImportErrorCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else str(code))
        self.code = code


def read_source(path: Path, *, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        raise DocumentImportError(ImportErrorCode.FILE_NOT_FOUND) from None
    except OSError as exc:
        raise DocumentImportError(ImportErrorCode.FILE_UNREADABLE, type(exc).__name__) from exc
    if size > max_bytes:
        raise DocumentImportError(ImportErrorCode.FILE_TOO_LARGE, str(size))
    try:
        with path.open("rb") as fh:
            data = fh.read(max_bytes + 1)
    except OSError as exc:
        raise DocumentImportError(ImportErrorCode.FILE_UNREADABLE, type(exc).__name__) from exc
    if len(data) > max_bytes:
        raise DocumentImportError(ImportErrorCode.FILE_TOO_LARGE, str(len(data)))
    return data


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def relative_document_path(sha256: str) -> str:
    if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
        raise ValueError("invalid sha256")
    return f"documents/{sha256[:2]}/{sha256}.pdf"


class DocumentStore:
    def __init__(self, data_root: Path) -> None:
        self.root = Path(data_root)

    def path_for(self, relative: str) -> Path:
        path = (self.root / relative).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("stored path escapes the data folder")
        return path

    def store(self, data: bytes, sha256: str) -> tuple[str, bool]:
        """Store ``data`` under its hash. Returns (relative path, newly_created)."""
        relative = relative_document_path(sha256)
        final = self.path_for(relative)
        if final.exists():
            if sha256_hex(final.read_bytes()) != sha256:
                raise DocumentImportError(ImportErrorCode.STORED_FILE_MISMATCH, relative)
            return relative, False
        final.parent.mkdir(parents=True, exist_ok=True)
        staging_dir = self.root / "documents" / ".staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staging = staging_dir / f"{uuid.uuid4().hex}.part"
        try:
            with staging.open("xb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(staging, final)
        finally:
            if staging.exists():
                staging.unlink()
        return relative, True

    def discard_new(self, relative: str) -> None:
        """Remove a file created by this import when its database record failed."""
        path = self.path_for(relative)
        if path.exists():
            path.unlink()

    def read(self, relative: str) -> bytes:
        return self.path_for(relative).read_bytes()
