"""Observed account performance and hypothetical monthly compounding, in PLN."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.domain.valuation import money


def validate_tax(rate: Decimal):
    if not rate.is_finite() or not Decimal(0) <= rate <= Decimal(100):
        raise ValueError("Stawka podatku musi mieścić się w zakresie od 0% do 100%.")


def chart_point(
    day, contributions, value, *, tax_enabled=False, tax_rate=Decimal("19"), investment_gain=None
):
    with localcontext(prec=80):
        raw_gain = (
            (investment_gain if investment_gain is not None else value - contributions)
            if value is not None
            else None
        )
        gain = Decimal(money(raw_gain)) if raw_gain is not None else None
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
        performance_gain = (
            max(raw_gain - tax, Decimal(0)) if raw_gain is not None and raw_gain >= 0 else raw_gain
        )
        return dict(
            date=day.isoformat(),
            contributions=money(contributions),
            capital=money(contributions),
            gross_value=money(gross_value),
            gross_gain=money(gain),
            tax=money(tax),
            value=money(gross_value - tax) if gross_value is not None else None,
            gain=money(gain - tax) if gain is not None else None,
            gain_percent=money(performance_gain / contributions * 100)
            if performance_gain is not None and contributions > 0
            else None,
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
    source: str = "RECORDED"


def acquisition_cost(quantity, price, commission, rate):
    if rate is None:
        return None
    with localcontext(prec=80):
        return (quantity * price + commission) * rate


def history(
    starts: dict[str, date],
    flows: list[tuple[str, date, Decimal]],
    observations: list[Observation],
    start: date,
    end: date,
    *,
    tax_enabled=False,
    tax_rate=Decimal("19"),
    acquisitions=None,
    force_cost=False,
):
    """No interpolation, invented past quotes, or purchases masquerading as deposits."""
    validate_tax(tax_rate)
    indexed = {(row.account_id, row.day): row for row in observations}
    acquisitions = acquisitions or []
    dates = sorted(
        {start, end}
        | {row.day for row in observations if start <= row.day <= end}
        | {day for _, day, _ in flows if start <= day <= end}
        | {day for _, day, _ in acquisitions if start <= day <= end}
    )
    points = []
    ordered = sorted(flows, key=lambda row: row[1])
    at = 0
    funded = dict.fromkeys(starts, Decimal(0))
    # Missing/incomplete deposits must never suppress already valued assets.
    basis = "contributions" if flows and not force_cost else "cost"
    for account in starts:
        row = indexed.get((account, end))
        cash = sum(
            (amount for key, when, amount in flows if key == account and when <= end), Decimal(0)
        )
        if row and row.cost is not None and (row.income is None or cash + row.income < row.cost):
            basis = "cost"
    trades = sorted(acquisitions, key=lambda row: row[1])
    trade_at = 0
    known_costs = dict.fromkeys(starts, Decimal(0))
    unknown_costs = set()
    with localcontext(prec=80):
        for day in dates:
            while at < len(ordered) and ordered[at][1] <= day:
                account, _, amount = ordered[at]
                funded[account] += amount
                at += 1
            contributions = sum(funded.values(), Decimal(0))
            while trade_at < len(trades) and trades[trade_at][1] <= day:
                account, _, amount = trades[trade_at]
                if amount is None:
                    unknown_costs.add(account)
                else:
                    known_costs[account] += amount
                trade_at += 1
            gains = []
            values = []
            costs = []
            cost_missing = value_missing = income_missing = False
            for key, begins in starts.items():
                if day < begins:
                    continue
                row = indexed.get((key, day))
                if row is None:
                    cost_missing = value_missing = income_missing = True
                    continue
                cost_missing |= row.cost is None
                value_missing |= row.value is None
                income_missing |= row.income is None
                if row.value is not None:
                    values.append(row.value)
                if row.cost is not None:
                    costs.append(row.cost)
                if all(value is not None for value in (row.cost, row.value, row.income)):
                    gains.append(row.value + row.income - row.cost)
            gain = (
                None if cost_missing or value_missing or income_missing else sum(gains, Decimal(0))
            )
            recorded_cost = None if cost_missing else sum(costs, Decimal(0))
            capital = (
                contributions
                if basis == "contributions"
                else (
                    recorded_cost
                    if recorded_cost is not None
                    else sum(known_costs.values(), Decimal(0))
                    if acquisitions and not unknown_costs
                    else None
                )
            )
            value = (
                None
                if value_missing or (basis == "contributions" and gain is None)
                else (contributions + gain if basis == "contributions" else sum(values, Decimal(0)))
            )
            point = chart_point(
                day,
                capital if capital is not None else Decimal(0),
                value if gain is not None else None,
                tax_enabled=tax_enabled,
                tax_rate=tax_rate,
                investment_gain=gain,
            )
            if gain is None and value is not None:
                point["value"] = point["gross_value"] = money(value)
            point["contributions"] = money(contributions)
            point["capital"] = money(capital)
            performance_gain = (
                max(gain - Decimal(point["tax"]), Decimal(0))
                if gain is not None and gain >= 0 and point["tax"] is not None
                else gain
            )
            point["gain_percent"] = (
                money(performance_gain / recorded_cost * 100)
                if performance_gain is not None and recorded_cost
                else None
            )
            point["valuation_source"] = (
                "RECONSTRUCTED"
                if any(row.source == "RECONSTRUCTED" and row.day == day for row in observations)
                else "RECORDED"
            )
            points.append(point)
    observed_dates = {row.day.isoformat() for row in observations}
    return dict(
        mode="history",
        points=points,
        summary=points[-1],
        has_contributions=bool(flows),
        capital_basis=basis,
        reconstructed_points=sum(
            point.get("valuation_source") == "RECONSTRUCTED" and point["value"] is not None
            for point in points
        ),
        observed_points=sum(
            point["value"] is not None and point["date"] in observed_dates for point in points
        ),
        tax_enabled=tax_enabled,
        tax_rate=format(tax_rate, "f"),
    )


def annual_returns(points, as_of: date):
    """Return flow-adjusted calendar-year performance from gross historical points."""
    by_day = {date.fromisoformat(point["date"]): point for point in points}
    results = []
    for year in range(as_of.year - 4, as_of.year + 1):
        period_start = date(year - 1, 12, 31)
        period_end = min(date(year, 12, 31), as_of)
        opening = by_day.get(period_start)
        closing = by_day.get(period_end)
        result = dict(
            year=year,
            period_start=period_start.isoformat(),
            period_end=period_end.isoformat(),
            return_percent=None,
            gain=None,
        )
        if opening is None or closing is None or period_end <= period_start:
            results.append(result)
            continue
        try:
            opening_value = Decimal(opening["gross_value"])
            opening_gain = Decimal(opening["gross_gain"])
            previous_capital = Decimal(opening["capital"])
            closing_gain = Decimal(closing["gross_gain"])
            denominator = opening_value
            period_days = Decimal((period_end - period_start).days)
            for point in points:
                day = date.fromisoformat(point["date"])
                if not period_start < day <= period_end:
                    continue
                capital = Decimal(point["capital"])
                flow = capital - previous_capital
                remaining_days = Decimal((period_end - day).days)
                denominator += flow * remaining_days / period_days
                previous_capital = capital
            profit = closing_gain - opening_gain
            if denominator <= 0:
                results.append(result)
                continue
            result["gain"] = money(profit)
            result["return_percent"] = money(profit / denominator * 100)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            pass
        results.append(result)
    return results
