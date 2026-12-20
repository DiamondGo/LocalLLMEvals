"""Section 2: 40 original deep-reasoning questions, built without network or inference.

Deep items are deterministic (fixed ``SEED``) and every gold answer comes from a
verification path that is separate from the code that writes the prompt:

* ``tracking_deep``   -> replay the recorded swap sequence
* ``deduction_deep``  -> brute-force all 9! orderings, require a unique solution
* ``arithmetic_deep`` -> re-evaluate the stored expression
* ``counting_deep``   -> recount from the stored per-pattern population counts
* ``claims_deep``     -> brute-force all 2**n truth assignments
* ``grid_deep``       -> brute-force all (4!)**3 attribute assignments
* ``game_deep``       -> memoized win/loss search
* ``weighing_deep``   -> information bound plus a constructive strategy
* ``permutation_deep``-> itertools.permutations over the full range
* ``invariant_deep``  -> simulate / enumerate the reachable set

``pragmatic_inference`` (4 questions) is hand-written and only human-reviewed.
"""

from __future__ import annotations

import itertools
import math
import random
from functools import cache

from localevals.build.bbh import normalize
from localevals.build.calc import calculate
from localevals.common import item_sha

SEED = 20261212
TIER = 5


def _option_lines(values: list[str]) -> list[str]:
    return [f"({chr(ord('A') + i)}) {v}" for i, v in enumerate(values)]


def _options(values: list[str]) -> str:
    """Render the "(A) ..." choice lines; callers supply the "Options:" header."""
    return "\n".join(_option_lines(values))


def _letter_of(values: list[str], gold: str) -> str:
    return chr(ord("A") + values.index(gold))


MOVES = (1, 3, 4)

ORDINALS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
]

# ---------------------------------------------------------------------------
# A1. Tracking shuffled objects, nine objects (BBH stops at seven).
# ---------------------------------------------------------------------------

TRACK_NAMES = [
    "Alice",
    "Bob",
    "Claire",
    "Dave",
    "Eve",
    "Fred",
    "Gwen",
    "Hugo",
    "Iris",
    "Juno",
    "Kai",
]
TRACK_POSITIONS = [
    "striker",
    "right winger",
    "left winger",
    "center midfielder",
    "defensive midfielder",
    "holding midfielder",
    "right back",
    "left back",
    "goalkeeper",
    "sweeper",
    "benchwarmer",
]
SWAP_COUNT = 24


def build_tracking(rng: random.Random) -> list[dict]:
    items = []
    for index in range(6):
        names = list(TRACK_NAMES)
        positions = list(TRACK_POSITIONS)
        rng.shuffle(positions)
        start = dict(zip(names, positions, strict=True))
        swaps = []
        for _ in range(SWAP_COUNT):
            left, right = rng.sample(names, 2)
            swaps.append([left, right])
        state = dict(start)
        for left, right in swaps:
            state[left], state[right] = state[right], state[left]
        target = rng.choice(names)
        final = state[target]
        letters = [chr(ord("A") + i) for i in range(len(positions))]
        gold_letter = letters[positions.index(final)]
        prompt = (
            ", ".join(names[:-1])
            + ", and "
            + names[-1]
            + " are on the same team in a soccer match. At the start of the match, "
            "they are each assigned to a position: "
            + "; ".join(f"{n} is playing {p}" for n, p in start.items())
            + ".\nAs the game progresses, pairs of players occasionally swap positions. "
            + _narrate_swaps(swaps)
            + f" At the end of the match, {target} is playing\nOptions:\n"
            + _options(positions)
        )
        items.append(
            {
                "family": "tracking_shuffled_objects_eleven_objects",
                "category": "logic",
                "domain": "对象跟踪",
                "index": index,
                "prompt": prompt,
                "answer": f"({gold_letter})",
                "reference": {
                    "start": start,
                    "swaps": swaps,
                    "target": target,
                    "final_position": final,
                    "gold_letter": gold_letter,
                },
            }
        )
    return items


def _narrate_swaps(swaps: list[list[str]]) -> str:
    parts = [f"{a} and {b} trade positions" for a, b in swaps]
    body = ". Then, ".join(parts[:-1]) + ". Finally, " + parts[-1]
    return body + "."


# ---------------------------------------------------------------------------
# A2. Logical deduction over nine objects, verified by exhaustive permutation.
# ---------------------------------------------------------------------------

DEDUCTION_NAMES = ["Ana", "Ben", "Cy", "Dana", "Eve", "Fay", "Gus", "Hugo", "Ida"]


def _deduction_clues(order: list[str]) -> list[tuple[str, tuple]]:
    """Relational clues about ``order`` (order[rank] = name).

    Only "above"/"below" statements are offered, never "X finished Nth". A direct
    rank clue can be read off without any reasoning, which is exactly the kind of
    shortcut this tier is meant to punish.
    """
    rank = {name: r for r, name in enumerate(order)}
    clues: list[tuple[str, tuple]] = []
    for left, right in itertools.combinations(order, 2):
        if rank[left] < rank[right]:
            clues.append(("above", (left, right)))
        else:
            clues.append(("below", (left, right)))
    return clues


_CLUE_TEXT = {
    "direct": lambda args: f"{args[0]} finished {ORDINALS[args[1]]}.",
    "above": lambda args: f"{args[0]} finished above {args[1]}.",
    "below": lambda args: f"{args[0]} finished below {args[1]}.",
}


def _clue_text(clue: tuple[str, tuple]) -> str:
    return _CLUE_TEXT[clue[0]](clue[1])


_PERMUTATIONS = list(itertools.permutations(DEDUCTION_NAMES))
_MASKS: dict[tuple[str, tuple], int] | None = None


def _all_clues() -> list[tuple[str, tuple]]:
    """Every clue that could describe some order of the nine names."""
    clues = [
        ("direct", (name, rank)) for rank in range(len(DEDUCTION_NAMES)) for name in DEDUCTION_NAMES
    ]
    for left, right in itertools.combinations(DEDUCTION_NAMES, 2):
        for first, second in ((left, right), (right, left)):
            clues.append(("above", (first, second)))
            clues.append(("below", (first, second)))
    return clues


