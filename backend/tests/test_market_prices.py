from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Event
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure import yahoo
from app.infrastructure.catalog import IUSQ_LISTING_ID
from app.infrastructure.models import PriceObservation, YahooListing
from app.main import create_app


def buy(client, account, listing=IUSQ_LISTING_ID, currency="EUR"):
    result = client.post(
        f"/api/accounts/{account}/purchases",
        json=dict(
            listing_id=str(listing),
            request_id=str(uuid4()),
            quantity="10",
            unit_price="100",
            commission="2",
            currency=currency,
            trade_date="2026-11-01",
        ),
    )
    assert result.status_code == 201, result.text


def quote(symbol="IUSQ.DE", mic="XETR", currency="EUR", *, at=None):
    return yahoo.Quote(
        Decimal("110.12"), at or datetime.now(UTC) - timedelta(minutes=16), currency, symbol, mic
    )


def expire(engine):
    with Session(engine) as session, session.begin():
        row = session.get(YahooListing, IUSQ_LISTING_ID)
        row.attempted_at = datetime.now(UTC) - timedelta(minutes=6)


def test_automatic_quote_updates_valuation_and_portfolio_with_cache(ledger, monkeypatch):
    client, engine, _, account = ledger
    buy(client, account)
    calls = []

    def lookup(*args):
        calls.append(args)
        return quote()

    monkeypatch.setattr(yahoo, "lookup", lookup)
    assert client.post("/api/market-prices/refresh").json()["updated"] == 1
    price = client.get(
        f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
    ).json()
    assert price["price"]["source"] == "YAHOO"
    assert price["display"]["market_value"] == "1101.20"
    assert price["display"]["gain"] == "99.20"
    assert price["history"] == []
    position = client.get("/api/portfolio").json()["positions"][0]
    assert position["native_value"] == "1101.20"
    assert isinstance(position["unit_price"], str)
    assert Decimal(position["unit_price"]) == Decimal("110.12")
    assert position["quoted_at"] and position["fetched_at"]
    purchase = client.get(f"/api/accounts/{account}/purchases").json()[0]
    assert purchase["market_price"] == "110.12"
    assert purchase["market_value"] == "1101.20"
    assert purchase["gain"] == "99.20"
    assert purchase["gain_percent"] == "9.90"
    assert purchase["valuation_status"] == "AVAILABLE"
    assert client.post("/api/market-prices/refresh").json()["updated"] == 0
    assert len(calls) == 1
    with Session(engine) as session:
        assert list(session.scalars(select(PriceObservation))) == []


def test_failed_refresh_preserves_quote_and_cools_down(ledger, monkeypatch):
    client, engine, _, account = ledger
    buy(client, account)
    monkeypatch.setattr(yahoo, "lookup", lambda *args: quote())
    client.post("/api/market-prices/refresh")
    expire(engine)
    calls = []

    def fail(*args):
        calls.append(1)
        raise yahoo.YahooUnavailable("synthetic")

    monkeypatch.setattr(yahoo, "lookup", fail)
    assert client.post("/api/market-prices/refresh").json()["failed"] == 1
    assert client.post("/api/market-prices/refresh").json()["failed"] == 0
    result = client.get(
        f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
    ).json()
    assert result["display"]["market_value"] == "1101.20"
    assert client.get("/api/portfolio").json()["positions"][0]["yahoo"]["failed"]
    assert len(calls) == 1


def test_newer_manual_wins_until_later_market_quote_and_disable_is_explicit(ledger, monkeypatch):
    client, engine, _, account = ledger
    buy(client, account)
    monkeypatch.setattr(yahoo, "lookup", lambda *args: quote())
    client.post("/api/market-prices/refresh")
    day = datetime.now(UTC).astimezone(ZoneInfo("Europe/Warsaw")).date().isoformat()
    saved = client.post(
        f"/api/accounts/{account}/prices",
        json=dict(
            request_id=str(uuid4()),
            listing_id=str(IUSQ_LISTING_ID),
            price="120",
            currency="EUR",
            observed_on=day,
        ),
    )
    assert saved.status_code == 201
    assert (
        client.get(
            f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
        ).json()["price"]["source"]
        == "MANUAL"
    )
    with Session(engine) as session, session.begin():
        row = session.get(YahooListing, IUSQ_LISTING_ID)
        row.quoted_at = datetime.now(UTC) + timedelta(seconds=1)
    assert (
        client.get(
            f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
        ).json()["price"]["source"]
        == "YAHOO"
    )
    assert client.delete(f"/api/listings/{IUSQ_LISTING_ID}/yahoo").status_code == 200
    assert (
        client.get(
            f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
        ).json()["price"]["source"]
        == "MANUAL"
    )


