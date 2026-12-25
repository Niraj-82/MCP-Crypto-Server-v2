from datetime import timedelta

import pytest

from mcp_crypto.adapters.fixture import load
from mcp_crypto.domain.quality import alignment, quality
from mcp_crypto.domain.replay import QuoteRow


@pytest.mark.parametrize(
    ("age", "error", "expected"),
    [
        (5000, 0, None),
        (5001, 0, "stale"),
        (4999, 1, None),
        (5000, 1, "stale"),
        (-1, 0, "future"),
        (0, None, "clock_unknown"),
    ],
)
def test_age(age: int, error: int | None, expected: str | None) -> None:
    j = load()
    cp = j.checkpoint()
    row = j.rows[2]
    assert isinstance(row, QuoteRow)
    obs = row.value.model_copy(
        update={
            "event_at": cp.evaluation_utc - timedelta(milliseconds=age),
            "fixture_error_ms": error,
        }
    )
    assert quality(obs, cp, 5000) == expected
    assert quality(obs, cp.model_copy(update={"local_error_ms": None}), 5000) == "clock_unknown"


def test_event_and_receipt_independent() -> None:
    j = load()
    a, b = j.rows[2], j.rows[-1]
    assert isinstance(a, QuoteRow) and isinstance(b, QuoteRow)
    assert alignment((a.value, b.value)) is None
    for ms, expected in [(1999, None), (2000, "skew")]:
        shifted = b.value.model_copy(
            update={
                "event_at": b.observed_at - timedelta(milliseconds=9000 - ms),
                "fixture_error_ms": 1,
            }
        )
        assert alignment((a.value, shifted)) == expected
    assert alignment((a.value, b.value.model_copy(update={"event_at": None}))) == "clock_unknown"
    assert (
        quality(a.value.model_copy(update={"time_kind": "trade"}), j.checkpoint(), 5000)
        == "clock_unknown"
    )


def test_local_error_counts_toward_freshness() -> None:
    journal = load()
    row = journal.rows[2]
    assert isinstance(row, QuoteRow)
    cp = journal.checkpoint()
    observation = row.value.model_copy(update={"fixture_error_ms": 1})
    # 1000 ms elapsed + 1 ms source uncertainty + local uncertainty.
    assert quality(observation, cp.model_copy(update={"local_error_ms": 3999}), 5000) is None
    assert quality(observation, cp.model_copy(update={"local_error_ms": 4000}), 5000) == "stale"


def test_checkpoint_epoch_mismatch() -> None:
    journal = load()
    row = journal.rows[2]
    assert isinstance(row, QuoteRow)
    cp = journal.checkpoint()
    assert quality(row.value, cp, 5000) is None
    assert quality(row.value, cp.model_copy(update={"clock_epoch": "e2"}), 5000) == "clock_unknown"
