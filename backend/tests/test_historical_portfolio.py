import json
from datetime import date
from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from app.application import historical_portfolio, portfolio, portfolio_history
from app.infrastructure import nbp, yahoo_history
from app.infrastructure.catalog import IUSQ_LISTING_ID
from app.infrastructure.models import AccountObservation, InflationRate, YahooListing
from tests.test_bonds import account, payload
from tests.test_portfolio import buy
from tests.test_yahoo_adapter import NOW, STAMP, body


def history_body(stamps=None, closes=None, **changes):
    result = json.loads(body())
    item = result["chart"]["result"][0]
    item.update(
        timestamp=stamps or [STAMP - 86400, STAMP],
        indicators={"quote": [{"close": closes or [100.123456789, 106]}]},
        **changes,
    )
    return json.dumps(result).encode()


def test_historical_quote_identity_dates_precision_and_missing_closes():
    parsed = yahoo_history.parse(history_body(), "IUSQ.DE", "XETR", "EUR", "ETF", now=NOW)
    assert parsed == {date(2026, 11, 26): D("100.12345679"), date(2026, 11, 27): D("106")}
    assert (
        len(
            yahoo_history.parse(
                history_body(closes=[None, 106]), "IUSQ.DE", "XETR", "EUR", "ETF", now=NOW
            )
        )
        == 1
    )
    with pytest.raises(yahoo_history.HistoryUnavailable):
        yahoo_history.parse(history_body(), "SSAC.L", "XETR", "EUR", "ETF", now=NOW)


@pytest.mark.parametrize(
    "data",
    [
        history_body(stamps=[STAMP, STAMP]),
        history_body(stamps=[STAMP, STAMP + 86400]),
        history_body(closes=[0, 106]),
        history_body(closes=[True, 106]),
        b"x" * (yahoo_history.LIMIT + 1),
    ],
)
def test_invalid_historical_series_is_rejected(data):
    with pytest.raises(yahoo_history.HistoryUnavailable):
        yahoo_history.parse(data, "IUSQ.DE", "XETR", "EUR", "ETF", now=NOW)


def test_splits_are_not_silently_applied_to_fixed_purchase_quantities():
    with pytest.raises(yahoo_history.HistoryUnavailable) as failure:
        yahoo_history.parse(
            history_body(events={"splits": {str(STAMP): {"numerator": 2, "denominator": 1}}}),
            "IUSQ.DE",
            "XETR",
            "EUR",
            "ETF",
            now=NOW,
        )
    assert failure.value.code == "splits"


def test_malformed_events_are_provider_failure():
    with pytest.raises(yahoo_history.HistoryUnavailable):
        yahoo_history.parse(
            history_body(events=["invalid"]), "IUSQ.DE", "XETR", "EUR", "ETF", now=NOW
        )


def clock(monkeypatch):
    for module in (portfolio, portfolio_history, historical_portfolio):
        monkeypatch.setattr(module, "business_today", lambda: date(2026, 11, 28))


