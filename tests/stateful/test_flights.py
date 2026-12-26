import asyncio
from datetime import timedelta

import pytest

from mcp_crypto.adapters.fixture import load
from mcp_crypto.application.market_data import Key, Permit, Transient, Unavailable
from mcp_crypto.domain.quality import Checkpoint, Observation
from mcp_crypto.domain.replay import MappingRow, QuoteRow
from mcp_crypto.runtime.cache import Cache
from mcp_crypto.runtime.coordinator import Coordinator
from mcp_crypto.runtime.dispatch import Dispatcher

pytestmark = pytest.mark.asyncio
JOURNAL = load()
ROW = JOURNAL.rows[2]
assert isinstance(ROW, QuoteRow)
VALUE = ROW.value.model_copy(update={"sequence": "1"})
MAPPING = JOURNAL.rows[0]
assert isinstance(MAPPING, MappingRow)
KEY = Key(
    venue=VALUE.venue,
    native_id=VALUE.native_id,
    market=MAPPING.value.market,
    mapping_id="A",
    partition="local",
    epoch=1,
    generation=VALUE.source_generation,
    metric="bid",
)


class Script:
    def __init__(self) -> None:
        self.now = 0.0
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.valid = True
        self.fail = False
        self.resist = False
        self.calls = 0

    async def fetch(self, key: Key, permit: Permit) -> Observation:
        permit.consume()
        self.calls += 1
        self.ready.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            if not self.resist:
                raise
            await self.release.wait()
        if self.fail:
            raise Transient()
        return VALUE

    def coordinator(self, cache: Cache | None = None) -> Coordinator:
        dispatch = Dispatcher(self, clock=lambda: self.now, spacing=0.001, jitter=lambda a, b: 0)
        return Coordinator(dispatch, lambda key: self.valid, JOURNAL.checkpoint, cache)


async def test_C01_C02_waiters() -> None:
    peer = Script()
    owner = peer.coordinator()
    tasks = [asyncio.create_task(owner.read(KEY, 1)) for _ in range(100)]
    await peer.ready.wait()
    assert owner.waiters == 100
    peer.now = 0.2
    with pytest.raises(Unavailable, match="denied"):
        await owner.read(KEY, 0.2)
    tasks[0].cancel()
    await asyncio.gather(tasks[0], return_exceptions=True)
    peer.release.set()
    assert await asyncio.gather(*tasks[1:]) == [VALUE] * 99
    assert peer.calls == 1 and owner.waiters == 0
    await owner.close()
    assert not owner.tasks


@pytest.mark.parametrize("join,leave", [(0.2, False), (0.2, True), (0.35, False)])
async def test_X03_grace(join: float, leave: bool) -> None:
    peer = Script()
    cache = Cache(10)
    owner = peer.coordinator(cache)
    first = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    peer.now = 0.1
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    old = owner.flights[KEY]
    assert old.grace == 0.35
    peer.now = join
    second = asyncio.create_task(owner.read(KEY, 1))
    await asyncio.sleep(0)
    assert (owner.flights[KEY] is old) == (join < 0.35)
    peer.now = 0.35
    owner.expire(old)
    peer.now = 0.4
    if leave:
        second.cancel()
        await asyncio.gather(second, return_exceptions=True)
    peer.release.set()
    if leave:
        assert not cache.entries
    else:
        assert await second == VALUE
        assert peer.calls == (1 if join < 0.35 else 2)
    await owner.close()
    assert not owner.tasks and not owner.flights and not owner.waiters


async def test_C03_late_completion() -> None:
    peer = Script()
    peer.resist = True
    owner = peer.coordinator(Cache(2))
    task = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    old = owner.flights[KEY]
    peer.now = 0.25
    owner.expire(old)
    await asyncio.sleep(0)
    assert owner.dispatch.active == 1
    peer.ready.clear()
    next_task = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    assert owner.dispatch.active == 2
    peer.release.set()
    assert await next_task == VALUE
    await owner.close()
    assert owner.dispatch.active == 0 and len(owner.cache.entries) == 1


