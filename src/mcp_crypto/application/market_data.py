"""Typed boundary for the single-source controlled peer."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import Field

from mcp_crypto.domain.identity import Id, Market, Model, Native
from mcp_crypto.domain.quality import Observation


class Key(Model):
    mode: Literal["peer"] = "peer"
    venue: Id
    native_id: Native
    market: Market
    mapping_id: Id
    partition: Id
    epoch: int = Field(ge=0)
    generation: Id
    metric: Literal["bid", "ask", "last"]
    schema_version: Literal[1] = 1


class Unavailable(Exception):
    pass


class Transient(Unavailable):
    def __init__(self, delay: float = 0):
        super().__init__("upstream_unavailable")
        self.delay = delay


@dataclass(frozen=True)
class Permit:
    number: int
    consume: Callable[[], None]


class Provider(Protocol):
    async def fetch(self, key: Key, permit: Permit) -> Observation: ...
