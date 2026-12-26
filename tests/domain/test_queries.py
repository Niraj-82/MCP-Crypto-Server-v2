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
    from mcp_crypto.interfaces.rest import Service
    from mcp_crypto.runtime.config import LocalGrants

    grants = LocalGrants()
    service = Service(j, grants)
    request = {**q.model_dump(mode="json", exclude={"position"}), "limit": 1}
    first_page = service.execute("get_ohlcv", request, grants.current())["result"]["data"]
    assert first_page["rows"][0]["offset"] == "7"
    second_page = service.execute(
        "get_ohlcv", {**request, "cursor": first_page["next_cursor"]}, grants.current()
    )["result"]["data"]
    assert second_page["rows"][0]["offset"] == "9" and second_page["next_cursor"] is None
    assert not result.complete and len(result.rows) == 2
    assert result.gaps == ((start + timedelta(minutes=1), start + timedelta(minutes=2)),)

    assert get_ohlcv(j, q.model_copy(update={"end": start + timedelta(minutes=1)})).complete
    with pytest.raises(ValidationError):
        GetOHLCV(venue="A", market=PAIR, interval="1m", start=end, end=end)
    for bad in ({"open_at": start + timedelta(seconds=1)}, {"high": "1"}, {"low": "3"}):
        with pytest.raises(ValidationError):
            Candle.model_validate({**v.model_dump(), **bad})
    assert (
        get_ohlcv(j, q.model_copy(update={"market": Market(base_id="ETH", quote_id="USD")})).rows
        == ()
    )
    missing = rows[0].model_copy(update={"value": v.model_copy(update={"native_id": "unknown"})})
    assert get_ohlcv(
        j.model_copy(update={"rows": (*j.rows[:6], missing, *rows[1:])}), q
    ).reasons == ("unknown_mapping",)
    step = timedelta(minutes=1)
    early = updated.model_copy(update={"event_horizon": end - timedelta(seconds=1)})
    assert len(get_ohlcv(j.model_copy(update={"checkpoints": (early,)}), q).rows) == 1
    assert get_ohlcv(j, q.model_copy(update={"limit": 1})).reasons == ("page_limit", "incomplete")
    assert len(get_ohlcv(j, q.model_copy(update={"end": start + 2 * step})).rows) == 1
    first = rows[0]
    duplicate = first.model_copy(
        update={"offset": 10, "logical_id": "copy", "value": v.model_copy(update={"close": "2.00"})}
    )
    cp10 = updated.model_copy(update={"frontier_offset": 10})
    copy = Journal(rows=(*j.rows, duplicate), checkpoints=(cp10,), default="c4", digest="test")
    assert get_ohlcv(copy, q).rows[0].offset == 10
    conflict = duplicate.model_copy(update={"value": v.model_copy(update={"close": "3"})})
    assert get_ohlcv(copy.model_copy(update={"rows": (*j.rows, conflict)}), q).reasons == (
        "conflicting_candle",
    )
    leading = rows[1].model_copy(
        update={"value": rows[1].value.model_copy(update={"finalized": True})}
    )
    missing = first.model_copy(update={"value": v.model_copy(update={"finalized": False})})
    page = get_ohlcv(
        j.model_copy(update={"rows": (*j.rows[:6], missing, leading, rows[2])}),
        q.model_copy(update={"limit": 1}),
    )
    assert page.gaps == ((start, start + step),) and page.reasons == ("page_limit", "incomplete")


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