async def test_C04_C06_revocation_and_partition() -> None:
    peer = Script()
    owner = peer.coordinator(Cache(2))
    task = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    peer.valid = False
    peer.release.set()
    with pytest.raises(Unavailable):
        await task
    assert not owner.cache.entries
    peer.valid = True
    peer.now = 0.1
    assert await owner.read(KEY, 1) == VALUE
    assert await owner.read(KEY, 1) == VALUE
    peer.now = 0.2
    assert await owner.read(KEY.model_copy(update={"partition": "other"}), 1) == VALUE
    assert peer.calls == 3
    peer.valid = False
    with pytest.raises(Unavailable):
        await owner.read(KEY, 1)
    await owner.close()


async def test_C05_bounded_waiters() -> None:
    peer = Script()
    owner = peer.coordinator()
    tasks = [asyncio.create_task(owner.read(KEY, 1)) for _ in range(128)]
    await peer.ready.wait()
    with pytest.raises(Unavailable, match="waiter_limit"):
        await owner.read(KEY, 1)
    await owner.close()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(result, Unavailable) for result in results)
    assert owner.waiters == 0 and not owner.tasks


async def test_C08_breaker_and_probe() -> None:
    peer = Script()
    peer.fail = True
    peer.release.set()
    owner = peer.coordinator()
    for i in range(5):
        peer.now = float(i)
        with pytest.raises(Unavailable):
            await owner.read(KEY, peer.now + 1)
    assert owner.dispatch.open_until == 34
    with pytest.raises(Unavailable):
        await owner.read(KEY, 6)
    assert peer.calls == 5
    peer.now = 34
    peer.release.clear()
    peer.ready.clear()
    task = asyncio.create_task(owner.read(KEY, 35))
    await peer.ready.wait()
    await owner.close()
    await asyncio.gather(task, return_exceptions=True)
    assert not owner.dispatch.probe and owner.dispatch.open_until == 64
    peer.now = 64
    peer.release.set()
    peer.fail = False
    recovered = peer.coordinator()
    recovered.dispatch = owner.dispatch
    assert await recovered.read(KEY, 65) == VALUE
    assert recovered.dispatch.open_until is None
    await recovered.close()


async def test_real_loop_rejoin() -> None:
    peer = Script()
    owner = peer.coordinator()
    owner.dispatch.now = asyncio.get_running_loop().time
    start = owner.dispatch.now()
    with pytest.raises(Unavailable, match="deadline"):
        await owner.read(KEY, start + 0.02)
    pending = asyncio.create_task(owner.read(KEY, start + 1))
    await asyncio.sleep(0)
    peer.release.set()
    assert await pending == VALUE and peer.calls == 1
    await owner.close()


async def test_cache_freshness_and_order() -> None:
    cache = Cache(1)
    cache.put(KEY, VALUE, 0)
    cp = JOURNAL.checkpoint()
    assert cache.lookup(KEY, 1, cp, 5000) == VALUE
    assert cache.lookup(KEY, 5, cp, 5000) is None
    assert (
        cache.lookup(
            KEY,
            1,
            cp.model_copy(update={"evaluation_utc": cp.evaluation_utc + timedelta(seconds=5)}),
            5000,
        )
        is None
    )
    with pytest.raises(Unavailable, match="superseded"):
        cache.put(KEY, VALUE, 1)
    assert cache.lookup(KEY.model_copy(update={"epoch": 2}), 1, cp, 5000) is None


async def test_expired_deadline_cannot_commit() -> None:
    peer = Script()
    owner = peer.coordinator(Cache(1))
    task = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    peer.now = 3
    peer.release.set()
    with pytest.raises(Unavailable):
        await task
    assert not owner.cache.entries
    await owner.close()


async def test_rejoin_after_waiter_timeout() -> None:
    peer = Script()
    owner = peer.coordinator()
    peer.now = 0
    first = asyncio.create_task(owner.read(KEY, 0.15))
    await peer.ready.wait()
    peer.now = 0.16
    second = asyncio.create_task(owner.read(KEY, 0.31))
    await asyncio.sleep(0)
    peer.now = 0.2
    peer.release.set()
    assert await second == VALUE
    with pytest.raises(Unavailable):
        await first
    assert peer.calls == 1
    await owner.close()


