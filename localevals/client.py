from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator

import httpx

from localevals.common import BenchError, positive_int
from localevals.extract import separate_reasoning


class StreamProtocolError(Exception):
    pass


async def sse_data(response: httpx.Response) -> AsyncIterator[str]:
    lines: list[str] = []
    async for line in response.aiter_lines():
        if not line:
            if lines:
                yield "\n".join(lines)
                lines = []
        elif line.startswith("data:"):
            value = line[5:]
            lines.append(value[1:] if value.startswith(" ") else value)
        # Ignore comments, id, retry, event fields and keep-alives.
    if lines:
        yield "\n".join(lines)


class CompletionClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        concurrency: int = 8,
        timeout: float = 1800,
        retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff: float = 1,
    ):
        self._semaphore = asyncio.Semaphore(positive_int(concurrency, "concurrency", 64))
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            trust_env=False,
            follow_redirects=False,
            headers={"Authorization": "Bearer " + api_key} if api_key else {},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 10)),
            limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency),
            transport=transport,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self._http.aclose()

    async def complete(self, request: dict, *, timeout: float | None = None) -> dict:
        limits = [k for k in ("max_tokens", "max_completion_tokens") if k in request]
        if len(limits) != 1:
            raise BenchError("Specify exactly one explicit output-token limit")
        positive_int(request[limits[0]], limits[0])
        if request.get("stream") is not True or request.get("stream_options") != {
            "include_usage": True
        }:
            raise BenchError("Requests must stream and include usage")
        async with self._semaphore:
            start = time.perf_counter()
            failures = []
            for attempt in range(self.retries + 1):
                result = {
                    "status": "error",
                    "raw_content": "",
                    "content": "",
                    "reasoning": "",
                    "tool_calls": [],
                    "usage": {},
                    "finish_reason": None,
                    "ttft": None,
                    "decode_tokens_per_second": None,
                    "truncated": False,
                }
                retry = False
                try:
                    # Total deadline per attempt, not merely an inactivity/read timeout.
                    await asyncio.wait_for(
                        self._consume(request, result, start), timeout=timeout or self.timeout
                    )
                    result["status"] = "ok"
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    result["error"] = {"type": "http", "status_code": status}
                    retry = 500 <= status <= 599
                except (
                    httpx.ConnectError,
                    httpx.ConnectTimeout,
                    httpx.ReadError,
                    httpx.RemoteProtocolError,
                ) as exc:
                    result["error"] = {"type": type(exc).__name__}
                    retry = True
                except (httpx.TimeoutException, asyncio.TimeoutError):
                    result["error"] = {"type": "timeout"}
                except (StreamProtocolError, ValueError, KeyError, TypeError):
                    result["error"] = {"type": "invalid_stream"}
                except httpx.HTTPError as exc:
                    result["error"] = {"type": type(exc).__name__}
                if result["status"] == "ok":
                    break
                failures.append({"attempt": attempt + 1, **result["error"]})
                if not retry or attempt == self.retries:
                    break
                await asyncio.sleep(self.backoff * 2**attempt)
            result["content"], result["reasoning"] = separate_reasoning(
                result["raw_content"], result["reasoning"], strip=False
            )
            result.update(
                {
                    "total_seconds": time.perf_counter() - start,
                    "attempts": attempt + 1,
                    "attempt_errors": failures,
                }
            )
            result["truncated"] = result["finish_reason"] == "length"
            return result

    async def _consume(self, request: dict, result: dict, start: float) -> None:
        first = None
        last = None
        calls: dict[int, dict] = {}
        done = False
        async with self._http.stream("POST", "chat/completions", json=request) as response:
            response.raise_for_status()
            if "text/event-stream" not in response.headers.get("content-type", ""):
                raise StreamProtocolError("Expected SSE")
            async for data in sse_data(response):
                if data.strip() == "[DONE]":
                    done = True
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    raise StreamProtocolError("Invalid SSE JSON") from None
                if not isinstance(chunk, dict) or "error" in chunk:
                    raise StreamProtocolError("Invalid completion chunk")
                if isinstance(chunk.get("model"), str):
                    result["reported_model"] = chunk["model"]
                if isinstance(chunk.get("usage"), dict):
                    result["usage"] = chunk["usage"]
                for choice in chunk.get("choices", []):
                    if choice.get("index", 0) != 0:
                        continue
                    delta = choice.get("delta") or {}
                    content = delta.get("content") or ""
                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if not isinstance(content, str) or not isinstance(reasoning, str):
                        raise StreamProtocolError("Non-string content")
                    result["raw_content"] += content
                    result["reasoning"] += reasoning
                    deltas = delta.get("tool_calls") or []
                    for call in deltas:
                        index = call["index"]
                        entry = calls.setdefault(
                            index,
                            {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if call.get("id"):
                            entry["id"] = call["id"]
                        function = call.get("function") or {}
                        for key in ("name", "arguments"):
                            entry["function"][key] += function.get(key) or ""
                    result["tool_calls"] = [calls[i] for i in sorted(calls)]
                    if content or reasoning or deltas:
                        now = time.perf_counter()
                        if first is None:
                            first = now
                            result["ttft"] = first - start
                        last = now
                    if choice.get("finish_reason") is not None:
                        result["finish_reason"] = choice["finish_reason"]
        if not done or result["finish_reason"] is None:
            # An abruptly closed HTTP 200 stream is NOT a completed sample.
            raise StreamProtocolError("Incomplete stream")
        tokens = result["usage"].get("completion_tokens")
        if (
            isinstance(tokens, int)
            and tokens > 1
            and first is not None
            and last is not None
            and last > first
        ):
            result["decode_tokens_per_second"] = (tokens - 1) / (last - first)
