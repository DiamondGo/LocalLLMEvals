import asyncio
import json
import time

import httpx
import pytest

from localevals import app, cli, paper
from localevals.client import CompletionClient
from localevals.common import BenchError, Redactor
from localevals.store import Store

PUBLIC = paper.load("public")[0]


def make_run(tmp_path, n=4, seconds=None):
    data, sha = paper.load("public")
    plan = [paper.task(q, "mock", {"max_tokens": 16384}) for q in data["items"][:n]]
    store = Store(tmp_path, Redactor(["NEVER-STORE-KEY"]))
    rid = store.create(
        {
            "kind": f"reasoning{data['size']}",
            "request_timeout": 600,
            "paper_size": data["size"],
            "paper_version": data["version"],
            "paper_sha256": sha,
            "model": "mock",
            "planned": n,
            "diagnostic": n != data["size"],
            "minutes": seconds / 60 if seconds is not None else None,
            "concurrency": 2,
            "options": {"max_tokens": 16384},
        },
        plan,
    )
    conn = app.Connection(
        "http://127.0.0.1:8080/v1", "mock", "test", store.redactor, "NEVER-STORE-KEY"
    )
    return store, rid, conn, plan


class FakeClient:
    delay = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def __init__(self, *args, **kwargs):
        pass

    async def complete(self, request, **kwargs):
        await asyncio.sleep(self.delay)
        question = request["messages"][0]["content"]
        answer = next(i for i in PUBLIC["items"] if question.startswith(i["prompt"]))["answer"]
        return {
            "status": "ok",
            "content": f"Answer: {answer}",
            "raw_content": f"Answer: {answer}",
            "finish_reason": "stop",
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            "ttft": 0.1,
            "decode_tokens_per_second": 99999,
            "total_seconds": 10,
        }


async def test_collection_and_no_performance_scoring(tmp_path):
    store, rid, connection, _ = make_run(tmp_path)
    await app.collect(store, rid, connection, client_factory=FakeClient)
    result = cli.summary(store, rid)
    assert result["answered"] == 4 and result["correct"] == 4 and result["full_score"] is None
    for sample in store.completed(rid).values():
        assert "ttft" not in sample["response"]
        assert "decode_tokens_per_second" not in sample["response"]
    assert "不显示整卷总分" in cli.write_report(store, rid)
    assert "胜者" in cli.compare(store, rid, rid)
    assert all("NEVER-STORE-KEY" not in p.read_text() for p in store.run_dir(rid).rglob("*.json"))


async def test_complete_paper_gets_accuracy_not_time_score(tmp_path):
    store, rid, connection, _ = make_run(tmp_path, n=PUBLIC["size"], seconds=60)
    await app.collect(store, rid, connection, client_factory=FakeClient)
    assert cli.summary(store, rid)["full_score"] == 1


async def test_hard_deadline_marks_pending_not_wrong(tmp_path):
    class Slow(FakeClient):
        delay = 1

    store, rid, connection, _ = make_run(tmp_path, seconds=0.04)
    start = time.monotonic()
    await app.collect(store, rid, connection, client_factory=Slow)
    # The deadline stops dispatching new work; only the in-flight wave (concurrency 2,
    # 1 s each) is awaited. A full run would take 2 s.
    assert time.monotonic() - start < 1.5
    assert store.load(rid)["status"] == "budget_exhausted"
    # The in-flight wave is recorded rather than discarded; the rest stays pending.
    result = cli.summary(store, rid)
    assert result["answered"] == 2 and result["full_score"] is None
    assert len(store.load(rid)["unanswered"]) == 2


async def test_bad_api_stops_early(tmp_path):
    class Bad(FakeClient):
        calls = 0

        async def complete(self, *args, **kwargs):
            self.__class__.calls += 1
            return {"status": "error", "error": {"status_code": 401}}

    store, rid, connection, _ = make_run(tmp_path)
    await app.collect(store, rid, connection, client_factory=Bad)
    assert Bad.calls <= 2
    assert store.load(rid)["status"] == "api_error"
    assert cli.summary(store, rid)["full_score"] is None


async def test_openai_reasoning_token_parameter_and_no_auth_header():
    def handler(req):
        data = json.loads(req.content)
        assert data["max_completion_tokens"] == 128 and "max_tokens" not in data
        assert "authorization" not in req.headers
        text = (
            "data: "
            + json.dumps(
                {
                    "model": "reported-version",
                    "choices": [
                        {"index": 0, "delta": {"content": "Answer: 3"}, "finish_reason": "stop"}
                    ],
                }
            )
            + "\n\ndata: [DONE]\n\n"
        )
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    async with CompletionClient(
        "https://example.test/v1", "", transport=httpx.MockTransport(handler)
    ) as client:
        out = await client.complete(
            {
                "model": "gpt-5",
                "messages": [],
                "max_completion_tokens": 128,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
        )
    assert out["status"] == "ok" and out["reported_model"] == "reported-version"


@pytest.mark.parametrize(
    "url",
    [
        "http://key:secret@example.com/v1",
        "https://example.com/v1?key=abc",
        "https://example.com/v1#token",
    ],
)
def test_url_never_takes_keys(url):
    with pytest.raises(BenchError):
        app.validate_url(url)


def test_defaults():
    args = cli.parser().parse_args(["run", "--dry-run"])
    assert args.minutes is None and args.limit is None and args.paper == "auto"
    assert args.max_output == 32768 and args.concurrency == 4 and args.request_timeout == 1800
    assert app.options(args, "gpt-5")["max_completion_tokens"] == 32768
    assert app.options(args, "Qwen")["max_tokens"] == 32768