def test_tos_history_grows_monthly_and_simulation_starts_from_selected_value(ledger, monkeypatch):
    client, engine, _, _ = ledger
    clock(monkeypatch)
    own = account(client, name="Historical TOS", kind="IKE_BONDS")
    created = client.post(
        f"/api/accounts/{own}/bonds",
        json=payload(
            series="TOS0428",
            trade_date="2025-04-28",
            annual_rate="5.95",
            quantity=300,
            unit_price="100",
        ),
    )
    assert created.status_code == 201, created.text
    group = client.post("/api/portfolios", json=dict(name="Only TOS", account_ids=[own])).json()[
        "id"
    ]
    totals = client.get("/api/portfolio", params=dict(portfolio_id=group, scope="IKE")).json()[
        "totals"
    ]
    result = client.get(
        "/api/portfolio/history", params=dict(portfolio_id=group, scope="IKE")
    ).json()
    known = [point for point in result["points"] if point["value"] is not None]
    assert len(known) > 18
    assert known[0]["date"] == "2025-04-28"
    assert known[0]["gain_percent"] == "0.00"
    assert D(known[3]["gain_percent"]) > D(known[2]["gain_percent"]) > 0
    assert result["summary"]["gain_percent"] == totals["gain_percent"]
    assert result["summary"]["value"] == totals["value"]
    assert result["history_requirements"] == 0
    args = dict(
        use_portfolio=True,
        initial="1",
        portfolio_id=group,
        scope="IKE",
        monthly="0",
        annual_rate="15",
        years=1,
    )
    response = client.post("/api/portfolio/simulation", json=args)
    assert response.status_code == 200, response.text
    simulation = response.json()
    assert simulation["points"][0]["value"] == totals["value"]
    assert simulation["summary"]["gain_percent"] == "15.00"
    assert (
        client.post("/api/portfolio/simulation", json=args | dict(scope="IKZE")).json()["points"][
            0
        ]["value"]
        == "0.00"
    )
    with Session(engine) as session, session.begin():
        row = session.get(AccountObservation, (UUID(own), date(2026, 5, 28)))
        assert row is None  # Reconstruction never writes fictional observations.
        session.add(
            AccountObservation(
                account_id=UUID(own),
                observed_on=date(2026, 5, 28),
                cost=D(30000),
                value=D(33333),
                income=D(0),
            )
        )
    preserved = client.get("/api/portfolio/history", params=dict(portfolio_id=group)).json()
    assert (
        next(row for row in preserved["points"] if row["date"] == "2026-05-28")["value"]
        == "33333.00"
    )


def test_etf_history_uses_dated_prices_fx_and_never_future_closes(ledger, monkeypatch):
    client, engine, _, own = ledger
    clock(monkeypatch)
    buy(client, own, IUSQ_LISTING_ID, "EUR", "10", "100")
    with Session(engine) as session, session.begin():
        mapping = session.get(YahooListing, IUSQ_LISTING_ID)
        if mapping is None:
            session.add(YahooListing(listing_id=IUSQ_LISTING_ID, symbol="IUSQ.DE"))
    calls = []

    def quotes(*args):
        assert engine.pool.checkedout() == 0
        calls.append(args)
        return {date(2026, 11, 9): D(101), date(2026, 11, 11): D(999)}

    def fx(currency, day):
        assert engine.pool.checkedout() == 0
        return nbp.FxQuote(currency, day, day, D(4), "TEST")

    monkeypatch.setattr(yahoo_history, "lookup", quotes)
    monkeypatch.setattr(nbp, "lookup", fx)
    refreshed = client.post("/api/portfolio/history/refresh").json()
    assert refreshed["failed"] == 0, refreshed
    assert len(calls) == 1
    history = client.get("/api/portfolio/history").json()
    trade = next(point for point in history["points"] if point["date"] == "2026-11-10")
    assert trade["value"] == "4040.00"
    assert trade["gain_percent"] == "1.00"
    again = client.post("/api/portfolio/history/refresh").json()
    assert len(calls) == 1 and again["remaining"] == 0
    with Session(engine) as session, session.begin():
        # Mapping changes invalidate previous closes even if downloaded today.
        mapping = session.get(YahooListing, IUSQ_LISTING_ID)
        mapping.symbol = "DIFFERENT.DE"
    client.post("/api/portfolio/history/refresh")
    assert len(calls) == 2


def test_foreign_group_and_unpriced_portfolio_cannot_be_used_as_simulation_base(ledger):
    client, _, _, own = ledger
    args = dict(use_portfolio=True, monthly="0", annual_rate="15", years=1)
    assert (
        client.post(
            "/api/portfolio/simulation", json=args | dict(portfolio_id=str(uuid4()))
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/portfolio/history/refresh", params=dict(portfolio_id=str(uuid4()))
        ).status_code
        == 404
    )
    buy(client, own, IUSQ_LISTING_ID, "EUR", "10", "100")
    assert client.post("/api/portfolio/simulation", json=args).status_code == 422


