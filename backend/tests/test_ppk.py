from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import historical_portfolio, portfolio, portfolio_history, ppk
from app.domain.ppk import funding, withdrawal
from app.infrastructure.models import PpkAudit, PpkBalance
from app.main import create_app


def profile(**changes):
    return SimpleNamespace(
        started_on=date(2025, 1, 1),
        first_payment_on=date(2025, 1, 15),
        salary=D("10000"),
        employee_rate=D(2),
        employee_extra=D(0),
        employer_rate=D("1.5"),
        other_income=D(0),
        paused=False,
        schedule=[],
        bonus_mode="ESTIMATE",
        welcome_elsewhere=False,
        welcome_on=None,
        annual_bonuses=[],
        retirement_started=False,
        **changes,
    )


def period(day, salary, paused=False, basic="2"):
    return SimpleNamespace(
        effective_from=date.fromisoformat(day),
        salary=D(salary),
        employee_rate=D(basic),
        employee_extra=D(0),
        employer_rate=D("1.5"),
        other_income=D(0),
        paused=paused,
    )


def test_salary_changes_pause_resume_and_state_awards_use_their_own_dates():
    plan = profile()
    plan.schedule = [period("2025-04-01", "10000", True), period("2025-07-01", "12000")]
    before = funding(plan, date(2025, 5, 14))
    assert before["employee"] == "600.00" and before["state"] == "0.00"
    assert funding(plan, date(2025, 5, 15))["state"] == "250.00"
    assert funding(plan, date(2026, 4, 14))["state"] == "250.00"
    current = funding(plan, date(2026, 11, 29))
    assert current["employee"] == "4680.00"
    assert current["employer"] == "3510.00"
    assert current["state"] == "490.00"
    assert current["total"] == "8680.00"


def test_three_full_months_and_low_income_eligibility_are_not_guessed():
    plan = profile()
    plan.started_on = date(2025, 1, 20)
    plan.first_payment_on = date(2025, 2, 15)
    assert funding(plan, date(2025, 8, 13))["state"] == "0.00"
    assert funding(plan, date(2025, 8, 14))["state"] == "250.00"
    plan.salary = D("3000")
    plan.employee_rate = D("0.5")
    assert funding(plan, date(2026, 5, 1))["state"] == "490.00"
    plan.other_income = D("10000")
    assert funding(plan, date(2026, 5, 1))["state"] == "250.00"
    plan.salary = None
    assert funding(plan, date(2026, 5, 1))["total"] is None


def test_future_annual_award_and_second_welcome_are_not_added():
    plan = profile()
    plan.welcome_elsewhere = True
    result = funding(plan, date(2025, 12, 31))
    assert result["state"] == "0.00"
    plan.bonus_mode = "CONFIRMED"
    plan.annual_bonuses = [{"year": 2025, "received_on": "2026-03-20"}]
    assert funding(plan, date(2026, 3, 19))["state"] == "0.00"
    assert funding(plan, date(2026, 3, 20))["state"] == "240.00"


@pytest.mark.parametrize(
    "value,expected,tax",
    [("2240", "1525.00", "0.00"), ("2464", "1648.52", "28.98"), ("1120", "762.50", "0.00")],
)
def test_return_separates_state_zus_and_tax_on_only_redeemed_profit(value, expected, tax):
    result = withdrawal(D(value), D(1000), D(750), D(490))
    assert result["net"] == expected and result["tax"] == tax
    assert sum(D(result[key]) for key in ("net", "zus", "state_return", "tax")) == D(value)


def config(**changes):
    return (
        dict(
            name="Test PPK",
            started_on="2025-01-01",
            first_payment_on="2025-01-15",
            salary="10000",
            employee_rate="2",
            employer_rate="1.5",
            periods=[
                dict(effective_from="2025-04-01", salary="10000", paused=True),
                dict(effective_from="2025-07-01", salary="12000"),
            ],
        )
        | changes
    )


def clock(monkeypatch):
    for module in (ppk, portfolio, portfolio_history, historical_portfolio):
        monkeypatch.setattr(module, "business_today", lambda: date(2026, 11, 29))


