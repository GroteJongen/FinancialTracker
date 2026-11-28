"""Bounded public daily closes; exact listing identity, no adjusted close substitution."""

import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from urllib.parse import quote
from urllib.request import Request

from app.infrastructure import yahoo

LIMIT = 2_000_000


class HistoryUnavailable(yahoo.YahooUnavailable):
    def __init__(self, message, code="unavailable"):
        super().__init__(message)
        self.code = code


def parse(payload, symbol, mic, currency, kind, *, now=None):
    now = now or datetime.now(UTC)
    try:
        yahoo.parse(payload, symbol, mic, currency, kind, now=now, limit=LIMIT)
        item = json.loads(payload, parse_float=Decimal, parse_constant=lambda _: None)["chart"][
            "result"
        ][0]
        events = item.get("events") or {}
        if not isinstance(events, dict):
            raise ValueError("events")
        if events.get("splits"):
            raise HistoryUnavailable(
                "Historia obejmuje podział jednostek; wymagane są operacje podziału.", "splits"
            )
        stamps, closes = item["timestamp"], item["indicators"]["quote"][0]["close"]
        if not stamps or len(stamps) != len(closes) or len(stamps) > 2000:
            raise ValueError("series")
        values = {}
        for stamp, close in zip(stamps, closes, strict=True):
            if type(stamp) is not int:
                raise ValueError("timestamp")
            instant = datetime.fromtimestamp(stamp, UTC)
            if not datetime(2000, 1, 1, tzinfo=UTC) <= instant <= now:
                raise ValueError("date")
            if close is None:
                continue
            if type(close) not in (int, Decimal):
                raise ValueError("close")
            value = Decimal(close)
            if not value.is_finite() or not 0 < value < Decimal("10000000000"):
                raise ValueError("price")
            with localcontext(prec=40):
                value = value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
            day = yahoo.market_day(instant, mic)
            if day in values or value <= 0:
                raise ValueError("duplicate/precision")
            values[day] = value
        if not values:
            raise ValueError("empty")
        return values
    except HistoryUnavailable:
        raise
    except (
        yahoo.YahooUnavailable,
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        InvalidOperation,
        OverflowError,
    ) as exc:
        raise HistoryUnavailable("Niepełna lub niezgodna historia Yahoo.") from exc


def lookup(symbol: str, mic: str, currency: str, kind: str) -> dict[date, Decimal]:
    yahoo.symbol_text(symbol)
    if mic not in yahoo.MARKETS:
        raise HistoryUnavailable("Nieobsługiwana giełda.")
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="")
    request = Request(
        url + "?interval=1d&range=5y&events=splits&includePrePost=false",
        headers={
            "User-Agent": "FinancialTracker/0.1 (personal portfolio)",
            "Accept": "application/json",
        },
    )
    try:
        with yahoo.urlopen(request, timeout=4) as response:
            if response.geturl() != request.full_url:
                raise HistoryUnavailable("Nieoczekiwane przekierowanie.")
            payload = response.read(LIMIT + 1)
        return parse(payload, symbol, mic, currency, kind)
    except HistoryUnavailable:
        raise
    except Exception as exc:
        raise HistoryUnavailable("Nie udało się pobrać historii Yahoo.") from exc