def test_download_failure_cools_down_and_mapping_changed_during_fetch_is_discarded(
    ledger, monkeypatch
):
    client, engine, _, own = ledger
    clock(monkeypatch)
    buy(client, own, IUSQ_LISTING_ID, "EUR", "1", "100")
    calls = []

    def unavailable(*args):
        assert engine.pool.checkedout() == 0
        calls.append(args)
        raise yahoo_history.HistoryUnavailable("Synthetic outage")

    monkeypatch.setattr(yahoo_history, "lookup", unavailable)
    monkeypatch.setattr(
        nbp, "lookup", lambda currency, day: nbp.FxQuote(currency, day, day, D(4), "TEST")
    )
    assert client.post("/api/portfolio/history/refresh").json()["failed"] == 1
    assert client.post("/api/portfolio/history/refresh").json()["failed"] == 0
    assert len(calls) == 1
    with Session(engine) as session, session.begin():
        session.get(YahooListing, IUSQ_LISTING_ID).symbol = "NEW.DE"

    def changed(*args):
        with Session(engine) as session, session.begin():
            session.get(YahooListing, IUSQ_LISTING_ID).symbol = "OTHER.DE"
        return {date(2026, 11, 9): D(123)}

    monkeypatch.setattr(yahoo_history, "lookup", changed)
    assert client.post("/api/portfolio/history/refresh").json()["updated"] == 0
    history = client.get("/api/portfolio/history").json()
    trade = next(point for point in history["points"] if point["date"] == "2026-11-10")
    assert trade["value"] is None


@pytest.mark.parametrize("series,rate,margin", [("COI1128", "5", "1.5"), ("EDO1134", "6", "2")])
def test_history_reconstructs_cpi_periods_and_coupon_or_capitalization(
    ledger, monkeypatch, series, rate, margin
):
    client, engine, _, _ = ledger
    clock(monkeypatch)
    own = account(client, name="CPI history")
    created = client.post(
        f"/api/accounts/{own}/bonds",
        json=payload(
            series=series,
            trade_date="2024-11-10",
            annual_rate=rate,
            margin=margin,
            unit_price="100",
        ),
    )
    assert created.status_code == 201, created.text
    with Session(engine) as session, session.begin():
        for year, rate in [(2025, "2.9"), (2026, "4.1")]:
            session.add(
                InflationRate(
                    year=year, month=9, rate=D(rate), source_url="https://stat.gov.pl/synthetic"
                )
            )
    client.get("/api/portfolio")
    points = client.get("/api/portfolio/history").json()["points"]
    anniversary = next(row for row in points if row["date"] == "2025-11-10")
    assert anniversary["gain_percent"] == ("5.00" if series.startswith("COI") else "6.00")
    second = next(row for row in points if row["date"] == "2026-11-10")
    assert second["gain"] == ("94.00" if series.startswith("COI") else "111.90")
    assert second["value"] == ("1000.00" if series.startswith("COI") else "1111.90")


def test_deposit_before_first_purchase_remains_in_timeline_as_idle_cash(ledger, monkeypatch):
    client, _, _, _ = ledger
    clock(monkeypatch)
    own = account(client, name="Funding timeline")
    assert client.post(f"/api/accounts/{own}/bonds", json=payload()).status_code == 201
    response = client.post(
        f"/api/accounts/{own}/contributions",
        json=dict(request_id=str(uuid4()), trade_date="2026-11-01", amount="2000"),
    )
    assert response.status_code == 201
    client.get("/api/portfolio")
    result = client.get("/api/portfolio/history").json()
    assert result["capital_basis"] == "contributions"
    assert result["points"][0]["date"] == "2026-11-01"
    assert result["points"][0]["contributions"] == "2000.00"
    assert result["points"][0]["value"] == "2000.00"