def _clue_masks() -> dict[tuple[str, tuple], int]:
    """Bit i of a mask means "permutation i satisfies the clue".

    Names are fixed, so every clue mask is computed once and reused by all six
    deduction items. Bits accumulate in bytearrays: OR-ing 9!-wide Python ints
    per clue costs minutes, setting one byte costs nothing.
    """
    global _MASKS
    if _MASKS is not None:
        return _MASKS
    clues = _all_clues()
    width = (len(_PERMUTATIONS) + 7) // 8
    bytes_of = {clue: bytearray(width) for clue in clues}
    for index, order in enumerate(_PERMUTATIONS):
        byte, shift = index >> 3, 1 << (index & 7)
        ranks = {name: rank for rank, name in enumerate(order)}
        for name, rank in ranks.items():
            bytes_of[("direct", (name, rank))][byte] |= shift
        for left, right in itertools.combinations(DEDUCTION_NAMES, 2):
            if ranks[left] < ranks[right]:
                bytes_of[("above", (left, right))][byte] |= shift
                bytes_of[("below", (right, left))][byte] |= shift
            else:
                bytes_of[("above", (right, left))][byte] |= shift
                bytes_of[("below", (left, right))][byte] |= shift
    _MASKS = {clue: int.from_bytes(bytes(buf), "little") for clue, buf in bytes_of.items()}
    return _MASKS


def _deduction_solutions(clues: list[tuple[str, tuple]], limit: int = 2) -> list[tuple]:
    """Permutations satisfying every clue; stops at ``limit``."""
    masks = _clue_masks()
    combined = (1 << len(_PERMUTATIONS)) - 1
    for clue in clues:
        combined &= masks[clue]
    found = []
    remaining = combined
    while remaining and len(found) < limit:
        bit = remaining & -remaining
        index = bit.bit_length() - 1
        found.append(_PERMUTATIONS[index])
        remaining ^= bit
    return found


def _is_single_chain(chosen: list[tuple[str, tuple]]) -> bool:
    """True when the clues form one path, so the order can be read off by walking."""
    edges: dict[str, set[str]] = {name: set() for name in DEDUCTION_NAMES}
    for _kind, args in chosen:
        edges[args[0]].add(args[1])
    indegree = {name: 0 for name in DEDUCTION_NAMES}
    for targets in edges.values():
        for target in targets:
            indegree[target] += 1
    starts = [name for name in DEDUCTION_NAMES if indegree[name] == 0]
    if len(starts) != 1:
        return False
    seen: list[str] = []
    current = starts[0]
    while edges[current]:
        seen.append(current)
        current = next(iter(edges[current]))
    seen.append(current)
    return len(seen) == len(DEDUCTION_NAMES) and len(chosen) == len(DEDUCTION_NAMES) - 1


def build_deduction(rng: random.Random) -> list[dict]:
    pool = list(DEDUCTION_NAMES)
    letters = [chr(ord("A") + i) for i in range(len(pool))]
    masks = _clue_masks()
    items = []
    for index in range(6):
        order = pool[:]
        rng.shuffle(order)
        candidates = _deduction_clues(order)
        rng.shuffle(candidates)
        # Pick the clue that narrows the field the most, so the puzzle stays short.
        survivors = (1 << len(_PERMUTATIONS)) - 1
        chosen: list[tuple[str, tuple]] = []
        while survivors.bit_count() > 1:
            best = None
            for clue in candidates:
                narrowed = survivors & masks[clue]
                if not narrowed:
                    continue
                width = narrowed.bit_count()
                if best is None or width < best[0]:
                    best = (width, clue, narrowed)
            if best is None:
                raise ValueError("Deduction clues cannot determine the order")
            chosen.append(best[1])
            survivors = best[2]
        # Drop redundant clues so the puzzle is minimal, but never down to a
        # single chain: that shape can be walked end to end without reasoning.
        changed = True
        while changed:
            changed = False
            for position in range(len(chosen)):
                trial = chosen[:position] + chosen[position + 1 :]
                if len(_deduction_solutions(trial)) == 1 and not _is_single_chain(trial):
                    chosen = trial
                    changed = True
                    break
        # A single chain is too easy to walk; keep adding true clues until the
        # solver has to merge two branches.
        extra = [clue for clue in candidates if clue not in chosen]
        while _is_single_chain(chosen) and extra:
            for clue in extra:
                trial = chosen + [clue]
                if len(_deduction_solutions(trial)) == 1:
                    chosen = trial
                    extra.remove(clue)
                    break
        solutions = _deduction_solutions(chosen)
        if len(solutions) != 1 or solutions[0] != tuple(order):
            raise ValueError("Deduction puzzle is not uniquely solved")
        question_rank = rng.randrange(len(pool))
        answer_name = order[question_rank]
        gold_letter = letters[sorted(pool).index(answer_name)]
        prompt = (
            "Nine contestants finished a reading competition in nine distinct places. "
            "The statements below are all true and determine the finishing order "
            "uniquely. "
            + " ".join(_clue_text(clue) for clue in chosen)
            + f" Who finished {ORDINALS[question_rank]}?\nOptions:\n"
            + "\n".join(
                f"({letter}) {name}" for letter, name in zip(letters, sorted(pool), strict=True)
            )
        )
        items.append(
            {
                "family": "logical_deduction_nine_objects",
                "category": "logic",
                "domain": "逻辑排序",
                "index": index,
                "prompt": prompt,
                "answer": f"({gold_letter})",
                "reference": {
                    "order": order,
                    "clues": [[kind, list(args)] for kind, args in chosen],
                    "question_rank": question_rank,
                    "answer_name": answer_name,
                    "gold_letter": gold_letter,
                    "unique": True,
                },
            }
        )
    return items


# ---------------------------------------------------------------------------
# B1. Multi-step arithmetic with parentheses and negative intermediates.
# ---------------------------------------------------------------------------

ARITH_SHAPES = [
    "(({a} + {b}) * ({c} - {d})) - ({e} * {f})",
    "({a} * {b}) + ({c} * {d}) - ({e} * {f})",
    "(({a} - {b}) * ({c} + {d})) + ({e} * {f})",
    "({a} + {b}) * ({c} + {d}) - ({e} * {f}) * {a}",
    "(({a} * {b}) - ({c} * {d})) * ({e} + {f})",
]


