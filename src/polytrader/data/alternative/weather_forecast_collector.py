"""
Weather Forecast Collector — NWP Ensemble Data for Weather Trading Strategy.

Fetches GFS (31 members) and ECMWF IFS (51 members) ensemble forecasts
from the Open-Meteo Ensemble API and stores them in the database.

Designed to run as a periodic task (every 60 minutes) that:
1. Discovers active weather markets via Gamma API (tag_slug=weather)
2. Parses each market's city, date, and temperature buckets
3. Fetches ensemble forecasts from Open-Meteo
4. Computes bucket probabilities from member distributions
5. Stores results in weather_ensemble_forecasts table

Open-Meteo API is free, no key required. Rate limit: ~2 req/s recommended.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Any, Optional

import httpx
from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.rate_limiter import get_rate_limiter

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GAMMA_API_URL = "https://gamma-api.polymarket.com"
OPEN_METEO_ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"

# When fetching both models together, member keys get model-specific suffixes
GFS_MEMBER_SUFFIX = "_ncep_gefs025"
ECMWF_MEMBER_SUFFIX = "_ecmwf_ifs025_ensemble"

# Model availability lag from initialization time
# GFS: available ~5h after init, ECMWF IFS: available ~7h after init
MODEL_AVAILABILITY_LAG_HOURS = {
    "gfs": 5.0,
    "ecmwf_ifs": 7.0,
}


class NWPModel(Enum):
    """Numerical Weather Prediction model identifiers."""
    GFS = "gfs"
    ECMWF_IFS = "ecmwf_ifs"


# Open-Meteo API model parameter names
OPEN_METEO_MODEL_PARAMS = {
    NWPModel.GFS: "gfs025",
    NWPModel.ECMWF_IFS: "ecmwf_ifs025",
}


# City → station ID mapping (ICAO codes for weather station verification)
CITY_STATION_MAP: dict[str, str] = {
    "new york city": "KLGA", "new york": "KLGA", "nyc": "KLGA",
    "chicago": "KORD",
    "miami": "KMIA",
    "austin": "KAUS",
    "los angeles": "KLAX",
    "london": "EGLC",
    "seoul": "RKSI",
    "denver": "KDEN",
    "san francisco": "KSFO",
    "dallas": "KDAL",
    "houston": "KIAH",
    "atlanta": "KATL",
    "phoenix": "KPHX",
    "seattle": "KSEA",
    "boston": "KBOS",
    "paris": "LFPG",
    "sao paulo": "SBGR",
    "buenos aires": "SAEZ",
    "toronto": "CYYZ",
    "lucknow": "VILK",
    "ankara": "LTAC",
    "munich": "EDDM",
    "minneapolis": "KMSP",
    "washington": "KDCA",
    "wellington": "NZWN",
    "tokyo": "RJTT",
    "tel aviv": "LLBG",
}

# Station → geographic coordinates for Open-Meteo API
STATION_COORDINATES: dict[str, tuple[float, float]] = {
    "KLGA": (40.77, -73.87),
    "KORD": (41.98, -87.90),
    "KMIA": (25.79, -80.29),
    "KAUS": (30.19, -97.67),
    "KLAX": (33.94, -118.41),
    "EGLC": (51.50, 0.05),
    "RKSI": (37.46, 126.44),
    "KDEN": (39.86, -104.67),
    "KSFO": (37.62, -122.38),
    "KDAL": (32.85, -96.85),
    "KIAH": (29.97, -95.34),
    "KATL": (33.64, -84.43),
    "KPHX": (33.43, -112.01),
    "KSEA": (47.45, -122.31),
    "KBOS": (42.36, -71.01),
    "LFPG": (48.86, 2.35),
    "SBGR": (-23.55, -46.63),
    "SAEZ": (-34.60, -58.38),
    "CYYZ": (43.65, -79.38),
    "VILK": (26.85, 80.95),
    "LTAC": (39.93, 32.86),
    "EDDM": (48.14, 11.58),
    "KMSP": (44.88, -93.23),
    "KDCA": (38.85, -77.04),
    "NZWN": (-41.33, 174.81),
    "RJTT": (35.55, 139.78),
    "LLBG": (32.01, 34.88),
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class EnsembleForecast:
    """Forecast from a single NWP model for one market."""
    model: NWPModel
    station_id: str
    init_time: datetime          # Model initialization time (UTC)
    valid_time: datetime         # Target forecast period start (UTC)
    forecast_date: date          # Target date
    members_f: list[float]       # Per-member daily max temperatures in Fahrenheit
    mean_f: float                # Ensemble mean
    std_f: float                 # Ensemble standard deviation
    member_count: int


@dataclass
class WeatherMarketInfo:
    """Parsed information about a weather market event."""
    event_id: str
    event_title: str
    city: str
    station_id: str
    target_date: date
    unit: str                    # "F" or "C"
    buckets: list[MarketBucket]


@dataclass
class MarketBucket:
    """One temperature bucket from a binary market."""
    market_id: str
    question: str
    lower_bound: float           # In the market's native unit (F or C)
    upper_bound: float           # In the market's native unit
    yes_price: float             # Current market probability


# ---------------------------------------------------------------------------
# Temperature conversion
# ---------------------------------------------------------------------------

def celsius_to_fahrenheit(temp_c: float) -> float:
    """Convert Celsius to Fahrenheit. No rounding — preserve precision."""
    return temp_c * 9.0 / 5.0 + 32.0


def fahrenheit_to_celsius(temp_f: float) -> float:
    """Convert Fahrenheit to Celsius. No rounding — preserve precision."""
    return (temp_f - 32.0) * 5.0 / 9.0


# ---------------------------------------------------------------------------
# Market parsing (from Gamma API events)
# ---------------------------------------------------------------------------

def _extract_city_from_title(title: str) -> Optional[str]:
    """Extract city from event/market title.

    Handles both formats:
    - Event: "Highest temperature in Paris on March 8?"
    - Market: "Will the highest temperature in Chicago be between 44-45°F on March 8?"
    """
    # Format 1: "temperature in {city} on" (event titles)
    match = re.search(r'(?:temperature|temp)\s+in\s+(.+?)\s+on\s+', title, re.IGNORECASE)
    if match:
        city = match.group(1).strip()
        # If captured too much (market question format), trim at "be"
        if " be " in city.lower():
            city = city[:city.lower().index(" be ")].strip()
        return city
    # Format 2: "in {city} on {month}" (fallback)
    match = re.search(r'in\s+(.+?)\s+on\s+\w+\s+\d', title, re.IGNORECASE)
    if match:
        city = match.group(1).strip()
        if " be " in city.lower():
            city = city[:city.lower().index(" be ")].strip()
        return city
    return None


def _extract_date_from_title(title: str) -> Optional[date]:
    """Extract date from event title."""
    months = {
        "january": 1, "february": 2, "march": 3, "april": 4,
        "may": 5, "june": 6, "july": 7, "august": 8,
        "september": 9, "october": 10, "november": 11, "december": 12,
    }
    for month_name, month_num in months.items():
        pattern = rf'{month_name}\s+(\d{{1,2}})(?:\s*,?\s*(\d{{4}}))?'
        match = re.search(pattern, title.lower())
        if match:
            day = int(match.group(1))
            year = int(match.group(2)) if match.group(2) else datetime.now(timezone.utc).year
            try:
                return date(year, month_num, day)
            except ValueError:
                continue
    return None


def _detect_unit(question: str) -> str:
    """Detect if a market question uses Fahrenheit or Celsius."""
    if "°F" in question or "°f" in question or re.search(r'\d+\s*F\b', question):
        return "F"
    if "°C" in question or "°c" in question or re.search(r'\d+\s*C\b', question):
        return "C"
    return "F"


def _parse_bucket_bounds(question: str, unit: str) -> Optional[tuple[float, float]]:
    """Parse temperature bounds from a binary market question.

    Returns (lower_bound, upper_bound) in the market's native unit.
    Upper bound uses +0.99 convention for inclusive ranges.
    """
    u = "°?" + unit

    # "X°U or below" / "X°U or lower"
    match = re.search(rf'(\d+){u}\s+or\s+(?:below|lower)', question, re.IGNORECASE)
    if match:
        val = float(match.group(1))
        return (float('-inf'), val + 0.99)

    # "X°U or higher" / "X°U or above" / "X°U or more"
    match = re.search(rf'(\d+){u}\s+or\s+(?:higher|above|more)', question, re.IGNORECASE)
    if match:
        val = float(match.group(1))
        return (val, float('inf'))

    # "between X-Y°U" / "between X and Y°U"
    match = re.search(rf'between\s+(\d+)\s*[-–]\s*(\d+){u}', question, re.IGNORECASE)
    if match:
        lower = float(match.group(1))
        upper = float(match.group(2))
        return (lower, upper + 0.99)

    # Single degree: "be X°U on" (neither "or below" nor "or higher")
    match = re.search(rf'be\s+(\d+){u}\s+on\s', question, re.IGNORECASE)
    if match:
        val = float(match.group(1))
        return (val, val + 0.99)

    return None


def parse_weather_events(events: list[dict[str, Any]]) -> list[WeatherMarketInfo]:
    """Parse Gamma API events into WeatherMarketInfo objects.

    Only processes daily high temperature events (skips precipitation, etc.).
    """
    results: list[WeatherMarketInfo] = []

    for event in events:
        title = event.get("title", "")
        event_id = str(event.get("id", ""))

        # Only process daily temperature events
        if "highest temperature" not in title.lower() and "daily high" not in title.lower():
            continue

        city = _extract_city_from_title(title)
        target_date = _extract_date_from_title(title)

        if not city or not target_date:
            logger.debug("weather_event_skip_unparseable", title=title)
            continue

        # Skip past dates
        today = datetime.now(timezone.utc).date()
        if target_date < today:
            continue

        # Map city to station
        city_lower = city.lower()
        station_id = CITY_STATION_MAP.get(city_lower)
        if not station_id:
            logger.warning("weather_unknown_city", city=city, title=title)
            continue

        markets = event.get("markets", [])
        if not markets:
            continue

        # Detect unit from first market
        first_q = markets[0].get("question", "")
        unit = _detect_unit(first_q)

        buckets: list[MarketBucket] = []
        for m in markets:
            q = m.get("question", "")
            bounds = _parse_bucket_bounds(q, unit)
            if not bounds:
                logger.debug("weather_unparseable_bucket", question=q)
                continue

            # Extract Yes price from outcomePrices
            prices_raw = m.get("outcomePrices", [])
            if isinstance(prices_raw, str):
                try:
                    prices_raw = json.loads(prices_raw)
                except json.JSONDecodeError:
                    prices_raw = []

            yes_price = 0.0
            if prices_raw and len(prices_raw) >= 1:
                try:
                    yes_price = float(prices_raw[0])
                except (ValueError, TypeError):
                    yes_price = 0.0

            buckets.append(MarketBucket(
                market_id=str(m.get("id", "")),
                question=q,
                lower_bound=bounds[0],
                upper_bound=bounds[1],
                yes_price=yes_price,
            ))

        if buckets:
            buckets.sort(key=lambda b: b.lower_bound)
            results.append(WeatherMarketInfo(
                event_id=event_id,
                event_title=title,
                city=city,
                station_id=station_id,
                target_date=target_date,
                unit=unit,
                buckets=buckets,
            ))

    logger.info("weather_events_parsed", total_events=len(events), parsed=len(results))
    return results


# ---------------------------------------------------------------------------
# Ensemble forecast fetching
# ---------------------------------------------------------------------------

class WeatherForecastCollector:
    """Collects NWP ensemble forecasts for active weather markets.

    Uses Open-Meteo Ensemble API (free, no key required).
    Stores forecasts in weather_ensemble_forecasts table.

    Usage:
        collector = WeatherForecastCollector(database)
        count = collector.collect_forecasts_for_active_markets()
    """

    def __init__(self, database: Any) -> None:
        """Initialize collector.

        Args:
            database: Database instance (from get_database()).
        """
        self.database = database
        self.rate_limiter = get_rate_limiter("open_meteo", rate=2.0, capacity=5)
        self._http_client: Optional[httpx.Client] = None
        logger.info("weather_forecast_collector_initialized")

    @property
    def http_client(self) -> httpx.Client:
        """Lazy-initialize httpx client."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.Client(timeout=30.0)
        return self._http_client

    def close(self) -> None:
        """Close HTTP client."""
        if self._http_client is not None and not self._http_client.is_closed:
            self._http_client.close()
            self._http_client = None

    # ----- Public API -----

    def collect_forecasts_for_active_markets(self) -> int:
        """Discover active weather markets and fetch ensemble forecasts.

        This is the main scheduler entry point, designed to run every 60 minutes.

        Returns:
            Number of forecast rows inserted/updated.
        """
        logger.info("weather_collection_started")
        count = 0

        try:
            # Step 1: Discover active weather events from Gamma API
            weather_markets = self._discover_weather_markets()
            if not weather_markets:
                logger.info("weather_collection_no_markets")
                return 0

            logger.info("weather_markets_discovered", count=len(weather_markets))

            # Step 2: For each market, fetch ensemble forecasts and store
            for market_info in weather_markets:
                try:
                    inserted = self._collect_for_market(market_info)
                    count += inserted
                except Exception as e:
                    logger.error(
                        "weather_collection_market_error",
                        city=market_info.city,
                        event_id=market_info.event_id,
                        error=str(e),
                    )

            logger.info("weather_collection_completed", forecasts_stored=count)
            return count

        except Exception as e:
            logger.error("weather_collection_failed", error=str(e), exc_info=True)
            return count

    def fetch_ensemble_forecast(
        self,
        lat: float,
        lon: float,
        model: NWPModel,
        target_date: date,
    ) -> Optional[EnsembleForecast]:
        """Fetch ensemble forecast for one model at one location.

        Args:
            lat: Latitude.
            lon: Longitude.
            model: NWP model to query.
            target_date: Date to get daily max temperature forecast for.

        Returns:
            EnsembleForecast or None on failure.
        """
        station_id = ""
        # Find station by coordinates (reverse lookup)
        for sid, (slat, slon) in STATION_COORDINATES.items():
            if abs(slat - lat) < 0.1 and abs(slon - lon) < 0.1:
                station_id = sid
                break

        model_param = OPEN_METEO_MODEL_PARAMS[model]
        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m",
            "models": model_param,
            "forecast_days": 10,
            "timezone": "UTC",
        }

        self.rate_limiter.acquire(tokens=1, blocking=True)

        try:
            response = self.http_client.get(OPEN_METEO_ENSEMBLE_URL, params=params)
            if response.status_code != 200:
                logger.warning(
                    "open_meteo_api_error",
                    status=response.status_code,
                    model=model.value,
                    lat=lat,
                    lon=lon,
                )
                return None
            data = response.json()
        except Exception as e:
            logger.warning("open_meteo_request_failed", error=str(e), model=model.value)
            return None

        return self._parse_single_model_response(data, model, station_id, target_date)

    def fetch_all_models(
        self,
        station_id: str,
        target_date: date,
    ) -> dict[NWPModel, EnsembleForecast]:
        """Fetch forecasts from all models for a station in one API call.

        Open-Meteo supports multiple models in a single request, which
        reduces API calls but produces model-suffixed keys.

        Args:
            station_id: ICAO station identifier.
            target_date: Date to get daily max temperature forecast for.

        Returns:
            Dict mapping model to EnsembleForecast.
        """
        coords = STATION_COORDINATES.get(station_id)
        if not coords:
            logger.warning("unknown_station_coords", station_id=station_id)
            return {}

        lat, lon = coords
        all_models = ",".join(OPEN_METEO_MODEL_PARAMS[m] for m in NWPModel)

        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m",
            "models": all_models,
            "forecast_days": 10,
            "timezone": "UTC",
        }

        self.rate_limiter.acquire(tokens=1, blocking=True)

        try:
            response = self.http_client.get(OPEN_METEO_ENSEMBLE_URL, params=params)
            if response.status_code != 200:
                logger.warning(
                    "open_meteo_multi_model_error",
                    status=response.status_code,
                    station=station_id,
                )
                return {}
            data = response.json()
        except Exception as e:
            logger.warning(
                "open_meteo_multi_model_failed",
                error=str(e),
                station=station_id,
            )
            return {}

        return self._parse_multi_model_response(data, station_id, target_date)

    @staticmethod
    def compute_bucket_probabilities(
        members_f: list[float],
        buckets: list[MarketBucket],
        market_unit: str,
    ) -> dict[str, float]:
        """Compute probability for each temperature bucket from ensemble members.

        Converts bucket bounds to Fahrenheit if needed, then counts members
        falling in each range.

        Args:
            members_f: Ensemble member daily max temperatures in Fahrenheit.
            buckets: Market bucket definitions.
            market_unit: "F" or "C" — the unit of bucket boundaries.

        Returns:
            Dict mapping bucket label (market_id) to probability.
        """
        if not members_f:
            return {}

        n = len(members_f)
        probs: dict[str, float] = {}

        for bucket in buckets:
            # Convert bucket bounds to Fahrenheit for comparison
            if market_unit == "C":
                lower_f = celsius_to_fahrenheit(bucket.lower_bound) if math.isfinite(bucket.lower_bound) else float('-inf')
                upper_f = celsius_to_fahrenheit(bucket.upper_bound) if math.isfinite(bucket.upper_bound) else float('inf')
            else:
                lower_f = bucket.lower_bound
                upper_f = bucket.upper_bound

            count = sum(1 for m in members_f if lower_f <= m <= upper_f)
            probs[bucket.market_id] = count / n

        # Normalize to sum=1.0 (members should fall in exactly one bucket,
        # but floating-point boundary issues can cause slight discrepancies)
        total = sum(probs.values())
        if total > 0 and abs(total - 1.0) > 0.001:
            for k in probs:
                probs[k] /= total

        return probs

    # ----- Private methods -----

    def _discover_weather_markets(self) -> list[WeatherMarketInfo]:
        """Query Gamma API for active weather events."""
        all_events: list[dict] = []
        offset = 0
        limit = 100

        while True:
            self.rate_limiter.acquire(tokens=1, blocking=True)
            try:
                response = self.http_client.get(
                    f"{GAMMA_API_URL}/events",
                    params={
                        "tag_slug": "weather",
                        "active": "true",
                        "closed": "false",
                        "limit": limit,
                        "offset": offset,
                    },
                )
                if response.status_code != 200:
                    logger.warning("gamma_weather_events_error", status=response.status_code)
                    break

                events = response.json()
                if not events:
                    break

                all_events.extend(events)
                if len(events) < limit:
                    break
                offset += limit

            except Exception as e:
                logger.error("gamma_weather_discovery_failed", error=str(e))
                break

        return parse_weather_events(all_events)

    def _collect_for_market(self, market_info: WeatherMarketInfo) -> int:
        """Fetch and store ensemble forecasts for one weather market.

        Returns number of rows inserted.
        """
        forecasts = self.fetch_all_models(
            station_id=market_info.station_id,
            target_date=market_info.target_date,
        )

        if not forecasts:
            logger.debug(
                "weather_no_forecasts",
                city=market_info.city,
                station=market_info.station_id,
            )
            return 0

        count = 0
        for model, forecast in forecasts.items():
            bucket_probs = self.compute_bucket_probabilities(
                members_f=forecast.members_f,
                buckets=market_info.buckets,
                market_unit=market_info.unit,
            )

            # Store one row per market bucket per model
            # Actually, store one row per model per event (all buckets in JSONB)
            for bucket in market_info.buckets:
                stored = self._store_forecast(
                    market_id=bucket.market_id,
                    station_id=market_info.station_id,
                    model=model,
                    forecast=forecast,
                    bucket_probs=bucket_probs,
                )
                if stored:
                    count += 1

        return count

    def _store_forecast(
        self,
        market_id: str,
        station_id: str,
        model: NWPModel,
        forecast: EnsembleForecast,
        bucket_probs: dict[str, float],
    ) -> bool:
        """Insert or update forecast row in database.

        Uses ON CONFLICT to upsert on (market_id, model, init_time).

        Returns True if row was written.
        """
        try:
            with self.database.session() as session:
                session.execute(
                    text("""
                        INSERT INTO weather_ensemble_forecasts (
                            market_id, station_id, model, init_time, valid_time,
                            forecast_date, temperature_mean_f, temperature_std_f,
                            temperature_members_f, bucket_probabilities,
                            member_count, fetch_timestamp
                        ) VALUES (
                            :market_id, :station_id, :model, :init_time, :valid_time,
                            :forecast_date, :temperature_mean_f, :temperature_std_f,
                            :temperature_members_f, :bucket_probabilities,
                            :member_count, NOW()
                        )
                        ON CONFLICT (market_id, model, init_time)
                        DO UPDATE SET
                            temperature_mean_f = EXCLUDED.temperature_mean_f,
                            temperature_std_f = EXCLUDED.temperature_std_f,
                            temperature_members_f = EXCLUDED.temperature_members_f,
                            bucket_probabilities = EXCLUDED.bucket_probabilities,
                            member_count = EXCLUDED.member_count,
                            fetch_timestamp = NOW()
                    """),
                    {
                        "market_id": market_id,
                        "station_id": station_id,
                        "model": model.value,
                        "init_time": forecast.init_time,
                        "valid_time": forecast.valid_time,
                        "forecast_date": forecast.forecast_date,
                        "temperature_mean_f": forecast.mean_f,
                        "temperature_std_f": forecast.std_f,
                        "temperature_members_f": forecast.members_f,
                        "bucket_probabilities": json.dumps(bucket_probs),
                        "member_count": forecast.member_count,
                    },
                )
                session.commit()
                return True

        except Exception as e:
            logger.error(
                "weather_forecast_store_error",
                market_id=market_id[:16],
                model=model.value,
                error=str(e),
            )
            return False

    def _parse_single_model_response(
        self,
        data: dict,
        model: NWPModel,
        station_id: str,
        target_date: date,
    ) -> Optional[EnsembleForecast]:
        """Parse Open-Meteo response for a single-model request."""
        hourly = data.get("hourly", {})
        timestamps = hourly.get("time", [])
        if not timestamps:
            return None

        day_indices = self._find_daytime_indices(timestamps, target_date)
        if not day_indices:
            return None

        # Single model: keys are temperature_2m_memberNN (no suffix)
        members_c = self._extract_members(hourly, day_indices, suffix="")
        if not members_c:
            return None

        members_f = [celsius_to_fahrenheit(t) for t in members_c]
        mean_f = statistics.mean(members_f)
        std_f = statistics.stdev(members_f) if len(members_f) > 1 else 0.0

        return EnsembleForecast(
            model=model,
            station_id=station_id,
            init_time=self._estimate_init_time(model),
            valid_time=datetime(target_date.year, target_date.month, target_date.day, 12, 0, tzinfo=timezone.utc),
            forecast_date=target_date,
            members_f=members_f,
            mean_f=mean_f,
            std_f=std_f,
            member_count=len(members_f),
        )

    def _parse_multi_model_response(
        self,
        data: dict,
        station_id: str,
        target_date: date,
    ) -> dict[NWPModel, EnsembleForecast]:
        """Parse Open-Meteo response for a multi-model request.

        When fetching both GFS and ECMWF in one call, member keys get
        model-specific suffixes:
        - GFS: temperature_2m_member01_ncep_gefs025
        - ECMWF: temperature_2m_member01_ecmwf_ifs025_ensemble
        """
        hourly = data.get("hourly", {})
        timestamps = hourly.get("time", [])
        if not timestamps:
            return {}

        day_indices = self._find_daytime_indices(timestamps, target_date)
        if not day_indices:
            logger.debug("weather_no_daytime_data", date=target_date.isoformat(), station=station_id)
            return {}

        results: dict[NWPModel, EnsembleForecast] = {}

        model_configs = [
            (NWPModel.GFS, GFS_MEMBER_SUFFIX, 30),
            (NWPModel.ECMWF_IFS, ECMWF_MEMBER_SUFFIX, 50),
        ]

        for model, suffix, max_members in model_configs:
            members_c = self._extract_members(hourly, day_indices, suffix=suffix, max_members=max_members)
            if not members_c:
                logger.debug("weather_no_members", model=model.value, station=station_id)
                continue

            members_f = [celsius_to_fahrenheit(t) for t in members_c]
            mean_f = statistics.mean(members_f)
            std_f = statistics.stdev(members_f) if len(members_f) > 1 else 0.0

            results[model] = EnsembleForecast(
                model=model,
                station_id=station_id,
                init_time=self._estimate_init_time(model),
                valid_time=datetime(
                    target_date.year, target_date.month, target_date.day,
                    12, 0, tzinfo=timezone.utc,
                ),
                forecast_date=target_date,
                members_f=members_f,
                mean_f=mean_f,
                std_f=std_f,
                member_count=len(members_f),
            )

        return results

    @staticmethod
    def _find_daytime_indices(timestamps: list[str], target_date: date) -> list[int]:
        """Find indices for daytime hours (06:00-23:00) on target date."""
        target_str = target_date.isoformat()
        indices: list[int] = []
        for i, ts in enumerate(timestamps):
            if ts.startswith(target_str):
                hour = int(ts[11:13]) if len(ts) >= 13 else 0
                if 6 <= hour <= 23:
                    indices.append(i)
        return indices

    @staticmethod
    def _extract_members(
        hourly: dict,
        day_indices: list[int],
        suffix: str = "",
        max_members: int = 51,
    ) -> list[float]:
        """Extract daily max temperature per ensemble member (in Celsius).

        Args:
            hourly: Open-Meteo hourly data dict.
            day_indices: Indices for daytime hours.
            suffix: Model suffix for member keys (empty for single-model).
            max_members: Maximum number of perturbed members to look for.

        Returns:
            List of daily max temperatures in Celsius, one per member.
        """
        members: list[float] = []

        # Perturbed members: temperature_2m_member01{suffix} through temperature_2m_memberNN{suffix}
        for num in range(1, max_members + 1):
            key = f"temperature_2m_member{num:02d}{suffix}"
            values = hourly.get(key, [])
            if not values:
                break  # No more members
            day_values = [
                values[i] for i in day_indices
                if i < len(values) and values[i] is not None
            ]
            if day_values:
                members.append(max(day_values))

        # Control run: temperature_2m{suffix}
        ctrl_key = f"temperature_2m{suffix}"
        ctrl_values = hourly.get(ctrl_key, [])
        if ctrl_values:
            ctrl_day = [
                ctrl_values[i] for i in day_indices
                if i < len(ctrl_values) and ctrl_values[i] is not None
            ]
            if ctrl_day:
                members.append(max(ctrl_day))

        return members

    @staticmethod
    def _estimate_init_time(model: NWPModel) -> datetime:
        """Estimate the most recent model initialization time.

        NWP models run at fixed UTC hours:
        - GFS: 00Z, 06Z, 12Z, 18Z
        - ECMWF IFS: 00Z, 12Z

        We pick the most recent init time that should already be available
        (accounting for processing lag).
        """
        now = datetime.now(timezone.utc)
        lag_hours = MODEL_AVAILABILITY_LAG_HOURS.get(model.value, 6.0)
        available_before = now - timedelta(hours=lag_hours)

        if model == NWPModel.GFS:
            init_hours = [18, 12, 6, 0]
        else:
            init_hours = [12, 0]

        # Walk backwards through today and yesterday
        for day_offset in range(2):
            check_date = available_before.date() - timedelta(days=day_offset)
            for h in init_hours:
                init_time = datetime(
                    check_date.year, check_date.month, check_date.day,
                    h, 0, tzinfo=timezone.utc,
                )
                if init_time <= available_before:
                    return init_time

        # Fallback: 24 hours ago at 00Z
        yesterday = now - timedelta(days=1)
        return datetime(
            yesterday.year, yesterday.month, yesterday.day,
            0, 0, tzinfo=timezone.utc,
        )
