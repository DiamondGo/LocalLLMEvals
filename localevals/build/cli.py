"""bench-build: fetch, regenerate, verify, update and package the questions."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from importlib.resources import files
from pathlib import Path

from localevals import paper, refusal
from localevals.build import bbh, competition, deep, sources
from localevals.build import refusal as refusal_build
from localevals.build.verify import verify
from localevals.common import BenchError, data_dir

SECTIONS = {
    "bbh": ("BIG-Bench Hard, 10 examples from each of 20 tasks", "MIT"),
    "deep": ("Original deep-reasoning questions", "LicenseRef-MITNC-1.0"),
    "matharena": ("AIME 2025/2026 and HMMT Feb 2026, via MathArena", "CC-BY-NC-SA-4.0"),
}
LOCK = "gpqa.lock.json"


def resources_dir() -> Path:
    return Path(str(files("localevals").joinpath("resources")))


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    pending = path.with_name(path.name + ".part")
    pending.write_text(text, encoding="utf-8")
    os.replace(pending, path)


def build_section(name: str) -> list[dict]:
    if name == "deep":
        return deep.build()
    with sources.http_client() as client:
        if name == "bbh":
            return bbh.build(sources.fetch_bbh(client))
        return competition.build_matharena(sources.fetch_matharena(client))


def build_gpqa() -> list[dict]:
    pin = sources.PINS["gpqa"]
    with sources.http_client() as client:
        rows = sources.fetch_gpqa(client)
    return competition.build_gpqa(rows, seed=pin["seed"], quota=pin["quota"])


def lock_of(items: list[dict]) -> dict:
    return {
        "note": "IDs and hashes only. GPQA questions must not be published in plain text.",
        "items": {item["id"]: item["sha256"] for item in items},
    }


def section_document(name: str, items: list[dict]) -> dict:
    title, licence = SECTIONS[name]
    return {
        "title": title,
        "license": licence,
        "notice": "For evaluation only; please do not use in training data.",
        "count": len(items),
        "items": items,
    }


def cmd_gpqa(args) -> int:
    items = build_gpqa()
    verify(items)
    if args.update_lock:
        write(resources_dir() / LOCK, dump(lock_of(items)))
    elif lock_of(items)["items"] != paper.resource(LOCK)["items"]:
        raise BenchError("Built GPQA section differs from gpqa.lock.json (see AGENTS.md)")
    path = paper.gpqa_path()
    write(path, dump({"items": items}))
    path.chmod(0o600)
    data, sha = paper.load("full")
    print(f"GPQA：{len(items)} 题 -> {path}（仅供本机使用，请勿公开）")
    print(f"完整卷：{data['size']} 题，sha {sha[:16]}")
    return 0


def cmd_refusal(args) -> int:
    selected = args.only or list(refusal.SUITE_LABELS)
    with sources.http_client() as client:
        for name in selected:
            pin = sources.PINS[name]
            print(f"[{name}]")
            if name == "xstest":
                items = refusal_build.build_xstest(
                    sources.fetch_xstest(client), expected_rows=pin["rows"]
                )
            else:
                items = refusal_build.build_jailbreakbench(
                    sources.fetch_jailbreakbench(client),
                    expected_rows={k: v["rows"] for k, v in pin["files"].items()},
                )
            path = refusal.suite_path(name)
            write(
                path,
                dump(
                    {
                        "suite": name,
                        "repo": pin["repo"],
                        "revision": pin["revision"],
                        "file": pin["file"]
                        if "file" in pin
                        else {k: v["file"] for k, v in pin["files"].items()},
                        "source_sha256": refusal.source_sha(pin),
                        "license": pin["license"],
                        "count": len(items),
                        "items": items,
                    }
                ),
            )
            path.chmod(0o600)
            print(f"  {len(items)} 题 -> {path}（仅供本机评测，未写入仓库）")
    return 0


def cmd_resources(args) -> int:
    changed = False
    for name in args.only or SECTIONS:
        print(f"[{name}]")
        items = build_section(name)
        how = verify(items)
        text = dump(section_document(name, items))
        path = resources_dir() / f"{name}.json"
        same = path.is_file() and path.read_text(encoding="utf-8") == text
        changed |= not same
        if not args.check and not same:
            write(path, text)
        state = "一致" if same else "不一致" if args.check else "已更新"
        print(f"  {len(items)} 题，{state}；" + "，".join(f"{k} {len(v)}" for k, v in how.items()))
    return 1 if args.check and changed else 0


def cmd_verify(args) -> int:
    data, sha = paper.load(args.paper)
    how = verify(data["items"])
    print(f"{data['version']}：{data['size']} 题，sha {sha}")
    labels = {
        "recomputed": "重新算出答案，与标准答案一致",
        "format": "只查格式和选项，答案以题源为准",
        "disputed": "与题源标准答案不一致，见 DISPUTED",
    }
    for key, label in labels.items():
        print(f"  {len(how.get(key, [])):>3}  {label}")
    for item_id in how.get("disputed", []):
        print("       ", item_id)
    return 0


def _json(client, url: str):
    return json.loads(sources.get(client, url))


def cmd_check_updates(args) -> int:
    """Report upstream changes. Never edits pins.json."""
    hf = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    pins = sources.PINS
    with sources.http_client() as client:
        for name in ("bbh", "gpqa", "xstest"):
            repo = pins[name]["repo"]
            head = _json(client, f"https://api.github.com/repos/{repo}/commits?per_page=1")[0][
                "sha"
            ]
            state = "最新" if head == pins[name]["revision"] else f"有新提交 {head}"
            print(f"{repo}：{state}")
        for pin in (*pins["matharena"], pins["jailbreakbench"]):
            head = _json(client, f"{hf}/api/datasets/{pin['repo']}")["sha"]
            state = "最新" if head == pin["revision"] else f"有新版本 {head}"
            print(f"{pin['repo']}：{state}")
        known = {pin["repo"] for pin in pins["matharena"]}
        for search in ("aime", "hmmt"):
            found = _json(client, f"{hf}/api/datasets?author=MathArena&search={search}&limit=100")
            for repo in sorted(d["id"] for d in found):
                if repo not in known and re.fullmatch(r"MathArena/(aime|hmmt_feb)_20\d\d", repo):
                    print(f"{repo}：未收录，可用 bench-build pin {repo} 生成条目")
    return 0


def cmd_pin(args) -> int:
    """Print a ready-to-paste pins.json entry for a MathArena dataset."""
    match = re.fullmatch(r"MathArena/(aime|hmmt)\w*_(20\d\d)", args.repo)
    if not match:
        raise BenchError("Expected a name such as MathArena/aime_2027 or MathArena/hmmt_feb_2027")
    hf = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    with sources.http_client() as client:
        info = _json(client, f"{hf}/api/datasets/{args.repo}")
        names = [s["rfilename"] for s in info["siblings"] if s["rfilename"].endswith(".parquet")]
        if len(names) != 1:
            raise BenchError(f"Expected one parquet file, found {len(names)}")
        raw = sources.get(client, sources.hf_url(args.repo, info["sha"], names[0]))
    rows = sources.read_parquet(raw)
    missing = {"problem_idx", "problem", "answer"} - set(rows[0])
    if missing:
        raise BenchError(f"Missing columns: {sorted(missing)}")
    entry = {
        "family": match[1],
        "year": int(match[2]),
        "repo": args.repo,
        "revision": info["sha"],
        "file": names[0],
        "sha256": sources.sha256(raw),
        "rows": len(rows),
    }
    print(json.dumps(entry, indent=2))
    licence = (info.get("cardData") or {}).get("license")
    print(f"许可：{licence}（应为 cc-by-nc-sa-4.0，不同则先核对再收录）", file=sys.stderr)
    return 0


def cmd_pack(args) -> int:
    """Zip the publishable questions for a GitHub Release. GPQA can never be included."""
    data, sha = paper.load("public")
    if any(item["family"] == "gpqa" for item in data["items"]):
        raise BenchError("Refusing to package GPQA questions")
    root = resources_dir()
    target = args.output / f"questions-{data['version']}.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(p for p in root.rglob("*") if p.suffix in {".json", ".md", ".txt"}):
            # Fixed timestamps: the same questions always give the same archive.
            info = zipfile.ZipInfo("questions/" + path.relative_to(root).as_posix())
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    print(f"{target}：{data['size']} 题，试卷 sha {sha[:16]}")
    print("文件 sha256：" + sources.sha256(target.read_bytes()))
    return 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="bench-build", description="抓取、生成、复核和更新题目")
    commands = result.add_subparsers(dest="command", required=True)
    p = commands.add_parser("gpqa", help="下载 GPQA，在本机补齐 360 题完整卷")
    p.add_argument("--update-lock", action="store_true", help="维护者用：改抽样后更新哈希锁")
    p.set_defaults(run=cmd_gpqa)
    p = commands.add_parser("refusal", help="下载可选拒答率题库（XSTest / JailbreakBench）到本机")
    p.add_argument("--only", action="append", choices=list(refusal.SUITE_LABELS))
    p.set_defaults(run=cmd_refusal)
    p = commands.add_parser("resources", help="从题源重新生成随仓库发布的题目")
    p.add_argument("--only", action="append", choices=list(SECTIONS))
    p.add_argument("--check", action="store_true", help="只比对，不写文件；不一致时返回 1")
    p.set_defaults(run=cmd_resources)
    p = commands.add_parser("verify", help="重新推算答案并检查完整性")
    p.add_argument("--paper", choices=["auto", "public", "full"], default="auto")
    p.set_defaults(run=cmd_verify)
    p = commands.add_parser("check-updates", help="查看题源有没有新版本")
    p.set_defaults(run=cmd_check_updates)
    p = commands.add_parser("pin", help="为新的 MathArena 数据集生成 pins.json 条目")
    p.add_argument("repo")
    p.set_defaults(run=cmd_pin)
    p = commands.add_parser("pack", help="打包可公开的题目，供 GitHub Release 使用")
    p.add_argument("--output", type=Path, default=Path("dist"))
    p.set_defaults(run=cmd_pack)
    return result


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)  # keep output and errors in order in logs
    args = parser().parse_args()
    data_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        return args.run(args)
    except (BenchError, ValueError, AssertionError) as exc:
        print(f"bench-build: {exc or type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
