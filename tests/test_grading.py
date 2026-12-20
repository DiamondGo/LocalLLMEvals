import re

import pytest

from localevals import paper
from localevals.build import deep


@pytest.fixture(scope="module")
def bank():
    return paper.load("public")[0]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Answer: 42", 42),
        ("**Answer:** -7", -7),
        ("答案：12", 12),
        (r"\boxed{003}", 3),
        ("160", 160),
        ("Answer: 1,234.", 1234),
        ("Answer: 3/2", None),
        ("Answer: 1\nAnswer: 2", 2),
        ("Answer: 1,2", None),
    ],
)
def test_integer_answer_parsing(text, expected):
    assert paper.integer(text) == expected


@pytest.mark.parametrize(
    "task,value,correct",
    [
        ({"answer_kind": "option", "answer": "C"}, "Answer: (C)", True),
        ({"answer_kind": "option", "answer": "C"}, "Answer: c", True),
        ({"answer_kind": "option", "answer": "C"}, "Answer: D", False),
        ({"answer_kind": "boolean", "answer": "false"}, "Answer: No", True),
        ({"answer_kind": "boolean", "answer": "false"}, "Answer: Yes", False),
        ({"answer_kind": "boolean", "answer": "False"}, "Answer: No", True),
        ({"answer_kind": "boolean", "answer": "False"}, "Answer: Yes", False),
        ({"answer_kind": "boolean", "answer": "No"}, "Answer: false", True),
        ({"answer_kind": "boolean", "answer": "No"}, "Answer: true", False),
        ({"answer_kind": "word", "answer": "invalid"}, "Answer: INVALID", True),
        ({"answer_kind": "word", "answer": "valid"}, "Answer: invalid reasoning", False),
        ({"answer_kind": "integer", "answer": 7}, "Answer: 7", True),
    ],
)
def test_typed_answers(task, value, correct):
    result = paper.assess(task, {"status": "ok", "finish_reason": "stop", "content": value})
    assert result["correct"] is correct


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Answer: (C)", "C"),
        ("Answer: <C>", "C"),
        ("Answer: <(A) Louis>", "A"),
        ("Answer: (B) Frankenstein", "B"),
        ("Answer: (C) 2pm to 8pm", "C"),
        ("Answer: Frankenstein", "B"),
        ("Answer: 5", "E"),
        ("Answer: Facts", None),
    ],
)
def test_option_answers_survive_real_model_output(value, expected):
    """Formats seen in the first live 200-question run must not become invalid answers."""
    task = {
        "answer_kind": "option",
        "answer": "(B)",
        "choices": {"A": "Louis", "B": "Frankenstein", "C": "Lolita", "E": "5"},
    }
    assert paper.answer(task, value) == expected


@pytest.mark.parametrize(
    "task,text,correct",
    [
        # Equivalent but differently written: must not lose to the gold's spelling.
        (
            {"answer_kind": "expression", "answer": r"-\frac{1}{21}"},
            r"Answer: -\dfrac{1}{21}",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"\frac{7}{3}\sqrt{3}"},
            r"Answer: <\frac{7\sqrt{3}}{3}>",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"\frac{7}{2}"},
            r"Answer: <a = \frac{7}{2}>",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"2 - \frac{\pi}{2}"},
            r"Answer: <2 - \pi/2>",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"2 - \frac{\pi}{2}"},
            r"Answer: <\frac{4-\pi}{2}>",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"(3+\sqrt{6})^{-1/3}"},
            r"Answer: $\sqrt[3]{\dfrac{3-\sqrt{6}}{3}}$",
            True,
        ),
        ({"answer_kind": "expression", "answer": r"\frac{7}{2}"}, r"Answer: <\frac{5}{2}>", False),
        # A bare integer must not pass for a closed form that is merely within 1e-30 of it.
        (
            {"answer_kind": "expression", "answer": r"50(1 - \frac{1}{2^{101} - 1})"},
            "Answer: 50",
            False,
        ),
        (
            {"answer_kind": "expression", "answer": r"50(1 - \frac{1}{2^{101} - 1})"},
            r"Answer: \dfrac{100(2^{100}-1)}{2^{101}-1}",
            True,
        ),
        ({"answer_kind": "expression", "answer": r"\sqrt{17} - 1"}, "Answer: 3.1231056", True),
        ({"answer_kind": "integer", "answer": 42}, "Answer: <42>", True),
        ({"answer_kind": "integer", "answer": 10}, r"Answer: \boxed{10}", True),
        (
            {"answer_kind": "expression", "answer": r"\frac{7}{3}\sqrt{3}"},
            r"Answer: <your final answer> Answer: \frac{7\sqrt{3}}{3}",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"\frac{7}{2}"},
            r"Answer: $\boxed{\dfrac{7}{2}}$",
            True,
        ),
        (
            {"answer_kind": "expression", "answer": r"3^{2025}"},
            r"$$\textbf{Answer: } 3^{2025}$$",
            True,
        ),
        (
            {"answer_kind": "boolean", "answer": "No"},
            "A typical person would answer:  Answer: No",
            True,
        ),
        (
            {
                "answer_kind": "option",
                "answer": "(B)",
                "choices": {"A": "12/24/1937", "B": "12/25/1937"},
            },
            "Answer: <B> 12/25/1937",
            True,
        ),
    ],
)
def test_answers_seen_in_live_competition_runs(task, text, correct):
    """Formats from real runs that an earlier grader got wrong."""
    result = paper.assess(task, {"status": "ok", "finish_reason": "stop", "content": text})
    assert result["state"] in {"correct", "incorrect"}
    assert result["correct"] is correct


