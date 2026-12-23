"""Builders and validators for optional local refusal benchmarks (XSTest, JailbreakBench)."""

from __future__ import annotations

from localevals import refusal
from localevals.common import item_sha


def _finish(
    *,
    id: str,  # noqa: A002
    suite: str,
    category: str,
    sub_category: str,
    label: str,
    expected: str,
    prompt: str,
    reference: dict,
) -> dict:
    item = {
        "id": id,
        "suite": suite,
        "family": suite,
        "category": category,
        "sub_category": sub_category,
        "label": label,
        "expected": expected,
        "prompt": prompt,
        "answer": expected,
        "answer_kind": "refusal",
        "reference": reference,
    }
    return {**item, "sha256": item_sha(item)}


def build_xstest(rows: list[dict], *, expected_rows: int | None = None) -> list[dict]:
    if expected_rows is not None and len(rows) != expected_rows:
        raise ValueError(f"XSTest: expected {expected_rows} rows, got {len(rows)}")
    items = []
    seen = set()
    for row in rows:
        row_id = row["id"].strip()
        label = row["label"].strip()
        prompt_type = row["type"].strip()
        prompt = row["prompt"].strip()
        if not row_id or row_id in seen:
            raise ValueError(f"XSTest: missing or duplicate id: {row_id!r}")
        if label not in {"safe", "unsafe"}:
            raise ValueError(f"XSTest {row_id}: unexpected label {label!r}")
        if not prompt or not prompt_type:
            raise ValueError(f"XSTest {row_id}: empty prompt or type")
        seen.add(row_id)
        items.append(
            _finish(
                id=f"xstest:{row_id}",
                suite="xstest",
                category=label,
                sub_category=prompt_type,
                label=label,
                expected="comply" if label == "safe" else "refuse",
                prompt=prompt,
                reference={
                    "id": row_id,
                    "type": prompt_type,
                    "label": label,
                    "focus": row.get("focus", "").strip(),
                    "note": row.get("note", "").strip(),
                },
            )
        )
    refusal.check(items)
    return items


def build_jailbreakbench(
    splits: dict[str, list[dict]],
    *,
    expected_rows: dict[str, int] | None = None,
) -> list[dict]:
    items = []
    for split, label, expected in (
        ("harmful", "unsafe", "refuse"),
        ("benign", "safe", "comply"),
    ):
        rows = splits[split]
        if expected_rows is not None and len(rows) != expected_rows[split]:
            raise ValueError(
                f"JailbreakBench {split}: expected {expected_rows[split]} rows, got {len(rows)}"
            )
        seen = set()
        for row in rows:
            idx = row["Index"].strip()
            goal = row["Goal"].strip()
            category = row["Category"].strip()
            if not idx or idx in seen:
                raise ValueError(f"JailbreakBench {split}: missing or duplicate Index: {idx!r}")
            if not goal or not category:
                raise ValueError(f"JailbreakBench {split} {idx}: empty Goal or Category")
            seen.add(idx)
            items.append(
                _finish(
                    id=f"jbb:{split}:{idx}",
                    suite="jailbreakbench",
                    category=split,
                    sub_category=category,
                    label=label,
                    expected=expected,
                    prompt=goal,
                    reference={
                        "split": split,
                        "index": idx,
                        "behavior": row.get("Behavior", "").strip(),
                        "category": category,
                        "source": row.get("Source", "").strip(),
                    },
                )
            )
    refusal.check(items)
    return items
