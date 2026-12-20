import pytest

from localevals import app, cli, paper
from localevals.common import BenchError, Redactor
from localevals.store import Store


@pytest.fixture(autouse=True)
def no_ambient_keys(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("BENCH_API_KEY", raising=False)


async def test_online_auth_stays_in_memory(monkeypatch, tmp_path):
    secret = "REALISTIC-TEST-KEY-DO-NOT-STORE"
    monkeypatch.setenv("BENCH_TEST_PROVIDER_KEY", secret)
    args = cli.parser().parse_args(
        [
            "run",
            "--base-url",
            "https://example.test/v1",
            "--model",
            "online",
            "--api-key-env",
            "BENCH_TEST_PROVIDER_KEY",
        ]
    )
    connection = await app.resolve(args)
    assert connection.key == secret and secret not in repr(connection)
    store = Store(tmp_path, connection.redactor)
    rid = store.create({"echo": secret, "name": "test"}, [])
    assert secret not in (store.run_dir(rid) / "run.json").read_text()
    assert store.load(rid)["echo"] == "[REDACTED]"


async def test_explicit_anonymous_online_proxy():
    args = cli.parser().parse_args(
        ["run", "--base-url", "https://example.test/v1", "--model", "online", "--anonymous"]
    )
    connection = await app.resolve(args)
    assert connection.key == ""


async def test_missing_online_key_fails_before_requests():
    args = cli.parser().parse_args(
        ["run", "--base-url", "https://example.test/v1", "--model", "online"]
    )
    with pytest.raises(BenchError, match="OPENAI_API_KEY"):
        await app.resolve(args)


async def test_openai_key_is_not_sent_to_a_local_server(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "OPENAI-ONLY")
    local = ["run", "--base-url", "http://127.0.0.1:1234/v1", "--model", "m"]
    assert (await app.resolve(cli.parser().parse_args(local))).key == ""
    monkeypatch.setenv("BENCH_API_KEY", "LOCAL-KEY")
    assert (await app.resolve(cli.parser().parse_args(local))).key == "LOCAL-KEY"


def test_compare_uses_only_identical_answered_questions(tmp_path):
    store = Store(tmp_path, Redactor())
    data, sha = paper.load("public")
    plan = [paper.task(i, "mock", {"max_tokens": 16384}) for i in data["items"][:2]]
    meta = {
        "kind": f"reasoning{data['size']}",
        "paper_version": data["version"],
        "paper_sha256": sha,
        "paper_size": data["size"],
        "model": "mock",
        "planned": 2,
        "diagnostic": True,
        "options": {"max_tokens": 16384},
    }
    a, b = store.create(meta, plan), store.create(meta, plan)
    for rid, correct in [(a, True), (b, False)]:
        store.save_sample(
            rid,
            {
                **plan[0],
                "response": {"status": "ok"},
                "assessment": {"correct": correct, "state": "correct" if correct else "incorrect"},
            },
        )
    store.save_sample(
        a,
        {
            **plan[1],
            "response": {"status": "ok"},
            "assessment": {"correct": True, "state": "correct"},
        },
    )
    text = cli.compare(store, a, b)
    assert "共同已完成题：1。" in text
    assert "不比较整卷总分" in text
    assert plan[0]["item_id"] in text
    # Public and full papers differ, but their identical questions stay comparable.
    store.update(b, paper_sha256="different")
    assert "两份试卷不同" in cli.compare(store, a, b)
    empty = store.create({**meta, "paper_sha256": "other"}, [])
    with pytest.raises(BenchError, match="没有可比较的共同题"):
        cli.compare(store, a, empty)
