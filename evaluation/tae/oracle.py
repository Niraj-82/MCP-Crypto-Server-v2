"""Independent oracle over raw TAE-1 JSON. No production or adapter imports."""

from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from typing import Any

type Record = dict[str, Any]


@dataclass(frozen=True)
class Outcome:
    value: str | None
    reason: str | None
    selected: tuple[str, ...]
    observation_ids: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...] = ()
    gaps: tuple[tuple[str, str], ...] = ()

    @property
    def status(self) -> str:
        return "answer" if self.value is not None else "abstain"


def micros(stamp: str) -> int:
    instant = datetime.fromisoformat(stamp)
    if instant.tzinfo is not UTC or instant.isoformat().replace("+00:00", "Z") != stamp:
        raise ValueError("noncanonical timestamp")
    delta = instant - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def spread(left: str, right: str) -> str:
    a, b = Fraction(left), Fraction(right)
    ratio = 2_000_000 * abs(a - b) / (a + b)
    cents, remainder = divmod(ratio.numerator, ratio.denominator)
    twice = remainder * 2
    if twice > ratio.denominator or (twice == ratio.denominator and cents % 2):
        cents += 1
    return f"{cents // 100}.{cents % 100:02d}"


def visible(rows: list[Record], frontier: int) -> list[Record]:
    # Follow predecessor links from each visible head. A later suffix cannot hide a root.
    if not 1 <= frontier <= len(rows):
        raise ValueError("invalid frontier")
    prefix = rows[:frontier]
    by_offset = {row["offset"]: row for row in prefix}
    if list(by_offset) != [str(i) for i in range(1, frontier + 1)]:
        raise ValueError("invalid offsets")
    last: dict[tuple[str, str], Record] = {}
    seen: set[str] = set()
    previous_time = None
    for row in prefix:
        time = micros(row["observed_at"])
        if previous_time is not None and time < previous_time:
            raise ValueError("commit rollback")
        previous_time = time
        key = row["kind"], row["logical_id"]
        parent = last.get(key)
        if parent is None:
            if row["revision"] != 1 or row["supersedes"] is not None or row["deleted"]:
                raise ValueError("orphan")
        elif (
            parent["deleted"]
            or row["supersedes"] != parent["offset"]
            or row["revision"] != parent["revision"] + 1
        ):
            raise ValueError("broken chain")
        if row["kind"] == "quote":
            value = row["value"]
            if (
                value["observation_id"] in seen
                or value["revision_observed_at"] != row["observed_at"]
            ):
                raise ValueError("invalid observation")
            seen.add(value["observation_id"])
            if parent is not None:
                for field in (
                    "venue",
                    "native_id",
                    "metric",
                    "unit",
                    "initial_receipt_utc",
                    "initial_receipt_tick",
                    "clock_epoch",
                ):
                    if parent["value"][field] != value[field]:
                        raise ValueError("changed identity")
            if parent is None and value["initial_receipt_utc"] != row["observed_at"]:
                raise ValueError("wrong first receipt")
        last[key] = row
    replaced = {row["supersedes"] for row in prefix}
    heads = []
    for head in prefix:
        if head["offset"] in replaced:
            continue
        current = head
        while current["supersedes"] is not None:
            previous = by_offset[current["supersedes"]]
            if previous["logical_id"] != head["logical_id"] or previous["kind"] != head["kind"]:
                raise ValueError("wrong predecessor")
            if previous["revision"] + 1 != current["revision"] or previous["deleted"]:
                raise ValueError("broken history")
            current = previous
        if not head["deleted"]:
            heads.append(head)
    return heads


def _mapped(heads: list[Record], row: Record, market: Record, event: int) -> bool:
    value = row["value"]
    matching = [
        mapping["value"]
        for mapping in heads
        if mapping["kind"] == "mapping"
        and mapping["value"]["venue"] == value["venue"]
        and mapping["value"]["native_id"] == value["native_id"]
        and micros(mapping["value"]["effective_from"]) <= event
        and (
            mapping["value"]["effective_until"] is None
            or event < micros(mapping["value"]["effective_until"])
        )
    ]
    return len(matching) == 1 and all(matching[0][key] == val for key, val in market.items())


