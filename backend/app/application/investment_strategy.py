# ruff: noqa: I001
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.portfolio import get_portfolio
from app.infrastructure.models import InvestmentStrategy


BUCKETS = (
    ("STOCKS", "Akcje", ("STOCK", "REIT")),
    ("ETFS", "ETF-y", ("ETF",)),
    ("BONDS", "Obligacje", ("BOND",)),
)
DEFAULTS = {
    "stocks_pct": Decimal("60"),
    "etfs_pct": Decimal("20"),
    "bonds_pct": Decimal("20"),
    "include_bond_interest": True,
    "rebalance_mode": "MONTHLY_BUY",
}


def _strategy_values(row):
    if row is None:
        return {**DEFAULTS, "configured": False}
    return {
        "stocks_pct": row.stocks_pct,
        "etfs_pct": row.etfs_pct,
        "bonds_pct": row.bonds_pct,
        "include_bond_interest": row.include_bond_interest,
        "rebalance_mode": row.rebalance_mode,
        "configured": True,
    }


def save_strategy(session: Session, owner_id: UUID, data):
    values = {
        "stocks_pct": data.stocks_pct,
        "etfs_pct": data.etfs_pct,
        "bonds_pct": data.bonds_pct,
        "include_bond_interest": data.include_bond_interest,
        "rebalance_mode": data.rebalance_mode,
    }
    allocation = sum(
        (values[key] for key in ("stocks_pct", "etfs_pct", "bonds_pct")),
        Decimal("0"),
    )
    if allocation != Decimal("100"):
        raise ValueError("Udziały akcji, ETF-ów i obligacji muszą sumować się do 100%.")
    with session.begin():
        row = session.scalar(
            select(InvestmentStrategy)
            .where(InvestmentStrategy.owner_id == owner_id)
            .with_for_update()
        )
        if row is None:
            row = InvestmentStrategy(owner_id=owner_id, **values)
            session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
    return {**values, "configured": True}


def get_strategy_summary(
    session: Session,
    owner_id: UUID,
    scope="ALL",
    portfolio_id=None,
    *,
    include_ppk=False,
):
    snapshot = get_portfolio(session, owner_id, scope, portfolio_id, include_ppk=include_ppk)
    with session.begin():
        row = session.scalar(
            select(InvestmentStrategy).where(InvestmentStrategy.owner_id == owner_id)
        )
        config = _strategy_values(row)

    amounts = {key: Decimal("0") for key, _, _ in BUCKETS}
    complete = True
    for position in snapshot["positions"]:
        asset_class = position["asset_class"]
        bucket = next((key for key, _, classes in BUCKETS if asset_class in classes), None)
        if bucket is None:
            continue
        value = position.get("value_pln")
        if value is None:
            complete = False
            continue
        amount = Decimal(value)
        if asset_class == "BOND" and not config["include_bond_interest"]:
            interest = position.get("earned_interest")
            if interest is None:
                complete = False
                continue
            amount = max(Decimal("0"), amount - Decimal(interest))
        amounts[bucket] += amount

    total = sum(amounts.values(), Decimal("0"))
    targets = {
        "STOCKS": Decimal(config["stocks_pct"]),
        "ETFS": Decimal(config["etfs_pct"]),
        "BONDS": Decimal(config["bonds_pct"]),
    }
    shares = {
        key: (amounts[key] / total * Decimal("100") if total else Decimal("0")) for key in amounts
    }

    # For buy-only rebalancing, add enough cash to bring every non-zero target
    # bucket up to its target share without selling any current holdings.
    final_total = total
    if config["rebalance_mode"] == "MONTHLY_BUY":
        for key, target in targets.items():
            fraction = target / Decimal("100")
            if fraction:
                final_total = max(final_total, amounts[key] / fraction)

    recommendations = []
    for key, label, _ in BUCKETS:
        target = targets[key]
        drift = target - shares[key]
        active = abs(drift) >= Decimal("5")
        action = None
        amount = Decimal("0")
        if total and active:
            if config["rebalance_mode"] == "SELL_TO_BUY":
                if drift > 0:
                    action, amount = "BUY", max(Decimal("0"), total * target / 100 - amounts[key])
                elif drift < 0:
                    action, amount = "SELL", max(Decimal("0"), amounts[key] - total * target / 100)
            elif drift > 0:
                action = "BUY"
                amount = max(Decimal("0"), final_total * target / 100 - amounts[key])
        recommendations.append(
            {
                "asset_class": key,
                "label": label,
                "current_value": format(amounts[key].quantize(Decimal("0.01")), "f"),
                "current_pct": format(shares[key].quantize(Decimal("0.01")), "f"),
                "target_pct": format(target, "f"),
                "drift_pct": format(drift.quantize(Decimal("0.01")), "f"),
                "outside_tolerance": active,
                "action": action,
                "amount": format(amount.quantize(Decimal("0.01")), "f"),
            }
        )

    config_out = {
        key: (format(value, "f") if isinstance(value, Decimal) else value)
        for key, value in config.items()
    }
    return {
        "strategy": config_out,
        "scope": scope,
        "portfolio_id": snapshot.get("portfolio_id"),
        "total_value": format(total.quantize(Decimal("0.01")), "f"),
        "complete": complete,
        "threshold_pct_points": "5",
        "rebalance_mode": config["rebalance_mode"],
        "monthly_buy_total": format(
            max(Decimal("0"), final_total - total).quantize(Decimal("0.01")),
            "f",
        ),
        "recommendations": recommendations,
        "excluded_ppk": include_ppk,
        "note": (
            "REIT-y są liczone razem z akcjami. PPK nie wchodzi do struktury "
            "akcji, ETF-ów i obligacji."
        ),
    }
