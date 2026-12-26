from datetime import timedelta

import pytest

from mcp_crypto.adapters.fixture import load
from mcp_crypto.application.queries import CompareQuotes, Comparison, Result, compare_quotes
from mcp_crypto.domain.identity import Market
from mcp_crypto.domain.replay import Entry, Journal, MappingRow, QuoteRow, select

PAIR = Market(base_id="BTC", quote_id="USD")


def compare(journal: Journal, checkpoint: str = "c6r") -> Result[Comparison]:
    return compare_quotes(
        journal,
        CompareQuotes(venues=("A", "B"), market=PAIR, metric="bid", checkpoint_id=checkpoint),
    )


def test_three_frontiers() -> None:
    journal = load()
    first = compare(journal, "c4")
    stale = compare(journal, "c5")
    revised = compare(journal)
    assert first.data is not None and first.data.range_bps == "198.02"
    assert stale.data is None and stale.reasons == ("stale",)
    assert revised.data is not None and revised.data.range_bps == "99.50"
    assert [r.offset for r in first.receipt.selected] == [3, 4]
    assert [r.offset for r in stale.receipt.selected] == [5, 4]
    assert [r.offset for r in revised.receipt.selected] == [3, 6]
    assert revised.receipt.mapping_versions == ("A", "B")
    assert revised.receipt.checkpoint.view == "revised"
    assert first.receipt.checkpoint.event_horizon == revised.receipt.checkpoint.event_horizon
    assert revised.receipt.selected[1].value.initial_receipt_tick == 0
    assert (
        revised.receipt.selected[1].value.revision_observed_at
        != revised.receipt.selected[1].value.initial_receipt_utc
    )


def variant(journal: Journal, rows: tuple[Entry, ...], frontier: int = 6) -> Journal:
    cps = tuple(
        cp.model_copy(update={"frontier_offset": frontier}) if cp.checkpoint_id == "c6r" else cp
        for cp in journal.checkpoints
    )
    return Journal(rows=rows, checkpoints=cps, default="c4", digest="variant")


def test_X01_tombstone_and_moved_revision() -> None:
    journal = load()
    last = journal.rows[-1]
    assert isinstance(last, QuoteRow)
    observed = last.observed_at + timedelta(seconds=1)
    value = last.value.model_copy(update={"observation_id": "v7", "revision_observed_at": observed})
    for deleted in (True, False):
        if not deleted:
            value = value.model_copy(
                update={"event_at": value.initial_receipt_utc + timedelta(seconds=2)}
            )
        row = QuoteRow(
            offset=7,
            logical_id="B1",
            revision=3,
            supersedes=6,
            observed_at=observed,
            deleted=deleted,
            value=value,
        )
        changed = variant(journal, (*journal.rows, row), 7)
        assert compare(changed).data is None
        assert compare(changed).reasons == ("missing",)
        assert [r.offset for r in compare(changed).receipt.selected] == [3]
        for cp in ("c4", "c5"):
            assert compare(changed, cp).model_dump(exclude={"receipt": {"digest"}}) == compare(
                journal, cp
            ).model_dump(exclude={"receipt": {"digest"}})


@pytest.mark.parametrize(
    ("tick", "epoch", "expected"), [(2000, "e1", True), (2001, "e1", False), (0, "e2", False)]
)
def test_X02_initial_skew(tick: int, epoch: str, expected: bool) -> None:
    journal = load()
    rows = tuple(
        r.model_copy(
            update={
                "value": r.value.model_copy(
                    update={"initial_receipt_tick": tick, "clock_epoch": epoch}
                )
            }
        )
        if isinstance(r, QuoteRow) and r.logical_id == "B1"
        else r
        for r in journal.rows
    )
    assert (compare(variant(journal, rows)).data is not None) == expected


def test_X07_numeric_tie_no_fallback() -> None:
    journal = load()
    first = journal.rows[2]
    assert isinstance(first, QuoteRow)
    extra = []
    for i in range(7, 11):
        value = first.value.model_copy(
            update={"observation_id": f"v{i}", "fixture_error_ms": None if i == 10 else 0}
        )
        extra.append(
            QuoteRow(
                offset=i,
                logical_id=f"A{i}",
                value=value,
                revision=1,
                supersedes=None,
                observed_at=first.observed_at,
            )
        )
    changed = variant(journal, (*journal.rows, *extra), 10)
    assert (
        select(changed, changed.checkpoint("c6r"), PAIR, "bid", ("A", "B")).selected[0].offset == 10
    )
    assert compare(changed).reasons == ("clock_unknown",)


