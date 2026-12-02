"""Owner-private PPK salary history, dated balances and read-only return estimate."""

from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import delete, select

from app.application.bonds import lock_owner
from app.application.ppk_contracts import PpkConfig
from app.application.purchases import PurchaseError
from app.application.stocks import ensure_owner
from app.domain.ppk import funding, investment_value, withdrawal
from app.domain.purchases import business_today
from app.domain.valuation import money
from app.infrastructure.models import (
    Account,
    AccountObservation,
    PpkAudit,
    PpkBalance,
    PpkPeriod,
    PpkProfile,
)


def load_profile(session, owner):
    profile = session.scalar(select(PpkProfile).where(PpkProfile.owner_id == owner))
    if profile:
        profile.schedule = list(
            session.scalars(
                select(PpkPeriod)
                .where(PpkPeriod.account_id == profile.account_id)
                .order_by(PpkPeriod.effective_from)
            )
        )
    return profile


def config(profile, account):
    def encode(value):
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, list):
            return [encode(item) for item in value]
        if isinstance(value, dict):
            return {key: encode(item) for key, item in value.items()}
        return value

    fields = PpkConfig.model_fields.keys() - {"name", "expected_revision", "periods"}
    values = {key: getattr(profile, key) for key in fields}
    values["annual_bonuses"] = profile.annual_bonuses
    values["periods"] = [
        {
            key: getattr(row, key)
            for key in PpkPeriod.__table__.columns.keys()
            if key != "account_id"
        }
        for row in profile.schedule
    ]
    return PpkConfig(
        name=account.name, expected_revision=profile.revision, **encode(values)
    ).model_dump(mode="json")


def balances(session, account_id, day=None):
    query = select(PpkBalance).where(PpkBalance.account_id == account_id)
    if day:
        query = query.where(PpkBalance.observed_on <= day)
    return list(
        session.scalars(
            query.order_by(
                PpkBalance.observed_on.desc(), PpkBalance.recorded_at.desc(), PpkBalance.id.desc()
            )
        )
    )


def marked_funding(profile, mark):
    result = funding(profile, mark.observed_on)
    if mark.employee_paid is not None:
        result = result | dict(
            employee=money(mark.employee_paid),
            employer=money(mark.employer_paid),
            state=money(mark.state_paid),
            total=money(mark.employee_paid + mark.employer_paid + mark.state_paid),
            actual_totals=True,
        )
    return result


def snapshot(profile, mark):
    if mark is None:
        value = getattr(profile, "calculated_balance", None)
        observed_on = getattr(profile, "calculated_on", None)
        if value is None or observed_on is None:
            return dict(
                value=None,
                cost=None,
                gain=None,
                gain_percent=None,
                observed_on=None,
                withdrawal=None,
                estimated=False,
            )
        return dict(
            value=money(value),
            cost=money(value),
            gain=money(Decimal(0)),
            gain_percent=money(Decimal(0)),
            observed_on=observed_on.isoformat(),
            withdrawal=None,
            estimated=True,
            source="CONTRIBUTIONS_ESTIMATE",
        )
    contributions = marked_funding(profile, mark)
    total = Decimal(contributions["total"]) if contributions["total"] is not None else None
    with localcontext(prec=80):
        gain = mark.value - total if total is not None else None
        estimate = (
            withdrawal(
                mark.value,
                Decimal(contributions["employee"]),
                Decimal(contributions["employer"]),
                Decimal(contributions["state"]),
                employer_value=mark.employer_value,
                state_value=mark.state_value,
            )
            if total is not None and not profile.retirement_started
            else None
        )
        return dict(
            value=money(mark.value),
            cost=money(total),
            gain=money(gain),
            gain_percent=money(gain / total * 100) if gain is not None and total else None,
            observed_on=mark.observed_on.isoformat(),
            funding=contributions,
            withdrawal=estimate,
            id=str(mark.id),
            estimated=False,
            source="MANUAL",
        )


