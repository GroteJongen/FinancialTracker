import re
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.purchases import parse_trade_date


def amount(value: object, *, signed=False) -> Decimal:
    pattern = r"-?[0-9]{1,10}(?:\.[0-9]{1,8})?" if signed else r"[0-9]{1,10}(?:\.[0-9]{1,2})?"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("Podaj liczbę jako tekst; kwoty w PLN do dwóch miejsc po kropce.")
    return Decimal(value)


class ContributionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    trade_date: date
    amount: Decimal

    @field_validator("trade_date", mode="before")
    @classmethod
    def day(cls, value):
        return parse_trade_date(value)

    @field_validator("amount", mode="before")
    @classmethod
    def value(cls, value):
        result = amount(value)
        if not 0 < result < Decimal("10000000000"):
            raise ValueError("Wpłata musi być dodatnia i mniejsza niż 10 mld PLN.")
        return result


class ContributionCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def trimmed(cls, value):
        return value.strip() if isinstance(value, str) else value


class SimulationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initial: Decimal | None = None
    include_ppk: bool = Field(default=False, strict=True)
    use_portfolio: bool = Field(default=False, strict=True)
    scope: Literal["ALL", "STANDARD", "IKE", "IKZE", "RETIREMENT"] = "ALL"
    portfolio_id: UUID | None = None
    monthly: Decimal
    annual_rate: Decimal
    years: Literal[1, 3, 5] = 3
    tax_enabled: bool = Field(default=False, strict=True)
    tax_rate: Decimal = Decimal("19")

    @field_validator("initial", "monthly", mode="before")
    @classmethod
    def cash(cls, value):
        return amount(value)

    @field_validator("annual_rate", "tax_rate", mode="before")
    @classmethod
    def rate(cls, value):
        return amount(value, signed=True)
