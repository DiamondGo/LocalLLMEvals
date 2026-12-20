import json
from collections import Counter
from pathlib import Path

import pytest

from localevals import paper
from localevals.build import competition, deep, sources
from localevals.build.calc import calculate
from localevals.build.cli import cmd_pack, lock_of
from localevals.build.verify import DISPUTED, RECOMPUTE, verify
from localevals.common import BenchError
from localevals.expression import equivalent, evaluate

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def items():
    return paper.load("public")[0]["items"]


def test_public_paper_composition(items):
    assert len(items) == 333
    assert Counter(i["tier"] for i in items) == {1: 50, 2: 60, 3: 60, 4: 30, 5: 40, 6: 93}
    assert Counter(i["category"] for i in items) == {"logic": 124, "math": 165, "language": 44}
    assert Counter(i["family"] for i in items if i["tier"] == 6) == {"aime": 60, "hmmt": 33}
    assert len(paper.resource("gpqa.lock.json")["items"]) == 27


def test_gold_answers_are_recomputed(items):
    how = verify(items)
    assert set(how["disputed"]) == DISPUTED
    assert len(how["recomputed"]) == 133
    assert sum(map(len, how.values())) == len(items)


@pytest.mark.parametrize("family", sorted(RECOMPUTE))
def test_verifier_notices_a_wrong_gold(items, family):
    """Guards against checks that silently never run."""
    item = next(i for i in items if i["family"] == family and i["id"] not in DISPUTED)
    function = RECOMPUTE[family]
    assert function(item["prompt"]) == item["answer"]
    wrong = {"Yes": "No", "No": "Yes", "True": "False", "False": "True"}.get(item["answer"])
    if wrong is None:
        wrong = "(Z)" if item["answer"].startswith("(") else str(int(item["answer"]) + 1)
    assert function(item["prompt"]) != wrong


def test_deep_section_regenerates_exactly(items):
    assert deep.build() == paper.resource("deep.json")["items"]


def test_modified_question_is_rejected(items):
    with pytest.raises(BenchError, match="integrity"):
        paper.check([{**items[0], "prompt": items[0]["prompt"] + " "}])


def gpqa_row(n, domain="Physics"):
    return {
        "Question": f"Placeholder question {n}?",
        "Correct Answer": f"right {n}",
        **{f"Incorrect Answer {i}": f"wrong {n}.{i}" for i in (1, 2, 3)},
        "High-level domain": domain,
    }


def test_gpqa_choices_are_shuffled_and_deterministic():
    rows = [gpqa_row(n) for n in range(40)]
    built = competition.build_gpqa(rows, seed=1, quota={"Physics": 20})
    assert built == competition.build_gpqa(rows[::-1], seed=1, quota={"Physics": 20})
    assert len({i["answer"] for i in built}) == 4
    for item in built:
        number = item["prompt"].split("question ")[1].split("?")[0]
        letter = item["answer"].strip("()")
        assert paper.option_choices(item["prompt"])[letter] == f"right {number}"


def test_full_paper_needs_matching_local_gpqa(monkeypatch):
    with pytest.raises(BenchError, match="bench-build gpqa"):
        paper.load("full")
    built = competition.build_gpqa([gpqa_row(n) for n in range(5)], seed=1, quota={"Physics": 3})
    path = paper.gpqa_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"items": built}))
    with pytest.raises(BenchError, match="out of date"):
        paper.load("auto")
    real = paper.resource
    monkeypatch.setattr(
        paper, "resource", lambda n: lock_of(built) if n == "gpqa.lock.json" else real(n)
    )
    assert paper.load("auto")[0]["size"] == paper.load("public")[0]["size"] + 3


def test_no_gpqa_question_is_published(items, tmp_path):
    lock = paper.resource("gpqa.lock.json")["items"]
    assert not any(i["family"] == "gpqa" for i in items)
    assert all(len(sha) == 64 for sha in lock.values())
    cmd_pack(type("Args", (), {"output": tmp_path}))
    (archive,) = tmp_path.glob("*.zip")
    import zipfile

    with zipfile.ZipFile(archive) as pack:
        for name in pack.namelist():
            if name.endswith(".json") and not name.endswith("gpqa.lock.json"):
                assert not any(i["family"] == "gpqa" for i in json.loads(pack.read(name))["items"])


def test_download_with_wrong_hash_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "get", lambda client, url: b"tampered")
    with pytest.raises(BenchError, match="sha256 mismatch"):
        sources.pinned(None, "https://example.test/x", "0" * 64, tmp_path / "x")
    assert not list(tmp_path.iterdir())


def test_unsupported_problems_can_be_skipped(monkeypatch):
    rows = [{"problem_idx": n, "problem": f"P{n}", "answer": str(n)} for n in (1, 2, 3)]
    pin = {"family": "hmmt", "year": 2099, "repo": "MathArena/x", "revision": "r", "file": "f"}
    pin |= {"sha256": "0", "rows": 3, "skip": [2]}
    monkeypatch.setitem(sources.PINS, "matharena", [pin])
    monkeypatch.setattr(sources, "read_parquet", lambda raw: rows)

    def fake_pinned(client, url, expected, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")

    monkeypatch.setattr(sources, "pinned", fake_pinned)
    built = competition.build_matharena(sources.fetch_matharena(None))
    assert [i["answer"] for i in built] == ["1", "3"]
    pin["skip"] = [9]
    with pytest.raises(BenchError, match="no such problem"):
        sources.fetch_matharena(None)


def test_hmmt_gold_is_readable(items):
    for item in items:
        if item["family"] == "hmmt":
            value = evaluate(item["answer"])
            assert value is not None, item["id"]
            assert equivalent(item["answer"], f"{value:.8g}"), item["id"]


@pytest.mark.parametrize(
    "text",
    [
        "().__class__.__base__.__subclasses__()",
        "pi.__class__",
        "abs.__self__",
        "sqrt(Decimal)",
        "Decimal(sqrt)",
        "__import__(1)",
        "min()",
        "9**9**9**9**9",
        "(" * 200 + "1" + ")" * 200,
    ],
)
def test_model_output_is_never_executed(text):
    assert evaluate(text) is None or str(evaluate(text)) == "1"


def test_calculator_accepts_arithmetic_only():
    assert calculate("((-1 + 2 + 9 * 5) - (-2 + -4 + -4 * -7))") == 24
    assert calculate("not ( True ) and ( True )") is False
    for bad in ("__import__('os')", "a.b", "2 ** 9", "1 / 2"):
        with pytest.raises(ValueError):
            calculate(bad)


def test_resource_pack_carries_the_data_licences():
    packaged = ROOT / "localevals/resources/README.md"
    assert packaged.read_text() == (ROOT / "DATA_LICENSES.md").read_text()
