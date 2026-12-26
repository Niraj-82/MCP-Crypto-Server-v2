"""Closed synthetic ticker contract for G8. No exchange credentials or routes."""

from mcp_crypto.application.market_data import Key, Permit, Unavailable
from mcp_crypto.domain.identity import UTC, Model
from mcp_crypto.domain.quality import Observation
from mcp_crypto.runtime.gateway import decode

from .transport import Peer


class Ticker(Model):
    price: str
    sequence: str
    event_at: UTC | None
    error_ms: int | None


class Synthetic:
    def __init__(self, peer: Peer, key: Key, receipt: Observation):
        self.peer = peer
        self.key = key
        self.receipt = receipt

    async def fetch(self, key: Key, permit: Permit) -> Observation:
        if key != self.key:
            raise Unavailable("source_denied")
        raw = await self.peer.request(permit)
        try:
            data = Ticker.model_validate(decode(raw))
            return Observation.model_validate(
                {
                    **self.receipt.model_dump(),
                    "price": data.price,
                    "sequence": data.sequence,
                    "event_at": data.event_at,
                    "fixture_error_ms": data.error_ms,
                }
            )
        except (ValueError, RecursionError):
            raise Unavailable("invalid_ticker") from None
