"""Section 3: AIME + HMMT (MathArena) and GPQA Diamond.

AIME and HMMT are shipped in resources/matharena.json. GPQA is only ever built on the user's
own machine; the repository holds nothing but its question IDs and hashes (gpqa.lock.json).
"""

from __future__ import annotations

import hashlib
import random
from collections import defaultdict

from localevals.common import digest, item_sha
from localevals.expression import evaluate
from localevals.paper import HARD_TIER

DOMAINS = {"aime": "AIME 竞赛题", "hmmt": "HMMT 竞赛题", "gpqa": "GPQA 专家题"}


def _finish(
    *,
    id,
    family,
    category,
    kind,
    index,
    prompt,
    answer,
    reference,
    source,  # noqa: A002
) -> dict:
    item = {
        "id": id,
        "family": family,
        "category": category,
        "domain": DOMAINS[family],
        "tier": HARD_TIER,
        "track": "competition",
        "prompt": prompt,
        "answer": answer,
        "answer_kind": kind,
        "source_index": index,
        "reference": {
            **reference,
            "answer_kind": kind,
            "answer": answer,
            "tier": HARD_TIER,
            "source": source,
        },
    }
    return {**item, "sha256": item_sha(item)}


def build_matharena(datasets: list[tuple[dict, list[dict]]]) -> list[dict]:
    """``datasets`` is (pin, rows) in pins.json order. Question numbers continue across years,
    so append new years after the existing ones to keep old IDs stable."""
    items = []
    counters: dict[str, int] = defaultdict(int)
    for pin, rows in datasets:
        family, year = pin["family"], pin["year"]
        if family not in {"aime", "hmmt"}:
            raise ValueError("Unreviewed MathArena family: " + family)
        # String order ("1", "10", "11", ..., "2") is what version 4 of the paper used.
        for row in sorted(rows, key=lambda r: str(r["problem_idx"])):
            index = counters[family]
            counters[family] += 1
            answer = row["answer"]
            if family == "aime":
                if type(answer) is not int or not 0 <= answer <= 999:
                    raise ValueError("AIME gold must be an integer in 0..999")
                kind, answer, suffix = (
                    "integer",
                    str(answer),
                    "The answer is an integer from 0 to 999.",
                )
                reference = {"year": year, "grader": "exact_int"}
            else:
                kind, answer, suffix = "expression", str(answer).strip(), "Give the exact value."
                value = evaluate(answer)
                if value is None:
                    raise ValueError(
                        f"{pin['repo']} problem {row['problem_idx']}: "
                        f"HMMT gold is not readable: {answer}"
                    )
                reference = {"year": year, "grader": "math_equiv", "value": str(value)}
            items.append(
                _finish(
                    id=f"hard:{family}:{year}/{index + 1}",
                    family=family,
                    category="math",
                    kind=kind,
                    index=index,
                    prompt=f"{row['problem']}\n\n{suffix}",
                    answer=answer,
                    reference=reference,
                    source={"suite": family, "group": str(year)},
                )
            )
    return items


def build_gpqa(rows: list[dict], *, seed: int, quota: dict[str, int]) -> list[dict]:
    """Stratified sample with per-question choice shuffling (upstream lists the gold first)."""
    pools: dict[str, dict[str, tuple[str, list[str]]]] = defaultdict(dict)
    for row in rows:
        choices = [row["Correct Answer"]] + [row[f"Incorrect Answer {i}"] for i in (1, 2, 3)]
        body = {"question": row["Question"], "choices": choices, "answer": 0}
        pools[row["High-level domain"]]["gpqa:" + digest(body)[:12]] = (row["Question"], choices)
    rng = random.Random(seed)
    items = []
    for domain, count in quota.items():
        for key in rng.sample(sorted(pools[domain]), count):
            question, choices = pools[domain][key]
            order = list(range(len(choices)))
            random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)).shuffle(order)
            letter = "ABCD"[order.index(0)]
            options = "\n".join(
                f"({name}) {choices[i]}" for name, i in zip("ABCD", order, strict=True)
            )
            items.append(
                _finish(
                    id="hard:gpqa:" + key,
                    family="gpqa",
                    category="logic",
                    kind="option",
                    index=len(items),
                    prompt=f"{question}\nOptions:\n{options}",
                    answer=f"({letter})",
                    reference={
                        "domain": domain,
                        "grader": "mc",
                        "shuffled": True,
                        "gold_letter": letter,
                    },
                    source={"suite": "gpqa", "id": key},
                )
            )
    return items
