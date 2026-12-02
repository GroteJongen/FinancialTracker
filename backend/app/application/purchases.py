import hashlib
import json
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.application.purchase_contracts import (
    PurchaseCorrection,
    PurchaseCreate,
    PurchaseHistoryResponse,
    PurchaseResponse,
)
from app.domain.purchases import business_today
from app.domain.valuation import Lot, calculate
from app.infrastructure.catalog import IUSQ_LISTING_ID
from app.infrastructure.models import (
    Account,
    AuditEvent,
    Instrument,
    Listing,
    Operation,
    PriceObservation,
    PurchaseDetails,
    YahooListing,
)


class PurchaseError(Exception):
    def __init__(self, message: str, status_code: int = 404, *, field: str | None = None):
        self.message = message
        self.status_code = status_code
        self.field = field
        super().__init__(message)


def owned_account(session: Session, account_id: UUID, owner_id: UUID, *, lock=False):
    query = select(Account).where(Account.id == account_id, Account.owner_id == owner_id)
    if lock:
        query = query.with_for_update()
    account = session.scalar(query)
    if account is None:
        raise PurchaseError("Nie znaleziono rachunku.")
    return account


def supported_listing(session: Session, listing_id: UUID, owner_id: UUID):
    listing = session.get(Listing, listing_id)
    if listing is None:
        raise PurchaseError("Nie znaleziono obsługiwanego notowania.", 422)
    instrument = session.get(Instrument, listing.instrument_id)
    if instrument.owner_id is not None and instrument.owner_id != owner_id:
        raise PurchaseError("Nie znaleziono notowania.")
    stock = instrument.kind in {"STOCK", "ETF", "REIT"} and instrument.owner_id == owner_id
    etf = listing.id == IUSQ_LISTING_ID and instrument.owner_id is None
    if listing.currency not in {"EUR", "PLN", "USD"} or not (stock or etf):
        raise PurchaseError("Wybierz obsługiwane notowanie akcji lub IUSQ.", 422)
    return listing


def matching_currency(listing: Listing, currency: str):
    if listing.currency != currency:
        raise PurchaseError(
            "Waluta operacji musi być zgodna z walutą notowania.", 422, field="currency"
        )


def supported_account(session: Session, account: Account, listing: Listing):
    if account.kind == "PPK":
        raise PurchaseError("PPK obslugujemy w osobnej sekcji.", 422)
    if account.kind == "IKE_BONDS" and session.get(Instrument, listing.instrument_id).kind in {
        "STOCK",
        "ETF",
        "REIT",
    }:
        raise PurchaseError("Wybierz rachunek inwestycyjny do ewidencji akcji.", 422)


def snapshot(operation: Operation, details: PurchaseDetails) -> dict[str, str]:
    return {
        "listing_id": str(operation.listing_id),
        "trade_date": operation.trade_date.isoformat(),
        "quantity": format(details.quantity, "f"),
        "unit_price": format(details.unit_price, "f"),
        "commission": format(details.commission, "f"),
        "currency": details.currency,
    }


def response(operation: Operation, details: PurchaseDetails, listing: Listing, instrument):
    return PurchaseResponse(
        id=operation.id,
        account_id=operation.account_id,
        listing_id=listing.id,
        symbol=listing.symbol,
        isin=instrument.isin,
        trade_date=operation.trade_date,
        quantity=details.quantity,
        unit_price=details.unit_price,
        commission=details.commission,
        cost=calculate([Lot(details.quantity, details.unit_price, details.commission)]).cost,
        currency=details.currency,
        revision=operation.revision,
        created_at=operation.created_at,
        updated_at=operation.updated_at,
    )


def find_purchase(session: Session, account_id: UUID, purchase_id: UUID, *, lock=False):
    query = (
        select(Operation, PurchaseDetails, Listing, Instrument)
        .join(PurchaseDetails, PurchaseDetails.operation_id == Operation.id)
        .join(Listing, Listing.id == Operation.listing_id)
        .join(Instrument, Instrument.id == Listing.instrument_id)
        .where(Operation.account_id == account_id, Operation.id == purchase_id)
    )
    if lock:
        query = query.with_for_update(of=Operation)
    result = session.execute(query).one_or_none()
    if result is None:
        raise PurchaseError("Nie znaleziono zakupu.")
    return result


def fingerprint(data: PurchaseCreate) -> str:
    values = {
        "listing_id": str(data.listing_id),
        "trade_date": data.trade_date.isoformat(),
        "quantity": format(data.quantity.normalize(), "f"),
        "unit_price": format(data.unit_price.normalize(), "f"),
        "commission": format(data.commission.normalize(), "f"),
        "currency": data.currency,
    }
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def add_audit_event(session: Session, operation, details, owner_id, *, before=None, reason=None):
    session.add(
        AuditEvent(
            operation_id=operation.id,
            owner_id=owner_id,
            revision=operation.revision,
            kind="CREATE" if before is None else "CORRECT",
            reason=reason,
            before=before,
            after=snapshot(operation, details),
        )
    )


