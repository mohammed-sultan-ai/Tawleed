"""Explicit JSON transport conversion for generated records.

Pydantic models in the engine intentionally allow arbitrary cell values. This
adapter preserves binary columns losslessly instead of assuming UTF-8.
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel

_BYTES_MARKER = "$tawleed_type"


def to_transport_data(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return to_transport_data(value.model_dump(mode="python"))
    if isinstance(value, bytes):
        return {_BYTES_MARKER: "bytes", "hex": value.hex()}
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        # Escape mappings that contain the reserved discriminator. Without this
        # envelope, a legitimate JSON cell shaped like the bytes marker could
        # be decoded as binary data during export and silently lose its value.
        if _BYTES_MARKER in value:
            return {
                _BYTES_MARKER: "mapping",
                "items": [[str(key), to_transport_data(item)] for key, item in value.items()],
            }
        return {str(key): to_transport_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_transport_data(item) for item in value]
    return value


def from_transport_data(value: Any) -> Any:
    if isinstance(value, dict):
        marker = value.get(_BYTES_MARKER)
        if marker == "bytes" and set(value) == {_BYTES_MARKER, "hex"}:
            encoded = value["hex"]
            if not isinstance(encoded, str):
                raise ValueError("قيمة BLOB مرسلة عبر API يجب أن تحتوي hex نصياً.")
            try:
                return bytes.fromhex(encoded)
            except ValueError as exc:
                raise ValueError("قيمة BLOB مرسلة عبر API تحتوي على تمثيل hex غير صالح.") from exc
        if marker == "mapping" and set(value) == {_BYTES_MARKER, "items"}:
            items = value["items"]
            if not isinstance(items, list) or any(
                not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                for pair in items
            ):
                raise ValueError("تمثيل mapping مرسل عبر API غير صالح.")
            return {key: from_transport_data(item) for key, item in items}
        return {key: from_transport_data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [from_transport_data(item) for item in value]
    return value
