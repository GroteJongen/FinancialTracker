from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal, localcontext
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.application.bond_pricing import cached_inputs, calculate_bond, requirement_keys
from app.application.bonds import bond_account, find_purchase, lock_owner
from app.application.market_prices import mapping_info, selected_price
from app.application.portfolio_contracts import BondValuationCreate
from app.application.portfolio_groups import owned_group
from app.application.purchases import PurchaseError
from app.domain.bond_interest import MissingBondData, earned_interest
from app.domain.portfolio import Holding, summarize
from app.domain.purchases import business_today
from app.domain.valuation import Lot, calculate, money
from app.infrastructure import nbp
from app.infrastructure.models import (
    Account,
    BondIssue,
    BondPurchase,
    BondValuation,
    FxRate,
    Instrument,
    Listing,
    Operation,
    PortfolioAccount,
    PriceObservation,
    PurchaseDetails,
    YahooListing,
)

SCOPES = {
    "ALL": None,
    "STANDARD": {"STANDARD"},
    "IKE": {"IKE", "IKE_BONDS"},
    "IKZE": {"IKZE"},
    "RETIREMENT": {"IKE", "IKE_BONDS", "IKZE"},
}


def records(
    session: Session,
    owner_id: UUID,
    scope: str,
    *,
    lock=False,
    portfolio_id=None,
    include_ppk=False,
):
    query = select(Account).where(Account.owner_id == owner_id).order_by(Account.id)
    if not include_ppk:
        query = query.where(Account.kind != "PPK")
    if SCOPES[scope] is not None:
        query = query.where(Account.kind.in_(SCOPES[scope]))
    if lock:
        lock_owner(session, owner_id)
        query = query.with_for_update()
    if portfolio_id is not None:
        owned_group(session, owner_id, portfolio_id)
        query = query.where(
            Account.id.in_(
                select(PortfolioAccount.account_id).where(
                    PortfolioAccount.portfolio_id == portfolio_id
                )
            )
        )
    accounts = {account.id: account for account in session.scalars(query)}
    ids = list(accounts)
    securities = list(
        session.execute(
            select(Operation, PurchaseDetails, Listing, Instrument)
            .join(PurchaseDetails, PurchaseDetails.operation_id == Operation.id)
            .join(Listing, Listing.id == Operation.listing_id)
            .join(Instrument, Instrument.id == Listing.instrument_id)
            .where(Operation.account_id.in_(ids))
            .order_by(Operation.trade_date, Operation.id)
        )
    )
    bonds = list(
        session.execute(
            select(BondPurchase, BondIssue)
            .join(BondIssue, BondIssue.id == BondPurchase.issue_id)
            .where(BondPurchase.account_id.in_(ids))
            .order_by(BondPurchase.trade_date, BondPurchase.id)
        )
    )
    return accounts, securities, bonds


def fx_keys(securities):
    today = business_today()
    keys = set()
    for operation, _, listing, _ in securities:
        if listing.currency != "PLN":
            keys.add((listing.currency, operation.trade_date))
            keys.add((listing.currency, today))
    return keys


def cached_rates(session: Session, keys):
    if not keys:
        return {}
    return {
        (row.currency, row.requested_on): row
        for row in session.scalars(
            select(FxRate).where(tuple_(FxRate.currency, FxRate.requested_on).in_(keys))
        )
    }


