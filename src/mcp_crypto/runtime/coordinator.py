"""A03. One loop, one venue. A retired producer retains capacity until exit."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from mcp_crypto.application.market_data import Key, Unavailable
from mcp_crypto.domain.quality import Checkpoint, Observation, quality

from .cache import Cache
from .dispatch import Dispatcher


@dataclass
class Flight:
    key: Key
    deadline: float
    future: asyncio.Future[Observation | None]
    waiters: dict[object, float] = field(default_factory=dict)
    sent: bool = False
    grace: float | None = None
    task: asyncio.Task[None] | None = None
    timer: asyncio.TimerHandle | None = None

    def mark_sent(self, sent: bool) -> None:
        self.sent = sent


class Coordinator:
    def __init__(
        self,
        dispatch: Dispatcher,
        authorized: Callable[[Key], bool],
        sample: Callable[[], Checkpoint],
        cache: Cache | None = None,
    ):
        self.dispatch = dispatch
        self.authorized = authorized
        self.sample = sample
        self.cache = cache or Cache()
        self.loop = asyncio.get_running_loop()
        self.flights: dict[Key, Flight] = {}
        self.tasks: set[asyncio.Task[None]] = set()
        self.waiters = 0
        self.ready = True

    def valid(self, key: Key) -> bool:
        return self.ready and self.authorized(key)

    def retire(self, flight: Flight) -> None:
        if self.flights.get(flight.key) is not flight:
            return
        del self.flights[flight.key]
        if flight.timer:
            flight.timer.cancel()
        flight.future.set_result(None)
        if flight.task and flight.task is not asyncio.current_task():
            flight.task.cancel()

    def expire(self, flight: Flight) -> None:
        now = self.dispatch.now()
        if self.flights.get(flight.key) is not flight:
            return
        if now >= flight.deadline or (
            not flight.waiters and flight.grace is not None and now >= flight.grace
        ):
            self.retire(flight)
        elif not flight.waiters and flight.grace is not None:
            if flight.timer:
                flight.timer.cancel()
            flight.timer = self.loop.call_later(flight.grace - now, self.expire, flight)

    def release(self, flight: Flight, token: object) -> None:
        if token not in flight.waiters:
            return
        del flight.waiters[token]
        self.waiters -= 1
        if flight.waiters or self.flights.get(flight.key) is not flight:
            return
        now = self.dispatch.now()
        end = min(now + 0.25, flight.deadline, flight.grace or flight.deadline)
        if not flight.sent or now >= end:
            self.retire(flight)
            return
        flight.grace = end
        self.expire(flight)

    def prune(self, flight: Flight) -> None:
        now = self.dispatch.now()
        for token, deadline in tuple(flight.waiters.items()):
            if deadline <= now:
                self.release(flight, token)
        self.expire(flight)

    async def produce(self, flight: Flight) -> None:
        key = flight.key

        def eligible() -> bool:
            self.prune(flight)
            return bool(flight.waiters) and self.flights.get(key) is flight and self.valid(key)

        try:
            await asyncio.sleep(0)
            value = await self.dispatch.fetch(key, flight.deadline, eligible, flight.mark_sent)
            self.prune(flight)
            if self.flights.get(key) is not flight or not self.valid(key):
                return
            if (
                value.venue,
                value.native_id,
                value.unit,
                value.metric,
                value.source_generation,
            ) != (key.venue, key.native_id, key.market.quote_id, key.metric, key.generation):
                return
            if not quality(value, self.sample(), 5000):
                self.cache.put(key, value, self.dispatch.now())
            if flight.timer:
                flight.timer.cancel()
            del self.flights[key]
            flight.future.set_result(value)
        except Unavailable:
            return
        finally:
            self.retire(flight)

    def done(self, task: asyncio.Task[None]) -> None:
        self.tasks.remove(task)
        if not task.cancelled():
            task.exception()

    async def read(self, key: Key, deadline: float, max_age_ms: int = 5000) -> Observation:
        now = self.dispatch.now()
        if not self.valid(key) or not now < deadline or not 1 <= max_age_ms <= 5000:
            raise Unavailable("denied")
        value = self.cache.lookup(key, now, self.sample(), max_age_ms)
        if value is None:
            flight = self.flights.get(key)
            if flight:
                self.prune(flight)
                flight = self.flights.get(key)
            if self.waiters >= 512 or (flight and len(flight.waiters) >= 128):
                raise Unavailable("waiter_limit")
            if flight is None:
                if len(self.tasks) >= 32:
                    raise Unavailable("producer_limit")
                flight = Flight(key, now + 3, self.loop.create_future())
                self.flights[key] = flight
                flight.task = self.loop.create_task(self.produce(flight))
                self.tasks.add(flight.task)
                flight.task.add_done_callback(self.done)
            if flight.timer:
                flight.timer.cancel()
                flight.timer = None
            token = object()
            flight.waiters[token] = deadline
            self.waiters += 1
            try:
                async with asyncio.timeout(deadline - now):
                    value = await asyncio.shield(flight.future)
            except TimeoutError:
                raise Unavailable("deadline") from None
            finally:
                self.release(flight, token)
        if value is None:
            raise Unavailable("upstream_unavailable")
        if reason := quality(value, self.sample(), max_age_ms):
            raise Unavailable(reason)
        if not self.valid(key) or self.dispatch.now() >= deadline:
            raise Unavailable("denied")
        return value

    async def close(self) -> None:
        self.ready = False
        for flight in tuple(self.flights.values()):
            self.retire(flight)
        if self.tasks:
            _, pending = await asyncio.wait(self.tasks, timeout=2)
            if pending:
                raise Unavailable("drain_timeout")
