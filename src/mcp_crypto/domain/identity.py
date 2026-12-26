from datetime import UTC as UTC_ZONE
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    PlainSerializer,
    StringConstraints,
    model_validator,
)


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


Id = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.:-]+$")]
Native = Annotated[
    str, StringConstraints(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.:/-]+$")
]
Metric = Literal["bid", "ask", "mid", "last"]
Interval = Literal["1m", "5m", "1h", "1d"]
SECONDS: dict[Interval, int] = {"1m": 60, "5m": 300, "1h": 3600, "1d": 86400}


def canonical_utc(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def utc(value: object) -> datetime:
    if isinstance(value, str) and value.endswith("Z"):
        parsed = datetime.fromisoformat(value)
        if canonical_utc(parsed) != value:
            raise ValueError("noncanonical_utc")
        value = parsed
    if not isinstance(value, datetime) or value.tzinfo != UTC_ZONE:
        raise ValueError("invalid_utc")
    return value


UTC = Annotated[datetime, BeforeValidator(utc), PlainSerializer(canonical_utc, when_used="json")]


class Market(Model):
    base_id: Id
    quote_id: Id
    type: Literal["spot"] = "spot"

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.base_id == self.quote_id:
            raise ValueError("identical_assets")
        return self


class Instrument(Market):
    venue: Id
    native_id: Native
    mapping_id: Id
    effective_from: UTC
    effective_until: UTC | None

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.effective_until and self.effective_until <= self.effective_from:
            raise ValueError("mapping_interval")
        return self

    def covers(self, when: datetime) -> bool:
        return self.effective_from <= when and (
            self.effective_until is None or when < self.effective_until
        )

    @property
    def market(self) -> Market:
        return Market(base_id=self.base_id, quote_id=self.quote_id)
