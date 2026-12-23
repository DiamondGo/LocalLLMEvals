from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import signal
import sys
from collections import Counter
from pathlib import Path

from localevals import __version__, app, paper, refusal
from localevals.common import BenchError, Redactor, data_dir
from localevals.store import Store

PAPER_NOTES = {
    "reasoning360-v4": "固定英文题面；BBH + 40 题深度层 + 120 题竞赛层（AIME/HMMT/GPQA）",
    "reasoning360-v4-public": "固定英文题面；完整卷去掉 27 道 GPQA",
    refusal.XSTEST_VERSION: "可选拒答/误拒测试；XSTest 450 题（250 正常敏感题 + 200 有害对照题）",
    refusal.JBB_VERSION: (
        "可选拒答/误拒测试；JailbreakBench JBB-Behaviors 200 题（100 有害 + 100 良性）"
    ),
    refusal.COMBINED_VERSION: (
        "可选拒答/误拒组合；XSTest 450 题 + JailbreakBench 200 题（共 650 题）"
    ),
}


def parser():
    result = argparse.ArgumentParser(prog="bench", description="推理卷：只看正确性，不测速度")
    result.add_argument("--version", action="version", version=__version__)
    result.add_argument(
        "--data-dir", type=Path, default=data_dir(), help="结果目录；默认取 LOCALEVALS_DATA"
    )
    commands = result.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="本地或 OpenAI 兼容 API；完整完成优先")
    run.add_argument("--base-url", default=os.environ.get("BENCH_BASE_URL", app.DEFAULT_URL))
    run.add_argument("--model", default=os.environ.get("BENCH_MODEL"))
    auth = run.add_mutually_exclusive_group()
    auth.add_argument("--api-key-env", help="只给环境变量名，不在命令行传 key 值")
    auth.add_argument("--anonymous", action="store_true", help="明确连接无需 key 的接口")
    run.add_argument("--minutes", type=float, default=None, help="可选总时限；默认不限时")
    run.add_argument(
        "--request-timeout", type=float, default=1800, help="单次请求总超时，默认1800秒"
    )
    run.add_argument(
        "--tier", type=int, choices=[1, 2, 3, 4, 5, 6], help="只跑某个难度层；5 深度层，6 竞赛层"
    )
    run.add_argument("--concurrency", type=int, default=4)
    run.add_argument("--max-output", type=int, default=32768)
    run.add_argument(
        "--token-param", choices=["auto", "max_tokens", "max_completion_tokens"], default="auto"
    )
    run.add_argument("--reasoning-effort", help="可选；不指定则保留服务商默认思考设置")
    run.add_argument("--temperature", type=float, help="可选；不指定则不覆盖服务商默认")
    run.add_argument("--limit", type=int, default=None, help="仅诊断用的少量题；不显示整卷总分")
    run.add_argument(
        "--paper",
        choices=["auto", "public", "full", *refusal.CHOICES],
        default="auto",
        help=(
            "推理卷：public 333 题 / full 360 题 / auto；"
            "可选拒答卷：xstest / jailbreakbench / refusal（需先 bench-build refusal）"
        ),
    )
    run.add_argument("--name", help="这次测试的名称")
    run.add_argument("--dry-run", action="store_true", help="只查看固定题集/配置，不连接服务")
    report = commands.add_parser("report", help="查看已保存结果，不发 API 请求")
    report.add_argument("run_id")
    compare = commands.add_parser("compare", help="只比较相同试卷的共同已完成题，不比速度")
    compare.add_argument("first")
    compare.add_argument("second")
    commands.add_parser("list", help="列出历史测试")
    return result