def test_foreign_holdings_and_empty_portfolio_do_not_make_requests(ledger, monkeypatch):
    client, engine, settings, account = ledger
    monkeypatch.setattr(yahoo, "lookup", lambda *args: pytest.fail("unowned HTTP"))
    assert client.post("/api/market-prices/refresh").json()["updated"] == 0
    buy(client, account)
    with TestClient(
        create_app(settings.model_copy(update={"local_owner_id": uuid4()}), engine)
    ) as other:
        assert other.post("/api/market-prices/refresh").json()["updated"] == 0
        assert other.get("/api/portfolio").json()["positions"] == []


def test_stock_mapping_is_private_idempotent_and_invalidates_old_quote(ledger, monkeypatch):
    client, engine, settings, account = ledger
    listing = client.post(
        "/api/stocks",
        json=dict(name="Synthetic Yahoo test", symbol="SYN", mic="XNAS", currency="USD"),
    ).json()["id"]
    path = f"/api/listings/{listing}/yahoo"
    buy(client, account, listing, "USD")
    assert client.put(path, json=dict(symbol="aapl")).status_code == 200
    monkeypatch.setattr(yahoo, "lookup", lambda *args: quote("AAPL", "XNAS", "USD"))
    assert client.post("/api/market-prices/refresh").json()["updated"] == 1
    assert client.put(path, json=dict(symbol="AAPL")).status_code == 200
    assert (
        client.get(f"/api/accounts/{account}/valuation?listing_id={listing}").json()["status"]
        == "priced"
    )
    with TestClient(
        create_app(settings.model_copy(update={"local_owner_id": uuid4()}), engine)
    ) as other:
        assert other.put(path, json=dict(symbol="MSFT")).status_code == 404
        assert other.delete(path).status_code == 404
    assert client.put(path, json=dict(symbol="MSFT")).status_code == 200
    assert (
        client.get(f"/api/accounts/{account}/valuation?listing_id={listing}").json()["status"]
        == "unpriced"
    )
    assert client.put(path, json=dict(symbol="https://localhost")).status_code == 422
    assert client.put(path, json=dict(symbol="MSFT", owner_id=str(uuid4()))).status_code == 422
    assert (
        client.put(f"/api/listings/{IUSQ_LISTING_ID}/yahoo", json=dict(symbol="SSAC.L")).status_code
        == 422
    )


def test_parallel_refresh_has_one_http_call_and_does_not_hold_transaction(ledger, monkeypatch):
    client, engine, settings, account = ledger
    buy(client, account)
    started, release = Event(), Event()
    calls = []

    def lookup(*args):
        calls.append(1)
        started.set()
        assert release.wait(4)
        return quote()

    monkeypatch.setattr(yahoo, "lookup", lookup)

    def refresh():
        with TestClient(create_app(settings, engine)) as parallel:
            return parallel.post("/api/market-prices/refresh")

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(refresh)
        assert started.wait(4)
        try:
            assert client.post("/api/market-prices/refresh").json()["updated"] == 0
            # Changing the mapping is not blocked by the provider's slow network.
            assert client.delete(f"/api/listings/{IUSQ_LISTING_ID}/yahoo").status_code == 200
        finally:
            release.set()
        assert task.result().json()["updated"] == 0
    assert len(calls) == 1


