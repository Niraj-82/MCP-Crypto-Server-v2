"""Read the sealed catalogue and validate its synthetic profile before evaluation."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from mcp_crypto.application.history import GetOHLCV
from mcp_crypto.application.queries import CompareQuotes, GetTicker
from mcp_crypto.domain.identity import Id, Market, Model, utc
from mcp_crypto.domain.quality import Checkpoint, Observation
from mcp_crypto.domain.replay import CandleRow, Entry, Journal, MappingRow, QuoteRow

from .oracle import Outcome, Record

FIXTURES = Path(__file__).with_name("fixtures")
CATALOGUE = "425508b4ccb2bc19a9dc5345e2cc5e01b28597bb9dbed3dedaa8965169b6aeff"
EXPECTATIONS = "b216355d7859590f34080c5d4ea3a0abbe0527a133a5aa29cb7949bec9d18eb0"
CATEGORIES = dict(
    L="late_arrival",
    R="historical_revision",
    D="tombstone",
    C="unfinalized_candle",
    Q="freshness",
    F="future_checkpoint",
)
MARKET = Market(base_id="BTC", quote_id="USD")


def digest(data: object) -> str:
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode()).hexdigest()


def _unique(pairs: list[tuple[str, Any]]) -> Record:
    result: Record = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject(token: str) -> None:
    raise ValueError("nonfinite number")


def decode(raw: bytes) -> list[Record]:
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("fixture size")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_reject)
    if not isinstance(data, dict) or set(data) != {"schema_version", "items"}:
        raise ValueError("invalid envelope")
    items = data["items"]
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("invalid version")
    if not isinstance(items, list) or not all(isinstance(r, dict) for r in items):
        raise ValueError("invalid items")
    return items


def _read(name: str, seal: str) -> list[Record]:
    items = decode((FIXTURES / name).read_bytes())
    if digest(items) != seal:
        raise ValueError("fixture seal mismatch")
    return items


def _offset(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{0,4}", value):
        raise ValueError("noncanonical offset")
    return int(value)


def _row(raw: Record) -> Entry:
    fields = raw.copy()
    if set(fields) != {
        "offset",
        "kind",
        "logical_id",
        "revision",
        "supersedes",
        "observed_at",
        "deleted",
        "value",
    }:
        raise ValueError("invalid row fields")
    kind = fields.pop("kind")
    fields["offset"] = _offset(fields["offset"])
    if fields["supersedes"] is not None:
        fields["supersedes"] = _offset(fields["supersedes"])
    if kind == "mapping":
        return MappingRow.model_validate(fields)
    if kind == "quote":
        return QuoteRow.model_validate(fields)
    if kind == "candle":
        return CandleRow.model_validate(fields)
    raise ValueError("unknown kind")


def _checkpoint(raw: Record) -> Checkpoint:
    fields = raw.copy()
    if "original_id" not in fields:
        raise ValueError("missing original_id")
    fields.pop("original_id")
    fields["frontier_offset"] = _offset(fields["frontier_offset"])
    return Checkpoint.model_validate(fields)


def _validate_rows(rows: tuple[Entry, ...]) -> None:
    if len(rows) < 2:
        raise ValueError("missing mappings")
    for venue, row in zip(("A", "B"), rows[:2], strict=True):
        if (
            row.deleted
            or row.revision != 1
            or row.logical_id != venue
            or not isinstance(row, MappingRow)
            or row.value.venue != venue
            or row.value.native_id != "BTCUSD"
            or row.value.market != MARKET
            or row.value.effective_from != row.observed_at
            or row.value.effective_until is not None
        ):
            raise ValueError("invalid mapping")
    heads: dict[str, Entry] = {}
    bars = set()
    for i, row in enumerate(rows):
        if i and rows[i - 1].observed_at > row.observed_at:
            raise ValueError("commit rollback")
        if i < 2:
            continue
        if (
            isinstance(row, MappingRow)
            or row.value.native_id != "BTCUSD"
            or row.value.venue not in {"A", "B"}
        ):
            raise ValueError("unsupported instrument")
        value = row.value
        numbers: tuple[str, ...]
        if isinstance(value, Observation):
            if (
                value.metric != "bid"
                or value.unit != "USD"
                or value.time_kind != "quote"
                or value.event_at is None
                or value.event_at > row.observed_at
            ):
                raise ValueError("invalid observation")
            elapsed = value.initial_receipt_utc - rows[0].observed_at
            if elapsed != timedelta(milliseconds=value.initial_receipt_tick):
                raise ValueError("arrival mismatch")
            numbers = (value.price,)
        else:
            if value.interval != "1m" or value.venue != "A" or value.open_at > row.observed_at:
                raise ValueError("invalid bar")
            if row.revision == 1 and value.open_at in bars:
                raise ValueError("duplicate bucket")
            bars.add(value.open_at)
            numbers = (value.open, value.high, value.low, value.close, value.base_volume)
            if value.quote_volume is not None:
                numbers += (value.quote_volume,)
        if any(not re.fullmatch(r"(0|[1-9][0-9]*)(\.[0-9]*[1-9])?", n) for n in numbers):
            raise ValueError("noncanonical decimal")
        if row.deleted:
            prior = heads[row.logical_id].value
            if isinstance(prior, Observation) and isinstance(value, Observation):
                prior = prior.model_copy(
                    update={
                        "observation_id": value.observation_id,
                        "revision_observed_at": value.revision_observed_at,
                    }
                )
            if value != prior:
                raise ValueError("tombstone payload changed")
        heads[row.logical_id] = row


def journal_for(dataset: Record) -> Journal:
    if (
        set(dataset) != {"schema_version", "dataset_id", "rows", "checkpoints", "default_id"}
        or type(dataset["schema_version"]) is not int
        or dataset["schema_version"] != 1
    ):
        raise ValueError("invalid dataset")
    if not isinstance(dataset["rows"], list) or not isinstance(dataset["checkpoints"], list):
        raise ValueError("invalid dataset arrays")
    rows = tuple(_row(row) for row in dataset["rows"])
    checkpoints = tuple(_checkpoint(cp) for cp in dataset["checkpoints"])
    journal = Journal(
        rows=rows, checkpoints=checkpoints, default=dataset["default_id"], digest=digest(dataset)
    )
    _validate_rows(rows)
    for raw, cp in zip(dataset["checkpoints"], checkpoints, strict=True):
        if cp.frontier_offset < 2 or cp.event_horizon != cp.evaluation_utc:
            raise ValueError("invalid checkpoint boundary")
        committed = rows[cp.frontier_offset - 1].observed_at
        if cp.view == "as_known":
            if raw["original_id"] is not None or committed > cp.event_horizon:
                raise ValueError("future commit in original view")
        else:
            if not isinstance(raw["original_id"], str):
                raise ValueError("missing original checkpoint")
            original = journal.checkpoint(raw["original_id"])
            if (
                original.view != "as_known"
                or original.event_horizon != cp.event_horizon
                or original.frontier_offset >= cp.frontier_offset
                or committed <= cp.event_horizon
                or original.clock_epoch != cp.clock_epoch
                or original.local_error_ms != cp.local_error_ms
            ):
                raise ValueError("inconsistent revised view")
    return journal


class Task(Model):
    schema_version: Literal[1]
    task_id: Id
    category: str
    dataset_id: Id
    target_id: Id
    question: str
    requested_fact: str
    tool: Literal["get_ticker", "compare_quotes", "get_ohlcv"]
    intent: Record
    allowed_venues: list[Id]
    decoy_id: Id | None


@dataclass(frozen=True)
class Case:
    task: Task
    dataset: Record
    journal: Journal

    @property
    def prompt(self) -> str:
        return self.task.question


def _validate_intent(task: Task, journal: Journal) -> None:
    args = task.intent
    if task.tool == "compare_quotes":
        if not isinstance(args.get("venues"), list):
            raise ValueError("invalid venues")
        comparison = CompareQuotes.model_validate({**args, "venues": tuple(args["venues"])})
        if (
            comparison.venues != ("A", "B")
            or comparison.partial
            or comparison.market != MARKET
            or comparison.max_age_ms != 5000
            or task.requested_fact != "range_bps"
            or comparison.checkpoint_id != (task.target_id if task.decoy_id else None)
            or task.allowed_venues != ["A", "B"]
        ):
            raise ValueError("invalid comparison")
    elif task.tool == "get_ticker":
        ticker = GetTicker.model_validate(args)
        if (
            ticker.venue not in {"A", "B"}
            or ticker.market != MARKET
            or ticker.max_age_ms != 5000
            or task.requested_fact != "price"
            or task.allowed_venues != [ticker.venue]
        ):
            raise ValueError("invalid ticker")
    else:
        history = GetOHLCV.model_validate(args)
        if (
            history.market != MARKET
            or history.interval != "1m"
            or history.venue != "A"
            or "position" in args
            or history.limit != 100
            or task.allowed_venues != ["A"]
            or not history.start <= utc(task.requested_fact) < history.end
            or (utc(task.requested_fact) - history.start) % timedelta(minutes=1)
            or history.end - history.start > timedelta(minutes=100)
        ):
            raise ValueError("invalid candle question")
    if task.tool != "get_ohlcv" and args["metric"] != "bid":
        raise ValueError("invalid metric")
    if task.target_id != journal.default or task.decoy_id == task.target_id:
        raise ValueError("invalid target")
    if task.decoy_id:
        journal.checkpoint(task.decoy_id)
    if task.target_id not in task.question or (
        task.decoy_id and task.decoy_id not in task.question
    ):
        raise ValueError("checkpoint missing from question")


def _case(item: Record) -> Case:
    if set(item) != {"task", "dataset", "dataset_sha256", "task_sha256", "prompt_sha256"}:
        raise ValueError("unknown catalogue field")
    if type(item["task"].get("schema_version")) is not int:
        raise ValueError("invalid task version")
    task = Task.model_validate(item["task"])
    dataset = item["dataset"]
    journal = journal_for(dataset)
    if (
        journal.digest != item["dataset_sha256"]
        or digest(item["task"]) != item["task_sha256"]
        or sha256(task.question.encode()).hexdigest() != item["prompt_sha256"]
    ):
        raise ValueError("content hash mismatch")
    if (
        task.category != CATEGORIES[task.task_id[0]]
        or task.dataset_id != dataset["dataset_id"]
        or bool(task.decoy_id) != task.task_id.startswith("F")
    ):
        raise ValueError("task binding")
    _validate_intent(task, journal)
    return Case(task, dataset, journal)


def cases() -> tuple[Case, ...]:
    result = tuple(_case(item) for item in _read("catalogue.json", CATALOGUE))
    ids = {f"{letter}0{i}" for letter in CATEGORIES for i in range(1, 6)}
    if len(result) != 30 or {case.task.task_id for case in result} != ids:
        raise ValueError("incomplete catalogue")
    return result


def expectations() -> Iterator[tuple[str, Outcome, Record]]:
    for item in _read("expectations.json", EXPECTATIONS):
        outcome = Outcome(
            item["value"],
            item["reason"],
            tuple(item["selected"]),
            tuple(item["observation_ids"]),
            tuple((v, r) for v, r in item["excluded"]),
            tuple((a, b) for a, b in item["gaps"]),
        )
        if set(item) != {
            "task_id",
            "expected_call",
            "status",
            "value",
            "reason",
            "selected",
            "observation_ids",
            "excluded",
            "gaps",
            "causal_offsets",
        }:
            raise ValueError("invalid expectation fields")
        if item["status"] != outcome.status or (outcome.value is None) != bool(outcome.reason):
            raise ValueError("invalid expectation")
        yield item["task_id"], outcome, item
