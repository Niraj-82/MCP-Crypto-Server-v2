from datetime import timedelta

import pytest
from pydantic import ValidationError

from mcp_crypto.adapters.fixture import load
from mcp_crypto.application.history import GetOHLCV, ListMarkets, get_ohlcv, list_markets
from mcp_crypto.application.ports import Denied, Grant
from mcp_crypto.application.queries import CompareQuotes, GetTicker, compare_quotes, get_ticker
from mcp_crypto.domain.identity import Market
from mcp_crypto.domain.replay import Candle, CandleRow, Journal, QuoteRow

PAIR = Market(base_id="BTC", quote_id="USD")


def test_queries() -> None:
    j = load()
    assert list_markets(j, ListMarkets(venue="A")).markets == (PAIR,)
    t = get_ticker(j, GetTicker(venue="A", market=PAIR, metric="bid"))
    assert t.data and t.data.value.price == "100"
    usdt = Market(base_id="BTC", quote_id="USDT")
    assert get_ticker(j, GetTicker(venue="A", market=usdt, metric="bid")).data is None
    for name in ("missing", ""):
        with pytest.raises(ValueError):
            compare_quotes(
                j, CompareQuotes(venues=("A", "B"), market=PAIR, metric="bid", checkpoint_id=name)
            )
    with pytest.raises(ValidationError):
        CompareQuotes(venues=("A", "A"), market=PAIR, metric="bid")


def test_partial_and_revocation() -> None:
    j = load()
    q = CompareQuotes(venues=("A", "B", "C"), market=PAIR, metric="bid")
    assert compare_quotes(j, q).data is None
    partial = compare_quotes(j, q.model_copy(update={"partial": True}))
    assert partial.data and partial.data.included == ("A", "B")
    assert partial.receipt.excluded == (("C", "missing"),)

    class Revoked:
        epoch = 0

        def current(self) -> Grant:
            self.epoch += 1
            return Grant("test", self.epoch, frozenset(("A", "B", "C")))

    class Blocked:
        def current(self) -> Grant:
            return Grant("test", 1, frozenset())

    start = j.checkpoint().event_horizon - timedelta(seconds=1)
    history = GetOHLCV(
        venue="A", market=PAIR, interval="1m", start=start, end=start + timedelta(minutes=1)
    )
    ticker = GetTicker(venue="A", market=PAIR, metric="bid")
    for grants in (Blocked(), Revoked()):
        with pytest.raises(Denied, match="source_denied"):
            compare_quotes(j, q, grants)
        with pytest.raises(Denied, match="source_denied"):
            get_ticker(j, ticker, grants)
        with pytest.raises(Denied, match="source_denied"):
            list_markets(j, ListMarkets(venue="A"), grants)
        with pytest.raises(Denied, match="source_denied"):
            get_ohlcv(j, history, grants)


def test_history() -> None:
    j = load()
    cp = j.checkpoint()
    start = cp.event_horizon - timedelta(seconds=1)
    end = start + timedelta(minutes=3)
    q = GetOHLCV(venue="A", market=PAIR, interval="1m", start=start, end=end)
    assert get_ohlcv(j, q).gaps == ((start, end),)
    v = Candle(
        venue="A",
        native_id="BTCUSD",
        interval="1m",
        open_at=start,
        open="1",
        high="3",
        low="1",
        close="2",
        base_volume="0",
        quote_volume=None,
        finalized=True,
    )
    rows = tuple(
        CandleRow(
            offset=7 + i,
            logical_id=f"bar{i}",
            revision=1,
            supersedes=None,
            observed_at=end,
            value=v.model_copy(
                update={"open_at": start + timedelta(minutes=i), "finalized": i != 1}
            ),
        )
        for i in range(3)
    )
    updated = cp.model_copy(
        update={"frontier_offset": 9, "event_horizon": end, "evaluation_utc": end}
    )
    j = Journal(rows=(*j.rows, *rows), checkpoints=(updated,), default="c4", digest="test")
    result = get_ohlcv(j, q)
    assert not result.complete and len(result.rows) == 2
    assert result.gaps == ((start + timedelta(minutes=1), start + timedelta(minutes=2)),)


def test_chain_denial() -> None:
    j = load()
    last = j.rows[-1]
    assert isinstance(last, QuoteRow)
    for changes in ({"initial_receipt_tick": 1}, {"native_id": "new"}, {"observation_id": "v4"}):
        bad = last.model_copy(update={"value": last.value.model_copy(update=changes)})
        with pytest.raises(ValidationError):
            Journal(
                rows=(*j.rows[:-1], bad), checkpoints=j.checkpoints, default=j.default, digest="bad"
            )
