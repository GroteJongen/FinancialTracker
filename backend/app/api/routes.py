# ruff: noqa: I001
from collections.abc import Generator
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.application.accounts import list_accounts
from app.application.bond_contracts import (
    BondAccountCreate,
    BondCorrection,
    BondCreate,
    BondResponse,
)
from app.application.bond_pricing import refresh_bond_data
from app.application.bonds import (
    correct_bond_purchase,
    create_bond_account,
    create_bond_purchase,
    delete_bond_purchase,
    get_bond_audit,
    get_bond_purchases,
)
from app.application.historical_portfolio import refresh_history
from app.application.history_contracts import (
    ContributionCancel,
    ContributionCreate,
    SimulationInput,
    amount as chart_amount,
)
from app.application.investment_strategy import get_strategy_summary, save_strategy
from app.application.market_prices import MappingCreate, configure
from app.application.market_prices import refresh as refresh_yahoo
from app.application.portfolio import get_portfolio, refresh_fx, save_bond_valuation
from app.application.portfolio_contracts import BondValuationCreate
from app.application.portfolio_export import build_workbook
from app.application.portfolio_groups import GroupCreate, GroupUpdate, list_groups, save_group
from app.application.portfolio_history import cancel_contribution, create_contribution, get_history
from app.application.ppk import get_ppk, save_balance, save_config
from app.application.ppk_contracts import PpkBalanceInput, PpkConfig
from app.application.purchase_contracts import (
    AuditResponse,
    ListingResponse,
    PurchaseCorrection,
    PurchaseCreate,
    PurchaseHistoryResponse,
    PurchaseResponse,
)
from app.application.purchases import (
    PurchaseError,
    correct_purchase,
    create_purchase,
    delete_purchase,
    get_audit,
    get_purchases,
)
from app.application.stock_contracts import InvestmentAccountCreate, SecurityCreate, StockCreate
from app.application.stocks import catalogue, create_investment_account, create_stock
from app.application.valuation_contracts import PriceCreate, PriceResponse, ValuationResponse
from app.application.valuations import create_price, get_valuation
from app.domain.portfolio_history import simulate
from app.domain.purchases import business_today
from app.infrastructure import yahoo


class InvestmentStrategyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stocks_pct: Decimal = Field(ge=0, le=100, decimal_places=2)
    etfs_pct: Decimal = Field(ge=0, le=100, decimal_places=2)
    bonds_pct: Decimal = Field(ge=0, le=100, decimal_places=2)
    include_bond_interest: bool
    rebalance_mode: Literal["SELL_TO_BUY", "MONTHLY_BUY"]

    @model_validator(mode="after")
    def allocation_sums_to_100(self):
        if self.stocks_pct + self.etfs_pct + self.bonds_pct != Decimal("100"):
            raise ValueError("Udziały akcji, ETF-ów i obligacji muszą sumować się do 100%.")
        return self


router = APIRouter(prefix="/api")
PortfolioScope = Literal["ALL", "STANDARD", "IKE", "IKZE", "RETIREMENT"]


def get_session(request: Request) -> Generator[Session]:
    with request.app.state.session_factory() as session:
        yield session


@router.post("/bonds/refresh")
def bond_refresh(
    request: Request,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    session: Session = Depends(get_session),
):
    return refresh_bond_data(
        session, request.app.state.settings.local_owner_id, scope, portfolio_id
    )


@router.get("/yahoo/search")
def yahoo_search(q: str = ""):
    try:
        return yahoo.search(q)
    except yahoo.YahooUnavailable as failure:
        raise PurchaseError(
            "Wyszukiwanie Yahoo Finance jest teraz niedostępne. Spróbuj ponownie.",
            502,
        ) from failure


@router.get("/yahoo/verify")
def yahoo_verify(
    symbol: str,
    mic: str,
    currency: Literal["PLN", "EUR", "USD"],
    kind: Literal["STOCK", "ETF", "REIT"],
):
    try:
        quote = yahoo.lookup(symbol.strip().upper(), mic.strip().upper(), currency, kind)
    except (yahoo.YahooUnavailable, ValueError) as failure:
        raise PurchaseError(
            "Nie można pobrać zgodnego notowania Yahoo Finance dla tego tickera, giełdy i waluty.",
            422,
        ) from failure
    return {
        "symbol": quote.symbol,
        "price": format(quote.price, "f"),
        "currency": quote.currency,
        "quoted_at": quote.quoted_at.isoformat(),
    }


