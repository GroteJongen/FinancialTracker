"""Optional public-network probe; never fetch private holdings in acceptance tests."""

from app.infrastructure.yahoo_history import lookup

if __name__ == "__main__":
    points = lookup("IUSQ.DE", "XETR", "EUR", "ETF")
    print(
        f"PASS: Yahoo IUSQ.DE history: {len(points)} daily closes, {min(points)} to {max(points)}"
    )
