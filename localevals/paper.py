"""The fixed question paper and typed final-answer comparison. Model output is never executed."""

from __future__ import annotations

import json
import re
from importlib.resources import files
from pathlib import Path

from localevals.common import BenchError, data_dir, digest, item_sha
from localevals.expression import equivalent, evaluate
from localevals.extract import boxed, separate_reasoning

PAPER_VERSION = "reasoning360-v4"
# One file per licence; GPQA is added locally because its terms forbid republishing questions.
RESOURCES = ("bbh.json", "deep.json", "matharena.json")
DEEP_TIER = 5
HARD_TIER = 6

CATEGORIES = {"logic": "逻辑推理", "math": "数学推理", "language": "语言理解"}
ANSWER_KINDS = {
    "option": "选项字母",
    "boolean": "是/否",
    "integer": "整数",
    "word": "词语",
    "expression": "数学表达式",
}


def interleave(items: list[dict]) -> list[dict]:
    """Round-robin over tiers so a partial run still samples every tier."""
    groups = {
        tier: [i for i in items if i["tier"] == tier] for tier in sorted({i["tier"] for i in items})
    }
    return [
        group[index]
        for index in range(max(map(len, groups.values()), default=0))
        for group in groups.values()
        if index < len(group)
    ]


def gpqa_path() -> Path:
    return data_dir() / "private" / "gpqa.json"


def resource(name: str) -> dict:
    return json.loads(files("localevals").joinpath("resources", name).read_bytes())


def content_sha(items: list[dict]) -> str:
    """Identity of a paper: question IDs, order and content, not file formatting."""
    return digest([[item["id"], item["sha256"]] for item in items])


def check(items: list[dict]) -> None:
    if len({i["id"] for i in items}) != len(items):
        raise BenchError("Duplicate question ID")
    for item in items:
        if item_sha(item) != item["sha256"] or item["answer_kind"] not in ANSWER_KINDS:
            raise BenchError("Question integrity check failed: " + item["id"])


def gpqa_items() -> list[dict]:
    """The locally built GPQA section, checked against the committed ID/hash lock."""
    path = gpqa_path()
    if not path.is_file():
        return []
    try:
        items = json.loads(path.read_bytes())["items"]
        built = {i["id"]: i["sha256"] for i in items}
    except (OSError, ValueError, KeyError, TypeError):
        raise BenchError("Corrupt local GPQA section; run: bench-build gpqa") from None
    if built != resource("gpqa.lock.json")["items"]:
        raise BenchError("Local GPQA section is out of date; run: bench-build gpqa")
    return items


def load(which: str = "auto") -> tuple[dict, str]:
    """Return (paper, sha). ``public`` = shipped questions only; ``full`` adds local GPQA."""
    if which not in {"auto", "public", "full"}:
        raise BenchError("Unknown paper")
    items = [item for name in RESOURCES for item in resource(name)["items"]]
    private = [] if which == "public" else gpqa_items()
    if which == "full" and not private:
        raise BenchError("完整卷缺少 GPQA 部分；先运行：uv run bench-build gpqa")
    items = interleave(items + private)
    check(items)
    version = PAPER_VERSION if private else PAPER_VERSION + "-public"
    return {"version": version, "size": len(items), "items": items}, content_sha(items)


def _unwrap_template(value: str) -> str:
    """The prompt ends with "Answer: <your final answer>" and some models keep the
    angle brackets: "<a = \\frac{7}{2}>", "<B> 12/25/1937". Take what is inside the
    leading pair; anything after it (a restated choice text) is dropped."""
    match = re.match(r"^<\s*([^<>]+?)\s*>", value)
    return match[1] if match else value


def answer_text(text: str) -> str | None:
    text, _ = separate_reasoning(text)
    text = text.replace("−", "-")
    # Some models wrap the final answer as "<answer>(D)</answer>"; the tags carry no
    # meaning, so drop them before looking for "Answer:" or a boxed value.
    text = re.sub(r"(?i)</?\s*answer\s*>", " ", text)
    matches = re.findall(r"(?:\bAnswer\b|答案)\**\s*[:：]\s*([^\r\n]*)", text, re.I)
    if matches:
        value = matches[-1]
        # "would answer:  Answer: No" -- the first "answer:" swallowed the real label.
        while nested := re.match(r"\s*\**(?:Answer|答案)\**\s*[:：]\s*(.*)$", value, re.I):
            value = nested[1]
        # "Answer: <your final answer> Answer: \frac{7\sqrt{3}}{3}" -- the prompt's
        # placeholder copied, then the real answer after a second label on the same line.
        later = re.split(r"\**(?:\bAnswer\b|答案)\**\s*[:：]\s*", value, flags=re.I)
        if len(later) > 1 and later[-1].strip():
            value = later[-1]
        # "\textbf{Answer: } 3^{2025}" leaves the closing brace of the label in front.
        value = re.sub(r"^\s*\}", "", value)
        # "Answer: \boxed{10}" -- the box is only decoration around the answer.
        if inner := boxed(value):
            value = inner[-1]
        return _unwrap_template(value.strip(" *`$").rstrip("。.")).strip(" *`$")
    boxes = boxed(text)
    if boxes:
        return boxes[-1].strip()
    return text.strip().strip("` $\n")


