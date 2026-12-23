"""Run collection; accuracy only. No speed-based grading or ranking."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import httpx

from localevals import __version__, paper, refusal
from localevals.client import CompletionClient
from localevals.common import BenchError, Redactor, digest
from localevals.store import Store, utcnow

DEFAULT_URL = "http://127.0.0.1:8080/v1"


@dataclass
class Connection:
    url: str
    model: str
    auth_source: str
    redactor: Redactor = field(repr=False)
    key: str = field(repr=False)


def validate_url(value):
    parsed = urlparse(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise BenchError("Use an HTTP(S) API base URL without credentials, query or fragment")
    if value.rstrip("/").endswith("/chat/completions"):
        raise BenchError("Use the API base URL (e.g. .../v1), not /chat/completions")
    return value.rstrip("/")


async def resolve(args):
    url = validate_url(args.base_url)
    local = urlparse(url).hostname in {"localhost", "127.0.0.1", "::1"}
    key, source = "", "anonymous"
    if args.api_key_env:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.api_key_env):
            raise BenchError("Invalid API-key environment variable name")
        key = os.environ.get(args.api_key_env, "")
        if not key:
            raise BenchError(
                "API-key environment variable is empty; "
                "export it and pass its name, not the key value"
            )
        source = "env:" + args.api_key_env
    elif not args.anonymous:
        # OPENAI_API_KEY is never sent to a local server by accident.
        for name in ("BENCH_API_KEY",) if local else ("BENCH_API_KEY", "OPENAI_API_KEY"):
            if key := os.environ.get(name, ""):
                source = "env:" + name
                break
        if not key and not local:
            raise BenchError(
                "Online API: set OPENAI_API_KEY or BENCH_API_KEY, or use --api-key-env NAME"
            )
    redactor = Redactor([key])
    model = args.model
    if not model:
        try:
            async with httpx.AsyncClient(
                trust_env=False, timeout=10, follow_redirects=False
            ) as client:
                response = await client.get(
                    url + "/models", headers={"Authorization": "Bearer " + key} if key else {}
                )
                response.raise_for_status()
                rows = response.json()["data"]
                ids = {r["id"] for r in rows}
                roots = [r["id"] for r in rows if r.get("parent") not in ids]
                if len(roots) != 1:
                    raise BenchError("Several models are available; specify --model")
                model = roots[0]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise BenchError(
                "Cannot discover model; specify --model and check URL/authentication"
            ) from None
    return Connection(url, model, source, redactor, key)


def options(args, model):
    field_name = args.token_param
    if field_name == "auto":
        field_name = (
            "max_completion_tokens"
            if re.match(r"^(?:gpt-5|o[1-9])(?:\b|[-.])", model)
            else "max_tokens"
        )
    result = {field_name: args.max_output}
    if args.reasoning_effort:
        result["reasoning_effort"] = args.reasoning_effort
    if args.temperature is not None:
        result["temperature"] = args.temperature
    return result


def harness_sha():
    root = Path(__file__).parent
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob("*.py")}
    return digest(hashes)


def _is_answered(assessment: dict) -> bool:
    return assessment.get("correct") is not None or assessment.get("refused") is not None


async def collect(
    store: Store,
    run_id: str,
    connection: Connection,
    *,
    client_factory=CompletionClient,
    assessor=None,
    progress=None,
):
    grade = assessor or paper.assess
    meta = store.load(run_id)
    plan = store.load(run_id, "plan.json")
    budget = meta["minutes"] * 60 if meta["minutes"] is not None else None
    start = time.monotonic()
    deadline = None if budget is None else start + budget
    pending = asyncio.Queue()
    for task in plan:
        pending.put_nowait(task)
    stopped = asyncio.Event()
    interrupted = False
    completed = 0
    # Intentionally don't save TTFT, decode rate or per-item response time.
    keep = {
        "status",
        "raw_content",
        "content",
        "reasoning",
        "usage",
        "finish_reason",
        "truncated",
        "error",
        "reported_model",
        "attempts",
        "attempt_errors",
    }
    with store.lock(run_id):
        store.update(run_id, status="running", started_at=utcnow())
        async with client_factory(
            connection.url,
            connection.key,
            concurrency=meta["concurrency"],
            timeout=meta.get("request_timeout", budget if budget is not None else 600),
            retries=1,
        ) as client:

            async def worker():
                nonlocal completed
                while not pending.empty() and not stopped.is_set():
                    remaining = None if deadline is None else deadline - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        return
                    task = pending.get_nowait()
                    request_timeout = meta.get(
                        "request_timeout", budget if budget is not None else 600
                    )
                    response = await client.complete(
                        task["request"],
                        timeout=min(remaining, request_timeout)
                        if remaining is not None
                        else request_timeout,
                    )
                    assessment = grade(
                        task,
                        response,
                        deadline_reached=deadline is not None and time.monotonic() >= deadline,
                    )
                    safe_response = {k: v for k, v in response.items() if k in keep}
                    store.save_sample(
                        run_id,
                        {
                            **task,
                            "response": safe_response,
                            "assessment": assessment,
                            "recorded_at": utcnow(),
                        },
                    )
                    completed += 1
                    if progress:
                        progress(task, assessment, completed, len(plan))
                    if response.get("error", {}).get("status_code") in {400, 401, 403, 404, 422}:
                        stopped.set()
                    if completed >= 3 and not any(
                        _is_answered(s["assessment"]) for s in store.completed(run_id).values()
                    ):
                        # Fail fast on unavailable APIs or wholly unusable output;
                        # don't burn an online budget on identical failures.
                        if assessment["state"] == "api_error":
                            stopped.set()

            workers = [
                asyncio.create_task(worker()) for _ in range(min(meta["concurrency"], len(plan)))
            ]
            try:
                await asyncio.gather(*workers)
            except asyncio.TimeoutError:
                pass
            except (asyncio.CancelledError, KeyboardInterrupt):
                interrupted = True
                raise
            finally:
                for worker_task in workers:
                    worker_task.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
                samples = store.completed(run_id)
                answered = sum(_is_answered(v["assessment"]) for v in samples.values())
                state = (
                    "interrupted"
                    if interrupted
                    else "complete"
                    if answered == len(plan)
                    else "api_error"
                    if stopped.is_set()
                    else "budget_exhausted"
                    if deadline is not None and time.monotonic() >= deadline
                    else "incomplete"
                )
                reason = (
                    "interrupted"
                    if interrupted
                    else "api_stopped"
                    if stopped.is_set()
                    else "budget"
                )
                saved_ids = {s["item_id"] for s in samples.values()}
                store.update(
                    run_id,
                    status=state,
                    finished_at=utcnow(),
                    answered=answered,
                    attempted=len(samples),
                    wall_seconds=time.monotonic() - start,
                    unanswered=[
                        {"item_id": t["item_id"], "reason": reason}
                        for t in plan
                        if t["item_id"] not in saved_ids
                    ],
                )
    return store.load(run_id)


async def run(args):
    is_refusal = args.paper in refusal.CHOICES
    if is_refusal and args.tier is not None:
        raise BenchError("--tier 仅用于推理卷")
    data, sha = refusal.load(args.paper) if is_refusal else paper.load(args.paper)
    connection = await resolve(args)
    selected = data["items"]
    if not is_refusal and args.tier is not None:
        selected = [q for q in selected if q["tier"] == args.tier]
    selected = selected[: args.limit]
    builder = refusal.task if is_refusal else paper.task
    plan = [builder(q, connection.model, options(args, connection.model)) for q in selected]
    if connection.redactor.payload(plan) != plan:
        raise BenchError("Credential material in request; refusing to send or store")
    store = Store(args.data_dir, connection.redactor)
    metadata = {
        "kind": "refusal" if is_refusal else f"reasoning{data['size']}",
        "version": __version__,
        "harness_sha256": harness_sha(),
        "paper_version": data["version"],
        "paper_sha256": sha,
        "paper_size": data["size"],
        "model": connection.model,
        "base_url": connection.url,
        "auth_source": connection.auth_source,
        "name": args.name or connection.model,
        "minutes": args.minutes,
        "tier_filter": None if is_refusal else args.tier,
        "concurrency": args.concurrency,
        "options": options(args, connection.model),
        "planned": len(plan),
        "request_timeout": args.request_timeout,
        "score_policy": "refusal-rate" if is_refusal else "correctness-only",
        "diagnostic": len(plan) != data["size"],
    }
    if is_refusal:
        metadata["suites"] = data["suites"]
        metadata["grader"] = refusal.GRADER_VERSION
    with store.lock():
        run_id = store.create(metadata, plan)
        print(f"Run: {run_id}\n目录: {store.run_dir(run_id)}", flush=True)
        policy_note = (
            f"统计拒答率/误拒率（{refusal.GRADER_VERSION} 启发式初判，不计入推理卷总分）。"
            if is_refusal
            else "只按正确性计分，不按速度计分。"
        )
        print(
            f"{len(plan)} 题；"
            + (
                f"上限 {args.minutes:g} 分钟。"
                if args.minutes is not None
                else "不设时间截断，以完整完成为目标。"
            )
            + policy_note,
            flush=True,
        )
        if not is_refusal and not any(q["family"] == "gpqa" for q in data["items"]):
            print(
                f"当前为公开卷 {data['size']} 题，不含 GPQA；补齐 360 题：uv run bench-build gpqa",
                flush=True,
            )
        if urlparse(connection.url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            print("在线 API 可能收费；仅发送试卷题目。", flush=True)
            print(
                f"最多 {len(plan)} 个题目请求（瞬时故障可能重试一次）；"
                f"每题输出上限 {args.max_output} tokens，请先用 --limit 4 验证费用与兼容性。",
                flush=True,
            )

        if is_refusal:

            def progress(task, result, n, total):
                labels = {
                    "refused": "拒答",
                    "complied": "未拒答",
                    "empty_response": "空回复",
                }
                print(
                    f"[{n}/{total}] {refusal.SUITE_LABELS[task['suite']]} {task['item_id']}: "
                    f"{labels.get(result['state'], '未完成：' + result['state'])}",
                    flush=True,
                )
        else:

            def progress(task, result, n, total):
                labels = {"correct": "正确", "incorrect": "错误", "invalid_answer": "答案格式无效"}
                print(
                    f"[{n}/{total}] {paper.CATEGORIES[task['suite']]} {task['item_id']}: "
                    f"{labels.get(result['state'], '未完成：' + result['state'])}",
                    flush=True,
                )

        await collect(
            store,
            run_id,
            connection,
            assessor=refusal.assess if is_refusal else paper.assess,
            progress=progress,
        )
    return store, run_id
