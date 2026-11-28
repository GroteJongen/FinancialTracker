from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy.orm import Session

from app.application.portfolio_history import record_observations
from app.domain.portfolio import Holding
from app.domain.portfolio_history import Observation, chart_point, history, simulate
from app.domain.purchases import business_today
from app.infrastructure.models import AccountObservation


@pytest.mark.parametrize(
    "rate,tax,net",
    [
        ("19", "28.50", "1121.50"),
        ("12.5", "18.75", "1131.25"),
        ("0", "0.00", "1150.00"),
        ("100", "150.00", "1000.00"),
    ],
)
def test_tax_reduces_positive_profit_not_contributed_capital(rate, tax, net):
    result = simulate(
        D("1000"), D("0"), D("15"), 1, date(2026, 1, 1), tax_enabled=True, tax_rate=D(rate)
    )
    point = result["summary"]
    assert point["gross_value"] == "1150.00"
    assert point["gross_gain"] == "150.00"
    assert point["contributions"] == "1000.00"
    assert point["tax"] == tax
    assert point["value"] == net
    assert D(point["value"]) == D(point["contributions"]) + D(point["gain"])


def test_exit_tax_does_not_reduce_capitalization_each_year_or_refund_losses():
    result = simulate(D("1000"), D("0"), D("100"), 3, date(2026, 1, 1), tax_enabled=True)
    assert result["summary"]["gross_value"] == "8000.00"
    assert result["summary"]["tax"] == "1330.00"
    assert result["summary"]["value"] == "6670.00"
    loss = simulate(D("1000"), D("0"), D("-50"), 1, date(2026, 1, 1), tax_enabled=True)
    assert loss["summary"]["tax"] == "0.00"
    assert loss["summary"]["gain"] == "-500.00"
    deposits = simulate(D("1000"), D("100"), D("0"), 1, date(2026, 1, 1), tax_enabled=True)
    assert deposits["summary"]["tax"] == "0.00"
    assert deposits["summary"]["value"] == "2200.00"


def test_tax_rounding_and_unknown_values_stay_consistent():
    point = chart_point(date(2026, 1, 1), D("1"), D("1.005"), tax_enabled=True, tax_rate=D("100"))
    assert point["gross_gain"] == "0.01"
    assert point["tax"] == "0.01"
    assert point["gain"] == "0.00"
    assert point["value"] == "1.00"
    missing = chart_point(date(2026, 1, 1), D("1"), None, tax_enabled=True)
    assert missing["value"] is None and missing["tax"] is None


@pytest.mark.parametrize("rate", ["-1", "100.01", "NaN", "Infinity"])
def test_invalid_tax_rates_fail_closed(rate):
    with pytest.raises(ValueError):
        simulate(
            D("1000"), D("0"), D("15"), 1, date(2026, 1, 1), tax_enabled=True, tax_rate=D(rate)
        )


def test_history_tax_is_a_read_only_presentation_of_original_observations():
    day = date(2026, 1, 1)
    observations = [Observation("a", day, D("100"), D("110"), D("5"))]
    taxed = history({"a": day}, [("a", day, D("200"))], observations, day, day, tax_enabled=True)
    assert taxed["summary"]["tax"] == "2.85"
    assert taxed["summary"]["value"] == "212.15"
    assert taxed["summary"]["gain"] == "12.15"
    gross = history({"a": day}, [("a", day, D("200"))], observations, day, day)
    assert gross["summary"]["value"] == "215.00"
    assert observations[0].value == D("110")


def test_tax_api_validates_both_modes_and_preserves_default_behavior(ledger):
    client, engine, _, own = ledger
    body = dict(initial="1000", monthly="0", annual_rate="15", years=1)
    assert (
        client.post("/api/portfolio/simulation", json=body).json()["summary"]["value"] == "1150.00"
    )
    taxed = client.post(
        "/api/portfolio/simulation", json=body | dict(tax_enabled=True, tax_rate="19")
    )
    assert taxed.status_code == 200
    assert taxed.json()["summary"]["value"] == "1121.50"
    for rate in ("-1", "101", "NaN"):
        assert (
            client.post(
                "/api/portfolio/simulation", json=body | dict(tax_enabled=True, tax_rate=rate)
            ).status_code
            == 422
        )
        assert (
            client.get(f"/api/portfolio/history?tax_enabled=true&tax_rate={rate}").status_code
            == 422
        )
    assert client.get("/api/portfolio/history?tax_enabled=true&tax_rate=19").status_code == 200
    assert (
        client.post("/api/portfolio/simulation", json=body | dict(tax_enabled="true")).status_code
        == 422
    )
    from uuid import uuid4

    today = business_today()
    response = client.post(
        f"/api/accounts/{own}/contributions",
        json=dict(request_id=str(uuid4()), amount="1000", trade_date=today.isoformat()),
    )
    assert response.status_code == 201
    with Session(engine) as session, session.begin():
        record_observations(session, {own: [Holding("ETF", D("1000"), D("1150"))]}, today)
    response = client.get("/api/portfolio/history?tax_enabled=true&tax_rate=19")
    assert response.json()["summary"]["value"] == "1121.50"
    assert client.get("/api/portfolio/history").json()["summary"]["value"] == "1150.00"
    with Session(engine) as session:
        assert session.get(AccountObservation, (own, today)).value == D("1150")
