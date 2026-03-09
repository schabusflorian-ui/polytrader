"""
Weather Market Parser — Maps Polymarket markets to weather forecast parameters.

Parses market question text to extract:
- City name → station ID (ICAO code)
- Target date
- Temperature unit (F/C)
- Bucket boundaries

This parser is inherently fragile (depends on Polymarket question text format).
We use extensive logging and graceful None returns on parse failure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.weather_forecast_collector import (
    CITY_STATION_MAP,
    STATION_COORDINATES,
    MarketBucket,
    WeatherMarketInfo,
    _detect_unit,
    _extract_city_from_title,
    _extract_date_from_title,
    _parse_bucket_bounds,
)

logger = get_logger(__name__)


def parse_market(market: Market) -> Optional[WeatherMarketInfo]:
    """Parse a single Polymarket market into weather forecast parameters.

    This handles individual binary markets (one bucket of a daily temp event).
    For the full event-level parsing, use parse_weather_events() from the collector.

    Args:
        market: Polymarket market object.

    Returns:
        WeatherMarketInfo with a single bucket, or None if not a weather market.
    """
    question = market.question or ""

    # Quick gate: must mention temperature
    if "temperature" not in question.lower() and "temp" not in question.lower():
        return None

    city = _extract_city_from_title(question)
    target_date = _extract_date_from_title(question)

    if not city or not target_date:
        logger.debug(
            "weather_parse_fail",
            market_id=market.id[:16] if market.id else "unknown",
            reason="no_city_or_date",
        )
        return None

    city_lower = city.lower()
    station_id = CITY_STATION_MAP.get(city_lower)
    if not station_id:
        logger.debug("weather_parse_unknown_city", city=city)
        return None

    unit = _detect_unit(question)
    bounds = _parse_bucket_bounds(question, unit)
    if not bounds:
        logger.debug("weather_parse_no_bounds", question=question[:80])
        return None

    bucket = MarketBucket(
        market_id=market.id,
        question=question,
        lower_bound=bounds[0],
        upper_bound=bounds[1],
        yes_price=0.0,  # Will be filled by strategy from market data
    )

    return WeatherMarketInfo(
        event_id="",  # Not available from single market
        event_title=question,
        city=city,
        station_id=station_id,
        target_date=target_date,
        unit=unit,
        buckets=[bucket],
    )


def is_weather_market(market: Market) -> bool:
    """Quick check if a market is a weather temperature market.

    Args:
        market: Polymarket market object.

    Returns:
        True if this appears to be a daily temperature market.
    """
    question = (market.question or "").lower()
    category = (market.category or "").lower()

    if category == "weather":
        return True

    # Check question text
    return (
        "highest temperature" in question
        or "daily high" in question
        or ("temperature" in question and ("°f" in question or "°c" in question))
    )


def get_station_coordinates(station_id: str) -> Optional[tuple[float, float]]:
    """Get latitude, longitude for a station.

    Args:
        station_id: ICAO station code.

    Returns:
        (lat, lon) tuple or None.
    """
    return STATION_COORDINATES.get(station_id)