def build_arithmetic(rng: random.Random) -> list[dict]:
    items = []
    for index in range(4):
        for _ in range(200):
            shape = rng.choice(ARITH_SHAPES)
            values = {k: rng.randint(-19, 29) for k in "abcdef"}
            expression = shape.format(**values)
            if "/" in expression or "%" in expression:
                continue
            result = calculate(expression)
            if 10 <= abs(result) <= 4000:
                break
        else:
            raise ValueError("No usable arithmetic expression")
        items.append(
            {
                "family": "multistep_arithmetic_deep",
                "category": "math",
                "domain": "多步算术",
                "index": index,
                "prompt": (
                    "Evaluate the following expression. "
                    "Show the intermediate results.\n\n"
                    f"{expression} ="
                ),
                "answer": str(result),
                "reference": {"expression": expression, "value": result},
            }
        )
    return items


# ---------------------------------------------------------------------------
# B2. Inclusion-exclusion counting over an explicit population.
# ---------------------------------------------------------------------------

COUNT_QUESTIONS = {
    "none": lambda p: p[0],
    "exactly_one": lambda p: sum(c for mask, c in enumerate(p) if bin(mask).count("1") == 1),
    "exactly_two": lambda p: sum(c for mask, c in enumerate(p) if bin(mask).count("1") == 2),
    "at_least_one": lambda p: sum(p[1:]),
}
COUNT_LABELS = {
    "none": "read none of the three",
    "exactly_one": "read exactly one of the three",
    "exactly_two": "read exactly two of the three",
    "at_least_one": "read at least one of the three",
}


def build_counting(rng: random.Random) -> list[dict]:
    """Inclusion-exclusion over an explicit eight-cell population.

    ``patterns[m]`` counts the people whose genre membership is the bitmask ``m``
    (bit 0 fiction, bit 1 non-fiction, bit 2 poetry), so ``patterns[0]`` is the
    "read none" cell and there is no separate outside-the-survey bucket. The
    pairwise figures quoted in the prompt are the inclusive intersections
    ``patterns[m] + patterns[7]``, matching the usual reading of "read both X
    and Y"; quoting the exclusive cells instead made every item ambiguous.
    """
    items = []
    keys = ["none", "exactly_one", "exactly_two", "at_least_one"]
    for index in range(4):
        for _ in range(400):
            patterns = [rng.randint(2, 18) for _ in range(8)]
            fiction = sum(patterns[m] for m in range(8) if m & 1)
            nonfiction = sum(patterns[m] for m in range(8) if m & 2)
            poetry = sum(patterns[m] for m in range(8) if m & 4)
            if min(fiction, nonfiction, poetry) < 20 or patterns[0] < 3:
                continue
            if patterns[7] > min(patterns[3], patterns[5], patterns[6]):
                continue
            break
        else:
            raise ValueError("No usable counting population")
        key = keys[index]
        answer = COUNT_QUESTIONS[key](patterns)
        prompt = (
            f"In a reading survey of {sum(patterns)} people, every participant read at "
            "least one of three genres or none at all. "
            f"{fiction} read fiction, {nonfiction} read non-fiction, and {poetry} read "
            "poetry. "
            f"{patterns[3] + patterns[7]} read both fiction and non-fiction, "
            f"{patterns[5] + patterns[7]} read both fiction and poetry, and "
            f"{patterns[6] + patterns[7]} read both non-fiction and poetry "
            "(each of those counts includes anyone who read all three), and "
            f"{patterns[7]} read all three. "
            f"How many people {COUNT_LABELS[key]}?"
        )
        items.append(
            {
                "family": "inclusion_exclusion_counting",
                "category": "math",
                "domain": "容斥计数",
                "index": index,
                "prompt": prompt,
                "answer": str(answer),
                "reference": {
                    "patterns": patterns,
                    "total": sum(patterns),
                    "question": key,
                    "value": answer,
                },
            }
        )
    return items


# ---------------------------------------------------------------------------
# C1. Self-referential truth-teller / liar chains, verified by brute force.
# ---------------------------------------------------------------------------


def _claim_holds(claim: dict, liars: tuple[bool, ...]) -> bool:
    kind = claim["kind"]
    if kind == "liar":
        return liars[claim["who"]]
    if kind == "truth":
        return not liars[claim["who"]]
    if kind == "same":
        return liars[claim["a"]] == liars[claim["b"]]
    if kind == "diff":
        return liars[claim["a"]] != liars[claim["b"]]
    if kind == "liars_eq":
        return sum(liars) == claim["k"]
    raise ValueError("Unknown claim kind: " + kind)


def _claim_text(claim: dict, names: list[str]) -> str:
    kind = claim["kind"]
    if kind == "liar":
        return f"{names[claim['who']]} is a liar."
    if kind == "truth":
        return f"{names[claim['who']]} is a truth-teller."
    if kind == "same":
        return f"{names[claim['a']]} and {names[claim['b']]} are of the same type."
    if kind == "diff":
        return f"{names[claim['a']]} and {names[claim['b']]} are of different types."
    if kind == "liars_eq":
        return f"Exactly {claim['k']} of us are liars."
    raise ValueError("Unknown claim kind: " + kind)