@router.post("/market-prices/refresh")
def market_refresh(request: Request, session: Session = Depends(get_session)):
    return refresh_yahoo(session, request.app.state.settings.local_owner_id)


@router.put("/listings/{listing_id}/yahoo")
def yahoo_mapping(
    listing_id: UUID, data: MappingCreate, request: Request, session: Session = Depends(get_session)
):
    return configure(session, request.app.state.settings.local_owner_id, listing_id, data.symbol)


@router.delete("/listings/{listing_id}/yahoo")
def yahoo_disable(listing_id: UUID, request: Request, session: Session = Depends(get_session)):
    return configure(session, request.app.state.settings.local_owner_id, listing_id, None)


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    kind: str
    currency: str


@router.get("/portfolios")
def portfolios(request: Request, session: Session = Depends(get_session)):
    return list_groups(session, request.app.state.settings.local_owner_id)


@router.post("/portfolios", status_code=201)
def add_portfolio(
    data: GroupCreate, request: Request, response: Response, session: Session = Depends(get_session)
):
    result, created = save_group(session, request.app.state.settings.local_owner_id, data)
    if not created:
        response.status_code = 200
    return result


@router.put("/portfolios/{portfolio_id}")
def edit_portfolio(
    portfolio_id: UUID, data: GroupUpdate, request: Request, session: Session = Depends(get_session)
):
    return save_group(session, request.app.state.settings.local_owner_id, data, portfolio_id)[0]


