"""Lossless JSON-compatible snapshots of domain records.

Decimals become fixed-point strings, UUIDs and enums their string values,
datetimes ISO 8601. Used for immutable analysis snapshots in the database.
"""

from __future__ import annotations

import dataclasses
import json
import types
import typing
from datetime import datetime
from decimal import Decimal
from enum import Enum
from functools import cache
from typing import Any
from uuid import UUID

from .quantities import Quantity, decimal_to_str


OMIT_NONE = {"omit_none": True}  # dataclass field metadata, see to_jsonable


def to_jsonable(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        raise TypeError("binary floats are not allowed in domain snapshots")
    if isinstance(obj, Decimal):
        return decimal_to_str(obj)
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (frozenset, set)):
        return sorted(to_jsonable(x) for x in obj)
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        # Fields added in later versions are marked OMIT_NONE: left out while unset, so
        # snapshots of older runs stay byte-identical after a decode/encode round trip.
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)
                if not (f.metadata.get("omit_none") and getattr(obj, f.name) is None)}
    raise TypeError(f"cannot serialize {type(obj).__name__}")


def to_json(obj: Any) -> str:
    return json.dumps(to_jsonable(obj), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


# --- decoding ----------------------------------------------------------------
# Typed reconstruction of snapshots, driven by the dataclass type hints, so a
# stored run can be re-evaluated (corrections) or exported exactly.


@cache
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def from_jsonable(cls: Any, data: Any) -> Any:
    """Rebuild a value of type ``cls`` from :func:`to_jsonable` output."""
    origin = typing.get_origin(cls)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(cls) if a is not type(None)]
        if data is None:
            return None
        if len(args) != 1:
            raise TypeError(f"ambiguous union {cls}")
        return from_jsonable(args[0], data)
    if origin is tuple:
        (item_type, _ellipsis) = typing.get_args(cls)
        return tuple(from_jsonable(item_type, x) for x in data)
    if origin is frozenset:
        (item_type,) = typing.get_args(cls)
        return frozenset(from_jsonable(item_type, x) for x in data)
    if cls is Any or cls in (str, bool, int):
        if cls is int and isinstance(data, bool):
            raise TypeError("bool is not int")
        return data
    if cls is Decimal:
        if not isinstance(data, str):
            raise TypeError("Decimal must be stored as text")
        return Decimal(data)
    if cls is UUID:
        return UUID(data)
    if cls is datetime:
        return datetime.fromisoformat(data)
    if isinstance(cls, type) and issubclass(cls, Enum):
        return cls(data)
    if cls is Quantity:
        return Quantity(Decimal(data["value"]), data["unit"])
    if dataclasses.is_dataclass(cls):
        hints = _hints(cls)
        kwargs = {f.name: from_jsonable(hints[f.name], data[f.name])
                  for f in dataclasses.fields(cls) if f.name in data}
        return cls(**kwargs)
    raise TypeError(f"cannot decode {cls!r}")
