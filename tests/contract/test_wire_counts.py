import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Literal

import pytest

from mcp_crypto.adapters.fixture import load
from mcp_crypto.adapters.live.synthetic import Synthetic
from mcp_crypto.adapters.live.transport import Peer
from mcp_crypto.application.market_data import Key, Permit, Transient, Unavailable
from mcp_crypto.domain.quality import Observation
from mcp_crypto.domain.replay import MappingRow, QuoteRow
from mcp_crypto.runtime.dispatch import Dispatcher

pytestmark = pytest.mark.asyncio
mapping, row = load().rows[0], load().rows[2]
assert isinstance(mapping, MappingRow) and isinstance(row, QuoteRow)
VALUE = row.value
KEY = Key(
    venue=row.value.venue,
    native_id=row.value.native_id,
    market=mapping.value.market,
    mapping_id="A",
    partition="local",
    epoch=1,
    generation=row.value.source_generation,
    metric="bid",
)
GOOD = b'{"price":"100.0000","sequence":"1","event_at":"2026-01-01T12:00:00Z","error_ms":0}'


def response(body: bytes) -> bytes:
    return (
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
        + str(len(body)).encode()
        + b"\r\n\r\n"
        + body
    )


@dataclass
class Server:
    replies: list[bytes]
    counts: list[int] = field(default_factory=list)
    connections: int = 0

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        try:
            while self.replies:
                data = await reader.readuntil(b"\r\n\r\n")
                self.counts.append(int(data.lower().split(b"x-permit: ")[1].splitlines()[0]))
                reply = self.replies.pop(0)
                writer.write(reply)
                await writer.drain()
                if reply != response(GOOD) and b'"price":"1"' not in reply:
                    break
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()


async def test_X04_peer_counts() -> None:
    server = Server(
        [
            response(GOOD),
            response(GOOD),
            b"",
            response(GOOD)[:-1],
            b"HTTP/1.1 302 Found\r\nLocation: https://example.invalid/\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2097153\r\n\r\n",
            response(b'{"price":"1","price":"2"}'),
            response(GOOD),
        ]
    )
    listener = await asyncio.start_server(server.handle, "127.0.0.1", 0)
    peer = Peer(listener.sockets[0].getsockname()[1])
    dispatch = Dispatcher(Synthetic(peer, KEY, VALUE), spacing=0.001)
    try:
        async with listener:
            for i in range(8):
                deadline = dispatch.now() + 2
                if i in (0, 1, 7):
                    result = await dispatch.fetch(KEY, deadline, lambda: True, lambda sent: None)
                    assert result.price == "100.0000"
                else:
                    with pytest.raises(Unavailable):
                        await dispatch.fetch(KEY, deadline, lambda: True, lambda sent: None)
            assert server.counts == list(dispatch.ledger) == list(range(1, 9))
            assert server.connections == 5 and dispatch.active == 0
    finally:
        await peer.close()


class Faults:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[int] = []
        self.active = self.peak = 0
        self.now = 0.0

    async def fetch(self, key: Key, permit: Permit) -> Observation:
        permit.consume()
        self.calls.append(permit.number)
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.now += 0.01
        try:
            await asyncio.sleep(0)
            if self.fail or len(self.calls) % 2:
                raise Transient()
            return VALUE
        finally:
            self.active -= 1


async def test_64_cold_keys() -> None:
    provider = Faults(fail=True)
    dispatch = Dispatcher(provider, clock=lambda: provider.now, spacing=0.001)
    results = await asyncio.gather(
        *(
            dispatch.fetch(
                KEY.model_copy(update={"native_id": str(i)}), 3, lambda: True, lambda sent: None
            )
            for i in range(64)
        ),
        return_exceptions=True,
    )
    assert all(isinstance(r, Unavailable) for r in results)
    assert dispatch.open_until and 5 <= dispatch.sends <= 7
    assert provider.peak <= 3 and list(dispatch.ledger) == provider.calls
    assert not dispatch.active and not any(dispatch.queues)


async def test_retry_budget() -> None:
    provider = Faults()
    dispatch = Dispatcher(
        provider, clock=lambda: provider.now, spacing=0.001, jitter=lambda a, b: 0
    )
    for _ in range(100):
        try:
            await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
        except Unavailable:
            pass
    assert dispatch.originals == 100 and dispatch.sends == 110
    assert list(dispatch.ledger) == provider.calls


async def test_C07_cooldown() -> None:
    class Limited:
        async def fetch(self, key: Key, permit: Permit) -> Observation:
            permit.consume()
            raise Transient(60)

    dispatch = Dispatcher(Limited(), clock=lambda: 0.0)
    for _ in range(2):
        with pytest.raises(Unavailable):
            await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
    assert dispatch.sends == 1 and dispatch.cooldown == 60


async def test_no_replay() -> None:
    clock = [0.0]

    class Replay:
        async def fetch(self, key: Key, permit: Permit) -> Observation:
            permit.consume()
            clock[0] = 1.0
            permit.consume()
            return VALUE

    dispatch = Dispatcher(Replay(), clock=lambda: clock[0])
    with pytest.raises(Unavailable, match="invalid_permit"):
        await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
    assert dispatch.sends == 1 and not dispatch.active