def test_ppk_opt_in_groups_filters_history_simulation_and_read_only_return(ledger, monkeypatch):
    client, engine, settings, _ = ledger
    clock(monkeypatch)
    created = client.put("/api/ppk", json=config())
    assert created.status_code == 200, created.text
    own = created.json()["account_id"]
    assert client.put("/api/ppk", json=config()).json() == created.json()
    body = dict(
        request_id=str(uuid4()),
        observed_on="2026-11-29",
        value="10000",
        employer_value="4000",
        state_value="600",
    )
    first = client.post("/api/ppk/balances", json=body)
    assert first.status_code == 201, first.text
    assert client.post("/api/ppk/balances", json=body).status_code == 200
    assert client.post("/api/ppk/balances", json=body | dict(value="11000")).status_code == 409
    result = client.get("/api/ppk").json()
    assert result["estimated_funding"]["total"] == "8680.00"
    assert result["snapshot"]["withdrawal"]["net"] == "7998.03"
    assert client.get("/api/portfolio").json()["totals"]["value"] == "0.00"
    included = client.get("/api/portfolio?include_ppk=true").json()
    assert included["totals"]["value"] == "10000.00"
    assert included["totals"]["cost"] == "8680.00"
    assert included["totals"]["gain"] == "1320.00"
    assert included["totals"]["allocation_value"][0]["asset_class"] == "PPK"
    for scope in ("IKE", "IKZE", "STANDARD", "RETIREMENT"):
        assert (
            client.get(f"/api/portfolio?include_ppk=true&scope={scope}").json()["totals"]["value"]
            == "0.00"
        )
    group = client.post("/api/portfolios", json=dict(name="PPK group", account_ids=[own])).json()[
        "id"
    ]
    assert (
        client.get(f"/api/portfolio?include_ppk=true&portfolio_id={group}").json()["totals"][
            "value"
        ]
        == "10000.00"
    )
    history = client.get(f"/api/portfolio/history?include_ppk=true&portfolio_id={group}").json()
    assert history["summary"]["value"] == "10000.00"
    assert history["summary"]["capital"] == "8680.00"
    assert any(point["value"] is None for point in history["points"][:-1])
    assert all(point["value"] != "10000.00" for point in history["points"][:-1])
    args = dict(
        use_portfolio=True,
        include_ppk=True,
        monthly="0",
        annual_rate="0",
        years=1,
        portfolio_id=group,
    )
    assert (
        client.post("/api/portfolio/simulation", json=args).json()["summary"]["value"] == "10000.00"
    )
    assert (
        client.post("/api/portfolio/simulation", json=args | dict(include_ppk=False)).json()[
            "summary"
        ]["value"]
        == "0.00"
    )
    assert (
        client.post(
            f"/api/accounts/{own}/contributions",
            json=dict(request_id=str(uuid4()), trade_date="2026-11-20", amount="100"),
        ).status_code
        == 422
    )
    other = settings.model_copy(update={"local_owner_id": uuid4()})
    with TestClient(create_app(other, engine)) as foreign:
        assert foreign.get("/api/ppk").json() is None
        assert foreign.post("/api/ppk/balances", json=body).status_code == 404
        assert (
            foreign.get(f"/api/portfolio?include_ppk=true&portfolio_id={group}").status_code == 404
        )
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PpkBalance)) == 1
        assert session.scalar(select(func.count()).select_from(PpkAudit)) == 1


def test_contribution_estimate_is_saved_and_manual_balance_remains_distinct(ledger, monkeypatch):
    client, _, _, _ = ledger
    clock(monkeypatch)
    assert client.put("/api/ppk", json=config()).status_code == 200
    calculated = client.get("/api/ppk").json()
    assert calculated["snapshot"]["value"] == "8680.00"
    assert calculated["snapshot"]["estimated"] is True
    assert calculated["snapshot"]["withdrawal"] is None
    totals = client.get("/api/portfolio?include_ppk=true").json()["totals"]
    assert totals["value"] == "8680.00" and totals["cost"] == "8680.00"
    revision = calculated["config"]["expected_revision"]
    revision = client.get("/api/ppk").json()["config"]["expected_revision"]
    assert (
        client.put(
            "/api/ppk", json=config(expected_revision=revision, salary=None, periods=[])
        ).status_code
        == 200
    )
    body = dict(request_id=str(uuid4()), observed_on="2026-11-28", value="15000")
    assert client.post("/api/ppk/balances", json=body).status_code == 201
    view = client.get("/api/portfolio?include_ppk=true").json()["totals"]
    assert view["value"] == "15000.00" and view["cost"] is None and view["gain"] is None
    chart = client.get("/api/portfolio/history?include_ppk=true&tax_enabled=true").json()["summary"]
    assert chart["value"] == "15000.00" and chart["gain"] is None and chart["tax"] is None


@pytest.mark.parametrize(
    "changes",
    [
        dict(employee_rate="4"),
        dict(employer_rate="1"),
        dict(salary=10000),
        dict(owner_id=str(uuid4())),
        dict(periods=[dict(effective_from="2025-04-02", salary="10000")]),
        dict(annual_bonuses=[dict(year=2026, received_on="2026-10-01")]),
    ],
)
def test_invalid_ppk_inputs_are_rejected(ledger, changes):
    client, _, _, _ = ledger
    assert client.put("/api/ppk", json=config(**changes)).status_code == 422
