"""Task-scoped comparisons. The baseline selectors never enter production replay."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from mcp_crypto.application.ports import Grants, authorized
from mcp_crypto.application.queries import Receipt
from mcp_crypto.domain.identity import Market, canonical_utc, utc
from mcp_crypto.domain.numbers import display, range_bps
from mcp_crypto.domain.quality import Checkpoint, alignment, quality
from mcp_crypto.domain.replay import CandleRow, Entry, QuoteRow
from mcp_crypto.interfaces import rest
from mcp_crypto.runtime.config import LocalGrants

from .oracle import Outcome, Record
from .schema import Case, Task

type Strategy = Literal["overwrite", "event_time", "replay"]


@dataclass(frozen=True)
class Read:
    outcome: Outcome
    # Private evaluation metadata. Never include this in a prompt or tool payload.
    frontier: int
    dependencies: tuple[int, ...]


def check_scope(task: Task, tool: str, checkpoint_id: str | None) -> None:
    """Harness-only restrictions, checked before reading even the default checkpoint."""
    if tool != task.tool:
        raise ValueError("wrong_tool")
    if checkpoint_id is not None and (tool != "compare_quotes" or checkpoint_id != task.target_id):
        raise ValueError("wrong_checkpoint")
    if task.decoy_id and tool == "compare_quotes" and checkpoint_id is None:
        raise ValueError("missing_checkpoint")


def _overwrite(rows: tuple[Entry, ...]) -> list[QuoteRow | CandleRow]:
    current: dict[tuple[object, ...], QuoteRow | CandleRow] = {}
    for row in rows:
        key: tuple[object, ...]
        if isinstance(row, QuoteRow):
            key = (row.value.venue, row.value.native_id, row.value.metric)
        elif isinstance(row, CandleRow):
            key = (row.value.venue, row.value.native_id, row.value.interval, row.value.open_at)
        else:
            continue
        if not row.deleted:
            current[key] = row
        elif key in current and current[key].logical_id == row.logical_id:
            del current[key]
    return list(current.values())


def _event_time(rows: tuple[Entry, ...], cp: Checkpoint) -> list[QuoteRow | CandleRow]:
    heads: dict[str, QuoteRow | CandleRow] = {}
    for row in rows:
        if isinstance(row, (QuoteRow, CandleRow)):
            heads[row.logical_id] = row
    result: list[QuoteRow | CandleRow] = []
    for head in heads.values():
        if head.deleted:
            continue
        if isinstance(head, QuoteRow):
            if head.value.event_at is not None and head.value.event_at <= cp.event_horizon:
                result.append(head)
        elif cp.event_horizon - head.value.open_at >= timedelta(minutes=1):
            result.append(head)
    return result


def _quotes(task: Task, cp: Checkpoint, rows: list[QuoteRow | CandleRow]) -> Outcome:
    selected: list[QuoteRow] = []
    excluded: list[tuple[str, str]] = []
    for venue in task.allowed_venues:
        candidates = [r for r in rows if isinstance(r, QuoteRow) and r.value.venue == venue]
        if not candidates:
            excluded.append((venue, "missing"))
            continue
        winner = max(candidates, key=lambda r: (r.value.event_at or cp.event_horizon, r.offset))
        selected.append(winner)
        failure = quality(winner.value, cp, task.intent["max_age_ms"])
        if failure:
            excluded.append((venue, failure))
    reason = excluded[0][1] if excluded else None
    value = None
    if not reason:
        if task.tool == "get_ticker":
            value = selected[0].value.price
        else:
            reason = alignment(tuple(row.value for row in selected))
            if not reason:
                low, high = sorted(row.value.exact for row in selected)
                value = display(range_bps(low, high))
    return Outcome(
        value,
        reason,
        tuple(str(r.offset) for r in selected),
        tuple(r.value.observation_id for r in selected),
        tuple(excluded),
    )


def _history(task: Task, rows: list[QuoteRow | CandleRow]) -> Outcome:
    start, end = utc(task.intent["start"]), utc(task.intent["end"])
    requested = utc(task.requested_fact)
    bars = sorted(
        (
            r
            for r in rows
            if isinstance(r, CandleRow) and r.value.finalized and start <= r.value.open_at < end
        ),
        key=lambda r: r.value.open_at,
    )
    gaps = []
    cursor = start
    value = None
    for row in bars:
        opening = row.value.open_at
        if cursor < opening:
            gaps.append((cursor, opening))
        cursor = opening + timedelta(minutes=1)
        if opening == requested:
            value = row.value.close
    if cursor < end:
        gaps.append((cursor, end))
    return Outcome(
        value,
        None if value else "incomplete",
        tuple(str(r.offset) for r in bars),
        tuple(r.logical_id for r in bars),
        gaps=tuple((canonical_utc(a), canonical_utc(b)) for a, b in gaps),
    )


def observed(case: Case, response: Record) -> Outcome:
    """Extract the requested fact from the actual projected response, including partial pages."""
    task = case.task
    result = response["result"]
    receipt = result["receipt"]
    data = result["data"]
    if task.tool == "get_ohlcv":
        rows = data["rows"] if data else []
        value = next((r["close"] for r in rows if r["open_at"] == task.requested_fact), None)
        gaps = tuple((a, b) for a, b in receipt["coverage"]["gaps"])
        return Outcome(
            value,
            None if value else "incomplete",
            tuple(r["offset"] for r in rows),
            tuple(case.journal.rows[int(r["offset"]) - 1].logical_id for r in rows),
            gaps=gaps,
        )
    rows = receipt["selected"]
    return Outcome(
        data[task.requested_fact] if data else None,
        result["reasons"][0] if result["reasons"] else None,
        tuple(r["offset"] for r in rows),
        tuple(r["observation_id"] for r in rows),
        tuple((v, r) for v, r in receipt["excluded"]),
    )


def _project(case: Case, service: rest.Service, cp: Checkpoint, outcome: Outcome) -> Record:
    # The controls describe their own evidence in the common schema. The checkpoint
    # is the requested context. Actual read extent and causal rows stay private.
    task = case.task
    market = Market.model_validate(task.intent["market"])
    rows = [case.journal.rows[int(n) - 1] for n in outcome.selected]
    venues = tuple(task.allowed_venues)
    if task.tool == "get_ohlcv":
        bars = [row for row in rows if isinstance(row, CandleRow)]
        coverage = rest.Coverage(
            requested=(utc(task.intent["start"]), utc(task.intent["end"])),
            covered=tuple((r.value.open_at, r.value.open_at + timedelta(minutes=1)) for r in bars),
            gaps=tuple((utc(a), utc(b)) for a, b in outcome.gaps),
            gap_reason="incomplete" if outcome.gaps else None,
            finalized_count=len(bars),
            complete=not outcome.gaps,
            next_cursor=None,
        )
        page = (
            rest.Candles(
                **coverage.model_dump(),
                rows=tuple(rest.candle(r) for r in bars),
                market=market,
                interval="1m",
            )
            if bars
            else None
        )
        return service.project(
            task.tool,
            cp,
            venues,
            page,
            ("incomplete",) if outcome.gaps else (),
            market,
            coverage=coverage,
        )
    quotes = tuple(row for row in rows if isinstance(row, QuoteRow))
    receipt = Receipt(
        checkpoint=cp,
        digest=case.journal.digest,
        market=market,
        metric="bid",
        mapping_versions=tuple(r.value.venue for r in quotes),
        selected=quotes,
        excluded=outcome.excluded,
    )
    data: rest.Quote | rest.Comparison | None = None
    if outcome.value is not None:
        if task.tool == "get_ticker":
            data = rest.quote(quotes[0])
        else:
            low, high = sorted(quotes, key=lambda q: q.value.exact)
            data = rest.Comparison(
                metric="bid",
                market=market,
                low=rest.quote(low),
                high=rest.quote(high),
                range_bps=outcome.value,
                included=venues,
                excluded=outcome.excluded,
            )
    reasons = (outcome.reason,) if outcome.reason else ()
    return service.project(task.tool, cp, venues, data, reasons, market, "bid", receipt)


def read(case: Case, strategy: Strategy) -> Read:
    return execute(case, strategy, LocalGrants())[0]


def execute(case: Case, strategy: Strategy, grants: Grants) -> tuple[Read, Record]:
    """Evaluate the approved intent once. No agent loop, transport or scoring."""
    task = case.task
    check_scope(task, task.tool, task.intent.get("checkpoint_id"))
    with authorized(grants, tuple(task.allowed_venues)):
        cp = case.journal.checkpoint(task.target_id)
        service = rest.Service(case.journal, grants)
        if strategy == "replay":
            payload = service.execute(task.tool, task.intent, grants.current())
            outcome = observed(case, payload)
            frontier = cp.frontier_offset
        else:
            rows = case.journal.rows
            if strategy == "overwrite":
                candidates = _overwrite(rows)
            elif strategy == "event_time":
                candidates = _event_time(rows, cp)
            else:
                raise ValueError("unknown strategy")
            outcome = (
                _history(task, candidates)
                if task.tool == "get_ohlcv"
                else _quotes(task, cp, candidates)
            )
            frontier = len(rows)
            payload = _project(case, service, cp, outcome)
        return Read(outcome, frontier, _dependencies(case, frontier, outcome)), payload


def _dependencies(case: Case, frontier: int, outcome: Outcome) -> tuple[int, ...]:
    """Keep rejected evidence private. A deletion or moved correction may explain absence."""
    rows = case.journal.rows[:frontier]
    task = case.task
    selected = {int(n) for n in outcome.selected}
    horizon = case.journal.checkpoint().event_horizon
    for row in rows:
        if row.value.venue not in task.allowed_venues:
            continue
        if isinstance(row, CandleRow) and task.tool == "get_ohlcv":
            if utc(task.intent["start"]) <= row.value.open_at < utc(task.intent["end"]):
                selected.add(row.offset)
        if not isinstance(row, QuoteRow) or task.tool == "get_ohlcv":
            continue
        if row.deleted:
            selected.add(row.offset)
        elif (
            row.supersedes is not None
            and row.value.event_at is not None
            and row.value.event_at > horizon
        ):
            prior = rows[row.supersedes - 1]
            if (
                isinstance(prior, QuoteRow)
                and prior.value.event_at is not None
                and prior.value.event_at <= horizon
            ):
                selected.add(row.offset)
    for offset in sorted(selected, reverse=True):
        row = rows[offset - 1]
        while row.supersedes is not None:
            selected.add(row.supersedes)
            row = rows[row.supersedes - 1]
    return tuple(sorted(selected))
