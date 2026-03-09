"""
Weather Forecast Alpha — Phase 0 Data Study

Standalone research script to assess whether NWP ensemble forecasts provide
actionable alpha over Polymarket weather market prices.

Key finding from market exploration:
  - Weather markets are EVENTS with ~9 binary (Yes/No) markets per city/date
  - Event title: "Highest temperature in {City} on {Date}?"
  - Each market: "Will the highest temperature in {City} be {bucket} on {Date}?"
  - Bucket formats: "X°F or below", "between X-Y°F", "X°F or higher"
  - Also Celsius for international cities: "X°C", "X°C or below"
  - The "Yes" price across all buckets = market's probability distribution

GO/NO-GO decision gate:
  - If average |model_probability - market_price| < 5%, STOP.

Usage:
    python scripts/analysis/weather_alpha_data_study.py

Output:
    reports/analysis/weather_alpha_data_study.md
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx

# Add project root to path
project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GAMMA_API_URL = "https://gamma-api.polymarket.com"
OPEN_METEO_ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
OPEN_METEO_MODELS = "gfs025,ecmwf_ifs025"

# When fetching both models together, keys are suffixed with model identifier
GFS_MEMBER_SUFFIX = "_ncep_gefs025"
ECMWF_MEMBER_SUFFIX = "_ecmwf_ifs025_ensemble"

# City-to-coordinate mapping (extend as we discover more cities)
CITY_COORDS: dict[str, tuple[float, float]] = {
    "new york city": (40.78, -73.97),
    "new york": (40.78, -73.97),
    "nyc": (40.78, -73.97),
    "chicago": (41.98, -87.90),
    "miami": (25.79, -80.29),
    "austin": (30.19, -97.67),
    "los angeles": (33.94, -118.41),
    "london": (51.47, -0.46),
    "seoul": (37.56, 126.79),
    "denver": (39.86, -104.67),
    "san francisco": (37.62, -122.38),
    "dallas": (32.90, -97.04),
    "houston": (29.97, -95.34),
    "atlanta": (33.64, -84.43),
    "phoenix": (33.43, -112.01),
    "seattle": (47.45, -122.31),
    "boston": (42.36, -71.01),
    "paris": (48.86, 2.35),
    "sao paulo": (-23.55, -46.63),
    "buenos aires": (-34.60, -58.38),
    "toronto": (43.65, -79.38),
    "lucknow": (26.85, 80.95),
    "ankara": (39.93, 32.86),
    "munich": (48.14, 11.58),
    "minneapolis": (44.88, -93.23),
    "washington": (38.85, -77.04),
}

MIN_EDGE_THRESHOLD = 0.05
REPORT_PATH = project_root / "reports" / "analysis" / "weather_alpha_data_study.md"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class TempBucket:
    """One temperature bucket from a binary market within an event."""
    market_id: str
    question: str
    outcome_name: str  # The bucket description
    yes_price: float   # Market probability for this bucket
    lower_bound: float  # Temperature lower bound
    upper_bound: float  # Temperature upper bound
    unit: str  # "F" or "C"
    volume: float
    liquidity: float


@dataclass
class DailyTempEvent:
    """A daily temperature event (group of binary markets for one city/date)."""
    event_title: str
    city: str
    target_date: Optional[date]
    unit: str  # "F" or "C"
    buckets: list[TempBucket]
    is_resolved: bool = False
    # Ensemble forecast data (filled after API call)
    gfs_members: list[float] = field(default_factory=list)  # In native unit
    ecmwf_members: list[float] = field(default_factory=list)
    all_members: list[float] = field(default_factory=list)


@dataclass
class BucketEdge:
    """Edge analysis for one bucket."""
    city: str
    bucket_label: str
    market_price: float
    gfs_prob: float
    ecmwf_prob: float
    combined_prob: float
    edge: float  # combined_prob - market_price
    abs_edge: float
    unit: str


# ---------------------------------------------------------------------------
# Market parsing
# ---------------------------------------------------------------------------

def extract_city_from_title(title: str) -> Optional[str]:
    """Extract city from event title like 'Highest temperature in Paris on March 8?'"""
    match = re.search(r'(?:temperature|temp)\s+in\s+(.+?)\s+on\s+', title, re.IGNORECASE)
    if match:
        return match.group(1).strip()

    match = re.search(r'in\s+(.+?)\s+on\s+\w+\s+\d', title, re.IGNORECASE)
    if match:
        return match.group(1).strip()

    return None


def extract_date_from_title(title: str) -> Optional[date]:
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


def detect_unit(question: str) -> str:
    """Detect if a market question uses Fahrenheit or Celsius."""
    if "°F" in question or "°f" in question or re.search(r'\d+\s*F\b', question):
        return "F"
    if "°C" in question or "°c" in question or re.search(r'\d+\s*C\b', question):
        return "C"
    return "F"  # Default to Fahrenheit


def parse_bucket_from_question(question: str, unit: str) -> Optional[tuple[float, float]]:
    """Parse temperature bounds from a binary market question.

    Examples:
      "Will the highest temperature in Seattle be 43°F or below on March 8?" -> (-inf, 43.99)
      "Will the highest temperature in Seattle be between 44-45°F on March 8?" -> (44, 45.99)
      "Will the highest temperature in Seattle be 54°F or higher on March 8?" -> (54, inf)
      "Will the highest temperature in Paris be 16°C on March 8?" -> (16, 16.99) [single degree]
      "Will the highest temperature in Paris be 14°C or below on March 8?" -> (-inf, 14.99)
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


