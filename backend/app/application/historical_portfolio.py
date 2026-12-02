"""Reconstruct dated holdings from stored closes, FX and actual bond rules, never today's price."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from uuid import uuid4

from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert

from app.application.bond_pricing import cached_inputs, calculate_bond
from app.application.portfolio import records
from app.domain.bond_interest import MissingBondData, anniversary, inflation_month
from app.domain.bonds import BOND_TERMS
from app.domain.portfolio_history import Observation, acquisition_cost, month_after
from app.domain.purchases import business_today
from app.infrastructure import bond_sources, nbp, yahoo_history
from app.infrastructure.models import (
    AccountContribution,
    BondSeriesCache,
    BondValuation,
    FxRate,
    HistoricalQuote,
    HistoryDownload,
    InflationRate,
    PpkBalance,
    PpkProfile,
    PriceObservation,
    YahooListing,
)


def sample_dates(session, accounts, start, end, securities, bonds):
    entries = [row[0].trade_date for row in securities] + [row[0].trade_date for row in bonds]
    entries.extend(
        session.scalars(
            select(AccountContribution.trade_date).where(
                AccountContribution.account_id.in_(accounts),
                AccountContribution.cancelled_at.is_(None),
                AccountContribution.trade_date <= end,
            )
        )
    )
    for profile in session.scalars(select(PpkProfile).where(PpkProfile.account_id.in_(accounts))):
        entries.append(profile.started_on)
        entries.extend(
            session.scalars(
                select(PpkBalance.observed_on).where(
                    PpkBalance.account_id == profile.account_id, PpkBalance.observed_on <= end
                )
            )
        )
    first = max(start, min(entries, default=start))
    dates = {first, end}
    dates.update(
        date(year, 12, 31)
        for year in range(first.year, end.year + 1)
        if first <= date(year, 12, 31) <= end
    )
    for month in range(1, 62):
        day = month_after(first, month)
        if day >= end:
            break
        dates.add(day)
    dates.update(day for day in entries if first <= day <= end)
    return first, sorted(dates)


def inputs(session, securities, bonds, dates, today):
    ids = {row[2].id for row in securities}
    mappings = {
        row.listing_id: row
        for row in session.scalars(select(YahooListing).where(YahooListing.listing_id.in_(ids)))
    }
    downloads = {
        row.listing_id: row
        for row in session.scalars(
            select(HistoryDownload).where(HistoryDownload.listing_id.in_(ids))
        )
    }
    currencies = {
        (listing.currency, day)
        for operation, _, listing, _ in securities
        if listing.currency != "PLN"
        for day in dates
        if operation.trade_date <= day
    }
    currencies.update(
        (listing.currency, operation.trade_date)
        for operation, _, listing, _ in securities
        if listing.currency != "PLN"
    )
    rates = {
        (row.currency, row.requested_on): row
        for row in session.scalars(
            select(FxRate).where(FxRate.currency.in_({key[0] for key in currencies}))
        )
    }
    quotes, unmapped = {}, set()
    for operation, _, listing, instrument in securities:
        if not any(operation.trade_date <= day < today for day in dates):
            continue
        mapping, previous = mappings.get(listing.id), downloads.get(listing.id)
        if mapping is None:
            unmapped.add(str(listing.id))
        elif (
            previous is None
            or previous.symbol != mapping.symbol
            or previous.as_of is None
            or previous.as_of < today
        ):
            quotes[listing.id] = (
                listing.id,
                mapping.id,
                mapping.symbol,
                listing.mic,
                listing.currency,
                instrument.kind,
            )
    terms, inflation = cached_inputs(session)
    series, months = set(), set()
    for purchase, issue in bonds:
        known = terms.get(issue.series)
        if (
            issue.annual_rate is None or (issue.bond_type != "TOS" and issue.margin is None)
        ) and known is None:
            series.add(issue.series)
        if issue.bond_type != "TOS":
            for period in range(1, BOND_TERMS[issue.bond_type]):
                begins = anniversary(purchase.trade_date, period)
                if begins >= today:
                    break
                key = inflation_month(begins)
                if key not in inflation:
                    months.add(key)
    needs = dict(
        quotes=quotes,
        fx=currencies - rates.keys(),
        series=series,
        cpi=bool(months),
        unmapped=unmapped,
    )
    return needs, mappings, downloads, rates, terms, inflation


def count(needs):
    return (
        len(needs["quotes"])
        + len(needs["fx"])
        + len(needs["series"])
        + int(needs["cpi"])
        + len(needs["unmapped"])
    )


def reconstruct(session, accounts, securities, bonds, observed, start, today, *, invalidated=()):
    invalidated = set(invalidated)
    first, dates = sample_dates(session, accounts, start, today, securities, bonds)
    dates = sorted(set(dates) | {day for _, day in invalidated})
    needs, mappings, downloads, rates, terms, inflation = inputs(
        session, securities, bonds, dates, today
    )
    ids = set(mappings)
    closes = defaultdict(list)
    for row in session.scalars(
        select(HistoricalQuote).where(
            HistoricalQuote.listing_id.in_(ids),
            HistoricalQuote.observed_on.between(first - timedelta(days=7), today),
        )
    ):
        mapping, status = mappings.get(row.listing_id), downloads.get(row.listing_id)
        if mapping and row.symbol == mapping.symbol and not (status and status.error == "splits"):
            closes[row.listing_id].append((row.observed_on, row.price))
    manual = defaultdict(list)
    for row in session.scalars(
        select(PriceObservation).where(
            PriceObservation.account_id.in_(accounts),
            PriceObservation.observed_on.between(first - timedelta(days=7), today),
        )
    ):
        manual[(row.account_id, row.listing_id)].append(
            (row.observed_on, row.recorded_at, row.price)
        )
    marks = defaultdict(list)
    for row in session.scalars(
        select(BondValuation).where(BondValuation.purchase_id.in_([row[0].id for row in bonds]))
    ):
        marks[row.purchase_id].append(row)
    from app.application.ppk import balances, load_profile, snapshot
    from app.domain.ppk import funding

    owner = next(iter(accounts.values())).owner_id if accounts else None
    profile = (
        load_profile(session, owner)
        if any(row.kind == "PPK" for row in accounts.values())
        else None
    )
    ppk_marks = balances(session, profile.account_id, today) if profile else []
    present = {(row.account_id, row.day) for row in observed} - invalidated
    result = [row for row in observed if (row.account_id, row.day) not in invalidated]
    if (
        profile
        and (str(profile.account_id), today) not in present
        and (str(profile.account_id), today) not in invalidated
    ):
        current = snapshot(profile, ppk_marks[0] if ppk_marks else None)
        result.append(
            Observation(
                str(profile.account_id),
                today,
                Decimal(current["cost"]) if current["cost"] is not None else None,
                Decimal(current["value"]) if current["value"] is not None else None,
                Decimal(0),
            )
        )
    with localcontext(prec=80):
        for day in dates:
            for key in accounts:
                observation_key = (str(key), day)
                # Normally the current day comes only from the real dashboard observation.
                if day == today and observation_key not in invalidated:
                    continue
                if observation_key in present:
                    continue
                if accounts[key].kind == "PPK":
                    mark = next((row for row in ppk_marks if row.observed_on == day), None)
                    view = snapshot(profile, mark) if mark else None
                    cost = view["cost"] if view else funding(profile, day)["total"]
                    # Without a dated institution balance, use contributed capital as an
                    # explicitly estimated value with zero assumed investment return.
                    value = view["value"] if view else cost
                    result.append(
                        Observation(
                            str(key),
                            day,
                            Decimal(cost) if cost is not None else None,
                            Decimal(value) if value is not None else None,
                            Decimal(0),
                            "RECONSTRUCTED",
                        )
                    )
                    continue
                groups = defaultdict(list)
                for operation, details, listing, instrument in securities:
                    if operation.account_id == key and operation.trade_date <= day:
                        groups[listing.id].append((operation, details, listing, instrument))
                cost, value, income = Decimal(0), Decimal(0), Decimal(0)
                cost_known, value_known, income_known = True, True, True
                included_value_count = 0
                for listing_id, lots in groups.items():
                    listing = lots[0][2]
                    candidates = [
                        (when, price, 0, None)
                        for when, price in closes[listing_id]
                        if day - timedelta(days=7) <= when <= day
                    ]
                    candidates.extend(
                        (when, price, 1, stamp)
                        for when, stamp, price in manual[(key, listing_id)]
                        if day - timedelta(days=7) <= when <= day
                    )
                    chosen = max(candidates, key=lambda row: (row[0], row[2], row[3]), default=None)
                    if chosen is None:
                        continue
                    fx = rates.get((listing.currency, day))
                    rate = Decimal(1) if listing.currency == "PLN" else fx.rate if fx else None
                    if rate is None:
                        continue
                    listing_cost = Decimal(0)
                    listing_cost_known = True
                    for operation, details, _, _ in lots:
                        fx = rates.get((listing.currency, operation.trade_date))
                        rate = Decimal(1) if listing.currency == "PLN" else fx.rate if fx else None
                        amount = acquisition_cost(
                            details.quantity, details.unit_price, details.commission, rate
                        )
                        if amount is None:
                            listing_cost_known = False
                            break
                        listing_cost += amount
                    if not listing_cost_known:
                        continue
                    quantity = sum((row[1].quantity for row in lots), Decimal(0))
                    value += acquisition_cost(quantity, chosen[1], Decimal(0), rate)
                    cost += listing_cost
                    included_value_count += 1
                for purchase, issue in bonds:
                    if purchase.account_id != key or purchase.trade_date > day:
                        continue
                    cost += acquisition_cost(
                        purchase.quantity, purchase.unit_price, Decimal(0), Decimal(1)
                    )
                    mark = max(
                        (
                            row
                            for row in marks[purchase.id]
                            if row.purchase_revision == purchase.revision and row.observed_on == day
                        ),
                        key=lambda row: row.recorded_at,
                        default=None,
                    )
                    if mark:
                        value += mark.value
                        income += mark.paid_interest
                        included_value_count += 1
                    else:
                        try:
                            calculated, _, _ = calculate_bond(
                                purchase, issue, day, terms, inflation
                            )
                            value += calculated.value
                            income += calculated.due_interest
                            included_value_count += 1
                        except MissingBondData:
                            value_known = income_known = False
                if groups and included_value_count == 0:
                    value_known = False
                result.append(
                    Observation(
                        str(key),
                        day,
                        cost if cost_known else None,
                        value if value_known else None,
                        income if income_known else None,
                        "RECONSTRUCTED",
                    )
                )
    return first, result, count(needs)


def refresh_history(session, owner, scope="ALL", portfolio_id=None, years=3, *, include_ppk=False):
    today, now = business_today(), datetime.now(UTC)
    jobs = []
    with session.begin():
        accounts, securities, bonds = records(
            session, owner, scope, lock=True, portfolio_id=portfolio_id, include_ppk=include_ppk
        )
        _, dates = sample_dates(
            session, accounts, month_after(today, -12 * years), today, securities, bonds
        )
        needs, _, _, _, _, _ = inputs(session, securities, bonds, dates, today)
        for item in list(needs["quotes"].values())[:2]:
            listing_id, mapping_id, symbol, mic, currency, kind = item
            token = uuid4()
            statement = insert(HistoryDownload).values(
                listing_id=listing_id, symbol=symbol, attempted_at=now, lease=token
            )
            reserved = session.scalar(
                statement.on_conflict_do_update(
                    index_elements=["listing_id"],
                    set_=dict(
                        symbol=symbol,
                        attempted_at=now,
                        lease=token,
                        as_of=case(
                            (HistoryDownload.symbol != symbol, None), else_=HistoryDownload.as_of
                        ),
                    ),
                    where=(HistoryDownload.attempted_at < now - timedelta(minutes=5))
                    | (HistoryDownload.symbol != symbol),
                ).returning(HistoryDownload.listing_id)
            )
            if reserved:
                jobs.append(("quotes", (item, token)))
        for series in sorted(needs["series"])[:1]:
            jobs.append(("terms", series))
        if needs["cpi"]:
            jobs.append(("cpi", None))
        for key in sorted(needs["fx"])[: max(0, 8 - len(jobs))]:
            jobs.append(("fx", key))

    def fetch(job):
        kind, arg = job
        try:
            if kind == "quotes":
                item, _ = arg
                return yahoo_history.lookup(*item[2:])
            if kind == "terms":
                return bond_sources.terms(arg)
            if kind == "cpi":
                return bond_sources.inflation()
            return nbp.lookup(*arg)
        except (
            yahoo_history.HistoryUnavailable,
            bond_sources.SourceUnavailable,
            nbp.FxUnavailable,
        ) as failure:
            return failure

    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = list(pool.map(fetch, jobs))
    updated = failed = 0
    with session.begin():
        for (kind, arg), value in zip(jobs, fetched, strict=True):
            if kind == "quotes":
                item, token = arg
                status = session.get(HistoryDownload, item[0], with_for_update=True)
                mapping = session.get(YahooListing, item[0])
                if (
                    status is None
                    or status.lease != token
                    or mapping is None
                    or (mapping.id, mapping.symbol) != (item[1], item[2])
                ):
                    continue
                status.lease = None
                if isinstance(value, Exception):
                    status.error = getattr(value, "code", "unavailable")
                else:
                    for day, price in value.items():
                        session.execute(
                            insert(HistoricalQuote)
                            .values(
                                listing_id=item[0], symbol=item[2], observed_on=day, price=price
                            )
                            .on_conflict_do_update(
                                index_elements=["listing_id", "symbol", "observed_on"],
                                set_=dict(price=price, fetched_at=now),
                            )
                        )
                    status.as_of, status.error = today, None
                    updated += 1
            elif not isinstance(value, Exception):
                if kind == "fx":
                    result = session.execute(
                        insert(FxRate)
                        .values(
                            currency=value.currency,
                            requested_on=value.requested_on,
                            effective_on=value.effective_on,
                            rate=value.rate,
                            table_number=value.table_number,
                        )
                        .on_conflict_do_nothing()
                        .returning(FxRate.id)
                    )
                    updated += int(result.scalar_one_or_none() is not None)
                elif kind == "terms":
                    result = session.execute(
                        insert(BondSeriesCache)
                        .values(
                            series=value.series,
                            annual_rate=value.annual_rate,
                            margin=value.margin,
                            source_url=value.source_url,
                        )
                        .on_conflict_do_nothing()
                        .returning(BondSeriesCache.series)
                    )
                    updated += int(result.scalar_one_or_none() is not None)
                else:
                    for (year, month), rate in value.items():
                        if date(year, month, 1) >= today.replace(day=1):
                            continue
                        result = session.execute(
                            insert(InflationRate)
                            .values(
                                year=year, month=month, rate=rate, source_url=bond_sources.GUS_URL
                            )
                            .on_conflict_do_nothing()
                            .returning(InflationRate.year)
                        )
                        updated += int(result.scalar_one_or_none() is not None)
            failed += int(isinstance(value, Exception))
        accounts, securities, bonds = records(session, owner, scope, portfolio_id=portfolio_id)
        _, dates = sample_dates(
            session, accounts, month_after(today, -12 * years), today, securities, bonds
        )
        remaining = count(inputs(session, securities, bonds, dates, today)[0])
    return dict(updated=updated, failed=failed, remaining=remaining)