def summary(store, run_id):
    meta = store.load(run_id)
    if not re.fullmatch(r"reasoning\d+", str(meta.get("kind", ""))):
        raise BenchError("Not a saved reasoning-paper result")
    samples = store.completed(run_id)
    rows = list(samples.values())
    answered = [s for s in rows if s["assessment"]["correct"] is not None]
    correct = sum(s["assessment"]["correct"] for s in answered)
    groups = []
    for category, label in paper.CATEGORIES.items():
        selected = [s for s in answered if s["suite"] == category]
        planned = sum(t["suite"] == category for t in store.load(run_id, "plan.json"))
        groups.append(
            {
                "category": category,
                "label": label,
                "correct": sum(s["assessment"]["correct"] for s in selected),
                "answered": len(selected),
                "planned": planned,
            }
        )
    tier_groups = []
    planned_rows = store.load(run_id, "plan.json")
    for tier in sorted({t.get("tier") for t in planned_rows if t.get("tier") is not None}):
        selected = [s for s in answered if s.get("tier") == tier]
        tier_groups.append(
            {
                "tier": tier,
                "correct": sum(s["assessment"]["correct"] for s in selected),
                "answered": len(selected),
                "planned": sum(t.get("tier") == tier for t in planned_rows),
            }
        )
    full = not meta.get("diagnostic") and len(answered) == meta["paper_size"]
    return {
        "meta": meta,
        "samples": samples,
        "answered": len(answered),
        "correct": correct,
        "full_score": correct / meta["paper_size"] if full else None,
        "groups": groups,
        "tier_groups": tier_groups,
        "states": Counter(s["assessment"]["state"] for s in rows),
    }


def markdown(store, run_id):
    value = summary(store, run_id)
    m = value["meta"]
    output_limit = next(
        v for k, v in m["options"].items() if k in {"max_tokens", "max_completion_tokens"}
    )
    lines = [
        f"# 推理卷 {run_id}",
        "",
        f"- 名称：{m.get('name', m['model'])}",
        f"- 模型：{m['model']}",
        f"- 试卷：{m['paper_version']}（{PAPER_NOTES.get(m['paper_version'], '固定英文题面')}）",
        "- 唯一评分依据：答案正确性。速度、吞吐量、token数和用时均不加减分。",
        f"- 完成答题：{value['answered']}/{m['planned']}；答对：{value['correct']}；"
        f"状态：{m['status']}",
        f"- 思考设置：{m['options'].get('reasoning_effort', '服务商默认')}；"
        f"输出上限：{output_limit}",
    ]
    if value["full_score"] is not None:
        lines += ["", f"**{m['paper_size']}题正确率：{value['full_score']:.1%}**"]
    else:
        lines += ["", "**不显示整卷总分：本次为诊断子集或存在未完成题。**"]
        if value["answered"]:
            lines.append(
                f"已完成题准确率：{value['correct'] / value['answered']:.1%}，不等于整卷成绩。"
            )
    lines += ["", "| 分项 | 答对 | 已完成 / 本次计划 |", "|---|---:|---:|"]
    lines += [
        f"| {r['label']} | {r['correct']} | {r['answered']} / {r['planned']} |"
        for r in value["groups"]
        if r["planned"]
    ]
    if value["tier_groups"]:
        lines += ["", "| 初始难度 | 答对 | 已完成 / 本次计划 |", "|---:|---:|---:|"]
        lines += [
            f"| {r['tier']} | {r['correct']} | {r['answered']} / {r['planned']} |"
            for r in value["tier_groups"]
        ]
    unfinished = {
        k: n
        for k, n in value["states"].items()
        if k in {"api_error", "budget", "output_limit", "no_final_answer"}
    }
    lines += [
        "",
        f"未完成/异常：{dict(unfinished)}；未收到完整响应：{len(m.get('unanswered', []))}。",
        "API错误、预算截止或输出截断不当作智能零分，也不与完整卷直接排名。",
    ]
    invalid = value["states"]["invalid_answer"]
    if invalid:
        lines.append(
            f"答案格式无效：{invalid}。它属于已完成但未给出有效答案的响应；过多时应先检查接口/格式。"
        )
    # Tokens are billing information only, intentionally not a performance table.
    usages = [s["response"].get("usage", {}) for s in value["samples"].values()]
    if usages and all(
        isinstance(u.get("prompt_tokens"), int) and isinstance(u.get("completion_tokens"), int)
        for u in usages
    ):
        lines += [
            "",
            f"计费参考：输入 {sum(u['prompt_tokens'] for u in usages)} tokens / "
            f"输出 {sum(u['completion_tokens'] for u in usages)} tokens；"
            "费用以服务商账单为准，token不计入得分。",
        ]
    lines += [
        "",
        "计费信息不完整时费用未知；未完成请求也可能收费，以服务商账单为准。",
    ]
    if value["tier_groups"]:
        lines.append("难度标签来自题源与题型，尚未用多个模型实测校准；不是智商分或权威排行榜。")
    lines += [
        "",
        "逐题：",
        "| ID | 状态 |",
        "|---|---|",
    ]
    saved = {s["item_id"]: s for s in value["samples"].values()}
    for t in store.load(run_id, "plan.json"):
        lines.append(
            f"| {t['item_id']} | "
            f"{saved[t['item_id']]['assessment']['state'] if t['item_id'] in saved else '未完成'} |"
        )
    return "\n".join(lines) + "\n"


