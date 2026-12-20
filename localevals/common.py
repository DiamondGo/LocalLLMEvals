"""Shared helpers: safe errors, canonical hashing, data directory, redaction."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REDACTED = "[REDACTED]"


class BenchError(Exception):
    """Expected, safe-to-display error (never include raw HTTP bodies or keys)."""


def canonical(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def positive_int(value: object, label: str, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise BenchError(f"{label} must be a positive integer")
    if maximum is not None and value > maximum:
        raise BenchError(f"{label} must be <= {maximum}")
    return value


def data_dir() -> Path:
    """Runs, downloaded sources and the locally built GPQA section live here, not in the repo."""
    value = os.environ.get("LOCALEVALS_DATA")
    return Path(value).expanduser() if value else Path.home() / ".local/share/localevals"


def item_sha(item: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            [item["prompt"], item["answer"], item["answer_kind"], item["reference"]],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


class Redactor:
    """Replace known key values before anything is written to disk or printed."""

    def __init__(self, secrets: list[str] | None = None):
        self._secrets = sorted({s for s in (secrets or []) if s}, key=len, reverse=True)

    def literal(self, value: str) -> str:
        for secret in self._secrets:
            value = value.replace(secret, REDACTED)
            escaped = json.dumps(secret, ensure_ascii=True)[1:-1]
            if escaped != secret:
                value = value.replace(escaped, REDACTED)
        return value

    def payload(self, value: Any) -> Any:
        if isinstance(value, Mapping):
            return {self.literal(str(k)): self.payload(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.payload(v) for v in value]
        if isinstance(value, str):
            return self.literal(value)
        if value is None or isinstance(value, (int, float, bool)):
            return value
        return self.literal(str(value))
