import asyncio
from dataclasses import replace
from typing import Any

import pytest
from starlette.types import Message, Scope

from mcp_crypto.adapters.fixture import load
from mcp_crypto.application.ports import Grant
from mcp_crypto.domain.quality import Checkpoint
from mcp_crypto.domain.replay import Entry
from mcp_crypto.interfaces.rest import Cursor, Invalid
from mcp_crypto.runtime.asgi import App, create
from mcp_crypto.runtime.gateway import Gateway

pytestmark = pytest.mark.asyncio
MARKET = {"base_id": "BTC", "quote_id": "USD"}
CASES = [
    ("list_markets", {"venue": "A"}),
    ("get_ticker", {"venue": "A", "market": MARKET, "metric": "bid"}),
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
    (
        "compare_quotes",
        {"venues": ["A", "B"], "market": MARKET, "metric": "bid", "checkpoint_id": "c5"},
    ),
]
GRANT = Grant("P", 1, frozenset({"A", "B"}))


class Spy:
    def __init__(self, grant: Grant, change: int = 0):
        self.grant = grant
        self.calls = 0
        self.change = change
        self.reads = 0
        self.journal = load()
        self.digest = self.journal.digest

    def current(self) -> Grant:
        self.calls += 1
        if self.calls == self.change:
            self.grant = replace(self.grant, partition="Q")
        return self.grant

    def checkpoint(self, name: str | None = None) -> Checkpoint:
        self.reads += 1
        return self.journal.checkpoint(name)

    def prefix(self, cp: Checkpoint) -> tuple[Entry, ...]:
        self.reads += 1
        return self.journal.prefix(cp)


@pytest.mark.parametrize("name,args", CASES)
@pytest.mark.parametrize("mcp", [True, False])
async def test_grants(name: str, args: dict[str, Any], mcp: bool) -> None:
    async def call(spy: Spy) -> bytes:
        gate = Gateway(spy, spy)
        output: list[bytes] = []

        async def send(status: int, data: bytes) -> None:
            output.append(data)

        if mcp:
            meta = {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            }
            await gate.respond(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": args, "_meta": meta},
                },
                send,
            )
        else:
            await gate.respond(args, send, tool=name)
        assert gate.active == 0
        return output[0]

    denied = Spy(replace(GRANT, venues=frozenset({"B"})))
    assert b"source_denied" in await call(denied) and denied.reads == 0
    ok = Spy(GRANT)
    assert b"receipt" in await call(ok) and ok.reads >= 2 and ok.calls == 5
    revoked = Spy(GRANT, 5)
    result = await call(revoked)
    assert b"receipt" not in result and b"source_denied" in result
    changed = Spy(GRANT, 2)
    assert b"source_denied" in await call(changed) and changed.reads == 0


async def test_cursor() -> None:
    now = 10.0
    cursor = Cursor(lambda: now)
    token = cursor.issue(b"scope", 1)
    assert cursor.read(b"scope", token) == 1
    for bad in (
        token + "=",
        token[:-1],
        token[:8] + ("B" if token[8] == "A" else "A") + token[9:],
        "x" * 2048,
        "!",
        cursor.issue(b"scope", 0),
    ):
        with pytest.raises(Invalid):
            cursor.read(b"scope", bad)
    with pytest.raises(Invalid):
        Cursor().read(b"scope", token)
    with pytest.raises(Invalid):
        cursor.read(b"different", token)
    now += 300
    with pytest.raises(Invalid):
        cursor.read(b"scope", token)


async def test_pressure() -> None:
    gate = Gateway(load(), Spy(GRANT))
    entered = asyncio.Event()
    count = 0

    async def send(status: int, body: bytes) -> None:
        nonlocal count
        if status == 503:
            assert body == b'{"error":"busy"}'
            return
        count += 1
        if count == 64:
            entered.set()
        await asyncio.Event().wait()

    tasks = [
        asyncio.create_task(gate.respond({"venue": "A"}, send, tool="list_markets"))
        for _ in range(64)
    ]
    try:
        await asyncio.wait_for(entered.wait(), 3)
        assert gate.active == 64
        await gate.respond({"venue": "A"}, send, tool="list_markets")
        assert gate.active == count == 64
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    assert gate.active == 0


