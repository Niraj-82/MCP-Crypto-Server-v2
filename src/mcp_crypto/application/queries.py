from fractions import Fraction
from typing import Literal, Self

from pydantic import Field, model_validator

from mcp_crypto.domain.identity import Id, Market, Metric, Model
from mcp_crypto.domain.numbers import display, range_bps
from mcp_crypto.domain.quality import Checkpoint, alignment, quality
from mcp_crypto.domain.replay import QuoteRow, select

from .ports import Grants, Reader, authorized


class CompareQuotes(Model):
    venues: tuple[Id, ...] = Field(min_length=2, max_length=4)
    market: Market
    metric: Metric
    max_age_ms: int = Field(default=5000, ge=1, le=5000)
    partial: bool = False
    checkpoint_id: Id | None = None

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len(set(self.venues)) != len(self.venues):
            raise ValueError("duplicate_venue")
        return self


class GetTicker(Model):
    venue: Id
    market: Market
    metric: Metric
    max_age_ms: int = Field(default=5000, ge=1, le=5000)


class Receipt(Model):
    checkpoint: Checkpoint
    digest: str
    market: Market
    metric: Metric
    mapping_versions: tuple[str, ...]
    selected: tuple[QuoteRow, ...]
    excluded: tuple[tuple[str, str], ...]


class Comparison(Model):
    low: QuoteRow
    high: QuoteRow
    exact_bps: Fraction
    range_bps: str
    included: tuple[str, ...]


class Result[T](Model):
    status: Literal["ok", "unavailable"]
    data: T | None
    reasons: tuple[str, ...]
    receipt: Receipt


def compare_quotes(
    journal: Reader, intent: CompareQuotes, grants: Grants | None = None
) -> Result[Comparison]:
    with authorized(grants, intent.venues):
        return _compare(journal, intent)


def _compare(journal: Reader, intent: CompareQuotes) -> Result[Comparison]:
    cp = journal.checkpoint(intent.checkpoint_id)
    selection = select(journal, cp, intent.market, intent.metric, intent.venues)
    excluded = list(selection.excluded)
    eligible = []
    for row in selection.selected:
        reason = quality(row.value, cp, intent.max_age_ms)
        if reason:
            excluded.append((row.value.venue, reason))
        else:
            eligible.append(row)
    receipt = Receipt(
        checkpoint=cp,
        digest=journal.digest,
        market=intent.market,
        metric=intent.metric,
        selected=selection.selected,
        mapping_versions=selection.mapping_versions,
        excluded=tuple(excluded),
    )
    reasons = tuple(dict.fromkeys(reason for _, reason in excluded))
    data = None
    if len(eligible) >= 2 and (intent.partial or not reasons):
        skew = alignment(tuple(r.value for r in eligible))
        if skew:
            reasons = (*reasons, skew)
        else:
            ordered = sorted(eligible, key=lambda r: r.value.exact)
            low, high = ordered[0], ordered[-1]
            ratio = range_bps(low.value.exact, high.value.exact)
            data = Comparison(
                low=low,
                high=high,
                exact_bps=ratio,
                range_bps=display(ratio),
                included=tuple(r.value.venue for r in eligible),
            )
    return Result[Comparison](
        status="ok" if data else "unavailable", data=data, reasons=reasons, receipt=receipt
    )


def get_ticker(
    journal: Reader, intent: GetTicker, grants: Grants | None = None
) -> Result[QuoteRow]:
    with authorized(grants, (intent.venue,)):
        return _ticker(journal, intent)


def _ticker(journal: Reader, intent: GetTicker) -> Result[QuoteRow]:
    cp = journal.checkpoint()
    selected = select(journal, cp, intent.market, intent.metric, (intent.venue,))
    row = selected.selected[0] if selected.selected else None
    reason = quality(row.value, cp, intent.max_age_ms) if row else selected.excluded[0][1]
    receipt = Receipt(
        checkpoint=cp,
        digest=journal.digest,
        market=intent.market,
        metric=intent.metric,
        selected=selected.selected,
        mapping_versions=selected.mapping_versions,
        excluded=((intent.venue, reason),) if reason else (),
    )
    return Result[QuoteRow](
        status="unavailable" if reason else "ok",
        data=None if reason else row,
        reasons=(reason,) if reason else (),
        receipt=receipt,
    )