def test_X08_competing_mapping() -> None:
    journal = load()
    mapping = journal.rows[0]
    assert isinstance(mapping, MappingRow)
    other = mapping.model_copy(
        update={
            "offset": 7,
            "logical_id": "other",
            "value": mapping.value.model_copy(update={"mapping_id": "other"}),
        }
    )
    changed = variant(journal, (*journal.rows, other), 7)
    assert compare(changed, "c4").data == compare(journal, "c4").data
    assert compare(changed).reasons == ("ambiguous_mapping",)


def test_suffix_invariance_against_latest_only_control() -> None:
    j = load()
    prefix = Journal(rows=j.rows[:4], checkpoints=(j.checkpoint(),), default="c4", digest="prefix")
    original = compare(prefix, "c4")
    full = compare(j, "c4")
    assert original.model_dump(exclude={"receipt": {"digest"}}) == full.model_dump(
        exclude={"receipt": {"digest"}}
    )
    # A deliberately contaminated market-only reducer loses A1 before horizon filtering.
    latest = {row.value.venue: row for row in j.rows if isinstance(row, QuoteRow)}
    assert latest["A"].offset == 5 and latest["B"].offset == 6
    assert latest["A"].value.event_at is not None
    assert latest["A"].value.event_at > full.receipt.checkpoint.event_horizon
    assert full.receipt.selected[0].offset == 3


def test_revision_time_alone_does_not_change_alignment() -> None:
    j = load()
    row = j.rows[-1]
    assert isinstance(row, QuoteRow)
    changed = row.observed_at + timedelta(hours=1)
    amended = row.model_copy(
        update={
            "observed_at": changed,
            "value": row.value.model_copy(update={"revision_observed_at": changed}),
        }
    )
    result = compare(variant(j, (*j.rows[:-1], amended)))
    assert result.data and result.data.range_bps == "99.50"
    assert result.receipt.selected[1].value.revision_observed_at == changed


def test_unit_mismatch_blocks_older_quote() -> None:
    journal = load()
    older = journal.rows[2]
    assert isinstance(older, QuoteRow)
    assert compare(journal).data is not None
    later = older.observed_at + timedelta(milliseconds=500)
    wrong_unit = older.value.model_copy(
        update={
            "observation_id": "v7",
            "unit": "USDT",
            "event_at": later,
            "initial_receipt_utc": later,
            "initial_receipt_tick": 500,
            "revision_observed_at": later,
        }
    )
    newer = QuoteRow(
        offset=7,
        logical_id="A3",
        revision=1,
        supersedes=None,
        observed_at=later,
        value=wrong_unit,
    )
    result = compare(variant(journal, (*journal.rows, newer), 7))
    assert result.data is None
    assert result.reasons == ("unit_mismatch",)
    assert result.receipt.excluded == (("A", "unit_mismatch"),)
    assert [row.offset for row in result.receipt.selected] == [6]


def test_identity_and_checkpoint_refusals() -> None:
    from pydantic import ValidationError

    from mcp_crypto.domain.identity import utc
    from mcp_crypto.domain.replay import reduce_rows

    j = load()
    mapping = j.rows[0]
    assert isinstance(mapping, MappingRow)
    with pytest.raises(ValueError):
        utc("2026-01-01 00:00:00Z")
    with pytest.raises(ValueError):
        utc("2026-01-01T00:00:00")
    with pytest.raises(ValidationError):
        Market(base_id="BTC", quote_id="BTC")
    with pytest.raises(ValidationError):
        type(mapping.value).model_validate(
            {**mapping.value.model_dump(), "effective_until": mapping.value.effective_from}
        )
    with pytest.raises(ValueError):
        reduce_rows((mapping.model_copy(update={"logical_id": "wrong"}),))
    with pytest.raises(ValueError):
        reduce_rows((mapping.model_copy(update={"revision": 2}),))
    with pytest.raises(ValidationError):
        Journal(rows=j.rows, checkpoints=j.checkpoints, default="invalid", digest="test")
    with pytest.raises(ValueError):
        j.prefix(j.checkpoint().model_copy(update={"frontier_offset": 2}))
    quote = j.rows[2]
    assert isinstance(quote, QuoteRow)
    for updates in ({"metric": "mid"}, {"bid": "10"}, {"bid": "10", "ask": "11"}):
        with pytest.raises(ValidationError):
            type(quote.value).model_validate({**quote.value.model_dump(), **updates})
    missing = quote.model_copy(update={"value": quote.value.model_copy(update={"event_at": None})})
    modified = j.model_copy(update={"rows": (*j.rows[:2], missing, *j.rows[3:])})
    assert compare(modified, "c4").reasons == ("clock_unknown",)
