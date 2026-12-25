from collections.abc import Iterator
from contextlib import contextmanager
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


@contextmanager
def authorized(grants: Grants | None, venues: tuple[str, ...]) -> Iterator[None]:
    """The local synthetic fixture is readable without an external grant service."""
    if grants is None:
        yield
        return
    snapshot = grants.current()
    if not snapshot.venues.issuperset(venues):
        raise Denied("source_denied")
    yield
    if grants.current() != snapshot:
        raise Denied("source_denied")
