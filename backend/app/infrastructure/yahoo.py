"""Small, replaceable adapter to Yahoo's unofficial public chart endpoint.

No cookies, authentication, scraping, adjusted prices or alternate exchanges.
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from http.client import HTTPException
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

MARKETS = {
    "XETR": ({"GER"}, "Europe/Berlin"),
    "XNAS": ({"NMS", "NGM", "NCM"}, "America/New_York"),
    "XNYS": ({"NYQ"}, "America/New_York"),
    "XWAR": ({"WSE", "WAR"}, "Europe/Warsaw"),
}
LIMIT = 128 * 1024


class YahooUnavailable(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise YahooUnavailable("Nieoczekiwane przekierowanie Yahoo.")


def urlopen(request, *, timeout):
    return build_opener(NoRedirect()).open(request, timeout=timeout)


@dataclass(frozen=True)
class Quote:
    price: Decimal
    quoted_at: datetime
    currency: str
    symbol: str
    mic: str


def symbol_text(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,29}", value):
        raise ValueError("Podaj symbol Yahoo (do 30 znakow), np. IUSQ.DE lub AAPL.")
    return value


def parse(
    payload: bytes, symbol: str, mic: str, currency: str, kind: str, *, now=None, limit=LIMIT
):
    now = now or datetime.now(UTC)
    try:
        if len(payload) > limit or mic not in MARKETS:
            raise ValueError("response/market")
        data = json.loads(payload, parse_float=Decimal, parse_constant=lambda _: None)
        chart = data["chart"]
        if chart.get("error") or len(chart["result"]) != 1:
            raise ValueError("result")
        meta = chart["result"][0]["meta"]
        exchanges, zone = MARKETS[mic]
        if (
            meta["symbol"] != symbol
            or meta["currency"] != currency
            or meta["exchangeName"] not in exchanges
            or meta["exchangeTimezoneName"] != zone
            or meta["instrumentType"] != ("ETF" if kind == "ETF" else "EQUITY")
        ):
            raise ValueError("identity")
        number = meta["regularMarketPrice"]
        if type(number) not in (int, Decimal):
            raise ValueError("price")
        price = Decimal(number)
        if not price.is_finite() or not 0 < price < Decimal("10000000000"):
            raise ValueError("price range")
        with localcontext(prec=40):
            price = price.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        if price <= 0:
            raise ValueError("price precision")
        stamp = meta["regularMarketTime"]
        if type(stamp) is not int:
            raise ValueError("time")
        instant = datetime.fromtimestamp(stamp, UTC)
        if instant < datetime(2000, 1, 1, tzinfo=UTC) or instant > now + timedelta(seconds=60):
            raise ValueError("time range")
        return Quote(price, instant, currency, symbol, mic)
    except (KeyError, TypeError, ValueError, IndexError, InvalidOperation, OverflowError) as exc:
        raise YahooUnavailable("Yahoo zwrocilo niezgodne lub niepelne dane notowania.") from exc



@dataclass(frozen=True)
class SearchResult:
    symbol: str
    name: str
    exchange: str
    mic: str | None
    currency: str | None
    kind: str


def search(query: str, *, limit=LIMIT) -> list[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    if len(query) > 100:
        raise YahooUnavailable("Wpisz maksymalnie 100 znaków wyszukiwania.")
    url = "https://query1.finance.yahoo.com/v1/finance/search?q=" + quote(query, safe="")
    request = Request(
        url + "&quotesCount=12&newsCount=0&enableFuzzyQuery=true",
        headers={
            "User-Agent": "FinancialTracker/0.1 (personal portfolio)",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=4) as response:
            if response.geturl() != request.full_url:
                raise YahooUnavailable("Nieoczekiwane przekierowanie Yahoo.")
            payload = response.read(limit + 1)
    except (URLError, TimeoutError, OSError, HTTPException) as exc:
        raise YahooUnavailable("Yahoo jest niedostepne lub ogranicza liczbe zapytan.") from exc
    try:
        if len(payload) > limit:
            raise ValueError("response size")
        document = json.loads(payload)
        if not isinstance(document, dict):
            raise ValueError("search document")
        rows = document.get("quotes", [])
        if not isinstance(rows, list):
            raise ValueError("quotes")
        results = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            symbol, quote_type = row.get("symbol"), row.get("quoteType")
            if quote_type not in {"EQUITY", "ETF"} or not isinstance(symbol, str):
                continue
            try:
                symbol = symbol_text(symbol)
            except ValueError:
                continue
            exchange = row.get("exchange")
            exchange = exchange if isinstance(exchange, str) else ""
            mic = next(
                (code for code, (exchanges, _) in MARKETS.items() if exchange in exchanges),
                None,
            )
            currency = row.get("currency")
            currency = (
                currency
                if isinstance(currency, str) and currency in {"PLN", "EUR", "USD"}
                else None
            )
            name = row.get("longname") or row.get("shortname") or symbol
            if not isinstance(name, str):
                name = symbol
            results.append(
                SearchResult(
                    symbol=symbol,
                    name=name[:200],
                    exchange=str(row.get("exchDisp") or exchange)[:80],
                    mic=mic,
                    currency=currency,
                    kind="ETF" if quote_type == "ETF" else "STOCK",
                ).__dict__
            )
            if len(results) >= 12:
                break
        return results
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise YahooUnavailable("Yahoo zwrocilo niezgodne dane wyszukiwania.") from exc


def lookup(symbol: str, mic: str, currency: str, kind: str) -> Quote:
    symbol_text(symbol)
    if mic not in MARKETS:
        raise YahooUnavailable("Ta gielda nie jest jeszcze obslugiwana.")
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="")
    request = Request(
        url + "?interval=1d&range=5d&includePrePost=false",
        headers={
            "User-Agent": "FinancialTracker/0.1 (personal portfolio)",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=4) as response:
            # Do not follow an upstream redirect to a different host or protocol.
            if response.geturl() != request.full_url:
                raise YahooUnavailable("Nieoczekiwane przekierowanie Yahoo.")
            payload = response.read(LIMIT + 1)
    except (URLError, TimeoutError, OSError, HTTPException) as exc:
        raise YahooUnavailable("Yahoo jest niedostepne lub ogranicza liczbe zapytan.") from exc
    return parse(payload, symbol, mic, currency, kind)


def market_day(instant: datetime, mic: str):
    return instant.astimezone(ZoneInfo(MARKETS[mic][1])).date()
