from datetime import date
from decimal import Decimal as D
from uuid import uuid4

from app.application import portfolio, portfolio_history
from app.domain.portfolio_history import Observation, history
from app.infrastructure import nbp
from app.infrastructure.catalog import IUSQ_LISTING_ID
from tests.test_bonds import payload
from tests.test_portfolio import account, buy


def test_purchase_cost_is_a_labelled_reference_not_an_invented_deposit():
    start, trade, end = date(2026, 11, 1), date(2026, 11, 10), date(2026, 11, 28)
    result = history(
        {"a": trade},
        [],
        [Observation("a", end, D("43894"), D("46825"), D("0"))],
        start,
        end,
        acquisitions=[("a", trade, D("43894"))],
    )
    assert result["summary"]["capital"] == "43894.00"
    assert result["summary"]["value"] == "46825.00"
    assert result["summary"]["gain_percent"] == "6.68"
    assert result["summary"]["contributions"] == "0.00"
    point = next(point for point in result["points"] if point["date"] == trade.isoformat())
    assert point["capital"] == "43894.00"
    assert point["value"] is None
    assert result["observed_points"] == 1


def test_coupons_count_in_profit_but_do_not_inflate_observed_asset_value():
    day = date(2026, 11, 28)
    result = history({"a": day}, [], [Observation("a", day, D("100"), D("110"), D("5"))], day, day)
    assert result["summary"]["value"] == "110.00"
    assert result["summary"]["gain"] == "15.00"
    assert result["summary"]["gain_percent"] == "15.00"
    taxed = history(
        {"a": day},
        [],
        [Observation("a", day, D("100"), D("110"), D("5"))],
        day,
        day,
        tax_enabled=True,
    )
    assert taxed["summary"]["tax"] == "2.85"
    assert taxed["summary"]["value"] == "107.15"


def test_unknown_fx_does_not_become_a_zero_cost_reference():
    day = date(2026, 11, 28)
    result = history(
        {"a": day},
        [],
        [Observation("a", day, None, None, D("0"))],
        day,
        day,
        acquisitions=[("a", day, None)],
    )
    assert result["summary"]["capital"] is None
    assert result["summary"]["value"] is None


def test_return_percentage_uses_unrounded_observed_values():
    day = date(2026, 11, 28)
    result = history(
        {"a": day},
        [],
        [Observation("a", day, D("0.004"), D("0.005"), D("0"))],
        day,
        day,
    )
    assert result["summary"]["gain"] == "0.00"
    assert result["summary"]["gain_percent"] == "25.00"


def test_existing_portfolio_matches_chart_without_manually_entering_deposits(ledger, monkeypatch):
    client, _, _, _ = ledger
    monkeypatch.setattr(portfolio, "business_today", lambda: date(2026, 11, 28))
    monkeypatch.setattr(portfolio_history, "business_today", lambda: date(2026, 11, 28))
    own = account(client, "Chart regression", "STANDARD")
    listing = client.post(
        "/api/stocks", json=dict(name="Chart stock", symbol="CHARTFIX", mic="XWAR", currency="PLN")
    ).json()
    buy(client, own, listing["id"], "PLN", "1", "43894")
    assert (
        client.post(
            f"/api/accounts/{own}/prices",
            json=dict(
                request_id=str(uuid4()),
                listing_id=listing["id"],
                currency="PLN",
                price="46825",
                observed_on="2026-11-28",
            ),
        ).status_code
        == 201
    )
    totals = client.get("/api/portfolio").json()["totals"]
    result = client.get("/api/portfolio/history").json()
    assert result["capital_basis"] == "cost"
    assert result["summary"]["capital"] == totals["cost"] == "43894.00"
    assert result["summary"]["value"] == totals["value"] == "46825.00"
    assert result["summary"]["gain"] == totals["gain"]
    assert result["summary"]["gain_percent"] == totals["gain_percent"] == "6.68"
    assert result["contributions"] == []
    assert client.get("/api/portfolio/history?scope=IKE").json()["summary"]["value"] == "0.00"


def test_mixed_eur_etf_and_pln_bond_use_the_same_cost_and_value_as_dashboard(ledger, monkeypatch):
    client, _, _, own = ledger
    day = date(2026, 11, 28)
    monkeypatch.setattr(portfolio, "business_today", lambda: day)
    monkeypatch.setattr(portfolio_history, "business_today", lambda: day)
    monkeypatch.setattr(
        nbp,
        "lookup",
        lambda currency, when: nbp.FxQuote(currency, when, when, D("4"), "TEST"),
    )
    buy(client, own, IUSQ_LISTING_ID, "EUR", "10", "100")
    bond = client.post(
        "/api/bond-accounts",
        json=dict(name="Mixed history", kind="STANDARD"),
    ).json()
    assert client.post(f"/api/accounts/{bond['id']}/bonds", json=payload()).status_code == 201
    assert client.post("/api/portfolio/fx/refresh").json()["failed"] == 0
    totals = client.get("/api/portfolio").json()["totals"]
    result = client.get("/api/portfolio/history").json()
    assert result["capital_basis"] == "cost"
    assert result["summary"]["value"] == totals["value"] == "5002.20"
    assert result["summary"]["capital"] == totals["cost"] == "4999.00"
    assert result["summary"]["gain_percent"] == totals["gain_percent"]
    trade = next(row for row in result["points"] if row["date"] == "2026-11-10")
    assert trade["capital"] == "4999.00"
    assert trade["value"] is None
