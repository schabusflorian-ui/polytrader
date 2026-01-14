"""Data import utilities for PolyTrader."""

import csv
import random
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from pathlib import Path

from polytrader.core import Market, MarketStatus, Quote


def load_quotes_from_csv(
    filepath: str | Path,
    market_id: str,
    timestamp_col: str = "timestamp",
    bid_col: str = "bid",
    ask_col: str = "ask",
    last_col: str = "last",
    timestamp_format: str | None = None,
) -> list[Quote]:
    """Load quotes from a CSV file.

    Args:
        filepath: Path to CSV file.
        market_id: Market ID to assign to quotes.
        timestamp_col: Column name for timestamp.
        bid_col: Column name for bid price.
        ask_col: Column name for ask price.
        last_col: Column name for last price.
        timestamp_format: Format string for parsing timestamps.
            If None, tries ISO format first, then common formats.

    Returns:
        List of Quote objects sorted by timestamp.

    Raises:
        FileNotFoundError: If CSV file doesn't exist.
        ValueError: If CSV parsing fails.
    """
    quotes: list[Quote] = []
    path = Path(filepath)

    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {filepath}")

    with open(path, newline="") as f:
        reader = csv.DictReader(f)

        for row_num, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
            try:
                # Parse timestamp
                ts_str = row.get(timestamp_col, "").strip()
                if not ts_str:
                    continue

                timestamp = _parse_timestamp(ts_str, timestamp_format)

                # Parse prices (allow empty/missing)
                bid = _parse_decimal(row.get(bid_col))
                ask = _parse_decimal(row.get(ask_col))
                last = _parse_decimal(row.get(last_col))

                # Skip if no price data
                if bid is None and ask is None and last is None:
                    continue

                quote = Quote(
                    market_id=market_id,
                    timestamp=timestamp,
                    bid=bid,
                    ask=ask,
                    last=last,
                )
                quotes.append(quote)

            except Exception as e:
                raise ValueError(f"Error parsing row {row_num}: {e}") from e

    return sorted(quotes, key=lambda q: q.timestamp)


def _parse_timestamp(ts_str: str, format: str | None = None) -> datetime:
    """Parse timestamp string to datetime."""
    if format:
        dt = datetime.strptime(ts_str, format)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt

    # Try common formats
    formats = [
        "%Y-%m-%dT%H:%M:%S%z",  # ISO with timezone
        "%Y-%m-%dT%H:%M:%SZ",   # ISO with Z
        "%Y-%m-%dT%H:%M:%S",    # ISO without timezone
        "%Y-%m-%d %H:%M:%S",    # Common format
        "%Y-%m-%d",             # Date only
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(ts_str.replace("Z", "+00:00") if "Z" in ts_str else ts_str, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt
        except ValueError:
            continue

    # Try fromisoformat as last resort
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError:
        pass

    raise ValueError(f"Could not parse timestamp: {ts_str}")


def _parse_decimal(value: str | None) -> Decimal | None:
    """Parse string to Decimal, returning None for empty/invalid."""
    if not value or not value.strip():
        return None
    try:
        return Decimal(value.strip())
    except Exception:
        return None


def generate_sample_data(
    market_id: str,
    days: int = 30,
    interval_hours: int = 1,
    start_price: Decimal = Decimal("0.5"),
    volatility: Decimal = Decimal("0.02"),
    seed: int | None = None,
) -> tuple[Market, list[Quote]]:
    """Generate sample market data for testing.

    Uses a random walk with mean reversion to simulate realistic
    prediction market price behavior.

    Args:
        market_id: Market identifier.
        days: Number of days of data to generate.
        interval_hours: Hours between data points.
        start_price: Starting price (0-1).
        volatility: Price volatility per period.
        seed: Random seed for reproducibility.

    Returns:
        Tuple of (Market, list[Quote]).
    """
    if seed is not None:
        random.seed(seed)

    market = Market(
        id=market_id,
        exchange="sample",
        question=f"Sample market: {market_id}",
        description="Generated sample data for testing",
        status=MarketStatus.OPEN,
    )

    quotes: list[Quote] = []
    base_time = datetime.now(UTC) - timedelta(days=days)
    price = start_price

    num_points = (days * 24) // interval_hours

    for i in range(num_points):
        # Random walk with mean reversion to 0.5
        change = Decimal(str(random.gauss(0, float(volatility))))
        mean_reversion = (Decimal("0.5") - price) * Decimal("0.02")
        price = price + change + mean_reversion

        # Clamp to valid range
        price = max(Decimal("0.01"), min(Decimal("0.99"), price))

        # Add spread
        spread = Decimal("0.01")
        bid = price - spread / 2
        ask = price + spread / 2

        quote = Quote(
            market_id=market_id,
            timestamp=base_time + timedelta(hours=i * interval_hours),
            bid=bid.quantize(Decimal("0.0001")),
            ask=ask.quantize(Decimal("0.0001")),
            last=price.quantize(Decimal("0.0001")),
        )
        quotes.append(quote)

    return market, quotes


def export_quotes_to_csv(
    quotes: list[Quote],
    filepath: str | Path,
) -> None:
    """Export quotes to CSV file.

    Args:
        quotes: List of quotes to export.
        filepath: Output file path.
    """
    path = Path(filepath)

    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "market_id", "bid", "ask", "last", "volume_24h"])

        for quote in sorted(quotes, key=lambda q: q.timestamp):
            writer.writerow([
                quote.timestamp.isoformat(),
                quote.market_id,
                str(quote.bid) if quote.bid else "",
                str(quote.ask) if quote.ask else "",
                str(quote.last) if quote.last else "",
                str(quote.volume_24h),
            ])