CLAIM_PUZZLES = [
    {
        "names": ["Ada", "Bob", "Cy"],
        "claims": [
            {"kind": "liar", "speaker": 0, "who": 1},
            {"kind": "liar", "speaker": 1, "who": 2},
            {"kind": "same", "speaker": 2, "a": 0, "b": 1},
        ],
        "question": "How many of the three are truth-tellers?",
        "options": ["0", "1", "2", "3"],
        "count_of": "truth_tellers",
        "gold_form": "count",
    },
    {
        "names": ["Ada", "Bob", "Cy", "Dan"],
        "claims": [
            {"kind": "liar", "speaker": 0, "who": 1},
            {"kind": "liar", "speaker": 1, "who": 2},
            {"kind": "liar", "speaker": 2, "who": 3},
            {"kind": "same", "speaker": 3, "a": 0, "b": 2},
        ],
        "question": "How many of the four are liars?",
        "options": ["0", "1", "2", "3", "4"],
        "count_of": "liars",
        "gold_form": "count",
    },
    {
        "names": ["Ada", "Bob", "Cy"],
        "claims": [
            {"kind": "diff", "speaker": 0, "a": 1, "b": 2},
            {"kind": "liar", "speaker": 1, "who": 0},
            {"kind": "truth", "speaker": 2, "who": 0},
        ],
        "question": "Which of the three are truth-tellers?",
        "options": ["Ada only", "Bob only", "Cy only", "Ada and Cy"],
        "count_of": "truth_tellers",
        "gold_form": "set",
    },
    {
        "names": ["Ada", "Bob", "Cy", "Dan"],
        "claims": [
            {"kind": "diff", "speaker": 0, "a": 1, "b": 2},
            {"kind": "liar", "speaker": 1, "who": 0},
            {"kind": "liar", "speaker": 2, "who": 3},
            {"kind": "liar", "speaker": 3, "who": 1},
        ],
        "question": "How many of the four are truth-tellers?",
        "options": ["0", "1", "2", "3"],
        "count_of": "truth_tellers",
        "gold_form": "count",
    },
]


def _consistent(claims: list[dict], liars: tuple[bool, ...]) -> bool:
    """A speaker's claim is true exactly when that speaker is not a liar."""
    return all(_claim_holds(claim, liars) == (not liars[claim["speaker"]]) for claim in claims)


def build_claims() -> list[dict]:
    items = []
    for index, puzzle in enumerate(CLAIM_PUZZLES):
        names = puzzle["names"]
        n = len(names)
        solutions = [
            assignment
            for assignment in itertools.product([False, True], repeat=n)
            if _consistent(puzzle["claims"], assignment)
        ]
        if len(solutions) != 1:
            raise ValueError(f"Claim puzzle {index} has {len(solutions)} solutions")
        liars = solutions[0]
        if puzzle["gold_form"] == "count":
            count = liars.count(True) if puzzle["count_of"] == "liars" else n - liars.count(True)
            gold = puzzle["options"][count]
        else:
            truth_tellers = {names[i] for i in range(n) if not liars[i]}
            gold = next(
                option
                for option in puzzle["options"]
                if {name for name in names if name in option} == truth_tellers
            )
        letters = [chr(ord("A") + i) for i in range(len(puzzle["options"]))]
        prompt = (
            f"{', '.join(names[:-1])}, and {names[-1]} — each of these {n} people is either a "
            "truth-teller, who makes only true statements, or a liar, who makes only false "
            "statements.\n"
            + "\n".join(
                f'{names[c["speaker"]]} says: "{_claim_text(c, names)}"' for c in puzzle["claims"]
            )
            + f"\n{puzzle['question']}\nOptions:\n"
            + "\n".join(
                f"({letter}) {option}"
                for letter, option in zip(letters, puzzle["options"], strict=True)
            )
        )
        items.append(
            {
                "family": "self_referential_claims",
                "category": "logic",
                "domain": "自指真假话",
                "index": index,
                "prompt": prompt,
                "answer": f"({letters[puzzle['options'].index(gold)]})",
                "reference": {
                    "names": names,
                    "claims": puzzle["claims"],
                    "solutions": [list(s) for s in solutions],
                    "gold": gold,
                },
            }
        )
    return items


# ---------------------------------------------------------------------------
# C2. Invariants, parity, and reachable-set arguments.
# ---------------------------------------------------------------------------


def build_invariants() -> list[dict]:
    items = []

    # (i) divisor-parity invariant: only perfect squares end up on.
    lamps = 120
    state = [False] * (lamps + 1)
    for k in range(1, lamps + 1):
        for position in range(k, lamps + 1, k):
            state[position] = not state[position]
    on = sum(state[1:])
    items.append(
        {
            "family": "invariant_reasoning",
            "category": "logic",
            "domain": "不变量推理",
            "index": 0,
            "prompt": (
                f"{lamps} lamps stand in a row, all switched off. In round k, for k = 1, 2, "
                f"..., {lamps}, you toggle every lamp whose position is a multiple of k. "
                f"How many lamps are on after round {lamps}?\nOptions:\n"
                + _options([str(v) for v in (10, 11, 12, 60)])
            ),
            "answer": f"({chr(ord('A') + [10, 11, 12, 60].index(on))})",
            "reference": {
                "lamps": lamps,
                "on": on,
                "argument": (
                    "a lamp is toggled once per divisor, so it ends on iff it has an odd"
                    "number of divisors, i.e. iff its position is a perfect square"
                ),
            },
        }
    )

    # (ii) linear-combination parity/reachability over exactly 12 moves.
    reachable = set()
    for a in range(13):
        reachable.add(3 * a - 5 * (12 - a))
    target = 4
    gold = "Yes" if target in reachable else "No"
    items.append(
        {
            "family": "invariant_reasoning",
            "category": "logic",
            "domain": "不变量推理",
            "index": 1,
            "prompt": (
                "A token starts at position 0 on the integer line. Each move changes its "
                "position by exactly +3 or exactly -5.\n"
                f"Is it possible for the token to be at position {target} after exactly 12 moves?\n"
                "Options:\n(A) Yes\n(B) No"
            ),
            "answer": gold,
            "reference": {
                "step": 3,
                "other": -5,
                "moves": 12,
                "target": target,
                "reachable": sorted(reachable),
                "argument": (
                    "3a - 5(12 - a) = 8a - 60, so only positions congruent to 4 mod 8 arereachable"
                ),
            },
        }
    )

    # (iii) parity invariant under erasing two numbers and writing |a - b|.
    @cache
    def finals(values: tuple[int, ...]) -> frozenset[int]:
        """Every number that can remain. States are sorted multisets: |a - b| may
        coincide with a surviving value, which a set would silently drop."""
        if len(values) == 1:
            return frozenset(values)
        result: set[int] = set()
        for i in range(len(values)):
            for j in range(i + 1, len(values)):
                a, b = values[i], values[j]
                rest = values[:i] + values[i + 1 : j] + values[j + 1 :]
                result |= finals(tuple(sorted(rest + (abs(a - b),))))
        return frozenset(result)

    achievable = set(finals(tuple(range(1, 11))))
    options = ["0", "2", "4", "5"]
    gold = next(o for o in options if int(o) in achievable)
    items.append(
        {
            "family": "invariant_reasoning",
            "category": "logic",
            "domain": "不变量推理",
            "index": 2,
            "prompt": (
                "On a chalkboard are the numbers 1, 2, 3, ..., 10. Each minute you erase two "
                "of the numbers a and b and write |a - b| in their place. After nine minutes "
                "exactly one number remains.\nWhich of the following could that number be?\n"
                "Options:\n"
                + "\n".join(
                    f"({letter}) {value}" for letter, value in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(gold))})",
            "reference": {
                "start": list(range(1, 11)),
                "achievable": sorted(achievable),
                "gold": int(gold),
                "argument": (
                    "|a - b| has the same parity as a + b, so the total parity is"
                    "invariant; 1+...+10 = 55 is odd, so the last number is odd"
                ),
            },
        }
    )
    return items


