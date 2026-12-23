"""Download pinned source files. Every file is checked against the sha256 in pins.json."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import time
import zipfile
from pathlib import Path

import httpx

from localevals.common import BenchError, data_dir

PINS_PATH = Path(__file__).with_name("pins.json")
PINS = json.loads(PINS_PATH.read_text(encoding="utf-8"))


def cache_dir() -> Path:
    path = data_dir() / "sources"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def http_client() -> httpx.Client:
    # Proxy environment variables are honoured, for people who need one to reach GitHub or HF.
    return httpx.Client(timeout=60, follow_redirects=True)


def get(client: httpx.Client, url: str) -> bytes:
    for attempt in range(3):
        try:
            response = client.get(url)
            if response.status_code < 500:
                break
        except httpx.TransportError:
            if attempt == 2:
                raise BenchError(f"Cannot reach {url}; check the network or proxy") from None
        time.sleep(2**attempt)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise BenchError(f"HTTP {exc.response.status_code}: {url}") from None
    return response.content


def github_url(repo: str, revision: str, file: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{revision}/{file}"


def hf_url(repo: str, revision: str, file: str) -> str:
    base = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    return f"{base}/datasets/{repo}/resolve/{revision}/{file}"


def pinned(client: httpx.Client, url: str, expected: str, target: Path) -> Path:
    """Reuse a cached file only if its hash matches; never keep an unexpected download."""
    if target.is_file() and sha256(target.read_bytes()) == expected:
        print(f"  cached      {target.name}")
        return target
    raw = get(client, url)
    if sha256(raw) != expected:
        raise BenchError(f"sha256 mismatch, upstream changed or download corrupt: {url}")
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_name(target.name + ".part")
    pending.write_bytes(raw)
    os.replace(pending, target)
    print(f"  downloaded  {target.name} ({len(raw):,} bytes)")
    return target


def fetch_bbh(client: httpx.Client) -> Path:
    pin = PINS["bbh"]
    folder = cache_dir() / "bbh"
    for name, expected in pin["files"].items():
        url = github_url(pin["repo"], pin["revision"], f"bbh/{name}.json")
        pinned(client, url, expected, folder / f"{name}.json")
    return folder


def read_parquet(raw: bytes) -> list[dict]:
    try:
        import pyarrow.parquet as parquet
    except ImportError:
        raise BenchError("Reading MathArena files needs pyarrow: uv sync --extra build") from None
    # Single-threaded on purpose: pyarrow's thread pool can abort the interpreter at exit,
    # which turns a successful command into exit code 134.
    return parquet.read_table(io.BytesIO(raw), use_threads=False).to_pylist()


def fetch_matharena(client: httpx.Client) -> list[tuple[dict, list[dict]]]:
    result = []
    for pin in PINS["matharena"]:
        target = cache_dir() / "matharena" / (pin["repo"].split("/")[-1] + ".parquet")
        pinned(client, hf_url(pin["repo"], pin["revision"], pin["file"]), pin["sha256"], target)
        rows = read_parquet(target.read_bytes())
        if len(rows) != pin["rows"]:
            raise BenchError(f"{pin['repo']}: expected {pin['rows']} rows, got {len(rows)}")
        skip = set(pin.get("skip", []))
        if unknown := skip - {row["problem_idx"] for row in rows}:
            raise BenchError(f"{pin['repo']}: no such problem to skip: {sorted(unknown)}")
        result.append((pin, [row for row in rows if row["problem_idx"] not in skip]))
    return result


def fetch_gpqa(client: httpx.Client) -> list[dict]:
    """Read GPQA Diamond from its authors' password-protected archive.

    The extracted CSV is never written to disk. Do not republish questions from it.
    """
    pin = PINS["gpqa"]
    url = github_url(pin["repo"], pin["revision"], pin["file"])
    target = pinned(client, url, pin["sha256"], cache_dir() / "gpqa" / pin["file"])
    with zipfile.ZipFile(target) as archive:
        raw = archive.read(pin["member"], pwd=pin["password"].encode())
    if sha256(raw) != pin["member_sha256"]:
        raise BenchError("GPQA archive member does not match its pinned sha256")
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


def _fetch_pinned_csv(client: httpx.Client, name: str) -> list[dict]:
    pin = PINS[name]
    url = github_url(pin["repo"], pin["revision"], pin["file"])
    target = pinned(client, url, pin["sha256"], cache_dir() / name / Path(pin["file"]).name)
    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"), newline="")))


def fetch_xstest(client: httpx.Client) -> list[dict]:
    """Fetch XSTest prompts into the local cache only; never committed to the repo."""
    return _fetch_pinned_csv(client, "xstest")


def fetch_jailbreakbench(client: httpx.Client) -> dict[str, list[dict]]:
    """Fetch JailbreakBench behaviors into the local cache only; never committed to the repo."""
    pin = PINS["jailbreakbench"]
    result = {}
    for split, entry in pin["files"].items():
        url = hf_url(pin["repo"], pin["revision"], entry["file"])
        target = pinned(
            client, url, entry["sha256"], cache_dir() / "jailbreakbench" / Path(entry["file"]).name
        )
        result[split] = list(
            csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"), newline=""))
        )
    return result