@router.post("/securities", response_model=ListingResponse, status_code=201)
def add_security(
    data: SecurityCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    quote = None
    if data.yahoo_symbol:
        try:
            quote = yahoo.lookup(
                data.yahoo_symbol,
                data.mic,
                data.currency,
                data.kind,
            )
        except (yahoo.YahooUnavailable, ValueError) as failure:
            raise PurchaseError(
                "Nie można pobrać zgodnego notowania Yahoo Finance dla tego tickera, "
                "giełdy i waluty. Instrument nie został dodany. Sprawdź dane lub wybierz "
                "wynik z wyszukiwarki.",
                422,
            ) from failure
    result, created = create_stock(
        session,
        request.app.state.settings.local_owner_id,
        data,
        yahoo_quote=quote,
    )
    if not created:
        response.status_code = 200
    return result


@router.get("/portfolio")
def portfolio(
    request: Request,
    include_ppk: bool = False,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    session: Session = Depends(get_session),
):
    return get_portfolio(
        session,
        request.app.state.settings.local_owner_id,
        scope,
        portfolio_id,
        include_ppk=include_ppk,
    )


@router.get("/portfolio/strategy")
def portfolio_strategy(
    request: Request,
    include_ppk: bool = False,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    session: Session = Depends(get_session),
):
    return get_strategy_summary(
        session,
        request.app.state.settings.local_owner_id,
        scope,
        portfolio_id,
        include_ppk=include_ppk,
    )


@router.put("/portfolio/strategy")
def portfolio_strategy_save(
    data: InvestmentStrategyInput,
    request: Request,
    session: Session = Depends(get_session),
):
    try:
        return save_strategy(session, request.app.state.settings.local_owner_id, data)
    except ValueError as failure:
        raise PurchaseError(str(failure), 422) from failure


@router.get("/portfolio/export.xlsx")
def portfolio_export(
    request: Request,
    include_ppk: bool = False,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    years: Literal["1", "3", "5"] = "3",
    tax_enabled: bool = False,
    tax_rate: str = "19",
    session: Session = Depends(get_session),
):
    try:
        owner = request.app.state.settings.local_owner_id
        snapshot = get_portfolio(session, owner, scope, portfolio_id, include_ppk=include_ppk)
        chart = get_history(
            session,
            owner,
            scope,
            portfolio_id,
            int(years),
            tax_enabled=tax_enabled,
            tax_rate=chart_amount(tax_rate, signed=True),
            include_ppk=include_ppk,
        )
    except ValueError as failure:
        raise PurchaseError(str(failure), 422) from failure
    return Response(
        content=build_workbook(snapshot, chart),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="zestawienie-portfela.xlsx"'},
    )


@router.post("/portfolio/fx/refresh")
def portfolio_fx(
    request: Request,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    session: Session = Depends(get_session),
    only_missing: bool = False,
):
    return refresh_fx(
        session, request.app.state.settings.local_owner_id, scope, portfolio_id, only_missing
    )


@router.post("/accounts/{account_id}/bonds/{purchase_id}/valuations", status_code=201)
def bond_valuation(
    account_id: UUID,
    purchase_id: UUID,
    data: BondValuationCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = save_bond_valuation(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id, data
    )
    if not created:
        response.status_code = 200
    return result


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", response_model=None)
def ready(request: Request):
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            if revision != request.app.state.schema_revision:
                return JSONResponse(status_code=503, content={"status": "unavailable"})
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok", "database": "ok"}


@router.get("/accounts", response_model=list[AccountResponse])
def accounts(request: Request, session: Session = Depends(get_session)):
    return list_accounts(session, request.app.state.settings.local_owner_id)


@router.get("/listings", response_model=list[ListingResponse])
def listings(
    request: Request,
    kind: Literal["ETF", "STOCK", "REIT", "ALL"] = "ETF",
    session: Session = Depends(get_session),
):
    return catalogue(session, request.app.state.settings.local_owner_id, kind)


@router.post("/stocks", response_model=ListingResponse, status_code=201)
def add_stock(
    data: StockCreate, request: Request, response: Response, session: Session = Depends(get_session)
):
    result, created = create_stock(session, request.app.state.settings.local_owner_id, data)
    if not created:
        response.status_code = 200
    return result


@router.post("/investment-accounts", response_model=AccountResponse, status_code=201)
def add_investment_account(
    data: InvestmentAccountCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_investment_account(
        session, request.app.state.settings.local_owner_id, data
    )
    if not created:
        response.status_code = 200
    return result


@router.get("/accounts/{account_id}/purchases", response_model=list[PurchaseHistoryResponse])
def purchases(account_id: UUID, request: Request, session: Session = Depends(get_session)):
    return get_purchases(session, request.app.state.settings.local_owner_id, account_id)


@router.post("/accounts/{account_id}/purchases", response_model=PurchaseResponse, status_code=201)
def add_purchase(
    account_id: UUID,
    data: PurchaseCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_purchase(
        session, request.app.state.settings.local_owner_id, account_id, data
    )
    if not created:
        response.status_code = 200
    return result


@router.put("/accounts/{account_id}/purchases/{purchase_id}", response_model=PurchaseResponse)
def edit_purchase(
    account_id: UUID,
    purchase_id: UUID,
    data: PurchaseCorrection,
    request: Request,
    session: Session = Depends(get_session),
):
    return correct_purchase(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id, data
    )


@router.delete("/accounts/{account_id}/purchases/{purchase_id}")
def remove_purchase(
    account_id: UUID,
    purchase_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
):
    return delete_purchase(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id
    )


@router.get(
    "/accounts/{account_id}/purchases/{purchase_id}/audit", response_model=list[AuditResponse]
)
def purchase_audit(
    account_id: UUID,
    purchase_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
):
    return get_audit(session, request.app.state.settings.local_owner_id, account_id, purchase_id)


@router.get("/accounts/{account_id}/valuation", response_model=ValuationResponse)
def valuation(
    account_id: UUID,
    request: Request,
    listing_id: UUID,
    session: Session = Depends(get_session),
):
    return get_valuation(session, request.app.state.settings.local_owner_id, account_id, listing_id)


@router.post("/accounts/{account_id}/prices", response_model=PriceResponse, status_code=201)
def add_price(
    account_id: UUID,
    data: PriceCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_price(
        session, request.app.state.settings.local_owner_id, account_id, data
    )
    if not created:
        response.status_code = 200
    return result


@router.post("/bond-accounts", response_model=AccountResponse, status_code=201)
def add_bond_account(
    data: BondAccountCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_bond_account(session, request.app.state.settings.local_owner_id, data)
    if not created:
        response.status_code = 200
    return result


@router.get("/accounts/{account_id}/bonds", response_model=list[BondResponse])
def bonds(account_id: UUID, request: Request, session: Session = Depends(get_session)):
    return get_bond_purchases(session, request.app.state.settings.local_owner_id, account_id)


@router.post("/accounts/{account_id}/bonds", response_model=BondResponse, status_code=201)
def add_bond(
    account_id: UUID,
    data: BondCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_bond_purchase(
        session, request.app.state.settings.local_owner_id, account_id, data
    )
    if not created:
        response.status_code = 200
    return result


@router.put("/accounts/{account_id}/bonds/{purchase_id}", response_model=BondResponse)
def edit_bond(
    account_id: UUID,
    purchase_id: UUID,
    data: BondCorrection,
    request: Request,
    session: Session = Depends(get_session),
):
    return correct_bond_purchase(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id, data
    )


@router.delete("/accounts/{account_id}/bonds/{purchase_id}")
def remove_bond(
    account_id: UUID, purchase_id: UUID, request: Request, session: Session = Depends(get_session)
):
    return delete_bond_purchase(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id
    )


@router.get("/accounts/{account_id}/bonds/{purchase_id}/audit", response_model=list[AuditResponse])
def bond_audit(
    account_id: UUID,
    purchase_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
):
    return get_bond_audit(
        session, request.app.state.settings.local_owner_id, account_id, purchase_id
    )


@router.get("/portfolio/history")
def portfolio_history(
    request: Request,
    include_ppk: bool = False,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    years: Literal["1", "3", "5"] = "3",
    tax_enabled: bool = False,
    tax_rate: str = "19",
    session: Session = Depends(get_session),
):
    try:
        return get_history(
            session,
            request.app.state.settings.local_owner_id,
            scope,
            portfolio_id,
            int(years),
            tax_enabled=tax_enabled,
            tax_rate=chart_amount(tax_rate, signed=True),
            include_ppk=include_ppk,
        )
    except ValueError as failure:
        raise PurchaseError(str(failure), 422) from failure


@router.post("/accounts/{account_id}/contributions", status_code=201)
def contribution(
    account_id: UUID,
    data: ContributionCreate,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = create_contribution(
        session, request.app.state.settings.local_owner_id, account_id, data
    )
    response.status_code = 201 if created else 200
    return result


@router.post("/accounts/{account_id}/contributions/{contribution_id}/cancel")
def cancel_funding(
    account_id: UUID,
    contribution_id: UUID,
    data: ContributionCancel,
    request: Request,
    session: Session = Depends(get_session),
):
    return cancel_contribution(
        session, request.app.state.settings.local_owner_id, account_id, contribution_id, data.reason
    )


@router.post("/portfolio/simulation")
def portfolio_simulation(
    data: SimulationInput, request: Request, session: Session = Depends(get_session)
):
    initial = data.initial
    if data.use_portfolio:
        snapshot = get_portfolio(
            session,
            request.app.state.settings.local_owner_id,
            data.scope,
            data.portfolio_id,
            include_ppk=data.include_ppk,
        )
        value = snapshot["totals"]["value"]
        if value is None:
            raise PurchaseError("Uzupełnij wyceny portfela przed uruchomieniem symulacji.", 422)
        initial = Decimal(value)
    if initial is None:
        raise PurchaseError("Podaj kapitał początkowy albo wybierz bieżący portfel.", 422)
    try:
        return simulate(
            initial,
            data.monthly,
            data.annual_rate,
            data.years,
            business_today(),
            tax_enabled=data.tax_enabled,
            tax_rate=data.tax_rate,
        )
    except ValueError as failure:
        raise PurchaseError(str(failure), 422) from failure


@router.post("/portfolio/history/refresh")
def portfolio_history_refresh(
    request: Request,
    include_ppk: bool = False,
    scope: PortfolioScope = "ALL",
    portfolio_id: UUID | None = None,
    years: Literal["1", "3", "5"] = "3",
    session: Session = Depends(get_session),
):
    return refresh_history(
        session,
        request.app.state.settings.local_owner_id,
        scope,
        portfolio_id,
        int(years),
        include_ppk=include_ppk,
    )


@router.get("/ppk")
def ppk_get(request: Request, session: Session = Depends(get_session)):
    return get_ppk(session, request.app.state.settings.local_owner_id)


@router.put("/ppk")
def ppk_config(data: PpkConfig, request: Request, session: Session = Depends(get_session)):
    return save_config(session, request.app.state.settings.local_owner_id, data)


@router.post("/ppk/balances", status_code=201)
def ppk_balance(
    data: PpkBalanceInput,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    result, created = save_balance(session, request.app.state.settings.local_owner_id, data)
    if not created:
        response.status_code = 200
    return result