def get_ppk(session, owner):
    with session.begin():
        profile = load_profile(session, owner)
        if profile is None:
            return None
        account = session.get(Account, profile.account_id)
        today = business_today()
        marks = balances(session, profile.account_id, today)
        mark = marks[0] if marks else None
        calculated = funding(profile, today)
        return_rates = {
            "AGGRESSIVE": Decimal("13.40"),
            "BALANCED": Decimal("11.50"),
            "CONSERVATIVE": Decimal("6.80"),
        }
        baseline = investment_value(profile, today, Decimal(0), mark)
        return_scenarios = {}
        for name, rate in return_rates.items():
            projected = investment_value(profile, today, rate, mark)
            return_scenarios[name] = (
                None
                if baseline is None or projected is None
                else {
                    "annual_rate": format(rate, "f"),
                    "base": money(baseline),
                    "projected": money(projected),
                    "gain": money(projected - baseline),
                }
            )
        if calculated["total"] is None:
            profile.calculated_balance = None
            profile.calculated_on = None
        else:
            profile.calculated_balance = Decimal(calculated["total"])
            profile.calculated_on = today
        return dict(
            account_id=str(account.id),
            config=config(profile, account),
            estimated_funding=calculated,
            snapshot=snapshot(profile, mark),
            return_scenarios=return_scenarios,
            balances=[
                dict(
                    id=str(row.id), observed_on=row.observed_on.isoformat(), value=money(row.value)
                )
                for row in marks
            ],
        )


def save_config(session, owner, data):
    with session.begin():
        ensure_owner(session, owner)
        lock_owner(session, owner)
        profile = load_profile(session, owner)
        values = data.model_dump(exclude={"expected_revision", "name", "periods", "annual_bonuses"})
        values["annual_bonuses"] = [row.model_dump(mode="json") for row in data.annual_bonuses]
        duplicate = session.scalar(
            select(Account).where(Account.owner_id == owner, Account.name == data.name)
        )
        if duplicate is not None and (profile is None or duplicate.id != profile.account_id):
            raise PurchaseError("Nazwa rachunku jest juz zajeta.", 409)
        if profile:
            account = session.get(Account, profile.account_id)
            previous = PpkConfig.model_validate(config(profile, account)).model_dump(
                exclude={"expected_revision"}
            )
            desired = data.model_dump(exclude={"expected_revision"})
            if previous == desired:
                return dict(account_id=str(account.id), revision=profile.revision)
            if data.expected_revision != profile.revision:
                raise PurchaseError("PPK zostalo zmienione. Odswiez dane.", 409)
            if any(mark.observed_on < data.started_on for mark in balances(session, account.id)):
                raise PurchaseError(
                    "Data rozpoczecia nie moze byc pozniejsza od zapisanego salda.", 422
                )
            account.name = data.name
            for key, value in values.items():
                setattr(profile, key, value)
            profile.revision += 1
            session.execute(delete(PpkPeriod).where(PpkPeriod.account_id == account.id))
            session.execute(
                delete(AccountObservation).where(AccountObservation.account_id == account.id)
            )
        else:
            if data.expected_revision:
                raise PurchaseError("Nie znaleziono PPK.", 404)
            account = Account(owner_id=owner, name=data.name, kind="PPK", currency="PLN")
            session.add(account)
            session.flush()
            profile = PpkProfile(account_id=account.id, owner_id=owner, revision=1, **values)
            session.add(profile)
            session.flush()
        for row in data.periods:
            session.add(PpkPeriod(account_id=account.id, **row.model_dump()))
        session.add(
            PpkAudit(
                account_id=account.id,
                revision=profile.revision,
                configuration=data.model_dump(mode="json"),
            )
        )
        session.flush()
        profile.schedule = list(
            session.scalars(
                select(PpkPeriod)
                .where(PpkPeriod.account_id == profile.account_id)
                .order_by(PpkPeriod.effective_from)
            )
        )
        calculated = funding(profile, business_today())
        profile.calculated_balance = (
            Decimal(calculated["total"]) if calculated["total"] is not None else None
        )
        profile.calculated_on = business_today() if calculated["total"] is not None else None
        session.flush()
        return dict(account_id=str(account.id), revision=profile.revision)


def save_balance(session, owner, data):
    with session.begin():
        lock_owner(session, owner)
        profile = load_profile(session, owner)
        if profile is None:
            raise PurchaseError("Najpierw skonfiguruj PPK.", 404)
        if data.observed_on < profile.started_on:
            raise PurchaseError("Saldo nie moze poprzedzac rozpoczecia PPK.", 422)
        previous = session.scalar(
            select(PpkBalance).where(
                PpkBalance.account_id == profile.account_id,
                PpkBalance.request_id == data.request_id,
            )
        )
        if previous:
            if any(getattr(previous, key) != value for key, value in data.model_dump().items()):
                raise PurchaseError("Identyfikator zapisu ma juz inne dane.", 409)
            return dict(id=str(previous.id)), False
        row = PpkBalance(account_id=profile.account_id, **data.model_dump())
        session.add(row)
        # Observations are a derived cache; dated manual PPK balances remain immutable.
        session.execute(
            delete(AccountObservation).where(
                AccountObservation.account_id == profile.account_id,
                AccountObservation.observed_on >= data.observed_on,
            )
        )
        session.flush()
        return dict(id=str(row.id)), True
