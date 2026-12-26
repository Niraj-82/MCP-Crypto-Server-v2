"""Offline catalog and finalized candle pages over one pinned prefix."""

from datetime import datetime, timedelta
from typing import Self

from pydantic import Field, model_validator

from mcp_crypto.domain.identity import SECONDS, UTC, Id, Interval, Market, Model
from mcp_crypto.domain.numbers import quantity
from mcp_crypto.domain.replay import CandleRow, MappingRow, aligned, resolve

from .ports import Grants, Reader, authorized


class ListMarkets(Model):
    venue: Id
    position: int = Field(default=0, ge=0, le=50000)
    limit: int = Field(default=25, ge=1, le=100)


class GetOHLCV(Model):
    venue: Id
    position: int = Field(default=0, ge=0, le=50000)
    market: Market
    interval: Interval
    start: UTC
    end: UTC
    limit: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode="after")
    def window(self) -> Self:
        if (
            not aligned(self.start, self.interval)
            or not aligned(self.end, self.interval)
            or self.end <= self.start
        ):
            raise ValueError("invalid_range")
        return self


class MarketPage(Model):
    remaining: bool = False
    markets: tuple[Market, ...]
    complete: bool
    reasons: tuple[str, ...]


class CandlePage(Model):
    remaining: bool = False
    rows: tuple[CandleRow, ...]
    covered: tuple[tuple[datetime, datetime], ...]
    gaps: tuple[tuple[datetime, datetime], ...]
    complete: bool
    reasons: tuple[str, ...]


def list_markets(reader: Reader, intent: ListMarkets, grants: Grants | None = None) -> MarketPage:
    with authorized(grants, (intent.venue,)):
        return _list_markets(reader, intent)


def _list_markets(reader: Reader, intent: ListMarkets) -> MarketPage:
    cp = reader.checkpoint()
    rows = reader.prefix(cp)
    active = [
        r.value
        for r in rows
        if isinstance(r, MappingRow)
        and r.value.venue == intent.venue
        and r.value.covers(cp.event_horizon)
    ]
    if len({v.native_id for v in active}) != len(active):
        return MarketPage(markets=(), complete=False, reasons=("ambiguous_mapping",))
    markets = sorted({v.market for v in active}, key=lambda m: (m.base_id, m.quote_id))
    markets = markets[intent.position :]
    reasons = () if 0 < len(markets) <= intent.limit else ("page_limit" if markets else "missing",)
    return MarketPage(
        remaining=len(markets) > intent.limit,
        markets=tuple(markets[: intent.limit]),
        complete=not reasons,
        reasons=reasons,
    )


def get_ohlcv(reader: Reader, intent: GetOHLCV, grants: Grants | None = None) -> CandlePage:
    with authorized(grants, (intent.venue,)):
        return _get_ohlcv(reader, intent)


def candle_key(row: CandleRow) -> tuple[object, ...]:
    v = row.value
    return (
        v.native_id,
        quantity(v.open),
        quantity(v.high),
        quantity(v.low),
        quantity(v.close),
        quantity(v.base_volume),
        None if v.quote_volume is None else quantity(v.quote_volume),
    )


def _get_ohlcv(reader: Reader, intent: GetOHLCV) -> CandlePage:
    cp = reader.checkpoint()
    rows = reader.prefix(cp)
    step = timedelta(seconds=SECONDS[intent.interval])
    bars: dict[datetime, CandleRow] = {}
    for row in rows:
        if not isinstance(row, CandleRow):
            continue
        v = row.value
        if (
            v.venue != intent.venue
            or v.interval != intent.interval
            or not v.finalized
            or not intent.start <= v.open_at < intent.end
            or cp.event_horizon - v.open_at < step
        ):
            continue
        matches = resolve(rows, v.venue, v.native_id, v.open_at)
        if len(matches) != 1:
            return CandlePage(
                rows=(),
                covered=(),
                gaps=((intent.start, intent.end),),
                complete=False,
                reasons=("ambiguous_mapping" if matches else "unknown_mapping",),
            )
        if matches[0].market != intent.market:
            continue
        previous = bars.get(v.open_at)
        if previous and candle_key(previous) != candle_key(row):
            return CandlePage(
                rows=(),
                covered=(),
                gaps=((intent.start, intent.end),),
                complete=False,
                reasons=("conflicting_candle",),
            )
        if previous is None or previous.offset < row.offset:
            bars[v.open_at] = row
    all_times = sorted(bars)
    times = all_times[intent.position : intent.position + intent.limit]
    remaining = len(all_times) > intent.position + intent.limit
    gaps = []
    covered = []
    cursor = intent.start
    returned = set(times)
    for start in all_times:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = start + step
        if start in returned:
            covered.append((start, cursor))
    if cursor < intent.end:
        gaps.append((cursor, intent.end))
    reasons: tuple[str, ...] = ("page_limit",) if remaining else ()
    if gaps:
        reasons += ("incomplete",)
    return CandlePage(
        remaining=remaining,
        rows=tuple(bars[t] for t in times),
        covered=tuple(covered),
        gaps=tuple(gaps),
        complete=not reasons,
        reasons=reasons,
    )