def test_old_replica_cannot_replace_newer_quote_and_pre_purchase_is_unpriced(ledger, monkeypatch):
    client, engine, _, account = ledger
    buy(client, account)
    good = quote()
    monkeypatch.setattr(yahoo, "lookup", lambda *args: good)
    client.post("/api/market-prices/refresh")
    expire(engine)
    monkeypatch.setattr(yahoo, "lookup", lambda *args: quote(at=datetime(2026, 10, 1, tzinfo=UTC)))
    assert client.post("/api/market-prices/refresh").json()["updated"] == 0
    assert client.get(
        f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
    ).json()["price"]["quoted_at"] == good.quoted_at.isoformat().replace("+00:00", "Z")
    with Session(engine) as session, session.begin():
        row = session.get(YahooListing, IUSQ_LISTING_ID)
        row.quoted_at = datetime(2026, 10, 1, tzinfo=UTC)
    assert (
        client.get(
            f"/api/accounts/{account}/valuation?listing_id=00000000-0000-4000-8000-000000000004"
        ).json()["status"]
        == "outdated"
    )
    position = client.get("/api/portfolio").json()["positions"][0]
    assert position["native_cost"] == "1002.00"
    assert position["native_value"] == "1101.20"
    assert position["native_gain"] == "99.20"
    assert "quote_before_purchase" in position["reasons"]
    purchase = client.get(f"/api/accounts/{account}/purchases").json()[0]
    assert purchase["market_price"] == "110.12"
    assert purchase["market_value"] == "1101.20"
    assert purchase["gain"] == "99.20"
    assert purchase["valuation_status"] == "OUTDATED_PRICE"


def test_unmapped_warsaw_holdings_receive_verified_yahoo_symbols(ledger, monkeypatch):
    client, engine, _, account = ledger
    asseco = client.post(
        "/api/stocks",
        json=dict(
            name="Asseco Business Solutions S.A.",
            symbol="ABS",
            mic="XWAR",
            currency="PLN",
            isin="PLABS0000018",
        ),
    )
    orlen = client.post(
        "/api/stocks",
        json=dict(
            name="Orlen S.A.",
            symbol="ORLEN",
            mic="XWAR",
            currency="PLN",
        ),
    )
    assert asseco.status_code == 201
    assert orlen.status_code == 201
    buy(client, account, asseco.json()["id"], "PLN")
    buy(client, account, orlen.json()["id"], "PLN")

    calls = []

    def lookup(symbol, mic, currency, kind):
        calls.append((symbol, mic, currency, kind))
        return quote(symbol, mic, currency)

    monkeypatch.setattr(yahoo, "lookup", lookup)
    result = client.post("/api/market-prices/refresh").json()

    assert result == {"updated": 2, "failed": 0, "cooldown_seconds": 300}
    assert sorted(call[0] for call in calls) == ["ABS.WA", "PKN.WA"]
    positions = client.get("/api/portfolio").json()["positions"]
    assert {row["symbol"]: row["native_value"] for row in positions} == {
        "ABS": "1101.20",
        "ORLEN": "1101.20",
    }
    with Session(engine) as session:
        symbols = set(session.scalars(select(YahooListing.symbol)))
    assert {"ABS.WA", "PKN.WA"} <= symbols


def test_unpriced_listing_does_not_hide_other_holdings_or_history(ledger, monkeypatch):
    client, _, _, account = ledger
    first = client.post(
        "/api/stocks",
        json=dict(name="Priced test stock", symbol="AAA", mic="XWAR", currency="PLN"),
    ).json()["id"]
    second = client.post(
        "/api/stocks",
        json=dict(name="Unavailable test stock", symbol="BBB", mic="XWAR", currency="PLN"),
    ).json()["id"]
    buy(client, account, first, "PLN")
    buy(client, account, second, "PLN")

    def lookup(symbol, mic, currency, kind):
        if symbol == "BBB.WA":
            raise yahoo.YahooUnavailable("synthetic outage")
        return quote(symbol, mic, currency)

    monkeypatch.setattr(yahoo, "lookup", lookup)
    client.post("/api/market-prices/refresh")
    snapshot = client.get("/api/portfolio").json()

    assert len(snapshot["positions"]) == 2
    assert snapshot["totals"]["cost"] == "1002.00"
    assert snapshot["totals"]["value"] == "1101.20"
    assert snapshot["totals"]["gain"] == "99.20"
    assert snapshot["totals"]["complete"] is False
    assert snapshot["excluded_quote_count"] == 1
    unavailable = next(row for row in snapshot["positions"] if row["symbol"] == "BBB")
    assert unavailable["native_value"] is None

    history = client.get("/api/portfolio/history?years=1").json()
    valued_points = [point for point in history["points"] if point["date"] == snapshot["as_of"]]
    assert valued_points and valued_points[-1]["value"] is not None
