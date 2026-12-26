import asyncio
import json
import socket
import sys
from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import httpx2
import pytest
from jsonschema import validate  # type: ignore[import-untyped]
from mcp import Client, StdioServerParameters, types
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mcp_crypto.runtime.asgi import App, loopback

pytestmark = pytest.mark.asyncio
MARKET = {"base_id": "BTC", "quote_id": "USD"}
COMPARE = {"market": MARKET, "venues": ["A", "B"], "metric": "bid"}
CASES: list[tuple[str, dict[str, Any]]] = [
    ("list_markets", {"venue": "A"}),
    ("get_ticker", {"venue": "A", "market": MARKET, "metric": "bid"}),
    ("get_ticker", {"venue": "A", "market": MARKET, "metric": "ask"}),
    (
        "get_ohlcv",
        {
            "venue": "A",
            "market": MARKET,
            "interval": "1m",
            "start": "2026-01-01T12:00:00Z",
            "end": "2026-01-01T12:01:00Z",
        },
    ),
    *(("compare_quotes", {**COMPARE, "checkpoint_id": cp}) for cp in ("c4", "c5", "c6r")),
    ("compare_quotes", {**COMPARE, "partial": "false"}),
]


class Bearer(httpx2.Auth):
    def __init__(self, token: str):
        self.token = token

    def auth_flow(
        self, request: httpx2.Request
    ) -> Generator[httpx2.Request, httpx2.Response, None]:
        request.headers["authorization"] = "Bearer " + self.token
        yield request


class InterruptOnce:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.interrupted = asyncio.Event()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self.interrupted.is_set():
            await self.app(scope, receive, send)
            return

        async def pause(event: Message) -> None:
            if event["type"] == "http.response.body":
                await asyncio.Event().wait()
            await send(event)

        await self.app(scope, receive, pause)
        self.interrupted.set()


@asynccontextmanager
async def local(interrupt: bool = False) -> AsyncIterator[tuple[str, str]]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(64)
        port = listener.getsockname()[1]
        server, token = loopback(port)
        if interrupt:
            assert isinstance(server.config.app, App)
            server.config.app = InterruptOnce(server.config.app)
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(8):
                while not server.started and not task.done():
                    await asyncio.sleep(0.01)
                assert server.started
            yield f"http://127.0.0.1:{port}", token
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=9)


async def collect(client: Client) -> list[dict[str, Any]]:
    assert client.protocol_version == "2026-07-28"
    assert client.server_capabilities.model_dump(exclude_none=True) == {
        "tools": {"list_changed": False}
    }
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {name for name, _ in CASES}
    answers = []
    for name, args in CASES:
        tool = tools[name]
        assert tool.annotations and tool.annotations.read_only_hint
        result = await client.call_tool(name, args)
        assert result.result_type == "complete"
        assert (
            result.meta
            and result.meta["io.modelcontextprotocol/serverInfo"]["name"] == "mcp-crypto"
        )
        assert isinstance(result.content[0], types.TextContent)
        payload = json.loads(result.content[0].text)
        assert payload == result.structured_content
        validate(payload, tool.output_schema)
        assert "exact_bps" not in str(payload)
        assert result.is_error == (payload["result"]["status"] == "error")
        answers.append(payload)
    assert [v["result"]["status"] for v in answers] == [
        "ok",
        "ok",
        "unavailable",
        "unavailable",
        "ok",
        "unavailable",
        "ok",
        "error",
    ]
    assert answers[4]["result"]["data"]["range_bps"] == "198.02"
    assert answers[5]["result"]["data"] is None and answers[5]["result"]["reasons"] == ["stale"]
    assert answers[6]["result"]["data"]["range_bps"] == "99.50"
    return answers


async def test_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_crypto.runtime.stdio"])
    async with Client(params, mode="auto", read_timeout_seconds=5) as stdio:
        expected = await collect(stdio)
    async with local() as (url, token):
        async with Client(
            url + "/mcp", auth=Bearer(token), mode="auto", read_timeout_seconds=5
        ) as http:
            assert await collect(http) == expected
        async with httpx.AsyncClient(
            base_url=url, trust_env=False, headers={"Authorization": "Bearer " + token}
        ) as rest:
            for (name, args), payload in zip(CASES, expected, strict=True):
                response = await rest.post("/api/v2/" + name, json=args)
                assert response.status_code == (
                    422 if payload["result"]["status"] == "error" else 200
                )
                assert response.json() == payload

                meta = {
                    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                    "io.modelcontextprotocol/clientCapabilities": {},
                }
                response = await rest.post(
                    "/mcp",
                    headers={
                        "Mcp-Protocol-Version": "2026-07-28",
                        "Mcp-Method": "tools/call",
                        "Mcp-Name": name,
                        "Accept": "application/json, text/event-stream",
                    },
                    json={
                        "jsonrpc": "2.0",
                        "id": "raw",
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args, "_meta": meta},
                    },
                )
                assert response.status_code == 200
                result = response.json()["result"]
                assert (
                    result["structuredContent"]
                    == payload
                    == json.loads(result["content"][0]["text"])
                )


async def test_raw_stdio() -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "mcp_crypto.runtime.stdio",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert process.stdin and process.stdout
    try:
        async with asyncio.timeout(10):
            for cp, expected in (("c4", "198.02"), ("c5", None), ("c6r", "99.50")):
                body = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "compare_quotes",
                        "arguments": {**COMPARE, "checkpoint_id": cp},
                        "_meta": {
                            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                            "io.modelcontextprotocol/clientCapabilities": {},
                        },
                    },
                }
                process.stdin.write(json.dumps(body).encode() + b"\n")
                await process.stdin.drain()
                response = json.loads(await process.stdout.readline())
                answer = response["result"]["structuredContent"]["result"]
                assert (answer["data"]["range_bps"] if answer["data"] else None) == expected
            process.stdin.write(b"x" * 65537)
            await process.stdin.drain()
            assert await process.stdout.read() == b""
            assert await process.wait() == 0
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def test_stalled_stdin() -> None:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "mcp_crypto.runtime.stdio",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert process.stdin and process.stdout
    try:
        process.stdin.write(b'{"jsonrpc":')
        await process.stdin.drain()
        assert await asyncio.wait_for(process.wait(), 10) == 0
        assert await process.stdout.read() == b""
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def test_http_interrupted_replay() -> None:
    async with local(interrupt=True) as (url, secret):
        headers = {
            "Authorization": "Bearer " + secret,
            "Mcp-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "compare_quotes",
            "Accept": "application/json, text/event-stream",
        }
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "compare_quotes",
                "arguments": COMPARE,
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                    "io.modelcontextprotocol/clientCapabilities": {},
                },
            },
        }
        async with httpx.AsyncClient(trust_env=False, timeout=5) as raw:
            async with raw.stream("POST", url + "/mcp", json=body, headers=headers) as first:
                assert first.status_code == 200
            reply = await raw.post(url + "/mcp", json={**body, "id": 2}, headers=headers)
            assert reply.status_code == 200
            assert reply.json()["id"] == 2
            assert (
                reply.json()["result"]["structuredContent"]["result"]["data"]["range_bps"]
                == "198.02"
            )
