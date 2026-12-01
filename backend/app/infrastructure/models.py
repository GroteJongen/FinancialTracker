from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Owner(Base):
    __tablename__ = "owners"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_accounts_owner_name"),
        CheckConstraint(
            "kind IN ('IKE', 'IKZE', 'STANDARD', 'IKE_BONDS', 'PPK')", name="ck_accounts_kind"
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_accounts_currency"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("owner_id", "isin", name="uq_instruments_owner_isin"),
        Index(
            "uq_instruments_public_isin",
            "isin",
            unique=True,
            postgresql_where=text("owner_id IS NULL"),
        ),
        CheckConstraint(
            "kind NOT IN ('STOCK', 'REIT') OR owner_id IS NOT NULL",
            name="ck_instruments_stock_owner",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("owners.id"))
    isin: Mapped[str | None] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))
    distribution: Mapped[str | None] = mapped_column(String(20))


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("instrument_id", "mic", "currency", name="uq_listings_market"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    instrument_id: Mapped[UUID] = mapped_column(ForeignKey("instruments.id"))
    symbol: Mapped[str] = mapped_column(String(30))
    mic: Mapped[str] = mapped_column(String(4))
    currency: Mapped[str] = mapped_column(String(3))


class PortfolioGroup(Base):
    __tablename__ = "portfolio_groups"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_portfolio_group_name"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    revision: Mapped[int] = mapped_column(server_default=text("1"))


class PortfolioAccount(Base):
    __tablename__ = "portfolio_accounts"
    portfolio_id: Mapped[UUID] = mapped_column(ForeignKey("portfolio_groups.id"), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"), primary_key=True)


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        UniqueConstraint("account_id", "request_id", name="uq_operations_request"),
        CheckConstraint("kind = 'PURCHASE'", name="ck_operations_kind"),
        CheckConstraint("revision > 0", name="ck_operations_revision"),
        Index("ix_operations_account_date", "account_id", "trade_date"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    listing_id: Mapped[UUID] = mapped_column(ForeignKey("listings.id"))
    kind: Mapped[str] = mapped_column(String(20))
    trade_date: Mapped[date] = mapped_column(Date)
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    request_id: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PurchaseDetails(Base):
    __tablename__ = "purchase_details"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_purchase_quantity"),
        CheckConstraint("unit_price > 0", name="ck_purchase_price"),
        CheckConstraint("commission >= 0", name="ck_purchase_commission"),
        CheckConstraint("currency IN ('EUR', 'PLN', 'USD')", name="ck_purchase_currency"),
    )

    operation_id: Mapped[UUID] = mapped_column(ForeignKey("operations.id"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    commission: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    currency: Mapped[str] = mapped_column(String(3))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        UniqueConstraint("operation_id", "revision", name="uq_audit_operation_revision"),
        CheckConstraint("kind IN ('CREATE', 'CORRECT')", name="ck_audit_kind"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    operation_id: Mapped[UUID] = mapped_column(ForeignKey("operations.id"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"))
    revision: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(500))
    before: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PriceObservation(Base):
    __tablename__ = "price_observations"
    __table_args__ = (
        UniqueConstraint("account_id", "request_id", name="uq_prices_request"),
        CheckConstraint("price > 0", name="ck_prices_positive"),
        CheckConstraint("currency IN ('EUR', 'PLN', 'USD')", name="ck_prices_currency"),
        CheckConstraint("source = 'MANUAL'", name="ck_prices_source"),
        Index("ix_prices_account_listing_date", "account_id", "listing_id", "observed_on"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    listing_id: Mapped[UUID] = mapped_column(ForeignKey("listings.id"))
    request_id: Mapped[UUID]
    price: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    currency: Mapped[str] = mapped_column(String(3))
    observed_on: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class BondIssue(Base):
    """Immutable, owner-private snapshot of manually supplied issue parameters."""

    __tablename__ = "bond_issues"
    __table_args__ = (
        UniqueConstraint("owner_id", "series", "terms_version", name="uq_bond_issue_version"),
        CheckConstraint("bond_type IN ('TOS', 'COI', 'EDO')", name="ck_bond_issue_type"),
        CheckConstraint("annual_rate BETWEEN 0 AND 100", name="ck_bond_issue_rate"),
        CheckConstraint("margin BETWEEN 0 AND 100", name="ck_bond_issue_margin"),
        CheckConstraint("bond_type <> 'TOS' OR margin IS NULL", name="ck_bond_issue_tos_margin"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"))
    series: Mapped[str] = mapped_column(String(7))
    bond_type: Mapped[str] = mapped_column(String(3))
    terms_version: Mapped[str] = mapped_column(String(64))
    annual_rate: Mapped[Decimal | None] = mapped_column(Numeric(11, 8))
    margin: Mapped[Decimal | None] = mapped_column(Numeric(11, 8))
    source_url: Mapped[str | None] = mapped_column(String(2000))


class BondPurchase(Base):
    __tablename__ = "bond_purchases"
    __table_args__ = (
        UniqueConstraint("account_id", "request_id", name="uq_bond_purchase_request"),
        CheckConstraint("quantity BETWEEN 1 AND 999999999", name="ck_bond_purchase_quantity"),
        CheckConstraint("unit_price > 0", name="ck_bond_purchase_price"),
        CheckConstraint("revision > 0", name="ck_bond_purchase_revision"),
        Index("ix_bond_purchases_account_date", "account_id", "trade_date"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    issue_id: Mapped[UUID] = mapped_column(ForeignKey("bond_issues.id"))
    trade_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    request_id: Mapped[UUID]
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BondAuditEvent(Base):
    __tablename__ = "bond_audit_events"
    __table_args__ = (
        UniqueConstraint("purchase_id", "revision", name="uq_bond_audit_revision"),
        CheckConstraint("kind IN ('CREATE', 'CORRECT')", name="ck_bond_audit_kind"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    purchase_id: Mapped[UUID] = mapped_column(ForeignKey("bond_purchases.id"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"))
    revision: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(500))
    before: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BondValuation(Base):
    __tablename__ = "bond_valuations"
    __table_args__ = (
        UniqueConstraint("purchase_id", "request_id", name="uq_bond_valuations_request"),
        CheckConstraint("value >= 0 AND paid_interest >= 0", name="ck_bond_valuations_amounts"),
        CheckConstraint("purchase_revision > 0", name="ck_bond_valuations_revision"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    purchase_id: Mapped[UUID] = mapped_column(ForeignKey("bond_purchases.id"))
    purchase_revision: Mapped[int]
    request_id: Mapped[UUID]
    value: Mapped[Decimal] = mapped_column(Numeric(22, 2))
    paid_interest: Mapped[Decimal] = mapped_column(Numeric(22, 2))
    observed_on: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class FxRate(Base):
    __tablename__ = "fx_rates"
    __table_args__ = (
        UniqueConstraint("currency", "requested_on", name="uq_fx_rates_requested"),
        CheckConstraint("currency IN ('EUR', 'USD')", name="ck_fx_rates_currency"),
        CheckConstraint("rate > 0 AND effective_on <= requested_on", name="ck_fx_rates_values"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    currency: Mapped[str] = mapped_column(String(3))
    requested_on: Mapped[date] = mapped_column(Date)
    effective_on: Mapped[date] = mapped_column(Date)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    table_number: Mapped[str] = mapped_column(String(40))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class YahooListing(Base):
    __tablename__ = "yahoo_listings"
    __table_args__ = (
        CheckConstraint("price > 0", name="ck_yahoo_price"),
        CheckConstraint(
            "(price IS NULL AND quoted_at IS NULL AND fetched_at IS NULL) OR "
            "(price IS NOT NULL AND quoted_at IS NOT NULL AND fetched_at IS NOT NULL)",
            name="ck_yahoo_quote_complete",
        ),
    )
    listing_id: Mapped[UUID] = mapped_column(ForeignKey("listings.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(default=uuid4, unique=True)
    symbol: Mapped[str] = mapped_column(String(30))
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    quoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease: Mapped[UUID | None]
    failed: Mapped[bool] = mapped_column(server_default=text("false"))


class AccountListing(Base):
    __tablename__ = "account_listings"
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    listing_id: Mapped[UUID] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True
    )


class BondSeriesCache(Base):
    __tablename__ = "bond_series_cache"
    __table_args__ = (
        CheckConstraint(
            "annual_rate BETWEEN 0 AND 100 AND (margin IS NULL OR margin BETWEEN 0 AND 100)",
            name="ck_bond_series_cache_rates",
        ),
    )
    series: Mapped[str] = mapped_column(String(7), primary_key=True)
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(11, 8))
    margin: Mapped[Decimal | None] = mapped_column(Numeric(11, 8))
    source_url: Mapped[str] = mapped_column(String(2000))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class InflationRate(Base):
    __tablename__ = "inflation_rates"
    __table_args__ = (
        CheckConstraint(
            "year BETWEEN 2000 AND 2099 AND month BETWEEN 1 AND 12 AND rate > -100 AND rate < 900",
            name="ck_inflation_rates_values",
        ),
    )
    year: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[int] = mapped_column(primary_key=True)
    rate: Mapped[Decimal] = mapped_column(Numeric(11, 8))
    source_url: Mapped[str] = mapped_column(String(2000))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AccountContribution(Base):
    __tablename__ = "account_contributions"
    __table_args__ = (
        UniqueConstraint("account_id", "request_id", name="uq_account_contribution_request"),
        CheckConstraint("amount > 0 AND amount < 10000000000", name="ck_contribution_amount"),
        CheckConstraint(
            "(cancelled_at IS NULL AND cancellation_reason IS NULL) OR "
            "(cancelled_at IS NOT NULL AND cancellation_reason IS NOT NULL "
            "AND length(trim(cancellation_reason)) > 0)",
            name="ck_contribution_cancellation",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    request_id: Mapped[UUID]
    trade_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))


class AccountObservation(Base):
    __tablename__ = "account_observations"
    __table_args__ = (
        CheckConstraint(
            "cost >= 0 AND value >= 0 AND income >= 0", name="ck_account_observation_amounts"
        ),
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(78, 24))
    value: Mapped[Decimal | None] = mapped_column(Numeric(78, 24))
    income: Mapped[Decimal | None] = mapped_column(Numeric(78, 24))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class HistoricalQuote(Base):
    __tablename__ = "historical_quotes"
    __table_args__ = (
        CheckConstraint("price > 0 AND price < 10000000000", name="ck_historical_quote_price"),
    )
    listing_id: Mapped[UUID] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True
    )
    symbol: Mapped[str] = mapped_column(String(30), primary_key=True)
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class HistoryDownload(Base):
    __tablename__ = "history_downloads"
    listing_id: Mapped[UUID] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), primary_key=True
    )
    symbol: Mapped[str] = mapped_column(String(30))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of: Mapped[date | None] = mapped_column(Date)
    lease: Mapped[UUID | None]
    error: Mapped[str | None] = mapped_column(String(30))


class PpkProfile(Base):
    __tablename__ = "ppk_profiles"
    __table_args__ = (
        CheckConstraint("salary >= 0 AND other_income >= 0", name="ck_ppk_salary"),
        CheckConstraint(
            (
                "employee_rate BETWEEN 0.5 AND 2 AND employee_extra BETWEEN 0 AND 2 AND "
                "employer_rate BETWEEN 1.5 AND 4"
            ),
            name="ck_ppk_rates",
        ),
        CheckConstraint(
            "first_payment_on >= started_on AND revision > 0", name="ck_ppk_dates_revision"
        ),
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("owners.id"), unique=True)
    started_on: Mapped[date] = mapped_column(Date)
    first_payment_on: Mapped[date] = mapped_column(Date)
    salary: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    employee_rate: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    employee_extra: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    other_income: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    paused: Mapped[bool]
    bonus_mode: Mapped[str] = mapped_column(String(20))
    welcome_elsewhere: Mapped[bool]
    welcome_on: Mapped[date | None] = mapped_column(Date)
    annual_bonuses: Mapped[list] = mapped_column(JSONB)
    retirement_started: Mapped[bool]
    calculated_balance: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    calculated_on: Mapped[date | None] = mapped_column(Date)
    revision: Mapped[int] = mapped_column(default=1)


class PpkBalance(Base):
    __tablename__ = "ppk_balances"
    __table_args__ = (
        UniqueConstraint("account_id", "request_id", name="uq_ppk_balance_request"),
        CheckConstraint(
            (
                "value >= 0 AND employee_paid >= 0 AND employer_paid >= 0 AND state_paid >= "
                "0 AND employer_value >= 0 AND state_value >= 0"
            ),
            name="ck_ppk_balance_amounts",
        ),
        CheckConstraint(
            (
                "(employee_paid IS NULL AND employer_paid IS NULL AND state_paid IS NULL) OR "
                "(employee_paid IS NOT NULL AND employer_paid IS NOT NULL AND state_paid IS "
                "NOT NULL)"
            ),
            name="ck_ppk_paid_complete",
        ),
        CheckConstraint(
            (
                "(employer_value IS NULL AND state_value IS NULL) OR (employer_value IS NOT "
                "NULL AND state_value IS NOT NULL AND employer_value + state_value <= value)"
            ),
            name="ck_ppk_value_complete",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("ppk_profiles.account_id"), index=True)
    request_id: Mapped[UUID]
    observed_on: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    employee_paid: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    employer_paid: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    state_paid: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    employer_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    state_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PpkAudit(Base):
    __tablename__ = "ppk_audits"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("ppk_profiles.account_id"), index=True)
    revision: Mapped[int]
    configuration: Mapped[dict] = mapped_column(JSONB)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PpkPeriod(Base):
    __tablename__ = "ppk_periods"
    __table_args__ = (
        CheckConstraint("salary >= 0 AND other_income >= 0", name="ck_ppk_period_salary"),
        CheckConstraint(
            (
                "employee_rate BETWEEN 0.5 AND 2 AND employee_extra BETWEEN 0 AND 2 AND "
                "employer_rate BETWEEN 1.5 AND 4"
            ),
            name="ck_ppk_period_rates",
        ),
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("ppk_profiles.account_id"), primary_key=True
    )
    effective_from: Mapped[date] = mapped_column(Date, primary_key=True)
    salary: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    employee_rate: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    employee_extra: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    employer_rate: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    other_income: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    paused: Mapped[bool]


class InvestmentStrategy(Base):
    __tablename__ = "investment_strategies"
    __table_args__ = (
        CheckConstraint(
            "stocks_pct BETWEEN 0 AND 100 AND etfs_pct BETWEEN 0 AND 100 "
            "AND bonds_pct BETWEEN 0 AND 100 AND stocks_pct + etfs_pct + bonds_pct = 100",
            name="ck_investment_strategy_allocation",
        ),
        CheckConstraint(
            "rebalance_mode IN ('SELL_TO_BUY', 'MONTHLY_BUY')",
            name="ck_investment_strategy_mode",
        ),
    )

    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("owners.id", ondelete="CASCADE"), primary_key=True
    )
    stocks_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("60"))
    etfs_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("20"))
    bonds_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("20"))
    include_bond_interest: Mapped[bool] = mapped_column(default=True)
    rebalance_mode: Mapped[str] = mapped_column(String(20), default="MONTHLY_BUY")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
