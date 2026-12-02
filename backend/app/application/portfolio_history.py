"""Owner-scoped contributions and observed daily valuations; no network I/O."""

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.application.bonds import lock_owner
from app.application.portfolio import cached_rates, records
from app.application.purchases import PurchaseError, owned_account
from app.domain.portfolio_history import (
    Observation,
    acquisition_cost,
    annual_returns,
    history,
    month_after,
    observation_amounts,
)
from app.domain.purchases import business_today
from app.domain.valuation import money
from app.infrastructure.models import AccountContribution, AccountObservation, BondAuditEvent


def record_observations(session, account_holdings, today):
    for account_id, holdings in account_holdings.items():
        values = observation_amounts(holdings)
        session.execute(
            insert(AccountObservation)
            .values(account_id=account_id, observed_on=today, **values)
            .on_conflict_do_update(
                index_elements=["account_id", "observed_on"],
                set_=values | dict(recorded_at=datetime.now(UTC)),
            )
        )


def invalidated_observations(rows, securities, bonds, flows, bond_events):
    """Find snapshots that predate a later-added or corrected backdated transaction."""
    changes_by_account = defaultdict(list)
    for operation, _, _, _ in securities:
        changes_by_account[operation.account_id].append(
            (operation.trade_date, operation.updated_at)
        )

    events_by_purchase = defaultdict(list)
    for event in bond_events:
        events_by_purchase[event.purchase_id].append(event)

    for purchase, _ in bonds:
        changes_by_account[purchase.account_id].append((purchase.trade_date, purchase.created_at))
        for event in events_by_purchase[purchase.id]:
            for version in (event.before, event.after):
                if version and version.get("trade_date"):
                    changes_by_account[purchase.account_id].append(
                        (date.fromisoformat(version["trade_date"]), event.created_at)
                    )

    for flow in flows:
        changes_by_account[flow.account_id].append((flow.trade_date, flow.created_at))

    security_accounts = {operation.account_id for operation, _, _, _ in securities}
    return {
        (str(row.account_id), row.observed_on)
        for row in rows
        if (
            row.account_id in security_accounts
            and (row.cost is None or row.value is None or row.income is None)
        )
        or any(
            trade_date <= row.observed_on and changed_at > row.recorded_at
            for trade_date, changed_at in changes_by_account[row.account_id]
        )
    }


def create_contribution(session, owner, account_id, data):
    with session.begin():
        lock_owner(session, owner)
        account = owned_account(session, account_id, owner, lock=True)
        if account.kind == "PPK":
            raise PurchaseError("Wplaty PPK wynikaja z historii wynagrodzenia.", 422)
        previous = session.scalar(
            select(AccountContribution).where(
                AccountContribution.account_id == account_id,
                AccountContribution.request_id == data.request_id,
            )
        )
        if previous:
            if (previous.trade_date, previous.amount) != (data.trade_date, data.amount):
                raise PurchaseError("Identyfikator wpłaty ma już inne dane.", 409)
            return dict(id=str(previous.id)), False
        row = AccountContribution(account_id=account_id, **data.model_dump())
        session.add(row)
        session.flush()
        return dict(id=str(row.id)), True


def cancel_contribution(session, owner, account_id, contribution_id, reason):
    with session.begin():
        lock_owner(session, owner)
        owned_account(session, account_id, owner, lock=True)
        row = session.scalar(
            select(AccountContribution).where(
                AccountContribution.account_id == account_id,
                AccountContribution.id == contribution_id,
            )
        )
        if row is None:
            raise PurchaseError("Nie znaleziono wpłaty.", 404)
        if row.cancelled_at is None:
            row.cancelled_at = datetime.now(UTC)
            row.cancellation_reason = reason
        return dict(id=str(row.id), cancelled=True)