def get_portfolio(
    session: Session, owner_id: UUID, scope="ALL", portfolio_id=None, *, include_ppk=False
):
    from app.application.portfolio_history import record_observations

    today = business_today()
    with session.begin(), localcontext(prec=80):
        accounts, securities, bonds = records(
            session, owner_id, scope, lock=True, portfolio_id=portfolio_id, include_ppk=include_ppk
        )
        rates = cached_rates(session, fx_keys(securities))
        prices = {}
        for row in session.scalars(
            select(PriceObservation)
            .where(
                PriceObservation.account_id.in_(accounts),
                PriceObservation.observed_on <= today,
            )
            .order_by(
                PriceObservation.observed_on.desc(),
                PriceObservation.recorded_at.desc(),
                PriceObservation.id.desc(),
            )
        ):
            prices.setdefault((row.account_id, row.listing_id), row)
        marks = {}
        for row in session.scalars(
            select(BondValuation)
            .join(BondPurchase)
            .where(
                BondPurchase.account_id.in_(accounts),
                BondValuation.purchase_revision == BondPurchase.revision,
                BondValuation.observed_on <= today,
            )
            .order_by(
                BondValuation.observed_on.desc(),
                BondValuation.recorded_at.desc(),
                BondValuation.id.desc(),
            )
        ):
            marks.setdefault(row.purchase_id, row)
        groups = defaultdict(list)
        for row in securities:
            groups[(row[0].account_id, row[0].listing_id)].append(row)
        automatic = {
            row.listing_id: row
            for row in session.scalars(
                select(YahooListing).where(YahooListing.listing_id.in_({key[1] for key in groups}))
            )
        }
        items, holdings = [], []
        account_holdings = {key: [] for key in accounts}

        def add(
            account_id,
            label,
            asset_class,
            currency,
            native_cost,
            native_value,
            paid,
            cost_pln,
            value_pln,
            reasons,
            observed_on,
            earned=Decimal("0"),
            include_in_aggregates=True,
            **extra,
        ):
            account = accounts[account_id]
            gain = (
                value_pln + paid - cost_pln
                if value_pln is not None and cost_pln is not None and paid is not None
                else None
            )
            native_gain = (
                native_value + paid - native_cost
                if native_value is not None and native_cost is not None and paid is not None
                else None
            )
            holding = Holding(asset_class, cost_pln, value_pln, paid, earned)
            if include_in_aggregates:
                holdings.append(holding)
                account_holdings[account_id].append(holding)
            items.append(
                dict(
                    account_id=str(account_id),
                    account_name=account.name,
                    account_kind="IKE" if account.kind == "IKE_BONDS" else account.kind,
                    label=label,
                    asset_class=asset_class,
                    currency=currency,
                    native_cost=money(native_cost),
                    native_value=money(native_value),
                    native_gain=money(native_gain),
                    native_gain_percent=(
                        money(native_gain / native_cost * 100)
                        if native_gain is not None and native_cost
                        else None
                    ),
                    paid_income=money(paid),
                    earned_interest=money(earned),
                    cost_pln=money(cost_pln),
                    value_pln=money(value_pln),
                    gain_pln=money(gain),
                    gain_percent=money(gain / cost_pln * 100)
                    if gain is not None and cost_pln
                    else None,
                    reasons=reasons,
                    observed_on=observed_on.isoformat() if observed_on else None,
                    **extra,
                )
            )

        for (account_id, listing_id), lots in groups.items():
            _, _, listing, instrument = lots[0]
            latest_trade = max(row[0].trade_date for row in lots)
            provider = automatic.get(listing_id)
            price = selected_price(prices.get((account_id, listing_id)), provider, listing)
            quote_before_purchase = price is not None and price.observed_on < latest_trade
            valid = price is not None
            position = calculate(
                [Lot(row[1].quantity, row[1].unit_price, row[1].commission) for row in lots],
                price.price if valid else None,
            )
            reasons = (
                ["missing_price"]
                if price is None
                else ["quote_before_purchase"]
                if quote_before_purchase
                else []
            )
            cost_pln = position.cost if listing.currency == "PLN" else None
            value_pln = position.market_value if listing.currency == "PLN" else None
            if listing.currency != "PLN":
                required = {(listing.currency, row[0].trade_date) for row in lots}
                if required.issubset(rates):
                    cost_pln = sum(
                        (
                            (row[1].quantity * row[1].unit_price + row[1].commission)
                            * rates[(listing.currency, row[0].trade_date)].rate
                            for row in lots
                        ),
                        Decimal("0"),
                    )
                current = rates.get((listing.currency, today))
                if current and position.market_value is not None:
                    value_pln = position.market_value * current.rate
                if cost_pln is None or current is None:
                    reasons.append("missing_fx")
            add(
                account_id,
                instrument.name,
                instrument.kind,
                listing.currency,
                position.cost,
                position.market_value,
                Decimal("0"),
                cost_pln,
                value_pln,
                reasons,
                price.observed_on if price else None,
                include_in_aggregates=valid,
                listing_id=str(listing_id),
                symbol=listing.symbol,
                mic=listing.mic,
                average_cost=money(position.average_cost),
                quantity=format(position.quantity, "f"),
                unit_price=format(price.price, "f") if price else None,
                price_source=price.source if price else None,
                quoted_at=price.quoted_at.isoformat() if price and price.quoted_at else None,
                fetched_at=price.recorded_at.isoformat() if price else None,
                yahoo=mapping_info(provider),
                stale_price=bool(price and (today - price.observed_on).days > 4),
            )
        bond_terms, inflation = cached_inputs(session)
        for purchase, issue in bonds:
            mark = marks.get(purchase.id)
            cost = purchase.quantity * purchase.unit_price
            value = mark.value if mark else None
            paid = mark.paid_interest if mark else None
            calculated, missing, mode, terms_source = (
                None,
                None,
                "PAYOUT" if issue.bond_type == "COI" else "CAPITALIZE",
                None,
            )
            if mark is None:
                try:
                    calculated, mode, terms_source = calculate_bond(
                        purchase, issue, today, bond_terms, inflation
                    )
                    value, paid = calculated.value, calculated.due_interest
                except MissingBondData as failure:
                    missing = str(failure)
            add(
                purchase.account_id,
                issue.series,
                "BOND",
                "PLN",
                cost,
                value,
                paid,
                cost,
                value,
                [] if value is not None else ["missing_bond_valuation"],
                mark.observed_on if mark else today if calculated else None,
                earned=earned_interest(value, paid, purchase.quantity),
                purchase_id=str(purchase.id),
                purchase_revision=purchase.revision,
                quantity=str(purchase.quantity),
                mark_id=str(mark.id) if mark else None,
                trade_date=purchase.trade_date.isoformat(),
                unit_price=money(value / purchase.quantity) if value is not None else None,
                average_cost=format(purchase.unit_price, "f"),
                bond_calculation="MANUAL" if mark else "ACCRUED" if calculated else None,
                bond_missing_data=missing,
                bond_interest_mode=mode,
                bond_current_rate=format(calculated.current_rate, "f") if calculated else None,
                bond_accrued_interest=money(calculated.accrued_interest) if calculated else None,
                bond_capitalized_interest=money(calculated.capitalized_interest)
                if calculated
                else None,
                bond_nominal_value=money(Decimal("100") * purchase.quantity),
                bond_terms_source=terms_source,
            )
        from app.application.ppk import balances, load_profile, snapshot

        if any(account.kind == "PPK" for account in accounts.values()):
            profile = load_profile(session, owner_id)
            marks = balances(session, profile.account_id, today)
            view = snapshot(profile, marks[0] if marks else None)
            cost = Decimal(view["cost"]) if view["cost"] is not None else None
            value = Decimal(view["value"]) if view["value"] is not None else None
            add(
                profile.account_id,
                accounts[profile.account_id].name,
                "PPK",
                "PLN",
                cost,
                value,
                Decimal(0),
                cost,
                value,
                ([] if value is not None else ["missing_ppk_balance"])
                + ([] if cost is not None else ["missing_ppk_funding"]),
                date.fromisoformat(view["observed_on"]) if view["observed_on"] else None,
                quantity="1",
                unit_price=None,
                price_source="PPK_ESTIMATE" if view.get("estimated") else "PPK_MANUAL",
                ppk_estimated_value=bool(view.get("estimated")),
                ppk_estimated_cost=not bool(marks and marks[0].employee_paid is not None),
            )
        record_observations(session, account_holdings, today)
        missing = sorted(fx_keys(securities) - rates.keys())
        excluded_quote_count = sum(
            item["asset_class"] in {"ETF", "STOCK", "REIT"}
            and "missing_price" in item["reasons"]
            for item in items
        )
        quote_before_purchase_count = sum(
            item["asset_class"] in {"ETF", "STOCK", "REIT"}
            and "quote_before_purchase" in item["reasons"]
            for item in items
        )
        totals = summarize(holdings)
        if excluded_quote_count:
            totals["complete"] = False
        return dict(
            scope=scope,
            portfolio_id=str(portfolio_id) if portfolio_id else None,
            currency="PLN",
            as_of=today.isoformat(),
            account_count=len(accounts),
            position_count=len(items),
            totals=totals,
            excluded_quote_count=excluded_quote_count,
            quote_before_purchase_count=quote_before_purchase_count,
            positions=items,
            estimated_fx=any(row[2].currency != "PLN" for row in securities),
            by_class=[
                dict(
                    asset_class=key,
                    **summarize([row for row in holdings if row.asset_class == key]),
                )
                for key in ("BOND", "ETF", "STOCK", "REIT", "PPK")
            ],
            bond_requirements=requirement_keys(session, bonds, today),
            missing_fx=[
                dict(currency=currency, requested_on=day.isoformat()) for currency, day in missing
            ],
            fx_rates=[
                dict(
                    currency=row.currency,
                    requested_on=row.requested_on.isoformat(),
                    effective_on=row.effective_on.isoformat(),
                    rate=format(row.rate, "f"),
                    table_number=row.table_number,
                    fetched_at=row.fetched_at.isoformat(),
                )
                for _, row in sorted(rates.items())
            ],
        )


