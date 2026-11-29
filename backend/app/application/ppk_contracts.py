from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.application.history_contracts import amount
from app.domain.purchases import business_today, parse_trade_date


class AnnualBonus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int = Field(ge=2019, le=2100, strict=True)
    received_on: date


class PpkRates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    salary: Decimal | None = None
    employee_rate: Decimal = Decimal("2")
    employee_extra: Decimal = Decimal("0")
    employer_rate: Decimal = Decimal("1.5")
    other_income: Decimal = Decimal("0")
    paused: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def rates_valid(self):
        if (
            not Decimal("0.5") <= self.employee_rate <= 2
            or not 0 <= self.employee_extra <= 2
            or not Decimal("1.5") <= self.employer_rate <= 4
        ):
            raise ValueError(
                "Pracownik: podstawowa 0,5-2%, dodatkowa 0-2%; pracodawca lacznie 1,5-4%."
            )
        if self.other_income is None:
            raise ValueError("Podaj pozostale wynagrodzenie, chocby 0.")
        return self

    @field_validator("salary", "other_income", mode="before")
    @classmethod
    def cash(cls, value):
        if value is None:
            return None
        result = amount(value)
        if not 0 <= result < Decimal("100000000"):
            raise ValueError("Kwota musi byc nieujemna i mniejsza niz 100 mln PLN.")
        return result

    @field_validator("employee_rate", "employee_extra", "employer_rate", mode="before")
    @classmethod
    def rate(cls, value):
        return amount(value)


class PpkPeriodInput(PpkRates):
    effective_from: date

    @field_validator("effective_from")
    @classmethod
    def month(cls, value):
        if value.day != 1 or not date(2019, 7, 1) <= value <= date(2100, 12, 1):
            raise ValueError("Zmiana obowiazuje od pierwszego dnia miesiaca.")
        return value


class PpkConfig(PpkRates):
    expected_revision: int = Field(default=0, ge=0, strict=True)
    name: str = Field(default="Moje PPK", min_length=1, max_length=120)
    started_on: date
    first_payment_on: date
    periods: list[PpkPeriodInput] = Field(default_factory=list, max_length=1000)
    bonus_mode: Literal["ESTIMATE", "CONFIRMED"] = "ESTIMATE"
    welcome_elsewhere: bool = Field(default=False, strict=True)
    welcome_on: date | None = None
    annual_bonuses: list[AnnualBonus] = Field(default_factory=list, max_length=82)
    retirement_started: bool = Field(default=False, strict=True)

    @field_validator("periods")
    @classmethod
    def ordered_periods(cls, rows):
        return sorted(rows, key=lambda row: row.effective_from)

    @field_validator("annual_bonuses")
    @classmethod
    def ordered_bonuses(cls, rows):
        return sorted(rows, key=lambda row: row.year)

    @field_validator("name", mode="before")
    @classmethod
    def name_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("started_on", mode="before")
    @classmethod
    def start(cls, value):
        return parse_trade_date(value)

    @model_validator(mode="after")
    def valid(self):
        if not date(2019, 7, 1) <= self.started_on <= business_today():
            raise ValueError("Data rozpoczecia PPK: od 01.07.2019 do dzisiaj.")
        if not self.started_on <= self.first_payment_on <= date(2100, 12, 31):
            raise ValueError("Pierwsza wplata nie moze poprzedzac rozpoczecia PPK.")
        dates = [row.effective_from for row in self.periods]
        if len(dates) != len(set(dates)) or any(
            day < self.started_on.replace(day=1) for day in dates
        ):
            raise ValueError("Zmiany musza miec rozne miesiace i nie moga poprzedzac PPK.")
        if self.welcome_on and (
            self.welcome_elsewhere or not self.started_on <= self.welcome_on <= business_today()
        ):
            raise ValueError("Sprawdz date i jednokrotnosc wplaty powitalnej.")
        years = [item.year for item in self.annual_bonuses]
        if len(years) != len(set(years)):
            raise ValueError("Doplata roczna moze wystapic tylko raz na rok.")
        for item in self.annual_bonuses:
            if (
                item.year < self.started_on.year
                or not date(item.year + 1, 1, 1) <= item.received_on <= business_today()
            ):
                raise ValueError("Sprawdz rok i date otrzymania doplaty rocznej.")
        return self


class PpkBalanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    observed_on: date
    value: Decimal
    employee_paid: Decimal | None = None
    employer_paid: Decimal | None = None
    state_paid: Decimal | None = None
    employer_value: Decimal | None = None
    state_value: Decimal | None = None

    @field_validator("observed_on", mode="before")
    @classmethod
    def day(cls, value):
        return parse_trade_date(value)

    @field_validator(
        "value",
        "employee_paid",
        "employer_paid",
        "state_paid",
        "employer_value",
        "state_value",
        mode="before",
    )
    @classmethod
    def cash(cls, value):
        if value is None:
            return None
        result = amount(value)
        if not 0 <= result < Decimal("10000000000"):
            raise ValueError("Kwota musi byc nieujemna i mniejsza niz 10 mld PLN.")
        return result

    @model_validator(mode="after")
    def complete(self):
        if any(
            v is not None for v in (self.employee_paid, self.employer_paid, self.state_paid)
        ) and any(v is None for v in (self.employee_paid, self.employer_paid, self.state_paid)):
            raise ValueError("Podaj wszystkie trzy kwoty wplat albo pozostaw je puste.")
        if (self.employer_value is None) != (self.state_value is None):
            raise ValueError("Podaj obie skladowe salda albo pozostaw je puste.")
        if self.employer_value is not None and self.employer_value + self.state_value > self.value:
            raise ValueError("Rozbicie salda przekracza saldo PPK.")
        return self
