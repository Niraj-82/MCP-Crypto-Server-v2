"""A05/06. One owner per upstream scope. No transport retries."""

import asyncio
import random
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from mcp_crypto.application.market_data import Key, Permit, Provider, Transient, Unavailable
from mcp_crypto.domain.quality import Observation


@dataclass
class Ticket:
    deadline: float
    eligible: Callable[[], bool]
    wake: asyncio.Event
    retry: bool
    history: bool
    consumed: bool = False


class Dispatcher:
    def __init__(
        self,
        provider: Provider,
        *,
        spacing: float = 1.0,
        clock: Callable[[], float] | None = None,
        jitter: Callable[[float, float], float] = random.uniform,
    ):
        if not 0 < spacing <= 60:
            raise ValueError("invalid_spacing")
        self.provider = provider
        self.now = clock or asyncio.get_running_loop().time
        self.jitter = jitter
        self.spacing = spacing
        self.queues: tuple[deque[Ticket], deque[Ticket]] = (deque(), deque())
        self.active = self.history = self.turn = 0
        self.credits = self.originals = self.sends = self.issued = 0
        self.next_send = self.cooldown = 0.0
        self.failures = self.epoch = 0
        self.open_until: float | None = None
        self.probe = False
        self.delayed = 0
        self.ledger: deque[int] = deque(maxlen=512)

    def wake(self) -> None:
        for queue in self.queues:
            if queue:
                queue[0].wake.set()

    def choose(self) -> Ticket | None:
        if self.active >= 3 or self.probe:
            return None
        interactive, history = self.queues
        if history and self.history < 2 and (self.turn == 4 or not interactive):
            return history[0]
        return interactive[0] if interactive else None

    async def admit(self, ticket: Ticket) -> None:
        queue = self.queues[ticket.history]
        if len(queue) >= (16 if ticket.history else 32):
            raise Unavailable("queue_full")
        queue.append(ticket)
        try:
            while True:
                now = self.now()
                if not ticket.eligible() or now >= ticket.deadline:
                    raise Unavailable("expired")
                if self.open_until is not None and now < self.open_until:
                    raise Unavailable("breaker_open")
                if ticket.retry and not self.credits:
                    raise Unavailable("retry_budget")
                due = max(self.cooldown, self.next_send)
                if due >= ticket.deadline:
                    raise Unavailable("quota")
                if self.choose() is ticket and now >= due:
                    self.active += 1
                    self.history += ticket.history
                    self.probe = self.open_until is not None
                    return
                ticket.wake.clear()
                delay = due - now if due > now else ticket.deadline - now
                try:
                    async with asyncio.timeout(delay):
                        await ticket.wake.wait()
                except TimeoutError:
                    pass
        finally:
            queue.remove(ticket)
            self.wake()

    def finish(self, epoch: int, result: Literal["ok", "fail", "other"]) -> None:
        if epoch != self.epoch:
            return
        if result == "ok":
            self.failures = 0
            self.open_until = None
        elif result == "fail":
            self.failures += 1
        if self.failures >= 5 or (self.probe and result != "ok"):
            self.open_until = self.now() + 30
            self.epoch += 1
        self.probe = False

    def permit(
        self, ticket: Ticket, epoch: int, number: int, sent: Callable[[bool], None]
    ) -> Permit:
        def consume() -> None:
            now = self.now()
            if (
                ticket.consumed
                or not ticket.eligible()
                or now >= ticket.deadline
                or epoch != self.epoch
                or now < max(self.cooldown, self.next_send)
                or (ticket.retry and not self.credits)
            ):
                raise Unavailable("invalid_permit")
            ticket.consumed = True
            self.turn = 0 if ticket.history else min(4, self.turn + 1)
            self.next_send = now + self.spacing
            if ticket.retry:
                self.credits -= 1
            else:
                self.originals += 1
                if self.originals % 10 == 0:
                    self.credits = min(5, self.credits + 1)
            self.sends += 1
            self.ledger.append(number)
            sent(True)

        return Permit(number, consume)

    async def fetch(
        self,
        key: Key,
        deadline: float,
        eligible: Callable[[], bool],
        sent: Callable[[bool], None],
        *,
        history: bool = False,
    ) -> Observation:
        for attempt in range(3):
            ticket = Ticket(deadline, eligible, asyncio.Event(), attempt > 0, history)
            await self.admit(ticket)
            epoch = self.epoch
            self.issued += 1
            number = self.issued
            result: Literal["ok", "fail", "other"] = "other"

            permit = self.permit(ticket, epoch, number, sent)
            try:
                async with asyncio.timeout(deadline - self.now()):
                    value = await self.provider.fetch(key, permit)
                if not ticket.consumed or self.now() >= deadline:
                    raise Unavailable("invalid_delivery")
                result = "ok"
                return value
            except Transient as exc:
                if exc.delay:
                    self.cooldown = max(self.cooldown, self.now() + exc.delay)
                else:
                    result = "fail"
                delay = max(exc.delay, self.jitter(0, min(0.8, 0.1 * 2**attempt)))
                if attempt == 2 or not self.credits or self.now() + delay + 0.001 >= deadline:
                    raise
            except TimeoutError:
                result = "fail"
                raise Unavailable("upstream_timeout") from None
            finally:
                ticket.consumed = True
                self.finish(epoch, result)
                self.active -= 1
                self.history -= history
                sent(False)
                self.wake()
            if not eligible():
                raise Unavailable("detached")
            if self.delayed >= 32:
                raise Unavailable("queue_full")
            self.delayed += 1
            try:
                await asyncio.sleep(delay)
            finally:
                self.delayed -= 1
        raise Unavailable("upstream_unavailable")
