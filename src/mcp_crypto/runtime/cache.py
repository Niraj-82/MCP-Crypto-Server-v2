"""Optional peer observation cache. Disabled by default."""

from collections import OrderedDict
from dataclasses import dataclass

from mcp_crypto.application.market_data import Key, Unavailable
from mcp_crypto.domain.quality import Checkpoint, Observation, quality


@dataclass(frozen=True)
class Entry:
    value: Observation
    expiry: float
    size: int


class Cache:
    def __init__(self, capacity: int = 0, limit: int = 32 * 1024 * 1024):
        if not 0 <= capacity <= 10000 or not 0 <= limit <= 32 * 1024 * 1024:
            raise ValueError("invalid_cache_limit")
        self.capacity = capacity
        self.limit = limit
        self.bytes = 0
        self.entries: OrderedDict[Key, Entry] = OrderedDict()

    def lookup(self, key: Key, now: float, cp: Checkpoint, max_age_ms: int) -> Observation | None:
        entry = self.entries.get(key)
        if entry is None or now >= entry.expiry or quality(entry.value, cp, max_age_ms):
            return None
        self.entries.move_to_end(key)
        return entry.value

    def put(self, key: Key, value: Observation, now: float) -> None:
        if not self.capacity or value.sequence is None:
            return
        old = self.entries.get(key)
        if old is not None:
            prior = old.value
            if (
                prior.source_generation != value.source_generation
                or prior.sequence is None
                or int(prior.sequence) >= int(value.sequence)
            ):
                raise Unavailable("superseded")
        size = len(key.model_dump_json().encode()) + len(value.model_dump_json().encode()) + 128
        if size > self.limit:
            return
        if old is not None:
            self.bytes -= self.entries.pop(key).size
        while len(self.entries) >= self.capacity or self.bytes + size > self.limit:
            self.bytes -= self.entries.popitem(last=False)[1].size
        self.entries[key] = Entry(value, now + 5, size)
        self.bytes += size