def scope(app: App, path: str) -> Scope:
    return {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": [
            (b"host", app.host.encode()),
            (b"authorization", b"Bearer " + app.secret.encode()),
            (b"content-type", b"application/json"),
        ],
    }


async def test_perimeter(caplog: pytest.LogCaptureFixture) -> None:
    app, _ = create(8080)

    async def receive() -> Message:
        return {"type": "http.request", "body": b"{}"}

    async def reject(req: Scope, status: int) -> None:
        sent: list[Message] = []

        async def send(event: Message) -> None:
            sent.append(event)

        await app(req, receive, send)
        assert sent[0]["status"] == status
        assert "private_marker" not in str(sent)

    for i in range(10000):
        await reject(scope(app, "/private_marker/" + str(i)), 404)
    assert app.metrics.counts == {("POST", "unknown", 404): 10000}
    for key, value, status in [
        (b"origin", b"https://private_marker", 403),
        (b"host", b"private_marker", 421),
        (b"authorization", b"private_marker", 400),
        (b"content-encoding", b"gzip", 415),
    ]:
        req = scope(app, "/api/v2/list_markets")
        req["headers"].append((key, value))
        await reject(req, status)
    req = scope(app, "/api/v2/list_markets")
    req["query_string"] = b"venue=A"
    await reject(req, 401)
    req = scope(app, "/api/v2/list_markets")
    req["headers"].append(req["headers"][0])
    await reject(req, 421)
    req = scope(app, "/api/v1/utils/status")
    await reject(req, 410)
    req["headers"].pop(1)
    await reject(req, 401)
    assert "private_marker" not in caplog.text and app.secret not in caplog.text
    assert not app.requests and app.gate.active == 0


async def test_disconnect() -> None:
    app, _ = create(8080)
    events: asyncio.Queue[Message] = asyncio.Queue()
    events.put_nowait({"type": "http.request", "body": b'{"venue":"A"}'})
    started = asyncio.Event()

    async def send(event: Message) -> None:
        started.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(app(scope(app, "/api/v2/list_markets"), events.get, send))
    await asyncio.wait_for(started.wait(), 2)
    assert app.gate.active == 1
    events.put_nowait({"type": "http.disconnect"})
    await asyncio.wait_for(task, 2)
    assert app.gate.active == 0 and not app.requests
    events.put_nowait({"type": "http.request", "body": b'{"venue":"A"}'})
    delivered: list[Message] = []

    async def retry(event: Message) -> None:
        delivered.append(event)

    await app(scope(app, "/api/v2/list_markets"), events.get, retry)
    assert delivered[0]["status"] == 200 and b"BTC" in delivered[1]["body"]


async def test_error_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    app, _ = create(8080)

    def broken(*args: object) -> None:
        raise RuntimeError("private_marker")

    monkeypatch.setattr(app.gate.service, "execute", broken)

    async def send(status: int, data: bytes) -> None:
        assert status == 500 and b"internal_error" in data and b"private_marker" not in data

    await app.gate.respond({"venue": "A"}, send, tool="list_markets")
    assert app.gate.active == 0


