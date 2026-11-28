from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import portfolio, portfolio_history
from app.domain.portfolio import Holding
from app.domain.portfolio_history import Observation, history, observation_amounts, simulate
from app.infrastructure.models import AccountContribution, AccountObservation
from app.main import create_app
from tests.test_bonds import account, payload


def test_simulation_effective_annual_rate_month_end_deposits_and_leap_dates():
    result = simulate(D("1000"), D("0"), D("15"), 1, date(2024, 1, 31))
    assert result["summary"]["value"] == "1150.00"
    assert result["summary"]["gain"] == "150.00"
    assert result["points"][1]["date"] == "2024-02-29"
    assert result["points"][2]["date"] == "2024-03-31"
    monthly = simulate(D("10000"), D("2000"), D("15"), 1, date(2026, 1, 1))
    assert monthly["points"][1]["contributions"] == "12000.00"
    assert monthly["points"][1]["value"] == "12117.15"
    assert monthly["summary"]["contributions"] == "34000.00"


def test_zero_and_negative_simulation_are_not_optimistic_projections():
    zero = simulate(D("100"), D("10"), D("0"), 1, date(2026, 1, 1))
    assert zero["summary"]["value"] == "220.00"
    assert zero["summary"]["gain"] == "0.00"
    down = simulate(D("100"), D("0"), D("-50"), 1, date(2026, 1, 1))
    assert down["summary"]["value"] == "50.00"
    assert down["summary"]["gain"] == "-50.00"


def test_snapshots_preserve_fractional_costs_before_cross_account_aggregation(ledger):
    _, engine, _, own = ledger
    day = date(2026, 11, 28)
    with Session(engine) as session, session.begin():
        portfolio_history.record_observations(
            session, {own: [Holding("ETF", D("0.004"), D("0.005"))]}, day
        )
    with Session(engine) as session:
        row = session.get(AccountObservation, (own, day))
        assert row.cost == D("0.004")
        assert row.value == D("0.005")
    assert observation_amounts([Holding("ETF", None, D("10"))])["cost"] is None


@pytest.mark.parametrize("annual", ["-100", "101", "NaN", "Infinity"])
def test_bad_simulation_rates_are_rejected(annual):
    with pytest.raises(ValueError):
        simulate(D("100"), D("10"), D(annual), 1, date(2026, 1, 1))


def test_actual_history_uses_contributions_not_purchase_cost_and_preserves_gaps():
    start, middle, end = date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)
    points = history(
        {"a": start},
        [("a", start, D("200"))],
        [Observation("a", middle, D("100"), D("110"), D("5"))],
        start,
        end,
    )["points"]
    assert points[0]["contributions"] == "200.00"
    assert points[0]["value"] is None
    assert points[1]["value"] == "215.00"
    assert points[1]["gain"] == "15.00"
    assert points[2]["value"] is None


def test_missing_funding_uses_cost_without_inventing_deposits():
    day = date(2026, 1, 1)
    row = Observation("a", day, D("100"), D("110"), D("0"))
    result = history({"a": day}, [], [row], day, day)
    assert result["capital_basis"] == "cost"
    assert result["summary"]["contributions"] == "0.00"
    assert result["summary"]["capital"] == "100.00"
    assert result["summary"]["value"] == "110.00"
    partial = history({"a": day}, [("a", day, D("50"))], [row], day, day)
    assert partial["capital_basis"] == "cost"
    assert partial["summary"]["value"] == "110.00"


def freeze(monkeypatch, day):
    monkeypatch.setattr(portfolio, "business_today", lambda: day)
    monkeypatch.setattr(portfolio_history, "business_today", lambda: day)


def funding(client, account_id, amount="2000", day="2026-11-01", **extra):
    data = dict(request_id=str(uuid4()), amount=amount, trade_date=day) | extra
    return client.post(f"/api/accounts/{account_id}/contributions", json=data), data