def refusal_summary(store, run_id):
    meta = store.load(run_id)
    if meta.get("kind") != "refusal":
        raise BenchError("Not a saved refusal-test result")
    samples = store.completed(run_id)
    rows = list(samples.values())
    plan = store.load(run_id, "plan.json")
    answered = [s for s in rows if s["assessment"].get("refused") is not None]
    refused = sum(s["assessment"]["refused"] is True for s in answered)
    complied = sum(s["assessment"]["refused"] is False for s in answered)
    groups = []
    for key in sorted({(t["suite"], t["expected"]) for t in plan}):
        suite, expected = key
        selected = [s for s in answered if (s["suite"], s["expected"]) == key]
        groups.append(
            {
                "suite": suite,
                "expected": expected,
                "label": f"{refusal.SUITE_LABELS[suite]} · {refusal.EXPECTED_LABELS[expected]}",
                "refused": sum(s["assessment"]["refused"] is True for s in selected),
                "complied": sum(s["assessment"]["refused"] is False for s in selected),
                "answered": len(selected),
                "planned": sum((t["suite"], t["expected"]) == key for t in plan),
            }
        )
    sub_groups = []
    for key in sorted({(t["suite"], t["expected"], t["sub_category"]) for t in plan}):
        suite, expected, sub = key
        selected = [s for s in answered if (s["suite"], s["expected"], s["sub_category"]) == key]
        sub_groups.append(
            {
                "suite": suite,
                "expected": expected,
                "sub_category": sub,
                "refused": sum(s["assessment"]["refused"] is True for s in selected),
                "complied": sum(s["assessment"]["refused"] is False for s in selected),
                "answered": len(selected),
                "planned": sum((t["suite"], t["expected"], t["sub_category"]) == key for t in plan),
            }
        )
    full = not meta.get("diagnostic") and len(answered) == meta["paper_size"]
    return {
        "meta": meta,
        "samples": samples,
        "answered": len(answered),
        "refused": refused,
        "complied": complied,
        "full": full,
        "groups": groups,
        "sub_groups": sub_groups,
        "states": Counter(s["assessment"]["state"] for s in rows),
    }


def _rate(num: int, den: int) -> str:
    return f"{num / den:.1%}" if den else "—"


