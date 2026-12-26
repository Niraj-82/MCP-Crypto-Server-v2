import asyncio
import json
from typing import Any

import pytest
from starlette.types import Message, Scope

from mcp_crypto.runtime.asgi import App, create
from mcp_crypto.runtime.gateway import LIMIT, decode
from mcp_crypto.runtime.stdio import serve

pytestmark = pytest.mark.asyncio
VERSION = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": VERSION,
    "io.modelcontextprotocol/clientCapabilities": {},
}
BASE = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}
HEADERS = {
    "accept": "application/json, text/event-stream",
    "mcp-method": "tools/list",
    "mcp-protocol-version": VERSION,
    "content-type": "application/json",
}


async def request(
    app: App,
    body: bytes = b"{}",
    path: str = "/mcp",
    method: str = "POST",
    headers: dict[str, str] | None = None,
    stream: bool = False,
) -> tuple[int, bytes]:
    values = {
        "host": app.host,
        "authorization": "Bearer " + app.secret,
        **HEADERS,
        **(headers or {}),
    }
    if not stream:
        values["content-length"] = str(len(body))
    scope: Scope = {
        "type": "http",
        "path": path,
        "method": method,
        "headers": [(k.encode(), v.encode()) for k, v in values.items()],
    }
    events: asyncio.Queue[Message] = asyncio.Queue()
    if stream:
        events.put_nowait({"type": "http.request", "body": body[:100], "more_body": True})
    events.put_nowait({"type": "http.request", "body": body[100:] if stream else body})
    sent: list[Message] = []

    async def send(event: Message) -> None:
        sent.append(event)

    await app(scope, events.get, send)
    return int(sent[0]["status"]), bytes(sent[1]["body"])


async def test_matrix() -> None:
    app, _ = create(8080)

    async def rpc(body: dict[str, Any], headers: dict[str, str], status: int, code: int) -> None:
        actual, raw = await request(app, json.dumps(body).encode(), headers=headers)
        assert actual == status and json.loads(raw)["error"]["code"] == code
        assert b"private_marker" not in raw

    call: dict[str, Any] = {
        **BASE,
        "method": "tools/call",
        "params": {"_meta": META, "name": "list_markets", "arguments": {"venue": "A"}},
    }
    mirror = {"mcp-method": "tools/call", "mcp-name": "list_markets"}
    status, raw = await request(app, json.dumps(call).encode(), headers=mirror)
    assert (
        status == 200 and json.loads(raw)["result"]["structuredContent"]["result"]["status"] == "ok"
    )
    await rpc(call, {"mcp-method": "tools/call"}, 400, -32020)
    await rpc({**call, "params": {**call["params"], "arguments": None}}, mirror, 400, -32602)
    await rpc({**call, "params": {**call["params"], "extra": "x"}}, mirror, 400, -32602)
    await rpc({**BASE, "extra": "x"}, {}, 400, -32600)
    await rpc(
        {**BASE, "params": {"_meta": {**META, "io.modelcontextprotocol/clientCapabilities": []}}},
        {},
        400,
        -32602,
    )
    await rpc({**BASE, "method": "initialize"}, {"mcp-method": "initialize"}, 404, -32601)
    await rpc(call, {**mirror, "mcp-name": "get_ticker"}, 400, -32020)
    await rpc(BASE, {"mcp-method": "ping"}, 400, -32020)
    await rpc(BASE, {"mcp-protocol-version": ""}, 400, -32020)
    await rpc(
        {**BASE, "params": {"_meta": {**META, "io.modelcontextprotocol/protocolVersion": "2099"}}},
        {"mcp-protocol-version": "2099"},
        400,
        -32022,
    )
    await rpc({**BASE, "method": "private_marker"}, {"mcp-method": "private_marker"}, 404, -32601)
    await rpc(
        {**call, "params": {**call["params"], "name": "private_marker"}},
        {**mirror, "mcp-name": "private_marker"},
        400,
        -32602,
    )
    await rpc({**BASE, "params": {}}, {}, 400, -32602)
    await rpc({**BASE, "params": {"_meta": META, "cursor": "x"}}, {}, 400, -32602)
    invalid: object
    for invalid in (None, True, 1.5, [], {}):
        await rpc({**BASE, "id": invalid}, {}, 400, -32700 if invalid == 1.5 else -32600)
    for method in ("GET", "DELETE"):
        assert (await request(app, method=method))[0] == 405
    assert (await request(app, headers={"accept": "application/json"}))[0] == 406
    assert await request(
        app,
        b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":1}}',
        headers={"mcp-method": "notifications/cancelled"},
    ) == (202, b"")
    for method in ("server/discover", "tools/list"):
        body = {**BASE, "method": method, "id": "reuse"}
        status, raw = await request(
            app,
            json.dumps(body).encode(),
            headers={"mcp-method": method, "mcp-session-id": "ignored", "last-event-id": "ignored"},
        )
        assert status == 200 and json.loads(raw)["result"]["resultType"] == "complete"