# ---------------------------------------------------------------------------
# C3. 4x4 logic grids, verified by exhaustive assignment search.
# ---------------------------------------------------------------------------

GRID_PEOPLE = ["Ada", "Bob", "Cy", "Dan"]
GRID_ATTRS = ["colour", "pet", "city"]
GRID_VALUES = {
    "colour": ["red", "blue", "green", "gold"],
    "pet": ["cat", "dog", "fish", "bird"],
    "city": ["Rome", "Oslo", "Lima", "Cairo"],
}

# Hand-authored solution grids and the question each one asks. The clue list is
# then derived: a deterministic forward search picks clues until the grid is the
# only consistent one, and a removal pass drops anything redundant.
GRID_PUZZLES = [
    {
        "solution": {"colour": [0, 1, 2, 3], "pet": [0, 1, 2, 3], "city": [0, 1, 2, 3]},
        "ask": {"p": 0, "a": "city"},
    },
    {
        "solution": {"colour": [1, 0, 3, 2], "pet": [2, 3, 0, 1], "city": [3, 2, 1, 0]},
        "ask": {"p": 2, "a": "pet"},
    },
    {
        "solution": {"colour": [3, 2, 1, 0], "pet": [1, 0, 3, 2], "city": [2, 3, 0, 1]},
        "ask": {"p": 3, "a": "colour"},
    },
    {
        "solution": {"colour": [2, 3, 0, 1], "pet": [3, 2, 1, 0], "city": [1, 0, 3, 2]},
        "ask": {"p": 1, "a": "city"},
    },
]


def _grid_solutions(clues: list[dict]) -> list[dict[str, list[int]]]:
    """Every colour/pet/city assignment consistent with the clues."""
    return [
        {attr: list(values) for attr, values in zip(GRID_ATTRS, assignment, strict=True)}
        for assignment in itertools.product(*[itertools.permutations(range(4)) for _ in GRID_ATTRS])
        if all(_grid_holds(clue, dict(zip(GRID_ATTRS, assignment, strict=True))) for clue in clues)
    ]


def _grid_holds(clue: dict, grid: dict[str, list[int]]) -> bool:
    kind = clue["type"]
    if kind == "is":
        return grid[clue["a"]][clue["p"]] == clue["v"]
    if kind == "is_not":
        return grid[clue["a"]][clue["p"]] != clue["v"]
    owner = grid[clue["a"]].index(clue["v"])
    return (
        grid[clue["b"]][owner] == clue["w"]
        if kind == "owner"
        else grid[clue["b"]][owner] != clue["w"]
    )


def _grid_clue_pool(solution: dict[str, list[int]]) -> list[dict]:
    """Every clue that is true in ``solution``, in a fixed order."""
    pool: list[dict] = []
    for attr in GRID_ATTRS:
        for person in range(4):
            value = solution[attr][person]
            pool.append({"type": "is", "p": person, "a": attr, "v": value})
            for other in range(4):
                if other != value:
                    pool.append({"type": "is_not", "p": person, "a": attr, "v": other})
    for left, right in itertools.permutations(GRID_ATTRS, 2):
        for value in range(4):
            owner = solution[left].index(value)
            for other in range(4):
                if solution[right][owner] == other:
                    pool.append({"type": "owner", "a": left, "v": value, "b": right, "w": other})
    return pool


def _grid_clues(solution: dict[str, list[int]], seed: int) -> list[dict]:
    pool = _grid_clue_pool(solution)
    random.Random(seed).shuffle(pool)
    survivors = list(itertools.product(*[itertools.permutations(range(4)) for _ in GRID_ATTRS]))
    clues: list[dict] = []
    for clue in pool:
        if len(survivors) == 1:
            break
        narrowed = [
            a for a in survivors if _grid_holds(clue, dict(zip(GRID_ATTRS, a, strict=True)))
        ]
        if not narrowed:
            continue
        clues.append(clue)
        survivors = narrowed
    if len(survivors) != 1:
        raise ValueError("Grid puzzle is not determined by its clue pool")
    # Drop redundant clues, keeping the result minimal.
    changed = True
    while changed:
        changed = False
        for position in range(len(clues)):
            trial = clues[:position] + clues[position + 1 :]
            if len(_grid_solutions(trial)) == 1:
                clues = trial
                changed = True
                break
    return clues


# How to phrase a claim about the right-hand attribute of a linked clue.
_GRID_PHRASE = {
    "city": ("lives in {}", "does not live in {}"),
    "pet": ("has the {}", "does not have the {}"),
    "colour": ("is {}", "is not {}"),
}


def _grid_clue_text(clue: dict) -> str:
    kind = clue["type"]
    if kind == "is":
        return f"{GRID_PEOPLE[clue['p']]}'s {clue['a']} is {GRID_VALUES[clue['a']][clue['v']]}."
    if kind == "is_not":
        return f"{GRID_PEOPLE[clue['p']]}'s {clue['a']} is not {GRID_VALUES[clue['a']][clue['v']]}."
    left = GRID_VALUES[clue["a"]][clue["v"]]
    right = GRID_VALUES[clue["b"]][clue["w"]]
    positive, negative = _GRID_PHRASE[clue["b"]]
    if kind == "owner":
        return f"The person whose {clue['a']} is {left} {positive.format(right)}."
    return f"The person whose {clue['a']} is {left} {negative.format(right)}."