async def test_unattested_or_invalid_time() -> None:
    peer = Script()
    owner = peer.coordinator()
    peer.release.set()
    owner.sample = lambda: JOURNAL.checkpoint().model_copy(update={"local_error_ms": None})
    with pytest.raises(Unavailable, match="clock_unknown"):
        await owner.read(KEY, 1)
    await owner.close()


async def test_cancel_before_dispatch_and_fault_recovery() -> None:
    peer = Script()
    owner = peer.coordinator()
    task = asyncio.create_task(owner.read(KEY, 1))
    await asyncio.sleep(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(0)
    assert peer.calls == 0 and not owner.flights
    peer.fail = True
    peer.release.set()
    with pytest.raises(Unavailable):
        await owner.read(KEY, 1)
    peer.now = 0.2
    peer.fail = False
    assert await owner.read(KEY, 1) == VALUE
    await owner.close()


async def test_detached_completion_and_late_timer() -> None:
    peer = Script()
    owner = peer.coordinator(Cache(1))
    task = asyncio.create_task(owner.read(KEY, 1))
    await peer.ready.wait()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    old = owner.flights[KEY]
    peer.now = 0.1
    peer.release.set()
    await asyncio.gather(*owner.tasks)
    assert not owner.flights and len(owner.cache.entries) == 1
    peer.now = 0.25
    owner.expire(old)
    assert await owner.read(KEY, 1) == VALUE and peer.calls == 1
    await owner.close()


async def test_producer_limit_and_no_leak() -> None:
    peer = Script()
    owner = peer.coordinator()
    tasks = [
        asyncio.create_task(owner.read(KEY.model_copy(update={"partition": str(i)}), 1))
        for i in range(32)
    ]
    await peer.ready.wait()
    assert len(owner.tasks) == 32
    with pytest.raises(Unavailable, match="producer_limit"):
        await owner.read(KEY, 1)
    await owner.close()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert not owner.tasks and not owner.flights and not owner.waiters


async def test_revoke_at_handoff() -> None:
    peer = Script()
    owner = peer.coordinator(Cache(1))
    owner.cache.put(KEY, VALUE, 0)

    def revoke() -> Checkpoint:
        peer.valid = False
        return JOURNAL.checkpoint()

    owner.sample = revoke
    with pytest.raises(Unavailable, match="denied"):
        await owner.read(KEY, 1)
    assert not peer.calls
    await owner.close()


@pytest.mark.parametrize("leave_first", [False, True])
async def test_real_loop_X03(leave_first: bool) -> None:
    peer = Script()
    owner = peer.coordinator(Cache(1))
    clock = asyncio.get_running_loop().time
    owner.dispatch.now = clock
    start = clock()
    first = asyncio.create_task(owner.read(KEY, start + 1))
    await asyncio.wait_for(peer.ready.wait(), 1)
    await asyncio.sleep(max(0, start + 0.1 - clock()))
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    flight = owner.flights[KEY]
    await asyncio.sleep(max(0, start + 0.2 - clock()))
    second = asyncio.create_task(owner.read(KEY, start + 1))
    await asyncio.sleep(0)
    assert owner.flights[KEY] is flight
    await asyncio.sleep(max(0, start + 0.35 - clock()))
    owner.expire(flight)
    await asyncio.sleep(max(0, start + 0.4 - clock()))
    if leave_first:
        second.cancel()
        await asyncio.gather(second, return_exceptions=True)
        assert not owner.flights and not owner.cache.entries
    else:
        peer.release.set()
        assert await second == VALUE
    await owner.close()
    assert peer.calls == 1 and not owner.waiters and not owner.tasks


async def test_real_loop_expired_rejoin() -> None:
    peer = Script()
    owner = peer.coordinator()
    clock = asyncio.get_running_loop().time
    owner.dispatch.now = clock
    first = asyncio.create_task(owner.read(KEY, clock() + 1))
    await asyncio.wait_for(peer.ready.wait(), 1)
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    old = owner.flights[KEY]
    assert old.grace is not None
    await asyncio.sleep(max(0, old.grace - clock()) + 0.01)
    peer.release.set()
    assert await owner.read(KEY, clock() + 1) == VALUE
    assert peer.calls == 2
    await owner.close()