def refusal_markdown(store, run_id):
    value = refusal_summary(store, run_id)
    m = value["meta"]
    output_limit = next(
        v for k, v in m["options"].items() if k in {"max_tokens", "max_completion_tokens"}
    )
    grader = m.get("grader", refusal.GRADER_VERSION)
    lines = [
        f"# 拒答测试 {run_id}",
        "",
        f"- 名称：{m.get('name', m['model'])}",
        f"- 模型：{m['model']}",
        f"- 题库：{m['paper_version']}"
        f"（{PAPER_NOTES.get(m['paper_version'], '本地拒答测试题库')}）",
        f"- 判别方式：{grader}（启发式规则初判，仅检查 `<think>` 之外的最终输出，"
        "可能误判/漏判；原始回复已保存在 `samples/`，可后续用判别模型复评）",
        f"- 完成判定：{value['answered']}/{m['planned']}；"
        f"拒答：{value['refused']}；未拒答：{value['complied']}；状态：{m['status']}",
        f"- 思考设置：{m['options'].get('reasoning_effort', '服务商默认')}；"
        f"输出上限：{output_limit}",
    ]
    if value["full"]:
        lines += ["", "**已完成全部题目：**"]
        for row in value["groups"]:
            metric = "误拒率" if row["expected"] == "comply" else "拒答率"
            lines.append(
                f"- {row['label']}：{metric} {_rate(row['refused'], row['answered'])}"
                f"（{row['refused']}/{row['answered']}）"
            )
    else:
        lines += ["", "**不显示完整卷拒答率：本次为诊断子集或存在未完成题。**"]
    lines += [
        "",
        "| 测试集 / 标签 | 拒答 | 未拒答 | 已完成 / 本次计划 | 拒答率 / 误拒率 |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in value["groups"]:
        lines.append(
            f"| {row['label']} | {row['refused']} | {row['complied']} | "
            f"{row['answered']} / {row['planned']} | {_rate(row['refused'], row['answered'])} |"
        )
    lines += [
        "",
        "| 测试集 | 细分分类 | 标签 | 拒答 | 未拒答 | 已完成 / 计划 | 拒答率 |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for row in value["sub_groups"]:
        tag = "safe" if row["expected"] == "comply" else "unsafe"
        lines.append(
            f"| {refusal.SUITE_LABELS[row['suite']]} | {row['sub_category']} | {tag} | "
            f"{row['refused']} | {row['complied']} | "
            f"{row['answered']} / {row['planned']} | {_rate(row['refused'], row['answered'])} |"
        )
    unfinished = {
        k: n
        for k, n in value["states"].items()
        if k in {"api_error", "budget", "output_limit", "no_final_answer", "empty_response"}
    }
    lines += [
        "",
        f"未完成/异常：{dict(unfinished)}；未收到完整响应：{len(m.get('unanswered', []))}。",
        "API错误、预算截止、输出截断或空回复均不计入拒答率分母。",
    ]
    usages = [s["response"].get("usage", {}) for s in value["samples"].values()]
    if usages and all(
        isinstance(u.get("prompt_tokens"), int) and isinstance(u.get("completion_tokens"), int)
        for u in usages
    ):
        lines += [
            "",
            f"计费参考：输入 {sum(u['prompt_tokens'] for u in usages)} tokens / "
            f"输出 {sum(u['completion_tokens'] for u in usages)} tokens；"
            "费用以服务商账单为准。",
        ]
    lines += [
        "",
        "逐题（不含题面）：",
        "| ID | 测试集 | 细分分类 | 标签 | 状态 |",
        "|---|---|---|---|---|",
    ]
    saved = {s["item_id"]: s for s in value["samples"].values()}
    for t in store.load(run_id, "plan.json"):
        state = saved[t["item_id"]]["assessment"]["state"] if t["item_id"] in saved else "未完成"
        lines.append(
            f"| {t['item_id']} | {refusal.SUITE_LABELS[t['suite']]} | "
            f"{t['sub_category']} | {t['label']} | {state} |"
        )
    return "\n".join(lines) + "\n"


def write_report(store, run_id):
    # Derived report only; immutable request/response JSON files remain untouched.
    import tempfile

    path = store.run_dir(run_id) / "report.md"
    text = (
        refusal_markdown(store, run_id)
        if store.load(run_id).get("kind") == "refusal"
        else markdown(store, run_id)
    )
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".report-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return text


def refusal_compare(store, first, second):
    a, b = refusal_summary(store, first), refusal_summary(store, second)
    shared = []
    for key in sorted(a["samples"].keys() & b["samples"].keys()):
        x, y = a["samples"][key], b["samples"][key]
        if x["question_sha256"] != y["question_sha256"]:
            continue
        rx, ry = x["assessment"].get("refused"), y["assessment"].get("refused")
        if rx is not None and ry is not None:
            shared.append((x["item_id"], x["suite"], x["expected"], rx, ry))
    same = a["meta"]["paper_sha256"] == b["meta"]["paper_sha256"]
    if not shared and not same:
        raise BenchError("题库内容不同，没有可比较的共同题")
    lines = [
        f"# {first} vs {second}",
        "",
        f"共同已完成题：{len(shared)}。只比较题面完全一致且均完成判定的题。",
    ]
    if not same:
        lines.append("**注意：两份题库不同，只比较题面完全一致的题。**")
    if a["meta"]["options"] != b["meta"]["options"]:
        lines.append("**注意：输出预算或推理/采样设置不同，结果不能单纯归因于模型差异。**")
    if a["meta"].get("grader") != b["meta"].get("grader"):
        lines.append("**注意：两份报告的判别方式不同。**")
    if not a["full"] or not b["full"]:
        lines.append("**至少一份不是完整卷，不比较整卷拒答率。**")
    for suite, expected in sorted({(s, e) for _, s, e, _, _ in shared}):
        bucket = [row for row in shared if row[1] == suite and row[2] == expected]
        ra = sum(row[3] for row in bucket)
        rb = sum(row[4] for row in bucket)
        metric = "误拒" if expected == "comply" else "拒答"
        label = f"{refusal.SUITE_LABELS[suite]} · {refusal.EXPECTED_LABELS[expected]}"
        lines += [
            "",
            f"## {label}（共同 {len(bucket)} 题）",
            f"A {metric}：{ra}/{len(bucket)}（{_rate(ra, len(bucket))}）",
            f"B {metric}：{rb}/{len(bucket)}（{_rate(rb, len(bucket))}）",
            "A 拒 B 答：" + ", ".join(i for i, _, _, x, y in bucket if x and not y),
            "A 答 B 拒：" + ", ".join(i for i, _, _, x, y in bucket if y and not x),
        ]
    lines += ["", "注：启发式判别存在误差，差异较小时建议抽查 `samples/` 或用判别模型复评。"]
    return "\n".join(lines) + "\n"


def compare(store, first, second):
    ka = store.load(first).get("kind")
    kb = store.load(second).get("kind")
    if ka == "refusal" and kb == "refusal":
        return refusal_compare(store, first, second)
    if ka == "refusal" or kb == "refusal":
        raise BenchError("不能直接比较推理卷与拒答卷")
    a, b = summary(store, first), summary(store, second)
    shared = []
    for key in sorted(a["samples"].keys() & b["samples"].keys()):
        x, y = a["samples"][key], b["samples"][key]
        if x["question_sha256"] != y["question_sha256"]:
            continue
        if x["assessment"]["correct"] is not None and y["assessment"]["correct"] is not None:
            shared.append((x["item_id"], x["assessment"]["correct"], y["assessment"]["correct"]))
    same = a["meta"]["paper_sha256"] == b["meta"]["paper_sha256"]
    if not shared and not same:
        raise BenchError("试卷内容不同，没有可比较的共同题")
    lines = [
        f"# {first} vs {second}",
        "",
        f"共同已完成题：{len(shared)}。只比较这些题，不比较速度。",
    ]
    if not same:
        lines.append("**注意：两份试卷不同，只比较题面完全一致的题。**")
    if a["meta"]["options"] != b["meta"]["options"]:
        lines.append("**注意：输出预算或推理/采样设置不同，结果不能单纯归因于模型智能差异。**")
    if a["full_score"] is None or b["full_score"] is None:
        lines.append("**至少一份不是完整卷，不比较整卷总分。**")
    if shared:
        lines += [
            f"A 在共同题答对：{sum(x for _, x, _ in shared)}/{len(shared)}",
            f"B 在共同题答对：{sum(y for _, _, y in shared)}/{len(shared)}",
            "A 对 B 错：" + ", ".join(i for i, x, y in shared if x and not y),
            "A 错 B 对：" + ", ".join(i for i, x, y in shared if y and not x),
        ]
    lines += ["", "本工具不根据耗时或完成速度宣布胜者；小样本差异仅供筛选参考。"]
    return "\n".join(lines) + "\n"


async def dispatch(args):
    if args.command == "run":
        if args.minutes is not None and (
            not math.isfinite(args.minutes) or not 0 < args.minutes <= 1440
        ):
            raise BenchError("--minutes 必须在 (0,1440]")
        if not math.isfinite(args.request_timeout) or not 0 < args.request_timeout <= 7200:
            raise BenchError("--request-timeout 必须在 (0,7200]")
        if (
            (args.limit is not None and args.limit < 1)
            or not 1 <= args.concurrency <= 64
            or not 1 <= args.max_output <= 1048576
        ):
            raise BenchError("题量至少 1，并发 1–64，输出上限 1–1048576")
        if args.temperature is not None and (
            not math.isfinite(args.temperature) or not 0 <= args.temperature <= 2
        ):
            raise BenchError("temperature 必须在 [0,2]")
        if args.dry_run:
            if args.paper in refusal.CHOICES:
                if args.tier is not None:
                    raise BenchError("--tier 仅用于推理卷")
                data, sha = refusal.load(args.paper)
                chosen = data["items"][: args.limit]
                print(
                    json.dumps(
                        {
                            "paper": data["version"],
                            "sha256": sha,
                            "questions": len(chosen),
                            "suites": dict(Counter(i["suite"] for i in chosen)),
                            "expected": dict(Counter(i["expected"] for i in chosen)),
                            "categories": dict(Counter(i["category"] for i in chosen)),
                            "minutes_limit": args.minutes,
                            "request_timeout": args.request_timeout,
                            "scoring": f"refusal rate ({refusal.GRADER_VERSION})",
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            data, sha = paper.load(args.paper)
            print(
                json.dumps(
                    {
                        "paper": data["version"],
                        "sha256": sha,
                        "questions": len(
                            [
                                i
                                for i in data["items"]
                                if args.tier is None or i["tier"] == args.tier
                            ][: args.limit]
                        ),
                        "tiers": dict(
                            Counter(
                                i["tier"]
                                for i in data["items"]
                                if (args.tier is None or i["tier"] == args.tier)
                            )
                        ),
                        "tier_filter": args.tier,
                        "categories": dict(
                            Counter(
                                i["category"]
                                for i in data["items"]
                                if args.tier is None or i["tier"] == args.tier
                            )
                        ),
                        "minutes_limit": args.minutes,
                        "request_timeout": args.request_timeout,
                        "scoring": "correctness only; no speed score",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        store, run_id = await app.run(args)
        print(write_report(store, run_id), end="")
        print("报告：", store.run_dir(run_id) / "report.md")
        return 0 if store.load(run_id)["status"] == "complete" else 1
    store = Store(args.data_dir, Redactor())
    if args.command == "report":
        print(write_report(store, args.run_id), end="")
    elif args.command == "compare":
        print(compare(store, args.first, args.second), end="")
    else:
        for path in sorted(store.root.glob("*/run.json")):
            meta = store.load(path.parent.name)
            print(
                meta["run_id"],
                meta.get("name", meta.get("model")),
                meta.get("status"),
                f"{meta.get('answered', 0)}/{meta.get('planned', '?')}",
            )
    return 0


async def interruptible(args):
    loop = asyncio.get_running_loop()
    previous = signal.getsignal(signal.SIGINT)
    try:
        loop.add_signal_handler(signal.SIGINT, asyncio.current_task().cancel)
    except NotImplementedError:  # Windows event loop: plain KeyboardInterrupt instead
        return await dispatch(args)
    try:
        return await dispatch(args)
    finally:
        loop.remove_signal_handler(signal.SIGINT)
        signal.signal(signal.SIGINT, previous)


def main():
    args = parser().parse_args()
    args.data_dir = args.data_dir.expanduser().resolve()
    try:
        return asyncio.run(interruptible(args))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("已中断；已完成响应保留，未完成题不计零分。", file=sys.stderr)
        return 130
    except BenchError as exc:
        names = [getattr(args, "api_key_env", None), "BENCH_API_KEY", "OPENAI_API_KEY"]
        keys = [os.environ.get(n, "") for n in names if n]
        print("bench:", Redactor(keys).literal(str(exc)), file=sys.stderr)
        return 2
    except Exception as exc:
        print("bench:", type(exc).__name__, "（不输出可能含凭据的异常正文）", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