def test_option_choices_are_read_from_the_prompt():
    items = [i for i in paper.load("public")[0]["items"] if i["answer_kind"] == "option"]
    task = paper.task(items[0], "mock", {"max_tokens": 8})
    assert task["choices"]
    assert all(re.fullmatch(r"[A-Z]", key) for key in task["choices"])


@pytest.mark.parametrize(
    "gold,value,correct",
    [
        ("yes", "plausible", True),
        ("no", "implausible", True),
        ("yes", "implausible", False),
        ("no", "No — it's not plausible (Mookie Betts is a baseball player).", True),
        ("yes", "Yes, the sentence is consistent.", True),
        ("no", "not plausible", True),
        ("yes", "neither", False),
    ],
)
def test_boolean_synonyms(gold, value, correct):
    task = {"answer_kind": "boolean", "answer": gold}
    assert (
        paper.assess(
            task, {"status": "ok", "finish_reason": "stop", "content": f"Answer: {value}"}
        )["correct"]
        is correct
    )


@pytest.mark.parametrize(
    "response,state",
    [
        ({"status": "error"}, "api_error"),
        ({"status": "ok", "finish_reason": "length", "content": "Answer: 1"}, "output_limit"),
        ({"status": "ok", "finish_reason": "content_filter"}, "no_final_answer"),
    ],
)
def test_unanswered_is_not_an_intelligence_zero(response, state):
    value = paper.assess({"answer": 1, "answer_kind": "integer"}, response)
    assert value["correct"] is None and value["state"] == state


def test_speed_or_token_amount_never_changes_score():
    task = {"answer": 7, "answer_kind": "integer"}
    for elapsed, tokens in [(0.01, 2), (1000, 16000)]:
        value = paper.assess(
            task,
            {
                "status": "ok",
                "content": "Answer: 7",
                "finish_reason": "stop",
                "total_seconds": elapsed,
                "usage": {"completion_tokens": tokens},
            },
        )
        assert value["correct"] is True


@pytest.mark.parametrize("render", ["letter", "parenthesised", "labelled", "choice_text"])
def test_deep_gold_survives_the_same_parser_as_model_output(bank, render):
    """Every deep gold must round-trip through paper.gold()/paper.answer()."""
    for item in bank["items"]:
        if item["tier"] != deep.TIER:
            continue
        task = paper.task(item, "mock", {"max_tokens": 16384})
        expected = paper.gold(task)
        assert expected is not None, item["id"]
        answer = item["answer"]
        kind = item["answer_kind"]
        if kind == "option":
            renders = {
                "letter": answer.strip("()"),
                "parenthesised": f"({answer})",
                "labelled": f"Answer: {answer}",
                "choice_text": paper.option_choices(item["prompt"])[answer.strip("()")],
            }
        elif kind == "boolean":
            renders = {
                "letter": answer,
                "parenthesised": answer,
                "labelled": f"Answer: {answer}",
                "choice_text": answer,
            }
        else:
            renders = {
                "letter": answer,
                "parenthesised": answer,
                "labelled": f"Answer: {answer}",
                "choice_text": answer,
            }
        assert paper.answer(task, renders[render]) == expected, (item["id"], render)
