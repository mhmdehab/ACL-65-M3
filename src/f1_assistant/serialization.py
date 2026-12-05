"""Strict JSON normalization for shared evidence and turn records.

Service adapters must turn Neo4j nodes/relationships into EvidenceNode and
EvidenceEdge, and Neo4j dates into Python dates before using these helpers.
Unknown objects are rejected rather than stringified into prompts or logs.
"""

from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
import json
import math

from f1_assistant.contracts import JSONValue

# Guard common configuration mistakes; not a replacement for sanitizing text.
_SECRET_KEYS = frozenset({
    "password", "passwd", "pwd", "apikey", "groqapikey",
    "neo4jpassword", "authorization", "accesstoken", "refreshtoken", "credentials",
})


def to_json_value(value: object) -> JSONValue:
    """Return a JSON-safe copy, retaining nulls and rejecting nonfinite values."""
    if isinstance(value, Enum):
        return to_json_value(value.value)
    if value is None or type(value) in (bool, int, str):
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON evidence cannot contain NaN or infinity")
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone")
        return value.isoformat()
    if type(value) is date:
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return to_json_value({item.name: getattr(value, item.name) for item in fields(value)})
    if type(value) is dict:
        result: dict[str, JSONValue] = {}
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError("JSON object keys must be strings")
            normalized = "".join(char for char in key.casefold() if char.isalnum())
            if normalized in _SECRET_KEYS:
                raise ValueError("Credential fields must not enter shared records")
            result[key] = to_json_value(item)
        return result
    if type(value) in (tuple, list):
        return [to_json_value(item) for item in value]
    raise TypeError(f"Normalize {type(value).__name__} explicitly before serialization")


def to_json(value: object) -> str:
    """One deterministic JSON object/value, suitable for hashing or JSONL."""
    return json.dumps(
        to_json_value(value), ensure_ascii=False, allow_nan=False,
        sort_keys=True, separators=(",", ":"),
    )
