"""Shared validated contract and explicit projections for REST and MCP."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import struct
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter, ValidationError

from mcp_crypto.application import history, queries
from mcp_crypto.application.ports import Denied, Grant, Grants, Reader
from mcp_crypto.domain.identity import UTC, Id, Interval, Market, Metric, Model
from mcp_crypto.domain.quality import Checkpoint
from mcp_crypto.domain.replay import CandleRow, QuoteRow


class Invalid(ValueError):
    pass


class Cursor:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.key = secrets.token_bytes(32)
        self.clock = clock

    def sign(self, scope: bytes, claims: bytes) -> bytes:
        return hmac.digest(self.key, scope + claims, "sha256")

    def issue(self, scope: bytes, position: int) -> str:
        claims = struct.pack(">IQ", position, int(self.clock() * 1000) + 300000)
        return base64.urlsafe_b64encode(claims + self.sign(scope, claims)).decode().rstrip("=")

    def read(self, scope: bytes, token: str) -> int:
        try:
            raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        except (ValueError, binascii.Error):
            raise Invalid("invalid_cursor") from None
        if len(raw) != 44 or base64.urlsafe_b64encode(raw).decode().rstrip("=") != token:
            raise Invalid("invalid_cursor")
        claims, signature = raw[:12], raw[12:]
        if not hmac.compare_digest(self.sign(scope, claims), signature):
            raise Invalid("invalid_cursor")
        pos, expiry = struct.unpack(">IQ", claims)
        if not 0 < pos < 50000 or expiry <= int(self.clock() * 1000):
            raise Invalid("invalid_cursor")
        return int(pos)


class Page(Model):
    venue: Id
    cursor: str = Field(default="", min_length=1, max_length=2048)


class Catalog(Page):
    limit: int = Field(default=25, ge=1, le=100)


class Bars(Page):
    market: Market
    interval: Interval
    start: UTC
    end: UTC
    limit: int = Field(default=100, ge=1, le=1000)


class Compare(Model):
    venues: list[Id] = Field(min_length=2, max_length=4)
    market: Market
    metric: Metric
    max_age_ms: int = Field(default=5000, ge=1, le=5000)
    partial: bool = False
    checkpoint_id: Id = Field(default="")


class Quote(Model):
    venue: Id
    native_id: str
    logical_id: Id
    observation_id: Id
    offset: str
    metric: Metric
    price: str
    unit: Id
    event_at: UTC | None
    time_kind: str
    fixture_error_ms: int | None
    initial_receipt_utc: UTC
    initial_receipt_tick: str
    revision_observed_at: UTC
    clock_epoch: Id
    source_generation: Id
    sequence: str | None


class Comparison(Model):
    metric: Metric
    market: Market
    low: Quote
    high: Quote
    range_bps: str = Field(pattern=r"^[0-9]+[.][0-9]{2}$")
    included: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...]


class Markets(Model):
    markets: tuple[Market, ...]
    metrics: tuple[Metric, ...]
    intervals: tuple[Interval, ...]
    next_cursor: str | None
    complete: bool


class Candle(Model):
    open_at: UTC
    open: str
    high: str
    low: str
    close: str
    base_volume: str
    quote_volume: str | None
    revision: int
    offset: str
    finalized: Literal[True]


class Coverage(Model):
    requested: tuple[UTC, UTC]
    covered: tuple[tuple[UTC, UTC], ...]
    gaps: tuple[tuple[UTC, UTC], ...]
    gap_reason: Literal["incomplete"] | None
    finalized_count: int
    complete: bool
    next_cursor: str | None


class Candles(Coverage):
    rows: tuple[Candle, ...]
    market: Market
    interval: Interval


class Receipt(Model):
    digest: str
    checkpoint_id: Id
    frontier_offset: str
    event_horizon: UTC
    evaluation_utc: UTC
    view: str
    clock_epoch: Id
    local_error_ms: int | None
    policy: str
    calculation: str
    venues: tuple[str, ...]
    market: Market | None
    metric: Metric | None
    selected: tuple[Quote, ...]
    excluded: tuple[tuple[str, str], ...]
    mapping_versions: tuple[str, ...]
    coverage: Coverage | None


class Envelope(Model):
    schema_version: Literal[2]
    mode: Literal["fixture"]


class Ok[T](Envelope):
    status: Literal["ok"]
    data: T
    receipt: Receipt
    reasons: tuple[str, ...]


class Unavailable(Envelope):
    status: Literal["unavailable"]
    data: None
    receipt: Receipt
    reasons: tuple[str, ...] = Field(min_length=1, max_length=16)


class Failure(Envelope):
    status: Literal["error"]
    code: str
    retryable: bool


class Output[T](Model):
    result: Annotated[Ok[T] | Unavailable | Failure, Field(discriminator="status")]


INPUTS: dict[str, type[Model]] = {
    "list_markets": Catalog,
    "get_ticker": queries.GetTicker,
    "get_ohlcv": Bars,
    "compare_quotes": Compare,
}
OUTPUTS: dict[str, TypeAdapter[Any]] = {
    "list_markets": TypeAdapter(Output[Markets]),
    "get_ticker": TypeAdapter(Output[Quote]),
    "get_ohlcv": TypeAdapter(Output[Candles]),
    "compare_quotes": TypeAdapter(Output[Comparison]),
}


def failure(code: str, retryable: bool = False) -> dict[str, Any]:
    return {
        "result": Failure(
            schema_version=2, mode="fixture", status="error", code=code, retryable=retryable
        ).model_dump()
    }


def decimal(raw: str) -> str:
    whole, _, part = raw.partition(".")
    part = part.rstrip("0")
    return (whole.lstrip("0") or "0") + ("." + part if part else "")


def quote(row: QuoteRow) -> Quote:
    v = row.value
    return Quote(
        venue=v.venue,
        native_id=v.native_id,
        logical_id=row.logical_id,
        observation_id=v.observation_id,
        offset=str(row.offset),
        metric=v.metric,
        price=decimal(v.price),
        unit=v.unit,
        event_at=v.event_at,
        time_kind=v.time_kind,
        fixture_error_ms=v.fixture_error_ms,
        initial_receipt_utc=v.initial_receipt_utc,
        initial_receipt_tick=str(v.initial_receipt_tick),
        revision_observed_at=v.revision_observed_at,
        clock_epoch=v.clock_epoch,
        source_generation=v.source_generation,
        sequence=v.sequence,
    )


def candle(row: CandleRow) -> Candle:
    v = row.value
    return Candle(
        open_at=v.open_at,
        open=decimal(v.open),
        high=decimal(v.high),
        low=decimal(v.low),
        close=decimal(v.close),
        base_volume=decimal(v.base_volume),
        quote_volume=decimal(v.quote_volume) if v.quote_volume is not None else None,
        revision=row.revision,
        offset=str(row.offset),
        finalized=True,
    )


class Service:
    def __init__(self, reader: Reader, grants: Grants):
        self.reader = reader
        self.grants = grants
        self.cursor = Cursor()

    def execute(self, name: str, args: dict[str, Any], grant: Grant) -> dict[str, Any]:
        if self.grants.current() != grant:
            raise Denied()
        try:
            request = INPUTS[name].model_validate(args)
            if isinstance(request, Compare) and len(set(request.venues)) != len(request.venues):
                raise Invalid("invalid_arguments")
            if isinstance(request, Compare):
                intent = queries.CompareQuotes.model_validate(
                    {**request.model_dump(exclude_unset=True), "venues": tuple(request.venues)}
                )
                decision = queries.compare_quotes(self.reader, intent, self.grants)
                receipt = decision.receipt
                reasons = decision.reasons
                venues = intent.venues
                result = decision.data
                data: Model | None = (
                    None
                    if result is None
                    else Comparison(
                        metric=intent.metric,
                        market=intent.market,
                        low=quote(result.low),
                        high=quote(result.high),
                        range_bps=result.range_bps,
                        included=result.included,
                        excluded=decision.receipt.excluded,
                    )
                )
            elif isinstance(request, queries.GetTicker):
                ticker = queries.get_ticker(self.reader, request, self.grants)
                receipt = ticker.receipt
                reasons = ticker.reasons
                venues = (request.venue,)
                data = quote(ticker.data) if ticker.data else None
            elif isinstance(request, Page):
                return self.page(name, request, grant)
            else:
                raise Invalid("invalid_arguments")
        except (ValidationError, ValueError, OverflowError) as exc:
            if isinstance(exc, Invalid):
                raise
            raise Invalid("invalid_arguments") from None
        return self.project(
            name, receipt.checkpoint, venues, data, reasons, receipt.market, receipt.metric, receipt
        )

    def page(self, name: str, request: Page, grant: Grant) -> dict[str, Any]:
        if request.venue not in grant.venues:
            raise Denied()
        scope = hashlib.sha256(
            json.dumps(
                [
                    2,
                    name,
                    request.model_dump(mode="json", exclude={"cursor"}),
                    grant.partition,
                    grant.epoch,
                    sorted(grant.venues),
                    self.reader.digest,
                ],
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).digest()
        pos = self.cursor.read(scope, request.cursor) if request.cursor else 0
        fields = request.model_dump(exclude={"cursor"})
        coverage = None
        market = None
        data: Model | None
        if isinstance(request, Catalog):
            page = history.list_markets(
                self.reader, history.ListMarkets(**fields, position=pos), self.grants
            )
            reasons = page.reasons
            token = self.cursor.issue(scope, pos + len(page.markets)) if page.remaining else None
            data = (
                Markets(
                    markets=page.markets,
                    metrics=("bid",),
                    intervals=("1m",),
                    complete=page.complete,
                    next_cursor=token,
                )
                if page.markets
                else None
            )
        elif isinstance(request, Bars):
            bars = history.get_ohlcv(
                self.reader, history.GetOHLCV(**fields, position=pos), self.grants
            )
            reasons = bars.reasons
            market = request.market
            token = self.cursor.issue(scope, pos + len(bars.rows)) if bars.remaining else None
            coverage = Coverage(
                requested=(request.start, request.end),
                covered=bars.covered,
                gaps=bars.gaps,
                gap_reason="incomplete" if bars.gaps else None,
                finalized_count=len(bars.rows),
                complete=bars.complete,
                next_cursor=token,
            )
            data = (
                Candles(
                    **coverage.model_dump(),
                    rows=tuple(candle(r) for r in bars.rows),
                    market=market,
                    interval=request.interval,
                )
                if bars.rows
                else None
            )
        else:
            raise Invalid("invalid_arguments")
        return self.project(
            name,
            self.reader.checkpoint(),
            (request.venue,),
            data,
            reasons,
            market,
            coverage=coverage,
        )

    def project(
        self,
        name: str,
        cp: Checkpoint,
        venues: tuple[str, ...],
        data: Model | None,
        reasons: tuple[str, ...],
        market: Market | None,
        metric: Metric | None = None,
        source: queries.Receipt | None = None,
        coverage: Coverage | None = None,
    ) -> dict[str, Any]:
        receipt = Receipt(
            digest=self.reader.digest,
            checkpoint_id=cp.checkpoint_id,
            frontier_offset=str(cp.frontier_offset),
            event_horizon=cp.event_horizon,
            evaluation_utc=cp.evaluation_utc,
            view=cp.view,
            clock_epoch=cp.clock_epoch,
            local_error_ms=cp.local_error_ms,
            policy=cp.policy,
            calculation=cp.calculation,
            venues=venues,
            market=market,
            metric=metric,
            selected=tuple(quote(row) for row in source.selected) if source else (),
            excluded=source.excluded if source else (),
            mapping_versions=source.mapping_versions if source else (),
            coverage=coverage,
        )
        payload = {
            "schema_version": 2,
            "mode": "fixture",
            "status": "ok" if data else "unavailable",
            "data": data,
            "receipt": receipt,
            "reasons": reasons,
        }
        result = OUTPUTS[name].validate_python({"result": payload})
        return dict(OUTPUTS[name].dump_python(result, mode="json"))
