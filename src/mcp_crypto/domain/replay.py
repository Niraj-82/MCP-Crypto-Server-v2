from datetime import datetime
from typing import Protocol, Self

from pydantic import Field, model_validator

from .identity import SECONDS, UTC, Id, Instrument, Interval, Market, Metric, Model, Native
from .numbers import price, quantity
from .quality import Checkpoint, Observation


class Candle(Model):
    venue: Id
    native_id: Native
    interval: Interval
    open_at: UTC
    open: str
    high: str
    low: str
    close: str
    base_volume: str
    quote_volume: str | None
    finalized: bool

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not aligned(self.open_at, self.interval):
            raise ValueError("unaligned_bar")
        a, b = price(self.open), price(self.close)
        if price(self.low) > min(a, b) or price(self.high) < max(a, b):
            raise ValueError("invalid_bar")
        quantity(self.base_volume)
        if self.quote_volume is not None:
            quantity(self.quote_volume)
        return self


def aligned(when: datetime, interval: Interval) -> bool:
    seconds = when.hour * 3600 + when.minute * 60 + when.second
    return not when.microsecond and seconds % SECONDS[interval] == 0


class Row(Model):
    offset: int = Field(ge=1, le=50000)
    logical_id: Id
    revision: int = Field(ge=1)
    supersedes: int | None
    observed_at: UTC
    deleted: bool = False


class MappingRow(Row):
    value: Instrument


class QuoteRow(Row):
    value: Observation


class CandleRow(Row):
    value: Candle


Entry = MappingRow | QuoteRow | CandleRow


def identity(row: Entry) -> tuple[object, ...]:
    v = row.value
    key = (v.venue, v.native_id)
    if isinstance(v, Observation):
        return (
            *key,
            v.metric,
            v.unit,
            v.initial_receipt_utc,
            v.initial_receipt_tick,
            v.clock_epoch,
        )
    if isinstance(v, Candle):
        return (*key, v.interval, v.open_at)
    return (*key, v.mapping_id, v.market)


def reduce_rows(rows: tuple[Entry, ...]) -> tuple[Entry, ...]:
    latest: dict[tuple[type[Row], str], Entry] = {}
    versions: set[str] = set()
    for offset, row in enumerate(rows, 1):
        key = type(row), row.logical_id
        previous = latest.get(key)
        if offset != row.offset:
            raise ValueError("offset_gap")
        if previous is None:
            if row.revision != 1 or row.supersedes is not None or row.deleted:
                raise ValueError("orphan_revision")
        elif (
            previous.deleted
            or row.revision != previous.revision + 1
            or row.supersedes != previous.offset
            or identity(previous) != identity(row)
        ):
            raise ValueError("invalid_chain")
        if isinstance(row, QuoteRow):
            obs = row.value
            if (
                obs.observation_id in versions
                or obs.revision_observed_at != row.observed_at
                or (previous is None and obs.initial_receipt_utc != row.observed_at)
            ):
                raise ValueError("invalid_observation")
            versions.add(obs.observation_id)
        if isinstance(row, MappingRow) and row.value.mapping_id != row.logical_id:
            raise ValueError("mapping_identity")
        latest[key] = row
    return tuple(r for r in latest.values() if not r.deleted)


class Journal(Model):
    rows: tuple[Entry, ...] = Field(min_length=1, max_length=50000)
    checkpoints: tuple[Checkpoint, ...] = Field(min_length=1)
    default: Id
    digest: str

    @model_validator(mode="after")
    def valid(self) -> Self:
        reduce_rows(self.rows)
        ids = {cp.checkpoint_id for cp in self.checkpoints}
        if len(ids) != len(self.checkpoints) or self.default not in ids:
            raise ValueError("checkpoint_ids")
        if any(cp.frontier_offset > len(self.rows) for cp in self.checkpoints):
            raise ValueError("invalid_frontier")
        return self

    def checkpoint(self, name: str | None = None) -> Checkpoint:
        for cp in self.checkpoints:
            if cp.checkpoint_id == (self.default if name is None else name):
                return cp
        raise ValueError("invalid_checkpoint")

    def prefix(self, cp: Checkpoint) -> tuple[Entry, ...]:
        if cp not in self.checkpoints:
            raise ValueError("invalid_checkpoint")
        return reduce_rows(self.rows[: cp.frontier_offset])


class Reader(Protocol):
    @property
    def digest(self) -> str: ...
    def checkpoint(self, name: str | None = None) -> Checkpoint: ...
    def prefix(self, cp: Checkpoint) -> tuple[Entry, ...]: ...


class Selection(Model):
    mapping_versions: tuple[str, ...]
    selected: tuple[QuoteRow, ...]
    excluded: tuple[tuple[str, str], ...]


def resolve(
    rows: tuple[Entry, ...], venue: str, native: str, when: datetime
) -> tuple[Instrument, ...]:
    return tuple(
        r.value
        for r in rows
        if isinstance(r, MappingRow)
        and r.value.venue == venue
        and r.value.native_id == native
        and r.value.covers(when)
    )


def select(
    journal: Reader, cp: Checkpoint, market: Market, metric: Metric, venues: tuple[str, ...]
) -> Selection:
    rows = journal.prefix(cp)
    selected: list[QuoteRow] = []
    versions: list[str] = []
    excluded: list[tuple[str, str]] = []
    for venue in venues:
        candidates: list[tuple[datetime, int, QuoteRow, str | None]] = []
        catalog: dict[str, list[Instrument]] = {}
        for mapping in rows:
            if isinstance(mapping, MappingRow) and mapping.value.venue == venue:
                catalog.setdefault(mapping.value.native_id, []).append(mapping.value)
        reason = None
        for row in rows:
            if not isinstance(row, QuoteRow):
                continue
            v = row.value
            if v.venue != venue or v.metric != metric:
                continue
            known = catalog.get(v.native_id, [])
            if v.event_at is None:
                if known and all(m.market != market for m in known):
                    continue
                reason = "clock_unknown"
                break
            if v.event_at > cp.event_horizon:
                continue
            mappings = [m for m in known if m.covers(v.event_at)]
            if not mappings:
                if known and v.event_at < min(m.effective_from for m in known):
                    continue
                reason = "unknown_mapping"
                break
            if any(m.market == market for m in mappings):
                mapping_id = mappings[0].mapping_id if len(mappings) == 1 else None
                candidates.append((v.event_at, row.offset, row, mapping_id))
        if reason or not candidates:
            excluded.append((venue, reason or "missing"))
        else:
            _, _, winner, mapping_id = max(candidates)
            if mapping_id is None:
                excluded.append((venue, "ambiguous_mapping"))
            elif winner.value.unit != market.quote_id:
                excluded.append((venue, "unit_mismatch"))
            else:
                selected.append(winner)
                versions.append(mapping_id)
    return Selection(
        mapping_versions=tuple(versions), selected=tuple(selected), excluded=tuple(excluded)
    )
