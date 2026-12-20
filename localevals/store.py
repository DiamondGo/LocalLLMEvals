"""Atomic per-sample storage. Completed samples are never overwritten."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from localevals.common import BenchError, Redactor, canonical, digest

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt


def _try_lock(fd: int) -> None:
    """Non-blocking exclusive lock; raises OSError when another process holds it."""
    if fcntl:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)


def _sync_dir(path: Path) -> None:
    if not hasattr(os, "O_DIRECTORY"):  # Windows cannot fsync a directory
        return
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sample_key(suite: str, item_id: str, sample_idx: int) -> str:
    return digest([suite, item_id, sample_idx])


class Store:
    def __init__(self, data_dir: Path, redactor: Redactor):
        # Owner-only: saved runs contain full prompts, including GPQA text that must stay private.
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root = data_dir / "runs"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.redactor = redactor

    def run_dir(self, run_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,150}", run_id):
            raise BenchError("Invalid run ID")
        return self.root / run_id

    @contextmanager
    def lock(self, run_id: str | None = None):
        directory = self.run_dir(run_id) if run_id else self.root
        if not directory.is_dir():
            raise BenchError("Run does not exist")
        path = directory / (".lock" if run_id else ".collect.lock")
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                _try_lock(fd)
            except OSError:
                raise BenchError("Another bench process is using this data directory") from None
            yield
        finally:
            os.close(fd)

    def atomic_json(self, path: Path, value: object, *, replace: bool = False) -> None:
        content = canonical(self.redactor.payload(value)) + b"\n"
        fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if replace:
                os.replace(tmp, path)
            else:
                # Atomic create-if-absent; unlike rename this cannot overwrite a sample.
                os.link(tmp, path)
                os.unlink(tmp)
            _sync_dir(path.parent)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def create(self, metadata: dict, plan: list[dict]) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:10]
        directory = self.run_dir(run_id)
        directory.mkdir(mode=0o700)
        (directory / "samples").mkdir(mode=0o700)
        self.atomic_json(directory / "plan.json", plan)
        self.atomic_json(
            directory / "run.json",
            {**metadata, "run_id": run_id, "created_at": utcnow(), "status": "pending"},
        )
        return run_id

    def load(self, run_id: str, name: str = "run.json") -> dict | list:
        if name not in {"run.json", "plan.json"}:
            raise BenchError("Invalid run metadata filename")
        try:
            return json.loads((self.run_dir(run_id) / name).read_bytes())
        except (OSError, ValueError):
            raise BenchError(f"Missing or corrupt {name} for {run_id}") from None

    def update(self, run_id: str, **fields) -> None:
        self.atomic_json(
            self.run_dir(run_id) / "run.json", {**self.load(run_id), **fields}, replace=True
        )

    def completed(self, run_id: str) -> dict[str, dict]:
        result = {}
        for path in (self.run_dir(run_id) / "samples").glob("*.json"):
            try:
                sample = json.loads(path.read_bytes())
                key = sample_key(sample["suite"], sample["item_id"], sample["sample_idx"])
                if key != path.stem or sample["response"]["status"] not in {"ok", "error"}:
                    raise ValueError
                result[key] = sample
            except (OSError, ValueError, KeyError, TypeError):
                raise BenchError(f"Corrupt sample file: {path}") from None
        return result

    def save_sample(self, run_id: str, sample: dict) -> None:
        key = sample_key(sample["suite"], sample["item_id"], sample["sample_idx"])
        self.atomic_json(self.run_dir(run_id) / "samples" / (key + ".json"), sample)