async def test_page_binding() -> None:
    from mcp_crypto.domain.replay import Journal, MappingRow

    spy = Spy(GRANT)
    j = spy.journal
    mapping = j.rows[0]
    assert isinstance(mapping, MappingRow)
    second = mapping.model_copy(
        update={
            "offset": 7,
            "logical_id": "extra",
            "value": mapping.value.model_copy(
                update={"mapping_id": "extra", "native_id": "ETHUSD", "base_id": "ETH"}
            ),
        }
    )
    cp = j.checkpoint().model_copy(update={"frontier_offset": 7})
    spy.journal = Journal(rows=(*j.rows, second), checkpoints=(cp,), default="c4", digest="test")
    service = Gateway(spy, spy).service
    query = {"venue": "A", "limit": 1}
    first = service.execute("list_markets", query, GRANT)["result"]["data"]
    assert first["markets"][0]["base_id"] == "BTC"
    next_query = {**query, "cursor": first["next_cursor"]}
    page = service.execute("list_markets", next_query, GRANT)["result"]["data"]
    assert page["markets"][0]["base_id"] == "ETH" and page["next_cursor"] is None
    assert service.execute("list_markets", next_query, GRANT)["result"]["data"] == page
    spy.digest = "different-fixture"
    with pytest.raises(Invalid):
        service.execute("list_markets", next_query, GRANT)
    spy.digest = j.digest
    for changes in ({"venue": "B"}, {"limit": 2}, {"cursor": first["next_cursor"] + "!"}):
        with pytest.raises(Invalid):
            service.execute("list_markets", {**next_query, **changes}, GRANT)
    for grant in (replace(GRANT, partition="other"), replace(GRANT, epoch=2)):
        spy.grant = grant
        with pytest.raises(Invalid):
            service.execute("list_markets", next_query, grant)


async def test_lifetime() -> None:
    app, _ = create(8080)
    messages: list[Message] = []

    async def send(event: Message) -> None:
        messages.append(event)

    async def receive() -> Message:
        return {"type": "lifespan.startup"} if not messages else {"type": "lifespan.shutdown"}

    await app({"type": "websocket"}, receive, send)
    assert messages.pop()["type"] == "websocket.close"
    await app({"type": "lifespan"}, receive, send)
    assert [m["type"] for m in messages] == [
        "lifespan.startup.complete",
        "lifespan.shutdown.complete",
    ]
    assert not app.gate.ready
    messages.clear()
    await app(scope(app, "/api/v2/list_markets"), receive, send)
    assert messages[0]["status"] == 503
    with pytest.raises(ValueError):
        create(0)


async def test_slow_body_and_oversize(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_crypto.runtime import gateway

    app, _ = create(8080)

    async def slow() -> Message:
        raise TimeoutError

    sent: list[Message] = []

    async def send(event: Message) -> None:
        sent.append(event)

    await app(scope(app, "/api/v2/list_markets"), slow, send)
    assert sent[0]["status"] == 504
    monkeypatch.setattr(gateway, "MAX_OUTPUT", 32)

    async def bounded(status: int, data: bytes) -> None:
        assert status == 413 and b"output_too_large" in data and b"receipt" not in data

    await app.gate.respond({"venue": "A"}, bounded, tool="list_markets")
    assert app.gate.active == 0


async def test_invalid_grant() -> None:
    for invalid in (
        replace(GRANT, partition=""),
        replace(GRANT, epoch=-1),
        replace(GRANT, venues=frozenset()),
        replace(GRANT, venues=frozenset({"unknown"})),
    ):
        spy = Spy(invalid)
        gate = Gateway(spy, spy)

        async def send(status: int, data: bytes) -> None:
            assert status == 403 and b"source_denied" in data

        await gate.respond({"venue": "A"}, send, tool="list_markets")
        assert spy.reads == 0


async def test_shutdown_inflight() -> None:
    app, _ = create(8080)
    started = asyncio.Event()
    released = asyncio.Event()

    async def pending() -> None:
        started.set()
        await released.wait()

    task = asyncio.create_task(pending())
    app.requests.add(task)
    await started.wait()
    events = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}]

    async def receive() -> Message:
        return events.pop(0)

    async def send(event: Message) -> None:
        if event["type"] == "lifespan.startup.complete":
            released.set()

    await app({"type": "lifespan"}, receive, send)
    assert task.done() and not app.gate.ready


