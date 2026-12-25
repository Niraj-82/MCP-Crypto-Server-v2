from datetime import timedelta
from fractions import Fraction
from itertools import combinations
from typing import Literal, Self

from pydantic import Field, model_validator

from .identity import UTC, Id, Metric, Model, Native
from .numbers import midpoint, price


class Observation(Model):
    observation_id: Id
    venue: Id
    native_id: Native
    metric: Metric
    price: str
    unit: Id
    bid: str | None = None
    ask: str | None = None
    event_at: UTC | None
    time_kind: Literal["quote", "trade", "unknown"]
    fixture_error_ms: int | None = Field(ge=0, le=86400000)
    attested_source_error_ms: None = None
    initial_receipt_utc: UTC
    initial_receipt_tick: int = Field(ge=0)
    revision_observed_at: UTC
    clock_epoch: Id
    source_generation: Id
    sequence: str | None = Field(default=None, pattern=r"^(0|[1-9][0-9]{0,37})$")

    @model_validator(mode="after")
    def coherent(self) -> Self:
        p = price(self.price)
        if self.bid is not None and self.ask is not None:
            bid, ask = price(self.bid), price(self.ask)
            expected = {"bid": bid, "ask": ask, "mid": midpoint(bid, ask)}
            if self.metric in expected and p != expected[self.metric]:
                raise ValueError("inconsistent_quote")
        elif self.metric == "mid" or self.bid is not None or self.ask is not None:
            raise ValueError("missing_side")
        return self

    @property
    def exact(self) -> Fraction:
        return price(self.price)


class Checkpoint(Model):
    checkpoint_id: Id
    frontier_offset: int = Field(ge=1, le=50000)
    event_horizon: UTC
    evaluation_utc: UTC
    local_error_ms: int | None = Field(ge=0, le=86400000)
    clock_epoch: Id
    view: Literal["as_known", "revised"]
    policy: Literal["strict-1"]
    calculation: Literal["exact-1"]


def quality(o: Observation, cp: Checkpoint, max_age_ms: int) -> str | None:
    kind = "trade" if o.metric == "last" else "quote"
    if (
        o.event_at is None
        or o.time_kind != kind
        or o.fixture_error_ms is None
        or cp.local_error_ms is None
        or o.clock_epoch != cp.clock_epoch
    ):
        return "clock_unknown"
    age = cp.evaluation_utc - o.event_at
    if age < timedelta():
        return "future"
    if age > timedelta(milliseconds=max_age_ms - cp.local_error_ms - o.fixture_error_ms):
        return "stale"
    return None


def alignment(rows: tuple[Observation, ...]) -> str | None:
    for a, b in combinations(rows, 2):
        if (
            a.event_at is None
            or b.event_at is None
            or a.fixture_error_ms is None
            or b.fixture_error_ms is None
            or a.clock_epoch != b.clock_epoch
        ):
            return "clock_unknown"
        if abs(a.initial_receipt_tick - b.initial_receipt_tick) > 2000 or abs(
            a.event_at - b.event_at
        ) > timedelta(milliseconds=2000 - a.fixture_error_ms - b.fixture_error_ms):
            return "skew"
    return None
