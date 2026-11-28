"""Observed account performance and hypothetical monthly compounding, in PLN."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.domain.valuation import money


def validate_tax(rate: Decimal):
    if not rate.is_finite() or not Decimal(0) <= rate <= Decimal(100):
        raise ValueError("Stawka podatku musi mieścić się w zakresie od 0% do 100%.")


def chart_point(day, contributions, value, *, tax_enabled=False, tax_rate=Decimal("19")):
    with localcontext(prec=80):
        gain = Decimal(money(value - contributions)) if value is not None else None
        gross_value = Decimal(money(value)) if value is not None else None
        tax = None
        if gain is not None:
            tax = (
                (max(gain, Decimal(0)) * tax_rate / 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if tax_enabled
                else Decimal(0)
            )
        return dict(
            date=day.isoformat(),
            contributions=money(contributions),
            gross_value=money(gross_value),
            gross_gain=money(gain),
            tax=money(tax),
            value=money(gross_value - tax) if gross_value is not None else None,
            gain=money(gain - tax) if gain is not None else None,
        )


def observation_amounts(holdings):
    with localcontext(prec=80):
        return {
            key: sum((getattr(row, field) for row in holdings), Decimal(0))
            if all(getattr(row, field) is not None for row in holdings)
            else None
            for key, field in (("cost", "cost"), ("value", "value"), ("income", "paid_income"))
        }


def month_after(start: date, months: int) -> date:
    index = start.year * 12 + start.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def simulate(
    initial: Decimal,
    monthly: Decimal,
    annual: Decimal,
    years: int,
    start: date,
    *,
    tax_enabled=False,
    tax_rate=Decimal("19"),
):
    validate_tax(tax_rate)
    if years not in (1, 3, 5):
        raise ValueError("Wybierz okres 1, 3 lub 5 lat.")
    if any(not value.is_finite() for value in (initial, monthly, annual)):
        raise ValueError("Podaj skończone wartości.")
    if not (0 <= initial < Decimal("10000000000") and 0 <= monthly < Decimal("10000000000")):
        raise ValueError("Kwoty muszą być nieujemne i mniejsze niż 10 mld PLN.")
    if not Decimal("-100") < annual <= Decimal("100"):
        raise ValueError("Roczna stopa musi być większa od -100% i nie większa niż 100%.")
    with localcontext(prec=80):
        factor = (1 + annual / 100) ** (Decimal(1) / 12)
        contributions, value = initial, initial
        points = []
        for month in range(years * 12 + 1):
            if month:
                value = value * factor + monthly
                contributions += monthly
            points.append(
                chart_point(
                    month_after(start, month),
                    contributions,
                    value,
                    tax_enabled=tax_enabled,
                    tax_rate=tax_rate,
                )
            )
    return dict(
        mode="simulation",
        annual_rate=format(annual, "f"),
        points=points,
        summary=points[-1],
        tax_enabled=tax_enabled,
        tax_rate=format(tax_rate, "f"),
    )


@dataclass(frozen=True)
class Observation:
    account_id: str
    day: date
    cost: Decimal | None
    value: Decimal | None
    income: Decimal | None


def history(
    starts: dict[str, date],
    flows: list[tuple[str, date, Decimal]],
    observations: list[Observation],
    start: date,
    end: date,
    *,
    tax_enabled=False,
    tax_rate=Decimal("19"),
):
    """No interpolation, invented past quotes, or purchases masquerading as deposits."""
    validate_tax(tax_rate)
    indexed = {(row.account_id, row.day): row for row in observations}
    dates = sorted(
        {start, end}
        | {row.day for row in observations if start <= row.day <= end}
        | {day for _, day, _ in flows if start <= day <= end}
    )
    points = []
    ordered = sorted(flows, key=lambda row: row[1])
    at = 0
    funded = dict.fromkeys(starts, Decimal(0))
    with localcontext(prec=80):
        for day in dates:
            while at < len(ordered) and ordered[at][1] <= day:
                account, _, amount = ordered[at]
                funded[account] += amount
                at += 1
            contributions = sum(funded.values(), Decimal(0))
            gains = []
            missing = False
            for key, begins in starts.items():
                if day < begins:
                    continue
                row = indexed.get((key, day))
                if row is None or any(value is None for value in (row.cost, row.value, row.income)):
                    missing = True
                    continue
                if funded[key] + row.income < row.cost:
                    missing = True
                    continue
                gains.append(row.value + row.income - row.cost)
            gain = None if missing else sum(gains, Decimal(0))
            # Empty funding history cannot establish the investor's starting capital.
            value = contributions + gain if flows and gain is not None else None
            points.append(
                chart_point(
                    day,
                    contributions,
                    value,
                    tax_enabled=tax_enabled,
                    tax_rate=tax_rate,
                )
            )
    return dict(
        mode="history",
        points=points,
        summary=points[-1],
        has_contributions=bool(flows),
        observed_points=sum(point["value"] is not None for point in points),
        tax_enabled=tax_enabled,
        tax_rate=format(tax_rate, "f"),
    )