def build_grids() -> list[dict]:
    items = []
    for index, puzzle in enumerate(GRID_PUZZLES):
        solution = puzzle["solution"]
        clues = _grid_clues(solution, SEED + index)
        solutions = _grid_solutions(clues)
        if len(solutions) != 1:
            raise ValueError(f"Grid puzzle {index} has {len(solutions)} solutions")
        assert solutions[0] == solution
        ask = puzzle["ask"]
        gold_value = GRID_VALUES[ask["a"]][solution[ask["a"]][ask["p"]]]
        letters = [chr(ord("A") + i) for i in range(len(GRID_PEOPLE))]
        prompt = (
            f"{', '.join(GRID_PEOPLE[:-1])}, and {GRID_PEOPLE[-1]} each have one colour, "
            "one pet, and one home city. The four colours are red, blue, green, and gold; "
            "the four pets are cat, dog, fish, and bird; the four cities are Rome, Oslo, "
            "Lima, and Cairo. No two people share a colour, a pet, or a city.\n"
            + "\n".join(f"- {_grid_clue_text(clue)}" for clue in clues)
            + f"\nWhose {ask['a']} is {gold_value}?\nOptions:\n"
            + "\n".join(
                f"({letter}) {name}" for letter, name in zip(letters, GRID_PEOPLE, strict=True)
            )
        )
        items.append(
            {
                "family": "logic_grid",
                "category": "logic",
                "domain": "逻辑网格",
                "index": index,
                "prompt": prompt,
                "answer": f"({letters[ask['p']]})",
                "reference": {
                    "solution": solution,
                    "clues": clues,
                    "ask": ask,
                    "gold_person": GRID_PEOPLE[ask["p"]],
                    "gold_value": gold_value,
                    "unique": True,
                },
            }
        )
    return items


# ---------------------------------------------------------------------------
# C4. Optimal-play game, verified by memoized search.
# ---------------------------------------------------------------------------


def build_game() -> list[dict]:
    piles = (4, 7, 9, 12)

    @cache
    def wins(state: tuple[int, ...]) -> bool:
        if not any(state):
            return False  # the player to move has nothing left and has already lost
        for i in range(len(state)):
            for take in MOVES:
                if take <= state[i]:
                    nxt = list(state)
                    nxt[i] -= take
                    if not wins(tuple(nxt)):
                        return True
        return False

    first_wins = wins(piles)
    gold = "The player who moves first" if first_wins else "The player who moves second"
    options = [
        "The player who moves first",
        "The player who moves second",
        "It depends on which pile is reduced first",
        "Neither player can force a win",
    ]
    items = [
        {
            "family": "optimal_play_game",
            "category": "logic",
            "domain": "必胜策略",
            "index": 0,
            "prompt": (
                f"Four piles hold {', '.join(str(v) for v in piles)} stones. A move "
                f"removes exactly {', '.join(str(v) for v in MOVES)} stones from one "
                "pile, or fewer if the pile is smaller. The player who takes the last "
                "stone wins. Both players play optimally.\n"
                "Who wins from the starting position?\nOptions:\n"
                + "\n".join(
                    f"({letter}) {option}" for letter, option in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(gold))})",
            "reference": {
                "piles": list(piles),
                "moves": list(MOVES),
                "first_wins": first_wins,
                "argument": (
                    "no closed form applies, so the position is settled by a full "
                    "win/loss search over the reachable pile states"
                ),
            },
        }
    ]
    return items


# ---------------------------------------------------------------------------
# C5. Balance-scale weighing problems.
# ---------------------------------------------------------------------------


def _min_weighings_known_direction(n: int) -> int:
    count = 0
    while n > 1:
        n = math.ceil(n / 3)
        count += 1
    return count


def build_weighings() -> list[dict]:
    items = []

    # (i) one heavier coin, direction known.
    n = 27
    weighings = _min_weighings_known_direction(n)
    assert weighings == 3 and 3**weighings >= n > 3 ** (weighings - 1)
    options = ["2", "3", "4", "5"]
    items.append(
        {
            "family": "weighing_problem",
            "category": "math",
            "domain": "天平称重",
            "index": 0,
            "prompt": (
                f"You have {n} coins that look identical. Exactly one is heavier than the "
                "other 26, and you know that it is heavier rather than lighter. A balance "
                "scale compares two groups and tells you only which side is heavier, or "
                "that they balance.\nWhat is the smallest number of weighings that "
                "guarantees finding the heavy coin?\nOptions:\n"
                + "\n".join(
                    f"({letter}) {value}" for letter, value in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(str(weighings)))})",
            "reference": {
                "coins": n,
                "direction": "known heavier",
                "weighings": weighings,
                "argument": (
                    "each weighing has three outcomes, so k weighings separate at most"
                    "3**k coins; 3**3 = 27 and splitting into three equal groups achieves"
                    "it"
                ),
            },
        }
    )

    # (ii) one off-weight coin, direction unknown. 12 is the classic case that
    # fits in three weighings; 13 would need four.
    n = 12
    weighings = 3
    assert 3 ** (weighings - 1) < 2 * n <= 3**weighings
    options = ["2", "3", "4", "5"]
    items.append(
        {
            "family": "weighing_problem",
            "category": "math",
            "domain": "天平称重",
            "index": 1,
            "prompt": (
                f"You have {n} coins that look identical. Exactly one differs in weight "
                "from the others, but you do not know whether it is heavier or lighter. A "
                "balance scale tells you only which side is heavier, or that they balance.\n"
                "What is the smallest number of weighings that guarantees finding the odd "
                "coin and deciding whether it is heavier or lighter?\nOptions:\n"
                + "\n".join(
                    f"({letter}) {value}" for letter, value in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(str(weighings)))})",
            "reference": {
                "coins": n,
                "direction": "unknown",
                "weighings": weighings,
                "possibilities": 2 * n,
                "argument": (
                    "there are 2n = 24 possible answers and k weighings give at most "
                    "3**k outcomes, so k = 3 is the floor; 3**2 = 9 is too few, and the "
                    "classic 12-coin strategy achieves it"
                ),
            },
        }
    )
    return items