def create_purchase(
    session: Session, owner_id: UUID, account_id: UUID, data: PurchaseCreate
) -> tuple[PurchaseResponse, bool]:
    with session.begin():
        account = owned_account(session, account_id, owner_id, lock=True)
        listing = supported_listing(session, data.listing_id, owner_id)
        matching_currency(listing, data.currency)
        supported_account(session, account, listing)
        digest = fingerprint(data)
        existing = session.scalar(
            select(Operation).where(
                Operation.account_id == account_id, Operation.request_id == data.request_id
            )
        )
        if existing is not None:
            if existing.request_hash != digest:
                raise PurchaseError("Identyfikator zapisu był już użyty dla innych danych.", 409)
            return response(*find_purchase(session, account_id, existing.id)), False
        operation = Operation(
            account_id=account_id,
            listing_id=listing.id,
            kind="PURCHASE",
            trade_date=data.trade_date,
            revision=1,
            request_id=data.request_id,
            request_hash=digest,
        )
        session.add(operation)
        session.flush()
        details = PurchaseDetails(
            operation_id=operation.id,
            quantity=data.quantity,
            unit_price=data.unit_price,
            commission=data.commission,
            currency=data.currency,
        )
        session.add(details)
        session.flush()
        session.refresh(details)
        add_audit_event(session, operation, details, owner_id)
        instrument = session.get(Instrument, listing.instrument_id)
        return response(operation, details, listing, instrument), True


def correct_purchase(
    session: Session,
    owner_id: UUID,
    account_id: UUID,
    purchase_id: UUID,
    data: PurchaseCorrection,
) -> PurchaseResponse:
    with session.begin():
        account = owned_account(session, account_id, owner_id, lock=True)
        operation, details, _, _ = find_purchase(session, account_id, purchase_id, lock=True)
        if operation.revision != data.expected_revision:
            raise PurchaseError(
                "Zakup został już zmieniony. Odśwież historię i spróbuj ponownie.", 409
            )
        listing = supported_listing(session, data.listing_id, owner_id)
        matching_currency(listing, data.currency)
        supported_account(session, account, listing)
        before = snapshot(operation, details)
        if operation.listing_id != listing.id:
            raise PurchaseError("Korekta nie może zmienić notowania zakupu.", 422)
        operation.listing_id = listing.id
        operation.trade_date = data.trade_date
        operation.revision += 1
        details.quantity = data.quantity
        details.unit_price = data.unit_price
        details.commission = data.commission
        details.currency = data.currency
        session.flush()
        session.refresh(operation)
        session.refresh(details)
        add_audit_event(session, operation, details, owner_id, before=before, reason=data.reason)
        instrument = session.get(Instrument, listing.instrument_id)
        return response(operation, details, listing, instrument)


def delete_purchase(session: Session, owner_id: UUID, account_id: UUID, purchase_id: UUID):
    with session.begin():
        owned_account(session, account_id, owner_id, lock=True)
        operation, _, _, _ = find_purchase(session, account_id, purchase_id, lock=True)
        session.execute(delete(AuditEvent).where(AuditEvent.operation_id == operation.id))
        session.execute(delete(PurchaseDetails).where(PurchaseDetails.operation_id == operation.id))
        session.execute(
            delete(Operation).where(
                Operation.id == operation.id, Operation.account_id == account_id
            )
        )
    return {"deleted": True}


def get_purchases(session: Session, owner_id: UUID, account_id: UUID):
    owned_account(session, account_id, owner_id)
    rows = list(
        session.execute(
            select(Operation, PurchaseDetails, Listing, Instrument)
            .join(PurchaseDetails, PurchaseDetails.operation_id == Operation.id)
            .join(Listing, Listing.id == Operation.listing_id)
            .join(Instrument, Instrument.id == Listing.instrument_id)
            .where(Operation.account_id == account_id)
            .order_by(Operation.trade_date.desc(), Operation.created_at.desc(), Operation.id)
        )
    )
    today = business_today()
    listing_ids = {row[0].listing_id for row in rows}
    latest_trades = {}
    manual_prices = {}
    for operation, _, _, _ in rows:
        latest_trades[operation.listing_id] = max(
            operation.trade_date, latest_trades.get(operation.listing_id, operation.trade_date)
        )
    if not listing_ids:
        return []

    for price in session.scalars(
        select(PriceObservation)
        .where(
            PriceObservation.account_id == account_id,
            PriceObservation.listing_id.in_(listing_ids),
            PriceObservation.observed_on <= today,
        )
        .order_by(
            PriceObservation.observed_on.desc(),
            PriceObservation.recorded_at.desc(),
            PriceObservation.id.desc(),
        )
    ):
        manual_prices.setdefault(price.listing_id, price)

    automatic_prices = {
        row.listing_id: row
        for row in session.scalars(
            select(YahooListing).where(YahooListing.listing_id.in_(listing_ids))
        )
    }

    from app.application.market_prices import selected_price

    result = []
    for row in rows:
        operation, details, listing, _ = row
        selected = selected_price(
            manual_prices.get(listing.id), automatic_prices.get(listing.id), listing
        )
        latest_trade = latest_trades[listing.id]
        quote_before_purchase = selected is not None and selected.observed_on < latest_trade
        cost = calculate([Lot(details.quantity, details.unit_price, details.commission)]).cost
        market_value = details.quantity * selected.price if selected else None
        gain = market_value - cost if market_value is not None else None
        gain_percent = gain / cost * Decimal("100") if gain is not None and cost else None
        base = response(*row).model_dump()
        result.append(
            PurchaseHistoryResponse(
                **base,
                market_price=selected.price if selected else None,
                market_value=market_value,
                gain=gain,
                gain_percent=gain_percent,
                price_date=selected.observed_on if selected else None,
                valuation_status=(
                    "MISSING_PRICE"
                    if selected is None
                    else "OUTDATED_PRICE"
                    if quote_before_purchase
                    else "AVAILABLE"
                ),
            )
        )
    return result


def get_audit(session: Session, owner_id: UUID, account_id: UUID, purchase_id: UUID):
    owned_account(session, account_id, owner_id)
    find_purchase(session, account_id, purchase_id)
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.operation_id == purchase_id, AuditEvent.owner_id == owner_id)
            .order_by(AuditEvent.revision)
        )
    )