def integer(text: str) -> int | None:
    candidate = answer_text(text)
    if candidate is None or len(candidate) > 64:
        return None
    if "," in candidate:
        if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.0+)?", candidate):
            return None
        candidate = candidate.replace(",", "")
    if not re.fullmatch(r"[+-]?\d+(?:\.0+)?", candidate):
        return None
    return int(candidate.split(".")[0])


BOOLEAN_WORDS = {
    "true": "true",
    "yes": "true",
    "y": "true",
    "plausible": "true",
    "not plausible": "false",
    "not true": "false",
    "not false": "true",
    "false": "false",
    "no": "false",
    "n": "false",
    "implausible": "false",
}

OPTION_ENTRY = re.compile(r"^\(?([A-Z])\)\s*(.*)$")


def option_choices(prompt: str) -> dict[str, str]:
    """Read the (A)/(B)/... choice list out of a prompt so text answers can be resolved."""
    choices = {}
    for line in prompt.splitlines():
        match = OPTION_ENTRY.match(line.strip())
        if match:
            choices[match[1]] = match[2].strip()
    return choices


def option_answer(value: str, choices: dict[str, str] | None) -> str | None:
    """Accept a bare letter, a parenthesised/bracketed letter, a letter plus its text,
    or the choice text on its own."""
    cleaned = value.strip().strip("*`$").strip()
    cleaned = re.sub(r"^<\s*", "", cleaned)
    cleaned = re.sub(r"\s*>$", "", cleaned).strip()
    bare = re.fullmatch(r"\(?\s*([A-Za-z])\s*\)?", cleaned)
    if bare:
        return bare[1].upper()
    labelled = re.match(r"^\(\s*([A-Za-z])\s*\)\s*\S", cleaned)
    if labelled:
        return labelled[1].upper()
    for letter, text in (choices or {}).items():
        if text and text.rstrip(".").lower() == cleaned.rstrip(".").lower():
            return letter
    return None


BOOLEAN_LEAD = re.compile(
    r"^(not plausible|not true|not false|plausible|implausible|true|yes|false|no|y|n)\b"
)


def boolean(value: str) -> str | None:
    """Collapse yes/no/true/false to a single semantic value, ignoring case.

    Tolerates a trailing clause such as "No — it's not plausible (...)".
    """
    cleaned = value.strip().strip(".*`$").lower()
    if cleaned in BOOLEAN_WORDS:
        return BOOLEAN_WORDS[cleaned]
    match = BOOLEAN_LEAD.match(cleaned)
    return BOOLEAN_WORDS[match[1]] if match else None


def answer(task, text: str):
    kind = task["answer_kind"]
    value = answer_text(text)
    if value is None or len(value) > 256:
        return None
    if kind == "integer":
        return integer(text)
    if kind == "expression":
        # An equivalent answer is reported as the gold text: assess() compares by string,
        # and "-\dfrac{1}{21}" must not lose to "-\frac{1}{21}".
        target = str(task["answer"])
        return target if equivalent(value, target) else _expression_mismatch(value, task)
    if kind == "option":
        return option_answer(value, task.get("choices"))
    if kind == "boolean":
        resolved = boolean(value)
        if resolved is not None:
            return resolved
        # The prompt may offer "(A) Yes / (B) No"; a bare letter is still an answer.
        letter = option_answer(value, task.get("choices"))
        return boolean(task["choices"][letter]) if letter else None
    if kind == "word":
        return value.lower() if re.fullmatch(r"[a-z]+", value, re.I) else None
    raise BenchError("Unknown answer type")


def _expression_mismatch(value: str, task) -> str | None:
    """Report a wrong closed-form answer by value, so the report shows what it said."""
    got, want = evaluate(value), evaluate(str(task["answer"]))
    return f"{got} != {want}" if got is not None and want is not None else None


def gold(task):
    """Normalize a stored gold answer through the same parser used for model output."""
    kind = task["answer_kind"]
    value = str(task["answer"])
    if kind == "integer":
        return integer(f"Answer: {value}")
    if kind == "expression":
        return value
    if kind == "option":
        return option_answer(value, None)
    if kind == "boolean":
        return boolean(value)
    return value.lower()


def assess(task, response, *, deadline_reached=False):
    if response["status"] != "ok":
        return {"state": "budget" if deadline_reached else "api_error", "correct": None}
    if response.get("finish_reason") in {"length", "max_tokens"}:
        return {"state": "output_limit", "correct": None}
    if response.get("finish_reason") not in {"stop", "eos"}:
        return {"state": "no_final_answer", "correct": None}
    value = answer(task, response.get("raw_content", response.get("content", "")))
    if value is None:
        return {"state": "invalid_answer", "correct": False, "answer": None}
    expected = gold(task)
    correct = value == expected
    return {"state": "correct" if correct else "incorrect", "correct": correct, "answer": value}


def task(item, model: str, options: dict):
    return {
        "suite": item["category"],
        "item_id": item["id"],
        "sample_idx": 0,
        "question_sha256": item["sha256"],
        "family": item["family"],
        "tier": item["tier"],
        "track": item["track"],
        "answer": item["answer"],
        "answer_kind": item["answer_kind"],
        "choices": option_choices(item["prompt"]),
        "request": {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": item["prompt"]
                    + "\n\nSolve independently. You may reason as needed. "
                    "Use the answer choices when provided. End your final response with exactly: "
                    "Answer: <your final answer>",
                }
            ],
            "stream": True,
            "stream_options": {"include_usage": True},
            **options,
        },
    }
