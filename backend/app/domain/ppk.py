"""PPK estimates from dated salary/rate changes and pauses; rules verified 2026-11-29."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.domain.portfolio_history import month_after
from app.domain.valuation import money

D = Decimal
RULE_VERSION = "PL-PPK-2026-11-29"
MINIMUM = {
    2019: D("2250"),
    2020: D("2600"),
    2021: D("2800"),
    2022: D("3010"),
    2023: D("3490"),
    2024: D("4242"),
    2025: D("4666"),
    2026: D("4806"),
}


def cents(value):
    return value.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def minimum(day):
    if day.year == 2023 and day.month >= 7:
        return D("3600")
    if day.year == 2024 and day.month >= 7:
        return D("4300")
    return MINIMUM.get(day.year)


def funding(profile, day):
    """Return estimates, not recorded transfers. Bonuses booked at statutory latest dates."""
    with localcontext(prec=80):
        salary = profile.salary
        own = employer = D(0)
        payments, annual = [], {}
        invalid_years, reduced_years, unknown_years = set(), set(), set()
        known = True
        for index in range(0, 1200):
            paid_on = month_after(profile.first_payment_on, index)
            if paid_on > day:
                break
            settings = max(
                (row for row in getattr(profile, "schedule", ()) if row.effective_from <= paid_on),
                key=lambda row: row.effective_from,
                default=profile,
            )
            if settings.paused:
                continue
            salary = settings.salary
            if salary is None:
                known = False
                unknown_years.add(paid_on.year)
                continue
            employee = cents(salary * (settings.employee_rate + settings.employee_extra) / 100)
            company = cents(salary * settings.employer_rate / 100)
            own += employee
            employer += company
            if employee > 0:
                payments.append(paid_on)
            annual[paid_on.year] = annual.get(paid_on.year, D(0)) + employee + company
            floor = minimum(paid_on)
            if settings.employee_rate < 2 and employee > 0:
                reduced_years.add(paid_on.year)
            if (
                settings.employee_rate < 2
                and employee > 0
                and (floor is None or salary + settings.other_income > floor * D("1.2"))
            ):
                invalid_years.add(paid_on.year)
        bonuses = []
        if profile.bonus_mode == "CONFIRMED":
            if profile.welcome_on and profile.welcome_on <= day:
                bonuses.append(
                    dict(
                        kind="WELCOME",
                        year=None,
                        received_on=profile.welcome_on.isoformat(),
                        amount="250.00",
                    )
                )
            for entry in profile.annual_bonuses:
                if date.fromisoformat(entry["received_on"]) <= day:
                    bonuses.append(
                        dict(
                            kind="ANNUAL",
                            year=entry["year"],
                            received_on=entry["received_on"],
                            amount="240.00",
                        )
                    )
        else:
            if len(payments) >= 3 and not profile.welcome_elsewhere:
                full_start = profile.started_on.replace(day=1)
                if profile.started_on.day != 1:
                    full_start = month_after(full_start, 1)
                qualified = max(month_after(full_start, 3) - timedelta(days=1), payments[2])
                quarter_month = (qualified.month - 1) // 3 * 3 + 3
                quarter_end = date(
                    qualified.year, quarter_month, monthrange(qualified.year, quarter_month)[1]
                )
                received = quarter_end + timedelta(days=45)
                if received <= day:
                    bonuses.append(
                        dict(
                            kind="WELCOME",
                            year=None,
                            received_on=received.isoformat(),
                            amount="250.00",
                        )
                    )
            for year, total in sorted(annual.items()):
                wage = MINIMUM.get(year)
                received = date(year + 1, 4, 15)
                if (
                    wage is None
                    or received > day
                    or year in invalid_years
                    or year in unknown_years
                    or profile.retirement_started
                ):
                    continue
                threshold = cents(
                    wage * 6 * D("0.035") * (D("0.25") if year in reduced_years else 1)
                )
                if total >= threshold:
                    bonuses.append(
                        dict(
                            kind="ANNUAL",
                            year=year,
                            received_on=received.isoformat(),
                            amount="240.00",
                        )
                    )
        state = sum((D(entry["amount"]) for entry in bonuses), D(0))
        return dict(
            employee=money(own) if known else None,
            employer=money(employer) if known else None,
            state=money(state),
            total=money(own + employer + state) if known else None,
            bonuses=bonuses,
            invalid_reduced_years=sorted(invalid_years),
            rule_version=RULE_VERSION,
            estimated=profile.bonus_mode == "ESTIMATE" or known,
        )


def investment_value(profile, day, annual_rate, mark=None):
    """Project dated contributions to today with an effective annual PPK scenario rate."""
    if not annual_rate.is_finite() or annual_rate <= D("-100") or annual_rate > D("100"):
        raise ValueError("Roczna stopa zwrotu musi być większa od -100% i nie większa niż 100%.")
    with localcontext(prec=80):
        initial = D(mark.value) if mark is not None else D(0)
        start = mark.observed_on if mark is not None else None
        monthly_factor = (D(1) + annual_rate / 100) ** (D(1) / 12)
        value = initial * monthly_factor ** months_elapsed(start, day) if start else D(0)
        for index in range(1200):
            paid_on = month_after(profile.first_payment_on, index)
            if paid_on > day:
                break
            if mark is not None and paid_on <= start:
                continue
            settings = max(
                (row for row in getattr(profile, "schedule", ()) if row.effective_from <= paid_on),
                key=lambda row: row.effective_from,
                default=profile,
            )
            if settings.paused:
                continue
            if settings.salary is None:
                return None
            employee = cents(
                settings.salary * (settings.employee_rate + settings.employee_extra) / 100
            )
            employer = cents(settings.salary * settings.employer_rate / 100)
            value += (employee + employer) * monthly_factor ** months_elapsed(paid_on, day)
        for bonus in funding(profile, day)["bonuses"]:
            received = date.fromisoformat(bonus["received_on"])
            if mark is not None and received <= start:
                continue
            value += D(bonus["amount"]) * monthly_factor ** months_elapsed(received, day)
        return cents(value)


def months_elapsed(start, end):
    if start is None or end <= start:
        return 0
    count = (end.year - start.year) * 12 + end.month - start.month
    if month_after(start, count) > end:
        count -= 1
    return max(0, count)


def withdrawal(
    value, employee_paid, employer_paid, state_paid, *, employer_value=None, state_value=None
):
    """Estimate source allocation unless supplied by the institution. No money is moved."""
    with localcontext(prec=80):
        total = employee_paid + employer_paid + state_paid
        if total <= 0 and employer_value is None:
            return None
        supplied = employer_value is not None and state_value is not None
        company = employer_value if supplied else cents(value * employer_paid / total)
        state = state_value if supplied else min(cents(value * state_paid / total), value - company)
        employee = value - company - state
        if min(company, state, employee) < 0:
            raise ValueError("Rozbicie salda przekracza saldo PPK.")
        zus = cents(company * D("0.30"))
        before_tax = value - zus - state
        # Only the participant's redeemed part: own units and 70% of employer units.
        taxable_gain = max(D(0), before_tax - employee_paid - employer_paid * D("0.70"))
        tax = min(cents(taxable_gain * D("0.19")), before_tax)
        return dict(
            value=money(value),
            employee_value=money(employee),
            employer_value=money(company),
            state_return=money(state),
            zus=money(zus),
            taxable_gain=money(taxable_gain),
            tax=money(tax),
            net=money(before_tax - tax),
            allocation="INSTITUTION" if supplied else "PROPORTIONAL_ESTIMATE",
            rule_version=RULE_VERSION,
        )
