from dataclasses import dataclass
from typing import Protocol

from mcp_crypto.domain.replay import Reader as Reader


@dataclass(frozen=True)
class Grant:
    partition: str
    epoch: int
    venues: frozenset[str]


class Grants(Protocol):
    def current(self) -> Grant: ...


class Denied(Exception):
    pass
