"""Recompute gold answers from the question text wherever that is possible.

``verify`` returns how each family was checked, so nobody has to take "verified" on trust:

* ``recomputed``  the answer was derived again from the prompt or the stored puzzle state
* ``format``      only the answer's type and range were checked; the gold is the upstream's
* ``disputed``    the recomputation disagrees with the upstream gold (listed in DISPUTED)
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from localevals import paper
from localevals.build import deep
from localevals.build.calc import calculate
from localevals.expression import evaluate

NUMBERS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    )
} | {"a": 1, "an": 1}
# Only categories where the list mixes in other things need a vocabulary.
NOT_INSTRUMENTS = {"stoves", "lamps"}
INSTRUMENTS = set("flute piano trombone violin accordion clarinet drum trumpet".split())

# The drawn shape is a rectangle and "rectangle" is an option, but upstream's gold is
# "trapezoid". Kept as published so that scores stay comparable across versions of this tool.
DISPUTED = {
    "bbh:geometric_shapes:2",
    "bbh:geometric_shapes:4",
    "bbh:geometric_shapes:8",
}


def boolean_expressions(prompt: str) -> str:
    return str(calculate(prompt.removesuffix(" is")))


def multistep_arithmetic_two(prompt: str) -> str:
    return str(calculate(prompt.rstrip(" =")))


def object_counting(prompt: str) -> str:
    listed, kind = re.fullmatch(r"I have (.+)\. How many (.+) do I have\?", prompt).groups()
    total = 0
    for phrase in re.split(r", and |, | and ", listed):
        number, _, noun = phrase.partition(" ")
        if kind == "musical instruments" and noun not in INSTRUMENTS:
            if noun not in NOT_INSTRUMENTS:
                raise ValueError("Unreviewed noun: " + noun)
            continue
        total += NUMBERS[number]
    return str(total)


def navigate(prompt: str) -> str:
    facing_fixed = "Always face forward" in prompt
    x = y = 0
    dx, dy = 0, 1
    body = prompt.split("starting point?", 1)[1].split("\nOptions:")[0]
    for sentence in filter(None, (s.strip() for s in body.split("."))):
        if sentence == "Always face forward":
            continue
        if sentence == "Turn around":
            dx, dy = -dx, -dy
        elif sentence == "Turn right":
            dx, dy = dy, -dx
        elif sentence == "Turn left":
            dx, dy = -dy, dx
        else:
            count, way = re.fullmatch(r"Take (\d+) steps?(?: (\w+))?", sentence).groups()
            if (way is not None) != facing_fixed:
                raise ValueError("Unreviewed navigation wording")
            step = {
                None: (dx, dy),
                "forward": (0, 1),
                "backward": (0, -1),
                "left": (-1, 0),
                "right": (1, 0),
            }[way]
            x, y = x + step[0] * int(count), y + step[1] * int(count)
    return "Yes" if (x, y) == (0, 0) else "No"


def web_of_lies(prompt: str) -> str:
    *facts, question = re.split(r"(?<=[.?]) ", prompt.removeprefix("Question: "))
    honest: dict[str, bool] = {}
    for fact in facts:
        match = re.fullmatch(r"(\w+) (?:says (\w+) )?(tells the truth|lies)\.", fact)
        name, about, claim = match.groups()
        says_true = claim == "tells the truth"
        honest[name] = says_true if about is None else honest[about] == says_true
    asked = re.fullmatch(r"Does (\w+) tell the truth\?", question)[1]
    return "Yes" if honest[asked] else "No"


def _option(prompt: str, value: str) -> str:
    matches = [k for k, v in paper.option_choices(prompt).items() if v.rstrip(".") == value]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one option {value!r}")
    return f"({matches[0]})"


def temporal_sequences(prompt: str) -> str:
    def hour(text: str) -> int:
        number, half = re.fullmatch(r"(\d+)(am|pm)", text).groups()
        return int(number) % 12 + (12 if half == "pm" else 0)

    start = hour(re.search(r"woke up at (\w+)", prompt)[1])
    end = hour(re.search(r"closed after (\w+)", prompt)[1])
    facts = prompt.split("\nOptions:")[0]
    busy = [(hour(a), hour(b)) for a, b in re.findall(r"from (\w+) to (\w+)", facts)]
    good = []
    for letter, text in paper.option_choices(prompt).items():
        a, b = map(hour, text.split(" to "))
        if a >= start and b <= end and all(b <= x or a >= y for x, y in busy):
            good.append(f"({letter})")
    if len(good) != 1:
        raise ValueError("Expected exactly one free slot")
    return good[0]


def tracking(prompt: str) -> str:
    """Replay the swaps. Names are the only capitalised words that open an assignment."""
    story, _ = prompt.split("\nOptions:")
    people = re.match(r"(.+?) are ", story)[1]
    names = re.split(r", and |, ", people)
    verb = r"(?:gets|is dancing with|is playing|has a|has|:)"
    state = {}
    setup = re.search(r": (.+?)\.\n", story + "\n", re.S)[1]
    for phrase in re.split(rf", (?:and )?(?=(?:{'|'.join(names)}) )", setup):
        name, value = re.fullmatch(rf"({'|'.join(names)}) {verb} (.+)", phrase).groups()
        state[name] = value
    if set(state) != set(names):
        raise ValueError("Unreviewed tracking setup")
    swaps = re.findall(r"(?:First|Then|Finally), (\w+) and (\w+) (?:swap|switch|trade)", story)
    if not swaps or len(swaps) != len(re.findall(r"\w+ and \w+ (?:swap|switch|trade)\b", story)):
        raise ValueError("Unreviewed swap wording")
    for left, right in swaps:
        state[left], state[right] = state[right], state[left]
    asked = re.search(r"At the end of [^,]+, (\w+) ", story)[1]
    return _option(prompt, state[asked])


def geometric_shapes(prompt: str) -> str:
    path = re.search(r'<path d="([^"]+)"/>', prompt)[1]
    points: list[tuple[float, float]] = []
    for x, y in re.findall(r"[ML]\s*([\d.]+),([\d.]+)", path):
        if not points or points[-1] != (float(x), float(y)):
            points.append((float(x), float(y)))
    if points[0] == points[-1]:
        points.pop()
    shape = {2: "line", 3: "triangle", 5: "pentagon", 6: "hexagon", 7: "heptagon", 8: "octagon"}
    if len(points) != 4:
        return _option(prompt, shape[len(points)])
    edges = [
        (q[0] - p[0], q[1] - p[1]) for p, q in zip(points, points[1:] + points[:1], strict=True)
    ]
    length = [math.hypot(*e) for e in edges]

    def near(value: float) -> bool:  # coordinates are rounded to 0.01
        return abs(value) < 0.03

    right = all(
        near((a[0] * b[0] + a[1] * b[1]) / max(math.hypot(*a), math.hypot(*b)))
        for a, b in zip(edges, edges[1:] + edges[:1], strict=True)
    )
    if right:
        return _option(prompt, "rectangle")
    if (near(length[0] - length[1]) and near(length[2] - length[3])) or (
        near(length[1] - length[2]) and near(length[3] - length[0])
    ):
        return _option(prompt, "kite")
    return _option(prompt, "trapezoid")


RECOMPUTE = {
    "boolean_expressions": boolean_expressions,
    "multistep_arithmetic_two": multistep_arithmetic_two,
    "object_counting": object_counting,
    "navigate": navigate,
    "web_of_lies": web_of_lies,
    "temporal_sequences": temporal_sequences,
    "geometric_shapes": geometric_shapes,
    "tracking_shuffled_objects_three_objects": tracking,
    "tracking_shuffled_objects_five_objects": tracking,
    "tracking_shuffled_objects_seven_objects": tracking,
}


def verify(items: list[dict]) -> dict[str, list[str]]:
    """Raise on any unexplained mismatch; return {how checked: [question IDs]}."""
    paper.check(items)
    result: dict[str, list[str]] = defaultdict(list)
    sections = defaultdict(list)
    for item in items:
        sections[item["track"]].append(item)
    for item in sections["core"]:
        function = RECOMPUTE.get(item["family"])
        if function is None:
            _format(item)
            result["format"].append(item["id"])
            continue
        value = function(item["prompt"])
        if value == item["answer"]:
            if item["id"] in DISPUTED:
                raise ValueError("No longer disputed, update DISPUTED: " + item["id"])
            result["recomputed"].append(item["id"])
        elif item["id"] in DISPUTED:
            result["disputed"].append(item["id"])
        else:
            raise ValueError(f"{item['id']}: recomputed {value}, upstream gold {item['answer']}")
    deep.verify(sections["deep"])
    for item in sections["deep"]:
        how = "format" if item["family"] == "pragmatic_inference" else "recomputed"
        result[how].append(item["id"])
    for item in sections["competition"]:
        _format(item)
        result["format"].append(item["id"])
    return dict(result)


def _format(item: dict) -> None:
    """The gold must survive the same parser used for model output."""
    task = paper.task(item, "check", {"max_tokens": 1})
    if paper.gold(task) is None or paper.answer(task, f"Answer: {item['answer']}") != paper.gold(
        task
    ):
        raise ValueError("Gold does not survive the answer parser: " + item["id"])
    if item["family"] == "aime" and not 0 <= int(item["answer"]) <= 999:
        raise ValueError("AIME gold out of range: " + item["id"])
    if item["answer_kind"] == "expression" and evaluate(item["answer"]) is None:
        raise ValueError("Unreadable expression: " + item["id"])
    if item["answer_kind"] == "option" and paper.gold(task) not in task["choices"]:
        raise ValueError("Gold is not one of the options: " + item["id"])