def get_history(
    session,
    owner: UUID,
    scope="ALL",
    portfolio_id=None,
    years=3,
    *,
    include_ppk=False,
    tax_enabled=False,
    tax_rate=Decimal("19"),
):
    from app.application.historical_portfolio import reconstruct

    today = business_today()
    start = month_after(today, -12 * years)
    with session.begin():
        accounts, securities, bonds = records(
            session, owner, scope, lock=True, portfolio_id=portfolio_id, include_ppk=include_ppk
        )
        flows = session.scalars(
            select(AccountContribution)
            .where(
                AccountContribution.account_id.in_(accounts),
                AccountContribution.cancelled_at.is_(None),
                AccountContribution.trade_date <= today,
            )
            .order_by(AccountContribution.trade_date, AccountContribution.id)
        ).all()
        rows = session.scalars(
            select(AccountObservation)
            .where(
                AccountObservation.account_id.in_(accounts),
                AccountObservation.observed_on.between(start, today),
            )
            .order_by(AccountObservation.observed_on)
        ).all()
        bond_ids = [purchase.id for purchase, _ in bonds]
        bond_events = (
            session.scalars(
                select(BondAuditEvent).where(BondAuditEvent.purchase_id.in_(bond_ids))
            ).all()
            if bond_ids
            else []
        )
        invalidated = invalidated_observations(rows, securities, bonds, flows, bond_events)
        starts = {
            str(key): value.created_at.astimezone(ZoneInfo("Europe/Warsaw")).date()
            for key, value in accounts.items()
        }
        from app.application.ppk import load_profile

        profile = (
            load_profile(session, owner)
            if any(row.kind == "PPK" for row in accounts.values())
            else None
        )
        if profile:
            starts[str(profile.account_id)] = profile.started_on
        for operation, _, _, _ in securities:
            key = str(operation.account_id)
            starts[key] = min(starts[key], operation.trade_date)
        for purchase, _ in bonds:
            key = str(purchase.account_id)
            starts[key] = min(starts[key], purchase.trade_date)
        for flow in flows:
            key = str(flow.account_id)
            starts[key] = min(starts[key], flow.trade_date)
        rates = cached_rates(
            session,
            {
                (listing.currency, operation.trade_date)
                for operation, _, listing, _ in securities
                if listing.currency != "PLN"
            },
        )
        acquisitions = []
        for operation, details, listing, _ in securities:
            quote = rates.get((listing.currency, operation.trade_date))
            rate = Decimal(1) if listing.currency == "PLN" else quote.rate if quote else None
            acquisitions.append(
                (
                    str(operation.account_id),
                    operation.trade_date,
                    acquisition_cost(
                        details.quantity, details.unit_price, details.commission, rate
                    ),
                )
            )
        acquisitions.extend(
            (
                str(purchase.account_id),
                purchase.trade_date,
                acquisition_cost(purchase.quantity, purchase.unit_price, Decimal(0), Decimal(1)),
            )
            for purchase, _ in bonds
        )
        first, observations, requirements = reconstruct(
            session,
            accounts,
            securities,
            bonds,
            [
                Observation(str(row.account_id), row.observed_on, row.cost, row.value, row.income)
                for row in rows
                if (str(row.account_id), row.observed_on) not in invalidated
            ],
            start,
            today,
            invalidated=invalidated,
        )
        if profile:
            previous = Decimal(0)
            for point in sorted(
                (row for row in observations if row.account_id == str(profile.account_id)),
                key=lambda row: row.day,
            ):
                acquisitions.append(
                    (
                        str(profile.account_id),
                        point.day,
                        point.cost - previous if point.cost is not None else None,
                    )
                )
                if point.cost is not None:
                    previous = point.cost
        result = history(
            starts,
            [(str(row.account_id), row.trade_date, row.amount) for row in flows],
            observations,
            first,
            today,
            tax_enabled=tax_enabled,
            tax_rate=tax_rate,
            acquisitions=acquisitions,
            force_cost=bool(profile),
        )
        return result | dict(
            annual_returns=annual_returns(result["points"], today),
            history_requirements=requirements,
            as_of=today.isoformat(),
            accounts=[
                dict(id=str(key), name=value.name)
                for key, value in accounts.items()
                if value.kind != "PPK"
            ],
            contributions=[
                dict(
                    id=str(row.id),
                    account_id=str(row.account_id),
                    account_name=accounts[row.account_id].name,
                    trade_date=row.trade_date.isoformat(),
                    amount=money(row.amount),
                )
                for row in reversed(flows)
            ],
        )