async def test_error_and_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_crypto.interfaces import mcp

    app, _ = create(8080)
    output: list[tuple[int, bytes]] = []

    async def send(status: int, data: bytes) -> None:
        output.append((status, data))

    async def expired(*args: object) -> None:
        raise TimeoutError

    monkeypatch.setattr(mcp, "dispatch", expired)
    await app.gate.respond({}, send)
    assert output[-1][0] == 504 and b"request_failed" in output[-1][1]
    assert app.gate.active == 0


async def test_cancel_and_reject() -> None:
    from mcp_crypto.runtime.gateway import decode

    with pytest.raises(ValueError):
        decode(b" " * 65537)
    app, _ = create(8080)

    async def disconnect() -> Message:
        return {"type": "http.disconnect"}

    async def send(event: Message) -> None:
        pytest.fail("disconnected request")

    with pytest.raises(asyncio.CancelledError):
        await app(scope(app, "/api/v2/list_markets"), disconnect, send)
    assert not app.requests
    req = scope(app, "/api/v2/list_markets")
    req["raw_path"] = b"/api/v2/%6cist_markets"
    events: list[Message] = []

    async def collect(event: Message) -> None:
        events.append(event)

    await app(req, disconnect, collect)
    assert events[0]["status"] == 400


async def test_encoded_limit() -> None:
    from datetime import timedelta

    from mcp_crypto.domain.replay import Candle, CandleRow, Journal

    j = load()
    cp = j.checkpoint()
    start = cp.event_horizon - timedelta(seconds=1)
    end = start + timedelta(minutes=1000)
    template = Candle(
        venue="A",
        native_id="BTCUSD",
        open_at=start,
        interval="1m",
        open="1" * 38,
        high="2" * 38,
        low="1" * 38,
        close="2" * 38,
        base_volume="1" * 38,
        quote_volume=None,
        finalized=True,
    )
    rows = tuple(
        CandleRow(
            offset=i + 7,
            logical_id=f"b{i}",
            revision=1,
            observed_at=end,
            supersedes=None,
            value=template.model_copy(update={"open_at": start + timedelta(minutes=i)}),
        )
        for i in range(1000)
    )
    cp = cp.model_copy(
        update={"event_horizon": end, "evaluation_utc": end, "frontier_offset": 1006}
    )
    gate = Gateway(
        Journal(rows=(*j.rows, *rows), checkpoints=(cp,), default="c4", digest="test"), Spy(GRANT)
    )
    body = {
        "venue": "A",
        "market": MARKET,
        "interval": "1m",
        "start": "2026-01-01T12:00:00Z",
        "end": end.isoformat().replace("+00:00", "Z"),
        "limit": 1000,
    }

    async def send(status: int, data: bytes) -> None:
        assert status in (400, 413) and b"output_too_large" in data and len(data) < 1024

    await gate.respond(body, send, tool="get_ohlcv")
    meta = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    await gate.respond(
        {
            "id": 1,
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "get_ohlcv", "arguments": body, "_meta": meta},
        },
        send,
    )
    assert gate.active == 0


async def test_delivery_readiness() -> None:
    spy = Spy(GRANT)
    gate = Gateway(spy, spy)
    sent: list[tuple[int, bytes]] = []

    async def send(status: int, data: bytes) -> None:
        sent.append((status, data))

    task = asyncio.create_task(gate.respond({"venue": "A"}, send, tool="list_markets"))
    await asyncio.sleep(0)
    assert spy.reads and not sent
    gate.ready = False
    await task
    assert sent[0][0] == 403 and b"source_denied" in sent[0][1]
    assert gate.active == 0


async def test_fixture_authority() -> None:
    spy = Spy(GRANT)
    for invalid in (frozenset(), frozenset({"live"})):
        with pytest.raises(ValueError):
            Gateway(spy, spy, venues=invalid)
    gate = Gateway(spy, spy, venues=frozenset({"A"}))

    async def send(status: int, data: bytes) -> None:
        assert status == 403

    await gate.respond({"venue": "A"}, send, tool="list_markets")
    assert spy.reads == 0
