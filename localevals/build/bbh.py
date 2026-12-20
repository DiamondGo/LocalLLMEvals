"""Section 1: 200 questions from 20 BIG-Bench Hard tasks (MIT), 10 per task.

To change it, edit COUNTS / CATEGORIES / TIERS / DOMAINS, add the task's sha256 to pins.json,
and give the family a check in verify.py (or list it there as upstream-gold only).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from localevals.common import item_sha

COUNTS = {
    "boolean_expressions": 10,
    "object_counting": 10,
    "navigate": 10,
    "multistep_arithmetic_two": 10,
    "tracking_shuffled_objects_three_objects": 10,
    "reasoning_about_colored_objects": 10,
    "formal_fallacies": 10,
    "tracking_shuffled_objects_five_objects": 10,
    "logical_deduction_five_objects": 10,
    "date_understanding": 10,
    "temporal_sequences": 10,
    "web_of_lies": 10,
    "geometric_shapes": 10,
    "penguins_in_a_table": 10,
    "tracking_shuffled_objects_seven_objects": 10,
    "logical_deduction_seven_objects": 10,
    "salient_translation_error_detection": 10,
    "disambiguation_qa": 10,
    "sports_understanding": 10,
    "causal_judgement": 10,
}
CATEGORIES = {
    "boolean_expressions": "math",
    "object_counting": "math",
    "multistep_arithmetic_two": "math",
    "date_understanding": "math",
    "geometric_shapes": "math",
    "penguins_in_a_table": "math",
    "reasoning_about_colored_objects": "logic",
    "navigate": "logic",
    "tracking_shuffled_objects_three_objects": "logic",
    "tracking_shuffled_objects_five_objects": "logic",
    "tracking_shuffled_objects_seven_objects": "logic",
    "formal_fallacies": "logic",
    "logical_deduction_five_objects": "logic",
    "logical_deduction_seven_objects": "logic",
    "temporal_sequences": "logic",
    "web_of_lies": "logic",
    "salient_translation_error_detection": "language",
    "disambiguation_qa": "language",
    "sports_understanding": "language",
    "causal_judgement": "language",
}
# Initial source-informed labels, not measured difficulty or official BBH tiers.
TIERS = {
    "boolean_expressions": 1,
    "object_counting": 1,
    "multistep_arithmetic_two": 1,
    "tracking_shuffled_objects_three_objects": 1,
    "reasoning_about_colored_objects": 1,
    "navigate": 2,
    "date_understanding": 2,
    "penguins_in_a_table": 2,
    "tracking_shuffled_objects_five_objects": 2,
    "disambiguation_qa": 2,
    "temporal_sequences": 3,
    "formal_fallacies": 3,
    "geometric_shapes": 3,
    "logical_deduction_five_objects": 3,
    "salient_translation_error_detection": 3,
    "logical_deduction_seven_objects": 4,
    "tracking_shuffled_objects_seven_objects": 4,
    "web_of_lies": 4,
    "sports_understanding": 2,
    "causal_judgement": 3,
}
DOMAINS = {
    "boolean_expressions": "布尔表达式",
    "object_counting": "集合计数",
    "multistep_arithmetic_two": "四则运算",
    "tracking_shuffled_objects_three_objects": "对象跟踪",
    "reasoning_about_colored_objects": "颜色与集合推理",
    "navigate": "方向跟踪",
    "date_understanding": "日期推理",
    "penguins_in_a_table": "表格推理",
    "tracking_shuffled_objects_five_objects": "对象跟踪",
    "disambiguation_qa": "指代消歧",
    "temporal_sequences": "时间推理",
    "formal_fallacies": "演绎有效性",
    "geometric_shapes": "几何路径",
    "logical_deduction_five_objects": "逻辑排序",
    "salient_translation_error_detection": "翻译差异",
    "logical_deduction_seven_objects": "逻辑排序",
    "tracking_shuffled_objects_seven_objects": "对象跟踪",
    "web_of_lies": "真假话",
    "sports_understanding": "情境常识",
    "causal_judgement": "因果判断",
}


def normalize(name: str, target: str) -> tuple[str, str]:
    if re.fullmatch(r"\([A-Z]\)", target):
        return "option", target[1]
    if target in {"True", "False", "Yes", "No"}:
        return "boolean", {"Yes": "true", "No": "false"}.get(target, target.lower())
    if target in {"valid", "invalid"}:
        return "word", target
    if target in {"yes", "no"}:
        return "boolean", target
    if re.fullmatch(r"[+-]?\d+", target):
        return "integer", target
    raise ValueError("Unreviewed answer format: " + name)


def reference(name: str, source: str, target: str, tier: int) -> dict:
    kind, value = normalize(name, target)
    result = {"answer_kind": kind, "answer": value, "tier": tier}
    if name == "boolean_expressions":
        result["expression"] = source.split(" is")[0].strip()
    elif name == "multistep_arithmetic_two":
        result["expression"] = source.rstrip(" =")
    elif name == "geometric_shapes":
        match = re.search(r'<path d="([^"]+)"/>', source)
        if not match:
            raise ValueError("Missing SVG path")
        points = []
        for command in re.findall(r"[ML]\s*([\d.]+),([\d.]+)", match[1]):
            point = tuple(float(v) for v in command)
            if not points or points[-1] != point:
                points.append(point)
        if points[0] == points[-1]:
            points = points[:-1]
        if len(points) < 2:
            raise ValueError("Expected a line or polygon")
        sides = [math.dist(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]
        result["shape"] = {
            "closed": len(points) > 2,
            "vertices": len(points),
            "side_lengths": sides,
            "edge_count": len(sides),
            "target": value,
        }
    return result


def build(cache: Path) -> list[dict]:
    """Take the first COUNTS[name] examples of each task, which must all be distinct."""
    items = []
    for name, count in COUNTS.items():
        rows = json.loads((cache / (name + ".json")).read_bytes())["examples"]
        if len({row["input"].rstrip() for row in rows[:count]}) != count:
            raise ValueError("Duplicate or missing sampled example: " + name)
        for index, row in enumerate(rows[:count]):
            prompt, target = row["input"].rstrip(), row["target"]
            item = {
                "id": f"bbh:{name}:{index}",
                "family": name,
                "category": CATEGORIES[name],
                "domain": DOMAINS[name],
                "tier": TIERS[name],
                "track": "core",
                "prompt": prompt,
                "answer": target,
                "answer_kind": normalize(name, target)[0],
                "source_index": index,
                "reference": reference(name, prompt, target, TIERS[name]),
            }
            items.append({**item, "sha256": item_sha(item)})
    return items