def parse_daily_temp_events(events: list[dict]) -> list[DailyTempEvent]:
    """Parse Gamma API events into DailyTempEvent objects."""
    results = []

    for event in events:
        title = event.get("title", "")

        # Only process daily temperature events
        if "highest temperature" not in title.lower() and "daily high" not in title.lower():
            continue

        city = extract_city_from_title(title)
        target_date = extract_date_from_title(title)
        is_resolved = event.get("closed", False)

        if not city:
            logger.warning("unparseable_city", title=title)
            continue

        markets = event.get("markets", [])
        if not markets:
            continue

        # Detect unit from first market
        first_q = markets[0].get("question", "")
        unit = detect_unit(first_q)

        buckets = []
        for m in markets:
            q = m.get("question", "")
            bounds = parse_bucket_from_question(q, unit)
            if not bounds:
                logger.debug("unparseable_bucket", question=q)
                continue

            # Extract Yes price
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

            vol = float(m.get("volume", 0) or 0)
            liq = float(m.get("liquidity", 0) or 0)

            buckets.append(TempBucket(
                market_id=str(m.get("id", "")),
                question=q,
                outcome_name=q.split("be ")[-1].split(" on ")[0] if " be " in q else q,
                yes_price=yes_price,
                lower_bound=bounds[0],
                upper_bound=bounds[1],
                unit=unit,
                volume=vol,
                liquidity=liq,
            ))

        if buckets:
            # Sort by lower bound
            buckets.sort(key=lambda b: b.lower_bound)
            results.append(DailyTempEvent(
                event_title=title,
                city=city,
                target_date=target_date,
                unit=unit,
                buckets=buckets,
                is_resolved=is_resolved,
            ))

    return results


# ---------------------------------------------------------------------------
# Ensemble forecast fetching
# ---------------------------------------------------------------------------

def celsius_to_fahrenheit(temp_c: float) -> float:
    return temp_c * 9.0 / 5.0 + 32.0