def save_bond_valuation(
    session: Session, owner_id: UUID, account_id: UUID, purchase_id: UUID, data: BondValuationCreate
):
    with session.begin():
        lock_owner(session, owner_id)
        bond_account(session, account_id, owner_id, lock=True)
        purchase, _ = find_purchase(session, account_id, purchase_id)
        previous = session.scalar(
            select(BondValuation).where(
                BondValuation.purchase_id == purchase_id,
                BondValuation.request_id == data.request_id,
            )
        )
        if previous is not None:
            if (
                previous.purchase_revision,
                previous.value,
                previous.paid_interest,
                previous.observed_on,
            ) != (data.purchase_revision, data.value, data.paid_interest, data.observed_on):
                raise PurchaseError("Identyfikator zapisu ma już inne dane.", 409)
            return dict(id=str(previous.id)), False
        if purchase.revision != data.purchase_revision:
            raise PurchaseError("Zakup został zmieniony. Odśwież podsumowanie.", 409)
        if data.observed_on < purchase.trade_date:
            raise PurchaseError("Wycena nie może poprzedzać zakupu.", 422)
        mark = BondValuation(purchase_id=purchase_id, **data.model_dump())
        session.add(mark)
        session.flush()
        return dict(id=str(mark.id)), True


def refresh_fx(
    session: Session, owner_id: UUID, scope="ALL", portfolio_id=None, only_missing=False
):
    today = business_today()
    with session.begin():
        _, securities, _ = records(session, owner_id, scope, portfolio_id=portfolio_id)
        keys = fx_keys(securities)
        cached = cached_rates(session, keys)
    selected = sorted(
        (key for key in keys if key not in cached or (not only_missing and key[1] == today)),
        key=lambda key: (key[1] != today, key),
    )[:8]

    def fetch(key):
        try:
            return nbp.lookup(*key)
        except nbp.FxUnavailable:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        quotes = list(pool.map(fetch, selected))
    with session.begin():
        for quote in quotes:
            if quote is None:
                continue
            statement = insert(FxRate).values(
                currency=quote.currency,
                requested_on=quote.requested_on,
                effective_on=quote.effective_on,
                rate=quote.rate,
                table_number=quote.table_number,
            )
            statement = statement.on_conflict_do_update(
                index_elements=["currency", "requested_on"],
                set_={
                    "effective_on": statement.excluded.effective_on,
                    "rate": statement.excluded.rate,
                    "table_number": statement.excluded.table_number,
                    "fetched_at": func.clock_timestamp(),
                },
            )
            session.execute(statement)
        remaining = len(keys - cached_rates(session, keys).keys())
    return dict(
        updated=sum(quote is not None for quote in quotes),
        failed=sum(quote is None for quote in quotes),
        remaining=remaining,
    )