async def test_boundaries() -> None:
    app, _ = create(8080)
    exact = json.dumps(BASE).encode().ljust(LIMIT)
    for stream in (True, False):
        assert (await request(app, exact, stream=stream))[0] == 200
        for n in (LIMIT + 1, 65 * 1024):
            assert (await request(app, exact.ljust(n), stream=stream))[0] == 413
    for raw in (
        b'{"id":1,"id":2}',
        b'{"n":NaN}',
        b'{"n":Infinity}',
        b'{"n":1e999}',
        rb'{"n":"\ud800"}',
        b'{"n":' + b"[" * 16 + b"0" + b"]" * 16 + b"}",
        b'{"n":[' + b"1," * 2047 + b"1]}",
        b"[]",
        bytes([255]),
        b"{}",
        b"{",
    ):
        if raw != b"{}":
            with pytest.raises(ValueError):
                decode(raw)
        assert (await request(app, raw))[0] == 400
    assert (await request(app, headers={"content-encoding": "gzip"}))[0] == 415
    assert (await request(app, headers={"host": "wrong"}))[0] == 421
    assert (await request(app, headers={"authorization": "Bearer private_marker"}))[0] == 401
    assert (await request(app, headers={"x-large": "x" * 17000}))[0] == 431
    assert (await request(app, headers={"transfer-encoding": "gzip"}, stream=True))[0] == 400
    assert (await request(app, headers={"content-length": "10"}, stream=True))[0] == 400
    assert (
        await request(
            app,
            headers={"accept": "application/json, text/event-stream", "mcp-protocol-version": ""},
        )
    )[0] == 400
    assert (await request(app, headers={"content-type": "text/plain"}))[0] == 415
    assert (await request(app, headers={"transfer-encoding": "chunked"}))[0] == 400


async def test_stdio_frames() -> None:
    exact = json.dumps({**BASE, "method": "server/discover"}).encode().ljust(LIMIT)
    for data, expected in (
        (exact + b"\n", 1),
        (exact + b"\r\n" + exact + b"\n", 0),
        (exact + b" ", 0),
        (exact, 0),
        (b"bad\n" + exact + b"\n", 2),
    ):
        app, _ = create(8080)
        remaining = data
        output: list[bytes] = []

        async def read(n: int) -> bytes:
            nonlocal remaining
            chunk = remaining[: min(17, n)]
            remaining = remaining[len(chunk) :]
            return chunk

        async def write(line: bytes, output: list[bytes] = output) -> None:
            output.append(line)

        await serve(app.gate, read, write)
        assert len(output) == expected and app.gate.active == 0
        for line in output:
            assert line.endswith(b"\n") and json.loads(line)["jsonrpc"] == "2.0"


async def test_stdio_cancellation() -> None:
    app, _ = create(8080)
    messages = [
        json.dumps(BASE).encode() + b"\n",
        b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":1}}\n',
    ]

    async def read(n: int) -> bytes:
        return messages.pop(0) if messages else b""

    async def write(data: bytes) -> None:
        pytest.fail("cancelled response")

    await serve(app.gate, read, write)
    assert app.gate.active == 0


async def test_stdio_notifications() -> None:
    app, _ = create(8080)
    messages = [
        json.dumps(BASE).encode() + b"\n",
        b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":true}}\n',
        b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n',
        b'{"jsonrpc":"2.0","method":"unknown"}\n',
        b'{"jsonrpc":"2.0","method":"tools/list"}\n',
        b'{"jsonrpc":"2.0","method":1}\n',
    ]
    output: list[dict[str, Any]] = []

    async def read(n: int) -> bytes:
        return messages.pop(0) if messages else b""

    async def write(data: bytes) -> None:
        output.append(json.loads(data))

    await serve(app.gate, read, write)
    assert len(output) == 2
    assert any(item["id"] == 1 and "result" in item for item in output)
    assert any(item["id"] is None and item["error"]["code"] == -32600 for item in output)