def fetch_ensemble_for_event(
    event: DailyTempEvent,
    client: httpx.Client,
) -> bool:
    """Fetch GFS + ECMWF ensemble data and populate event.gfs_members/ecmwf_members.

    Returns True if data was fetched, False on failure.
    """
    city_lower = event.city.lower()
    if city_lower not in CITY_COORDS:
        logger.warning("unknown_city_coords", city=event.city)
        return False

    lat, lon = CITY_COORDS[city_lower]

    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "temperature_2m",
        "models": OPEN_METEO_MODELS,
        "forecast_days": 10,
        "timezone": "auto",
    }

    try:
        response = client.get(OPEN_METEO_ENSEMBLE_URL, params=params, timeout=30.0)
        if response.status_code != 200:
            logger.warning("open_meteo_error", status=response.status_code, city=event.city)
            return False
        data = response.json()
    except Exception as e:
        logger.warning("open_meteo_failed", error=str(e), city=event.city)
        return False

    hourly = data.get("hourly", {})
    timestamps = hourly.get("time", [])

    if not timestamps or not event.target_date:
        return False

    # Find daytime hours (06:00-23:00) for target date
    target_str = event.target_date.isoformat()
    day_indices = []
    for i, ts in enumerate(timestamps):
        if ts.startswith(target_str):
            hour = int(ts[11:13]) if len(ts) >= 13 else 0
            if 6 <= hour <= 23:
                day_indices.append(i)

    if not day_indices:
        logger.warning("no_data_for_date", date=target_str, city=event.city)
        return False

    def extract_daily_max(member_key: str) -> Optional[float]:
        """Get daily max temperature for a member."""
        values = hourly.get(member_key, [])
        if not values:
            return None
        day_values = [values[i] for i in day_indices if i < len(values) and values[i] is not None]
        return max(day_values) if day_values else None

    # GFS members (Celsius from API)
    gfs_members_c = []
    for num in range(1, 31):
        key = f"temperature_2m_member{num:02d}{GFS_MEMBER_SUFFIX}"
        val = extract_daily_max(key)
        if val is not None:
            gfs_members_c.append(val)
    # Control run
    ctrl_val = extract_daily_max(f"temperature_2m{GFS_MEMBER_SUFFIX}")
    if ctrl_val is not None:
        gfs_members_c.append(ctrl_val)

    # ECMWF members (Celsius from API)
    ecmwf_members_c = []
    for num in range(1, 51):
        key = f"temperature_2m_member{num:02d}{ECMWF_MEMBER_SUFFIX}"
        val = extract_daily_max(key)
        if val is not None:
            ecmwf_members_c.append(val)
    ctrl_val = extract_daily_max(f"temperature_2m{ECMWF_MEMBER_SUFFIX}")
    if ctrl_val is not None:
        ecmwf_members_c.append(ctrl_val)

    if not gfs_members_c and not ecmwf_members_c:
        return False

    # Convert to market's unit
    if event.unit == "F":
        event.gfs_members = [celsius_to_fahrenheit(t) for t in gfs_members_c]
        event.ecmwf_members = [celsius_to_fahrenheit(t) for t in ecmwf_members_c]
    else:  # Celsius
        event.gfs_members = gfs_members_c
        event.ecmwf_members = ecmwf_members_c

    event.all_members = event.gfs_members + event.ecmwf_members
    return True


# ---------------------------------------------------------------------------
# Edge calculation
# ---------------------------------------------------------------------------

def compute_bucket_prob(members: list[float], lower: float, upper: float) -> float:
    """Fraction of ensemble members in [lower, upper]."""
    if not members:
        return 0.0
    count = sum(1 for m in members if lower <= m <= upper)
    return count / len(members)


def analyze_event_edges(event: DailyTempEvent) -> list[BucketEdge]:
    """Compare ensemble probabilities to market prices for each bucket."""
    edges = []
    for bucket in event.buckets:
        gfs_prob = compute_bucket_prob(event.gfs_members, bucket.lower_bound, bucket.upper_bound)
        ecmwf_prob = compute_bucket_prob(event.ecmwf_members, bucket.lower_bound, bucket.upper_bound)
        combined_prob = compute_bucket_prob(event.all_members, bucket.lower_bound, bucket.upper_bound)
        edge = combined_prob - bucket.yes_price

        edges.append(BucketEdge(
            city=event.city,
            bucket_label=bucket.outcome_name,
            market_price=bucket.yes_price,
            gfs_prob=gfs_prob,
            ecmwf_prob=ecmwf_prob,
            combined_prob=combined_prob,
            edge=edge,
            abs_edge=abs(edge),
            unit=event.unit,
        ))
    return edges


# ---------------------------------------------------------------------------
# Main study
# ---------------------------------------------------------------------------