async def test_C09_queue_fairness_and_cancellation() -> None:
    provider = Faults()
    provider.now = 0
    dispatch = Dispatcher(provider, clock=lambda: provider.now, spacing=0.001)
    dispatch.active = 3
    order: list[bool] = []

    async def request(history: bool) -> Observation:
        return await dispatch.fetch(
            KEY,
            3,
            lambda: True,
            lambda sent: order.append(history) if sent else None,
            history=history,
        )

    tasks = [asyncio.create_task(request(False)) for _ in range(32)]
    tasks.extend(asyncio.create_task(request(True)) for _ in range(16))
    await asyncio.sleep(0)
    assert [len(queue) for queue in dispatch.queues] == [32, 16]
    with pytest.raises(Unavailable, match="queue_full"):
        await request(False)
    tasks[-1].cancel()
    await asyncio.gather(tasks[-1], return_exceptions=True)
    assert not dispatch.sends
    dispatch.active = 0
    dispatch.wake()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert not any(dispatch.queues) and not dispatch.active
    assert provider.peak <= 3
    assert order[:5] == [False] * 4 + [True]


async def test_rate_and_cancel_before_send() -> None:
    provider = Faults()
    dispatch = Dispatcher(provider, clock=lambda: provider.now, spacing=1)
    with pytest.raises(Unavailable):
        await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
    task = asyncio.create_task(dispatch.fetch(KEY, 3, lambda: True, lambda sent: None))
    await asyncio.sleep(0)
    assert dispatch.sends == 1 and len(dispatch.queues[0]) == 1
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert not any(dispatch.queues) and dispatch.sends == 1
    provider.now = 1
    assert await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None) == VALUE


async def test_pre_send_fault_does_not_earn_credit() -> None:
    class Failed:
        async def fetch(self, key: Key, permit: Permit) -> Observation:
            raise Unavailable("local_failure")

    dispatch = Dispatcher(Failed(), clock=lambda: 0.0)
    for _ in range(10):
        with pytest.raises(Unavailable):
            await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
    assert dispatch.originals == dispatch.credits == dispatch.sends == 0


async def test_health_before_release(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = Faults(fail=True)
    dispatch = Dispatcher(provider, clock=lambda: provider.now, spacing=0.001)
    observed: list[int] = []
    finish = dispatch.finish

    def record(epoch: int, result: Literal["ok", "fail", "other"]) -> None:
        observed.append(dispatch.active)
        finish(epoch, result)

    monkeypatch.setattr(dispatch, "finish", record)
    with pytest.raises(Unavailable):
        await dispatch.fetch(KEY, 3, lambda: True, lambda sent: None)
    assert observed == [1] and dispatch.active == 0


async def test_cancel_after_send_does_not_replay() -> None:
    received = asyncio.Event()
    closed = asyncio.Event()

    async def hold(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await reader.readuntil(b"\r\n\r\n")
            received.set()
            assert await reader.read() == b""
        finally:
            writer.close()
            await writer.wait_closed()
            closed.set()

    listener = await asyncio.start_server(hold, "127.0.0.1", 0)
    peer = Peer(listener.sockets[0].getsockname()[1])
    dispatcher = Dispatcher(Synthetic(peer, KEY, VALUE))
    async with listener:
        task = asyncio.create_task(
            dispatcher.fetch(KEY, dispatcher.now() + 3, lambda: True, lambda sent: None)
        )
        await asyncio.wait_for(received.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(closed.wait(), 2)
    assert not dispatcher.active and dispatcher.sends == 1 and peer.writer is None


async def test_peer_is_loopback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    addresses: list[str] = []

    async def connect(host: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        addresses.append(host)
        raise OSError()

    monkeypatch.setattr(asyncio, "open_connection", connect)
    with pytest.raises(ValueError):
        Peer(0)
    peer = Peer(8080)
    dispatcher = Dispatcher(Synthetic(peer, KEY, VALUE))
    with pytest.raises(Unavailable):
        await dispatcher.fetch(
            KEY.model_copy(update={"native_id": "unknown"}),
            dispatcher.now() + 3,
            lambda: True,
            lambda sent: None,
        )
    assert not addresses
    with pytest.raises(Unavailable):
        await dispatcher.fetch(KEY, dispatcher.now() + 3, lambda: True, lambda sent: None)
    assert addresses == ["127.0.0.1"] and not dispatcher.sends


@pytest.mark.parametrize(
    "body",
    [
        GOOD.replace(b"100.0000", b"1e2"),
        GOOD.replace(b"100.0000", b"0"),
        GOOD.replace(b"100.0000", b"NaN"),
        GOOD.replace(b"100.0000", b"1" * 39),
        GOOD.replace(b"00Z", b"00.1234567Z"),
        GOOD.replace(b"error_ms", b"unknown"),
        b"[" * 18 + b"]" * 18,
        b"\xff",
    ],
)
async def test_invalid_ticker(body: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    peer = Peer(8080)

    async def read(permit: Permit) -> bytes:
        permit.consume()
        return body

    monkeypatch.setattr(peer, "request", read)
    dispatcher = Dispatcher(Synthetic(peer, KEY, VALUE))
    with pytest.raises(Unavailable, match="invalid_ticker"):
        await dispatcher.fetch(KEY, dispatcher.now() + 3, lambda: True, lambda sent: None)
    assert dispatcher.sends == 1 and not dispatcher.active