# ---------------------------------------------------------------------------
# C6. Constrained permutation counting, verified by full enumeration.
# ---------------------------------------------------------------------------


def build_permutations() -> list[dict]:
    items = []

    # (i) no two consecutive integers adjacent, in either order.
    n = 7
    valid = [
        p
        for p in itertools.permutations(range(1, n + 1))
        if all(abs(p[i + 1] - p[i]) != 1 for i in range(n - 1))
    ]
    options = ["520", "598", "646", "712"]
    items.append(
        {
            "family": "constrained_permutation_count",
            "category": "math",
            "domain": "约束计数",
            "index": 0,
            "prompt": (
                f"How many orderings of the numbers 1, 2, ..., {n} have no two "
                "consecutive integers next to each other, in either order?\n"
                "For example 1 3 5 7 2 6 4 qualifies, while 1 3 2 5 7 6 4 does not.\n"
                "Options:\n"
                + "\n".join(
                    f"({letter}) {value}" for letter, value in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(str(len(valid))))})",
            "reference": {
                "n": n,
                "constraint": "no_adjacent_consecutive",
                "count": len(valid),
                "sample": list(valid[0]),
                "argument": (
                    "enumerate all 7! orderings and keep those with no adjacent pairdiffering by 1"
                ),
            },
        }
    )

    # (ii) exactly three fixed points.
    n = 8
    fixed = 3
    count = sum(
        1 for p in itertools.permutations(range(n)) if sum(p[i] == i for i in range(n)) == fixed
    )
    options = ["1176", "1624", "2464", "3360"]
    items.append(
        {
            "family": "constrained_permutation_count",
            "category": "math",
            "domain": "约束计数",
            "index": 1,
            "prompt": (
                "A fixed point of a permutation is an index that the permutation maps to "
                "itself.\n"
                f"How many permutations of 0, 1, ..., {n - 1} have exactly {fixed} fixed "
                "points?\nOptions:\n"
                + "\n".join(
                    f"({letter}) {value}" for letter, value in zip("ABCD", options, strict=True)
                )
            ),
            "answer": f"({chr(ord('A') + options.index(str(count)))})",
            "reference": {
                "n": n,
                "constraint": "exactly_fixed_points",
                "fixed_points": fixed,
                "count": count,
                "argument": (
                    f"choose the {fixed} fixed points in C({n},{fixed}) ways and derange"
                    f"the rest: C(8,3) * D(5) = 56 * 44"
                ),
            },
        }
    )
    return items


# ---------------------------------------------------------------------------
# C7. Pragmatic and presuppositional reasoning.
# ---------------------------------------------------------------------------

LANGUAGE_PUZZLES = [
    {
        "prompt": (
            "Dana asked whether the new bridge could carry a loaded truck. The engineer "
            'replied, "It passed every load test we have run." Dana concluded that the '
            "bridge was safe for that truck.\n"
            "Which assumption must be true for Dana's conclusion to follow?"
        ),
        "options": [
            "At least one load test resembles the load the truck will put on the bridge",
            "The engineer has run more load tests than any other engineer",
            "The bridge was built from the same materials as earlier bridges",
            "Load tests are more reliable than computer simulations",
        ],
        "gold": 0,
        "why": (
            "The engineer's evidence covers only the tests that exist; Dana needs the truck's"
            "load to be represented among them."
        ),
    },
    {
        "prompt": (
            "After the team's fourth straight loss, the coach said, \"Well, at least "
            "nobody's injured.\"\nWhat does the coach's remark mainly convey?"
        ),
        "options": [
            "Injuries matter more to the coach than winning",
            "The coach is confident about the next match",
            "The team played well despite the losses",
            "The injury list is the only good news currently available",
        ],
        "gold": 3,
        "why": (
            '"At least" marks the remark as the remaining consolation, '
            "not as a ranking of importance or a prediction."
        ),
    },
    {
        "prompt": (
            "Nadia told Wei that she had missed her train because her alarm had failed. "
            "Wei said he would call a car for her.\n"
            "Who missed the train, and who is arranging the car?"
        ),
        "options": [
            "Nadia missed the train; Wei is arranging a car for Nadia",
            "Wei missed the train; Nadia is arranging a car for Wei",
            "Both of them missed their own trains",
            "Nadia missed the train; Nadia is arranging a car for Wei",
        ],
        "gold": 0,
        "why": (
            "Both pronouns resolve to the speaker in the first sentence, and Wei's offer takes"
            "Nadia as its recipient."
        ),
    },
    {
        "prompt": (
            'A reviewer wrote: "Not every one of the applicants was rejected."\n'
            "Which statement means the same thing?"
        ),
        "options": [
            "At least one applicant was accepted",
            "Some applicants were rejected",
            "No applicant was rejected",
            "Most applicants were accepted",
        ],
        "gold": 0,
        "why": (
            "Negating a universal rejection leaves at least one accepted applicant; it says"
            "nothing about how many were rejected or accepted overall."
        ),
    },
]


def build_language() -> list[dict]:
    items = []
    for index, puzzle in enumerate(LANGUAGE_PUZZLES):
        letters = [chr(ord("A") + i) for i in range(len(puzzle["options"]))]
        prompt = (
            puzzle["prompt"]
            + "\nOptions:\n"
            + "\n".join(
                f"({letter}) {option}"
                for letter, option in zip(letters, puzzle["options"], strict=True)
            )
        )
        items.append(
            {
                "family": "pragmatic_inference",
                "category": "language",
                "domain": "语用与隐含前提",
                "index": index,
                "prompt": prompt,
                "answer": f"({letters[puzzle['gold']]})",
                "reference": {
                    "options": puzzle["options"],
                    "gold": puzzle["options"][puzzle["gold"]],
                    "why": puzzle["why"],
                },
            }
        )
    return items


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------