def run_data_study() -> None:
    """Execute the full Phase 0 data study."""
    print("=" * 70)
    print("WEATHER FORECAST ALPHA — PHASE 0 DATA STUDY")
    print("=" * 70)
    print()

    gamma_client = httpx.Client(timeout=30.0)
    meteo_client = httpx.Client(timeout=30.0, http2=False)

    try:
        # --- Step 1: Discover weather events ---
        print("STEP 1: Discover weather events (tag_slug=weather)")
        print("-" * 50)

        all_events: list[dict] = []
        offset = 0
        while True:
            resp = gamma_client.get(f"{GAMMA_API_URL}/events", params={
                "tag_slug": "weather",
                "limit": 100,
                "offset": offset,
                "active": "true",
                "closed": "false",
            })
            if resp.status_code != 200:
                print(f"  API error: {resp.status_code}")
                break
            data = resp.json()
            events = data if isinstance(data, list) else data.get("data", [])
            if not events:
                break
            all_events.extend(events)
            offset += 100
            time.sleep(0.5)

        total_markets = sum(len(e.get("markets", [])) for e in all_events)
        print(f"  Active weather events: {len(all_events)}")
        print(f"  Active weather markets: {total_markets}")

        # Also get resolved events for historical analysis
        resolved_events: list[dict] = []
        offset = 0
        while offset < 500:  # Limit to 500 for speed
            resp = gamma_client.get(f"{GAMMA_API_URL}/events", params={
                "tag_slug": "weather",
                "limit": 100,
                "offset": offset,
                "closed": "true",
            })
            if resp.status_code != 200:
                break
            data = resp.json()
            events = data if isinstance(data, list) else data.get("data", [])
            if not events:
                break
            resolved_events.extend(events)
            offset += 100
            time.sleep(0.5)

        print(f"  Resolved weather events: {len(resolved_events)}")

        # --- Step 2: Parse daily temperature events ---
        print(f"\nSTEP 2: Parse daily temperature events")
        print("-" * 50)

        active_temp_events = parse_daily_temp_events(all_events)
        resolved_temp_events = parse_daily_temp_events(resolved_events)

        print(f"  Active daily temp events: {len(active_temp_events)}")
        print(f"  Resolved daily temp events: {len(resolved_temp_events)}")

        # Show cities and dates
        city_counts: dict[str, int] = defaultdict(int)
        for evt in active_temp_events:
            city_counts[evt.city] += 1
        print(f"  Active cities: {dict(city_counts)}")

        # Show sample event structure
        if active_temp_events:
            sample = active_temp_events[0]
            print(f"\n  Sample event: {sample.event_title}")
            print(f"  City: {sample.city}, Date: {sample.target_date}, Unit: {sample.unit}")
            print(f"  Buckets ({len(sample.buckets)}):")
            prob_sum = 0.0
            for b in sample.buckets:
                prob_sum += b.yes_price
                print(f"    [{b.lower_bound:>6.1f}, {b.upper_bound:>6.1f}] {sample.unit}: "
                      f"price={b.yes_price:.3f}, vol=${b.volume:,.0f}")
            print(f"  Sum of Yes prices: {prob_sum:.3f} (should be ~1.0)")

        # --- Step 3: Fetch ensembles and compute edges ---
        print(f"\nSTEP 3: Fetch ensemble forecasts & compute edges")
        print("-" * 50)

        all_edges: list[BucketEdge] = []
        events_with_data = 0

        # Process active events that have future dates
        today = date.today()
        processable = [e for e in active_temp_events if e.target_date and e.target_date >= today]
        print(f"  Events with future dates: {len(processable)}")

        for evt in processable:
            print(f"\n  {evt.city} on {evt.target_date} ({evt.unit}):")
            success = fetch_ensemble_for_event(evt, meteo_client)
            if not success:
                print(f"    SKIP: No ensemble data available")
                continue

            events_with_data += 1
            print(f"    GFS: {len(evt.gfs_members)} members, "
                  f"ECMWF: {len(evt.ecmwf_members)} members")

            if evt.all_members:
                mean_temp = statistics.mean(evt.all_members)
                std_temp = statistics.stdev(evt.all_members) if len(evt.all_members) > 1 else 0
                print(f"    Combined mean: {mean_temp:.1f}°{evt.unit}, "
                      f"std: {std_temp:.1f}°{evt.unit}")

            edges = analyze_event_edges(evt)
            all_edges.extend(edges)

            # Show per-bucket comparison
            for be in edges:
                direction = "BUY " if be.edge > 0.01 else ("SELL" if be.edge < -0.01 else "    ")
                flag = " ***" if be.abs_edge >= MIN_EDGE_THRESHOLD else ""
                print(f"    {be.bucket_label:>30s}: mkt={be.market_price:.3f} "
                      f"model={be.combined_prob:.3f} edge={be.edge:+.3f} "
                      f"{direction}{flag}")

            time.sleep(1.5)  # Rate limit Open-Meteo

        # --- Step 4: Edge analysis ---
        print(f"\n\nSTEP 4: Edge Analysis")
        print("=" * 50)

        if not all_edges:
            decision = "NO-GO (insufficient data)"
            print(f"  NO EDGES COMPUTED — insufficient data")
        else:
            abs_edges = [e.abs_edge for e in all_edges]
            avg_abs_edge = statistics.mean(abs_edges)
            max_abs_edge = max(abs_edges)
            median_abs_edge = statistics.median(abs_edges)

            # Filter to tradeable edges (above threshold)
            tradeable = [e for e in all_edges if e.abs_edge >= MIN_EDGE_THRESHOLD]
            tradeable_pct = len(tradeable) / len(all_edges) * 100

            print(f"  Events analyzed: {events_with_data}")
            print(f"  Total buckets compared: {len(all_edges)}")
            print(f"  Average |edge|: {avg_abs_edge:.4f} ({avg_abs_edge*100:.1f}%)")
            print(f"  Median |edge|:  {median_abs_edge:.4f} ({median_abs_edge*100:.1f}%)")
            print(f"  Max |edge|:     {max_abs_edge:.4f} ({max_abs_edge*100:.1f}%)")
            print(f"  Tradeable (>={MIN_EDGE_THRESHOLD*100:.0f}%): "
                  f"{len(tradeable)}/{len(all_edges)} ({tradeable_pct:.1f}%)")

            # Model comparison
            gfs_edges = [abs(e.gfs_prob - e.market_price) for e in all_edges]
            ecmwf_edges = [abs(e.ecmwf_prob - e.market_price) for e in all_edges]
            avg_gfs = statistics.mean(gfs_edges)
            avg_ecmwf = statistics.mean(ecmwf_edges)

            print(f"\n  Model comparison (avg |edge|):")
            print(f"    GFS alone:   {avg_gfs*100:.1f}%")
            print(f"    ECMWF alone: {avg_ecmwf*100:.1f}%")
            print(f"    Combined:    {avg_abs_edge*100:.1f}%")

            # Per-city breakdown
            city_edges: dict[str, list[float]] = defaultdict(list)
            for e in all_edges:
                city_edges[e.city].append(e.abs_edge)

            print(f"\n  Per-city avg |edge|:")
            for city, edges_list in sorted(city_edges.items(), key=lambda x: -statistics.mean(x[1])):
                avg = statistics.mean(edges_list)
                print(f"    {city:>20s}: {avg*100:.1f}% ({len(edges_list)} buckets)")

            # Top tradeable opportunities
            if tradeable:
                print(f"\n  Top tradeable edges (>={MIN_EDGE_THRESHOLD*100:.0f}%):")
                for e in sorted(tradeable, key=lambda x: -x.abs_edge)[:20]:
                    direction = "BUY" if e.edge > 0 else "SELL"
                    print(f"    {e.city:>15s} {e.bucket_label:>25s}: "
                          f"edge={e.edge:+.3f} ({direction})")

            # Decision
            if avg_abs_edge >= MIN_EDGE_THRESHOLD:
                decision = (f"GO — avg |edge| = {avg_abs_edge*100:.1f}% "
                           f"(>= {MIN_EDGE_THRESHOLD*100:.0f}% threshold)")
            else:
                decision = (f"NO-GO — avg |edge| = {avg_abs_edge*100:.1f}% "
                           f"(< {MIN_EDGE_THRESHOLD*100:.0f}% threshold)")

            print(f"\n  DECISION: {decision}")

        # --- Step 5: Generate report ---
        print(f"\n\nGenerating report to {REPORT_PATH}...")
        generate_report(
            all_events_count=len(all_events),
            total_markets=total_markets,
            resolved_events_count=len(resolved_events),
            active_temp_events=active_temp_events,
            resolved_temp_events=resolved_temp_events,
            all_edges=all_edges,
            events_with_data=events_with_data,
            decision=decision,
        )
        print(f"Report saved to {REPORT_PATH}")
        print(f"\nDECISION: {decision}")

    finally:
        gamma_client.close()
        meteo_client.close()


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def generate_report(
    all_events_count: int,
    total_markets: int,
    resolved_events_count: int,
    active_temp_events: list[DailyTempEvent],
    resolved_temp_events: list[DailyTempEvent],
    all_edges: list[BucketEdge],
    events_with_data: int,
    decision: str,
) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    lines.append("# Weather Forecast Alpha — Phase 0 Data Study")
    lines.append(f"\n**Generated**: {datetime.now(timezone.utc).isoformat()}")
    lines.append(f"\n**Decision**: **{decision}**")

    # Market discovery
    lines.append("\n## 1. Market Discovery")
    lines.append(f"\n| Metric | Value |")
    lines.append(f"|--------|-------|")
    lines.append(f"| Active weather events | {all_events_count} |")
    lines.append(f"| Active weather markets | {total_markets} |")
    lines.append(f"| Resolved weather events | {resolved_events_count} |")
    lines.append(f"| Active daily temp events | {len(active_temp_events)} |")
    lines.append(f"| Resolved daily temp events | {len(resolved_temp_events)} |")

    # Market structure insight
    lines.append("\n### Market Structure")
    lines.append("\nPolymarket weather markets use a **binary event structure**:")
    lines.append("- Each daily temperature forecast is an **event** with ~9 binary (Yes/No) markets")
    lines.append("- Example: \"Highest temperature in Paris on March 9?\" → 9 markets:")
    lines.append("  - \"Will the highest temperature in Paris be 12°C or below on March 9?\" (Yes/No)")
    lines.append("  - \"Will the highest temperature in Paris be 13°C on March 9?\" (Yes/No)")
    lines.append("  - ... one per temperature bucket")
    lines.append("- US cities use Fahrenheit (2°F ranges), international cities use Celsius (1°C buckets)")
    lines.append("- The \"Yes\" price across all buckets forms the market's probability distribution")

    # City distribution
    city_counts: dict[str, int] = defaultdict(int)
    for evt in active_temp_events:
        city_counts[evt.city] += 1
    if city_counts:
        lines.append("\n### Active Daily Temperature Cities")
        lines.append("\n| City | Events | Unit |")
        lines.append("|------|--------|------|")
        for evt in active_temp_events:
            if evt.city in city_counts:
                lines.append(f"| {evt.city} | {city_counts.pop(evt.city)} | °{evt.unit} |")

    # Event structure samples
    lines.append("\n## 2. Market Structure Analysis")
    for evt in active_temp_events[:5]:
        lines.append(f"\n### {evt.event_title}")
        lines.append(f"- City: {evt.city}, Date: {evt.target_date}, Unit: °{evt.unit}")
        prob_sum = sum(b.yes_price for b in evt.buckets)
        lines.append(f"- Sum of Yes prices: {prob_sum:.3f}")
        lines.append(f"\n| Bucket | Lower | Upper | Market Price | Volume |")
        lines.append(f"|--------|-------|-------|-------------|--------|")
        for b in evt.buckets:
            lower_s = f"{b.lower_bound:.0f}" if b.lower_bound > -999 else "-∞"
            upper_s = f"{b.upper_bound:.0f}" if b.upper_bound < 999 else "+∞"
            lines.append(f"| {b.outcome_name} | {lower_s} | {upper_s} | "
                        f"{b.yes_price:.3f} | ${b.volume:,.0f} |")

    # Edge analysis
    lines.append("\n## 3. Ensemble vs Market Edge Analysis")
    lines.append(f"\n- Events with forecast data: {events_with_data}")
    lines.append(f"- Total bucket comparisons: {len(all_edges)}")

    if all_edges:
        abs_edges = [e.abs_edge for e in all_edges]
        avg_abs = statistics.mean(abs_edges)
        median_abs = statistics.median(abs_edges)
        tradeable = [e for e in all_edges if e.abs_edge >= MIN_EDGE_THRESHOLD]

        lines.append(f"- **Average |edge|: {avg_abs*100:.2f}%**")
        lines.append(f"- Median |edge|: {median_abs*100:.2f}%")
        lines.append(f"- Max |edge|: {max(abs_edges)*100:.2f}%")
        lines.append(f"- Tradeable (>={MIN_EDGE_THRESHOLD*100:.0f}%): "
                     f"{len(tradeable)}/{len(all_edges)} ({len(tradeable)/len(all_edges)*100:.1f}%)")

        # Detail table
        lines.append("\n### Per-Bucket Detail")
        lines.append("\n| City | Bucket | Mkt Price | GFS | ECMWF | Combined | Edge |")
        lines.append("|------|--------|----------|-----|-------|----------|------|")
        for e in sorted(all_edges, key=lambda x: -x.abs_edge):
            flag = " **" if e.abs_edge >= MIN_EDGE_THRESHOLD else ""
            lines.append(f"| {e.city} | {e.bucket_label} | {e.market_price:.3f} | "
                        f"{e.gfs_prob:.3f} | {e.ecmwf_prob:.3f} | "
                        f"{e.combined_prob:.3f} | {e.edge:+.3f}{flag} |")

        # Model comparison
        gfs_avg = statistics.mean([abs(e.gfs_prob - e.market_price) for e in all_edges])
        ecmwf_avg = statistics.mean([abs(e.ecmwf_prob - e.market_price) for e in all_edges])

        lines.append("\n### Model Comparison")
        lines.append("\n| Model | Avg |Edge| |")
        lines.append("|-------|------------|")
        lines.append(f"| GFS alone | {gfs_avg*100:.2f}% |")
        lines.append(f"| ECMWF alone | {ecmwf_avg*100:.2f}% |")
        lines.append(f"| **Combined** | **{avg_abs*100:.2f}%** |")

        # Per-city
        city_edges: dict[str, list[float]] = defaultdict(list)
        for e in all_edges:
            city_edges[e.city].append(e.abs_edge)

        lines.append("\n### Per-City Edge")
        lines.append("\n| City | Avg |Edge| | Buckets |")
        lines.append("|------|-----------|---------|")
        for city, edges_list in sorted(city_edges.items(), key=lambda x: -statistics.mean(x[1])):
            lines.append(f"| {city} | {statistics.mean(edges_list)*100:.2f}% | {len(edges_list)} |")

    # Decision
    lines.append(f"\n## 4. GO/NO-GO Decision")
    lines.append(f"\n**{decision}**")
    lines.append(f"\n- Threshold: average |model - market| >= {MIN_EDGE_THRESHOLD*100:.0f}%")
    lines.append("- Rationale: At ~2% taker fee on winnings and ~60% win rate, "
                 "break-even edge is ~3.3%. The 5% threshold provides ~50% margin of safety.")

    # Next steps
    if all_edges and statistics.mean([e.abs_edge for e in all_edges]) >= MIN_EDGE_THRESHOLD:
        lines.append("\n### Recommendation: PROCEED to Phase 1")
        lines.append("\n1. Build WeatherForecastCollector for systematic data collection")
        lines.append("2. Accumulate ensemble data over time for historical validation")
        lines.append("3. Build EnsembleCombiner and WeatherForecastStrategy")
        lines.append("4. Run paper trading for 2-4 weeks before live deployment")
    else:
        lines.append("\n### Recommendation")
        lines.append("\nInsufficient data or edge below threshold. Consider:")
        lines.append("- Collecting data over 2-4 weeks to build historical baseline")
        lines.append("- Running Phase 1 collector anyway to accumulate comparison data")
        lines.append("- Re-evaluating after 100+ resolved markets with ensemble data")

    REPORT_PATH.write_text("\n".join(lines))


if __name__ == "__main__":
    run_data_study()