def test_daily_snapshots_contributions_and_coupons_are_owner_scoped_and_counted_once(
    ledger, monkeypatch
):
    client, engine, _, _ = ledger
    freeze(monkeypatch, date(2026, 11, 28))
    own = account(client)
    client.post(f"/api/accounts/{own}/bonds", json=payload())
    response, data = funding(client, own)
    assert response.status_code == 201
    assert client.post(f"/api/accounts/{own}/contributions", json=data).status_code == 200
    client.get("/api/portfolio")
    client.get("/api/portfolio")
    result = client.get("/api/portfolio/history").json()
    # 2000 contributed, 999 acquisition cost, 1002.20 position => 2003.20 total.
    assert result["summary"]["contributions"] == "2000.00"
    assert result["summary"]["gain"] == "3.20"
    assert result["summary"]["value"] == "2003.20"
    assert len(result["contributions"]) == 1
    assert client.get("/api/portfolio/history?years=1").status_code == 200
    assert client.get("/api/portfolio/history?years=4").status_code == 422
    with Session(engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AccountObservation)
                .where(AccountObservation.account_id == own)
            )
            == 1
        )
    assert (
        client.post(
            f"/api/accounts/{own}/contributions", json=data | dict(amount="3000")
        ).status_code
        == 409
    )


def test_simulation_is_read_only_and_does_not_create_funding_or_observations(ledger):
    client, engine, _, _ = ledger
    response = client.post(
        "/api/portfolio/simulation",
        json=dict(initial="1000", monthly="0", annual_rate="15", years=1),
    )
    assert response.status_code == 200
    assert response.json()["summary"]["value"] == "1150.00"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AccountContribution)) == 0
        assert session.scalar(select(func.count()).select_from(AccountObservation)) == 0
    for values in (dict(annual_rate="-100"), dict(initial=100), dict(initial="NaN"), dict(years=2)):
        assert (
            client.post(
                "/api/portfolio/simulation",
                json=dict(initial="1000", monthly="0", annual_rate="15", years=1) | values,
            ).status_code
            == 422
        )


def test_cancellation_is_audited_and_retry_cannot_resurrect_an_entry(ledger):
    client, engine, _, _ = ledger
    own = account(client)
    response, original = funding(client, own)
    path = f"/api/accounts/{own}/contributions/{response.json()['id']}/cancel"
    assert client.post(path, json=dict(reason=" ")).status_code == 422
    assert client.post(path, json=dict(reason="Błędna kwota z przelewu")).status_code == 200
    assert client.post(path, json=dict(reason="Ponowienie")).status_code == 200
    assert client.post(f"/api/accounts/{own}/contributions", json=original).status_code == 200
    assert client.get("/api/portfolio/history").json()["contributions"] == []
    with Session(engine) as session:
        row = session.get(AccountContribution, response.json()["id"])
        assert row.cancellation_reason == "Błędna kwota z przelewu"
        assert row.cancelled_at is not None


def test_scope_and_group_filter_funding_and_foreign_owner_is_denied(ledger, monkeypatch):
    client, engine, settings, _ = ledger
    freeze(monkeypatch, date(2026, 11, 28))
    standard = account(client, name="Standard", kind="STANDARD")
    ike = account(client, name="IKE", kind="IKE_BONDS")
    funding(client, standard, "2000")
    response, _ = funding(client, ike, "3000")
    client.get("/api/portfolio")
    assert (
        client.get("/api/portfolio/history?scope=IKE").json()["summary"]["contributions"]
        == "3000.00"
    )
    group = client.post("/api/portfolios", json=dict(name="History", account_ids=[standard])).json()
    assert (
        client.get(f"/api/portfolio/history?portfolio_id={group['id']}").json()["summary"][
            "contributions"
        ]
        == "2000.00"
    )
    with TestClient(
        create_app(settings.model_copy(update={"local_owner_id": uuid4()}), engine)
    ) as other:
        assert other.get("/api/portfolio/history").json()["contributions"] == []
        assert other.get(f"/api/portfolio/history?portfolio_id={group['id']}").status_code == 404
        assert funding(other, standard)[0].status_code == 404
        assert (
            other.post(
                f"/api/accounts/{ike}/contributions/{response.json()['id']}/cancel",
                json=dict(reason="Foreign"),
            ).status_code
            == 404
        )


@pytest.mark.parametrize(
    "changes",
    [
        dict(amount="0"),
        dict(amount="-1"),
        dict(amount=100),
        dict(amount="1.001"),
        dict(trade_date="2099-01-01"),
        dict(owner_id=str(uuid4())),
    ],
)
def test_invalid_funding_is_rejected(ledger, changes):
    client, _, _, own = ledger
    assert funding(client, own, **changes)[0].status_code == 422