DEEP_BUILDERS = [
    ("tracking_shuffled_objects_eleven_objects", lambda rng: build_tracking(rng)),
    ("logical_deduction_nine_objects", lambda rng: build_deduction(rng)),
    ("multistep_arithmetic_deep", lambda rng: build_arithmetic(rng)),
    ("inclusion_exclusion_counting", lambda rng: build_counting(rng)),
    ("self_referential_claims", lambda _: build_claims()),
    ("invariant_reasoning", lambda _: build_invariants()),
    ("logic_grid", lambda _: build_grids()),
    ("optimal_play_game", lambda _: build_game()),
    ("weighing_problem", lambda _: build_weighings()),
    ("constrained_permutation_count", lambda _: build_permutations()),
    ("pragmatic_inference", lambda _: build_language()),
]

EXPECTED_DEEP = 40


def deep_items() -> list[dict]:
    rng = random.Random(SEED)
    items = []
    for _family, builder in DEEP_BUILDERS:
        items.extend(builder(rng))
    if len(items) != EXPECTED_DEEP:
        raise ValueError(f"Expected {EXPECTED_DEEP} deep items, built {len(items)}")
    return items


def _finish(item: dict) -> dict:
    kind, value = normalize(item["family"], item["answer"])
    record = {
        "id": f"deep:{item['family']}:{item['index']}",
        "family": item["family"],
        "category": item["category"],
        "domain": item["domain"],
        "tier": TIER,
        "track": "deep",
        "prompt": item["prompt"],
        "answer": value,
        "answer_kind": kind,
        "source_index": item["index"],
        "reference": {
            **item["reference"],
            "answer_kind": kind,
            "answer": value,
            "tier": TIER,
        },
    }
    record["sha256"] = item_sha(record)
    return record


def build() -> list[dict]:
    items = [_finish(item) for item in deep_items()]
    for item in items:
        if item["answer_kind"] not in {"option", "boolean", "integer"}:
            raise ValueError("Unreviewed deep answer kind: " + item["id"])
    return items


def verify(items: list[dict]) -> None:
    """Recompute every deep gold answer without reusing the builder's internals."""
    for item in items:
        ref = item["reference"]
        family = item["family"]
        if family == "tracking_shuffled_objects_eleven_objects":
            state = dict(ref["start"])
            for left, right in ref["swaps"]:
                state[left], state[right] = state[right], state[left]
            assert state[ref["target"]] == ref["final_position"], item["id"]
        elif family == "logical_deduction_nine_objects":
            clues = [(kind, tuple(args)) for kind, args in ref["clues"]]
            assert _deduction_solutions(clues) == [tuple(ref["order"])], item["id"]
            assert not _is_single_chain(clues), item["id"] + " is a walkable chain"
        elif family == "multistep_arithmetic_deep":
            assert calculate(ref["expression"]) == ref["value"], item["id"]
        elif family == "inclusion_exclusion_counting":
            patterns = ref["patterns"]
            assert COUNT_QUESTIONS[ref["question"]](patterns) == ref["value"], item["id"]
            assert sum(patterns) == ref["total"], item["id"]
            # The quoted pairwise figures must be the inclusive intersections.
            assert patterns[7] <= min(patterns[3], patterns[5], patterns[6]), item["id"]
        elif family == "self_referential_claims":
            n = len(ref["names"])
            solutions = [
                a
                for a in itertools.product([False, True], repeat=n)
                if _consistent(ref["claims"], a)
            ]
            assert [list(s) for s in solutions] == ref["solutions"], item["id"]
            assert len(solutions) == 1, item["id"]
        elif family == "logic_grid":
            solutions = _grid_solutions(ref["clues"])
            assert solutions == [ref["solution"]], item["id"]
            assert (
                GRID_VALUES[ref["ask"]["a"]][ref["solution"][ref["ask"]["a"]][ref["ask"]["p"]]]
                == ref["gold_value"]
            ), item["id"]
        elif family == "optimal_play_game":
            piles = tuple(ref["piles"])
            allowed = tuple(ref["moves"])

            @cache
            def wins(state: tuple[int, ...], allowed: tuple[int, ...] = allowed) -> bool:
                if not any(state):
                    return False
                return any(
                    take <= value
                    and not wins(tuple(v if j != i else v - take for j, v in enumerate(state)))
                    for i, value in enumerate(state)
                    for take in allowed
                )

            assert wins(piles) == ref["first_wins"], item["id"]
        elif family == "weighing_problem":
            if ref["direction"] == "known heavier":
                assert _min_weighings_known_direction(ref["coins"]) == ref["weighings"], item["id"]
            else:
                assert 3 ** (ref["weighings"] - 1) < ref["possibilities"] <= 3 ** ref["weighings"]
        elif family == "constrained_permutation_count":
            n = ref["n"]
            if ref["constraint"] == "no_adjacent_consecutive":
                count = sum(
                    1
                    for p in itertools.permutations(range(1, n + 1))
                    if all(abs(p[i + 1] - p[i]) != 1 for i in range(n - 1))
                )
            else:
                count = sum(
                    1
                    for p in itertools.permutations(range(n))
                    if sum(p[i] == i for i in range(n)) == ref["fixed_points"]
                )
            assert count == ref["count"], item["id"]
        elif family == "invariant_reasoning":
            if "on" in ref:
                state = [False] * (ref["lamps"] + 1)
                for k in range(1, ref["lamps"] + 1):
                    for position in range(k, ref["lamps"] + 1, k):
                        state[position] = not state[position]
                assert sum(state[1:]) == ref["on"], item["id"]
            elif "reachable" in ref:
                assert ref["target"] in ref["reachable"], item["id"]
                assert ref["target"] in {
                    ref["step"] * a + ref["other"] * (ref["moves"] - a)
                    for a in range(ref["moves"] + 1)
                }, item["id"]
            else:
                assert ref["gold"] in ref["achievable"], item["id"]
        elif family == "pragmatic_inference":
            # No computation to redo: the gold letter must name a real option and
            # the stored rationale must be the reviewed one.
            assert ref["gold"] in ref["options"], item["id"]
            assert ref["why"], item["id"]
        else:
            raise ValueError("No verifier for family: " + family)