def _candles(heads: list[Record], task: Record, horizon: int) -> Outcome:
    args = task["intent"]
    start, end = micros(args["start"]), micros(args["end"])
    minute = 60_000_000
    bars = {}
    for row in heads:
        if row["kind"] != "candle":
            continue
        v = row["value"]
        opening = micros(v["open_at"])
        if (
            v["venue"] == args["venue"]
            and v["interval"] == args["interval"]
            and start <= opening < end
            and opening + minute <= horizon
            and v["finalized"]
            and _mapped(heads, row, args["market"], opening)
        ):
            bars[opening] = row
    gaps = []
    missing = None

    def stamp(us: int) -> str:
        return datetime.fromtimestamp(us // 1_000_000, UTC).isoformat().replace("+00:00", "Z")

    for t in range(start, end + minute, minute):
        if t not in bars and t < end:
            if missing is None:
                missing = t
        elif missing is not None:
            gaps.append((stamp(missing), stamp(t)))
            missing = None
    wanted = bars.get(micros(task["requested_fact"]))
    value = wanted["value"]["close"] if wanted else None
    rows = [bars[t] for t in sorted(bars)]
    return Outcome(
        value,
        None if wanted else "incomplete",
        tuple(r["offset"] for r in rows),
        tuple(r["logical_id"] for r in rows),
        gaps=tuple(gaps),
    )


def _quality(v: Record, cp: Record, age_limit: int) -> str | None:
    source, local = v["fixture_error_ms"], cp["local_error_ms"]
    if source is None or local is None or v["clock_epoch"] != cp["clock_epoch"]:
        return "clock_unknown"
    age = micros(cp["evaluation_utc"]) - micros(v["event_at"])
    if age < 0:
        return "future"
    if age + (source + local) * 1000 > age_limit * 1000:
        return "stale"
    return None


def evaluate(dataset: Record, task: Record) -> Outcome:
    cp = next(c for c in dataset["checkpoints"] if c["checkpoint_id"] == task["target_id"])
    horizon = micros(cp["event_horizon"])
    frontier = int(cp["frontier_offset"])
    heads = visible(dataset["rows"], frontier)
    if cp["view"] == "as_known" and micros(dataset["rows"][frontier - 1]["observed_at"]) > horizon:
        raise ValueError("future knowledge")
    if cp["view"] == "revised":
        origin = next(c for c in dataset["checkpoints"] if c["checkpoint_id"] == cp["original_id"])
        if (
            origin["view"] != "as_known"
            or micros(origin["event_horizon"]) != horizon
            or int(origin["frontier_offset"]) >= frontier
        ):
            raise ValueError("invalid original checkpoint")
    args = task["intent"]
    if task["tool"] == "get_ohlcv":
        return _candles(heads, task, horizon)

    selected: list[Record] = []
    excluded = []
    for venue in task["allowed_venues"]:
        candidates = []
        for row in heads:
            if row["kind"] != "quote":
                continue
            v = row["value"]
            if v["venue"] != venue or v["metric"] != args["metric"]:
                continue
            event = micros(v["event_at"])
            if event <= horizon and _mapped(heads, row, args["market"], event):
                candidates.append((event, int(row["offset"]), row))
        if not candidates:
            excluded.append((venue, "missing"))
            continue
        winner = max(candidates)[2]
        v = winner["value"]
        if v["unit"] != args["market"]["quote_id"]:
            excluded.append((venue, "unit_mismatch"))
            continue
        selected.append(winner)
        reason = _quality(v, cp, args["max_age_ms"])
        if reason:
            excluded.append((venue, reason))

    value = None
    reason = None
    if excluded:
        reason = excluded[0][1]
    elif task["tool"] == "get_ticker":
        value = selected[0]["value"]["price"]
    else:
        left, right = (row["value"] for row in selected)
        ticks = abs(left["initial_receipt_tick"] - right["initial_receipt_tick"])
        delta = abs(micros(left["event_at"]) - micros(right["event_at"]))
        uncertainty = (left["fixture_error_ms"] + right["fixture_error_ms"]) * 1000
        if ticks > 2000 or delta + uncertainty > 2_000_000:
            reason = "skew"
        else:
            value = spread(left["price"], right["price"])
    return Outcome(
        value,
        reason,
        tuple(r["offset"] for r in selected),
        tuple(r["value"]["observation_id"] for r in selected),
        tuple(excluded),
    )
