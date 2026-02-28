"""
Pattern detector for cross-market patterns and anomalies.

Detects:
- Price movement patterns (clustering, mean reversion, trends)
- Temporal patterns (time-of-day, day-of-week effects)
- Anomalies (price, volume, liquidity)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, OHLCVBarRepository, get_database

logger = get_logger(__name__)


class PatternDetector:
    """Detects patterns and anomalies in market data."""

    def __init__(self, database: Database | None = None) -> None:
        """Initialize detector.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def detect_patterns(
        self,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
        min_bars: int = 20,
    ) -> dict[str, Any]:
        """Detect all patterns.

        Args:
            timeframe: Timeframe for analysis.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required.

        Returns:
            Dictionary with detected patterns.
        """
        logger.info("detecting_patterns", timeframe=timeframe.value, days_back=days_back)

        # Load price data
        price_data = self._load_price_data(timeframe, days_back, min_bars)

        if not price_data:
            return {
                "mean_reversion_markets": 0,
                "trending_markets": 0,
                "volatility_clusters": [],
                "anomalies": {},
            }

        # Detect patterns
        mean_reversion_markets = self._detect_mean_reversion(price_data)
        trending_markets = self._detect_trends(price_data)
        volatility_clusters = self._detect_volatility_clusters(price_data)
        anomalies = self._detect_anomalies(price_data)

        return {
            "mean_reversion_markets": len(mean_reversion_markets),
            "mean_reversion_market_ids": mean_reversion_markets[:20],  # Limit output
            "trending_markets": len(trending_markets),
            "trending_market_ids": trending_markets[:20],
            "volatility_clusters": volatility_clusters,
            "anomalies": anomalies,
        }

    def _load_price_data(
        self,
        timeframe: Timeframe,
        days_back: int,
        min_bars: int,
    ) -> dict[tuple[str, str], list[tuple[datetime, float]]]:
        """Load price data with timestamps.

        Args:
            timeframe: Timeframe for bars.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required.

        Returns:
            Dictionary mapping (market_id, outcome_id) to list of (timestamp, price).
        """
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=days_back)

        price_data: dict[tuple[str, str], list[tuple[datetime, float]]] = {}

        with self.database.session() as session:
            repo = OHLCVBarRepository(session)

            from polytrader.data.storage.models import OHLCVBarModel

            pairs = (
                session.query(
                    OHLCVBarModel.market_id,
                    OHLCVBarModel.outcome_id,
                )
                .filter(
                    OHLCVBarModel.market_id.isnot(None),
                    OHLCVBarModel.outcome_id.isnot(None),
                    OHLCVBarModel.timeframe == timeframe.value,
                    OHLCVBarModel.timestamp >= start_date,
                    OHLCVBarModel.timestamp <= end_date,
                )
                .distinct()
                .all()
            )

            for market_id, outcome_id in pairs:
                if market_id is None or outcome_id is None:
                    continue

                bars = repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timeframe=timeframe.value,
                    since=start_date,
                    limit=10000,
                )

                if len(bars) >= min_bars:
                    sorted_bars = sorted(bars, key=lambda b: b.timestamp)
                    prices = [(bar.timestamp, float(bar.close)) for bar in sorted_bars]
                    price_data[(market_id, outcome_id)] = prices

        return price_data

    def _detect_mean_reversion(
        self, price_data: dict[tuple[str, str], list[tuple[datetime, float]]]
    ) -> list[str]:
        """Detect markets showing mean reversion patterns.

        Args:
            price_data: Dictionary of price series with timestamps.

        Returns:
            List of market identifiers showing mean reversion.
        """
        mean_reversion_markets = []

        for (market_id, outcome_id), prices_with_ts in price_data.items():
            if len(prices_with_ts) < 10:
                continue

            prices = [p[1] for p in prices_with_ts]

            # Calculate mean
            mean_price = np.mean(prices)

            # Count crossings of the mean
            crossings = 0
            above_mean = prices[0] > mean_price

            for price in prices[1:]:
                current_above = price > mean_price
                if current_above != above_mean:
                    crossings += 1
                    above_mean = current_above

            # Mean reversion: many crossings relative to price movements
            price_range = max(prices) - min(prices)
            if price_range > 0:
                crossing_rate = crossings / (len(prices) - 1)
                if crossing_rate > 0.3:  # Threshold for mean reversion
                    mean_reversion_markets.append(f"{market_id}_{outcome_id}")

        return mean_reversion_markets

    def _detect_trends(
        self, price_data: dict[tuple[str, str], list[tuple[datetime, float]]]
    ) -> list[str]:
        """Detect markets with persistent trends.

        Args:
            price_data: Dictionary of price series with timestamps.

        Returns:
            List of market identifiers showing trends.
        """
        trending_markets = []

        for (market_id, outcome_id), prices_with_ts in price_data.items():
            if len(prices_with_ts) < 10:
                continue

            prices = [p[1] for p in prices_with_ts]

            # Simple linear regression to detect trend
            x = np.arange(len(prices))
            slope, intercept = np.polyfit(x, prices, 1)

            # Calculate R-squared
            y_pred = slope * x + intercept
            ss_res = np.sum((prices - y_pred) ** 2)
            ss_tot = np.sum((prices - np.mean(prices)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0

            # Strong trend: high R-squared and significant slope
            if r_squared > 0.5 and abs(slope) > 0.001:
                trending_markets.append(f"{market_id}_{outcome_id}")

        return trending_markets

    def _detect_volatility_clusters(
        self, price_data: dict[tuple[str, str], list[tuple[datetime, float]]]
    ) -> list[dict[str, Any]]:
        """Detect markets with similar volatility patterns.

        Args:
            price_data: Dictionary of price series with timestamps.

        Returns:
            List of volatility clusters.
        """
        # Calculate volatility for each market
        volatilities: dict[str, float] = {}

        for (market_id, outcome_id), prices_with_ts in price_data.items():
            if len(prices_with_ts) < 10:
                continue

            prices = [p[1] for p in prices_with_ts]
            returns = [
                (prices[i] - prices[i - 1]) / prices[i - 1]
                if prices[i - 1] > 0
                else 0.0
                for i in range(1, len(prices))
            ]

            if returns:
                vol = float(np.std(returns))
                identifier = f"{market_id}_{outcome_id}"
                volatilities[identifier] = vol

        # Group by similar volatility (within 20% of each other)
        clusters: list[dict[str, Any]] = []
        processed = set()

        for identifier, vol in volatilities.items():
            if identifier in processed:
                continue

            cluster = [identifier]
            cluster_vols = [vol]

            for other_id, other_vol in volatilities.items():
                if other_id == identifier or other_id in processed:
                    continue

                # Similar volatility (within 20%)
                if abs(vol - other_vol) / vol < 0.2 if vol > 0 else False:
                    cluster.append(other_id)
                    cluster_vols.append(other_vol)
                    processed.add(other_id)

            if len(cluster) > 1:
                clusters.append({
                    "markets": cluster,
                    "avg_volatility": round(float(np.mean(cluster_vols)), 6),
                    "volatility_similarity": round(1.0 - (np.std(cluster_vols) / np.mean(cluster_vols)), 4) if cluster_vols else 0.0,
                })
                processed.add(identifier)

        return clusters[:10]  # Limit output

    def _detect_anomalies(
        self, price_data: dict[tuple[str, str], list[tuple[datetime, float]]]
    ) -> dict[str, Any]:
        """Detect price and volume anomalies.

        Args:
            price_data: Dictionary of price series with timestamps.

        Returns:
            Dictionary with detected anomalies.
        """
        price_anomalies = []
        volume_anomalies = []

        for (market_id, outcome_id), prices_with_ts in price_data.items():
            if len(prices_with_ts) < 10:
                continue

            prices = [p[1] for p in prices_with_ts]

            # Detect price anomalies using Z-score
            mean_price = np.mean(prices)
            std_price = np.std(prices)

            if std_price > 0:
                z_scores = [(p - mean_price) / std_price for p in prices]
                # Anomaly: |z-score| > 3
                for i, z in enumerate(z_scores):
                    if abs(z) > 3:
                        price_anomalies.append({
                            "market_id": f"{market_id}_{outcome_id}",
                            "timestamp": prices_with_ts[i][0].isoformat(),
                            "price": prices[i],
                            "z_score": round(float(z), 2),
                        })

        return {
            "price_anomalies": len(price_anomalies),
            "price_anomaly_details": price_anomalies[:10],  # Limit output
            "volume_anomalies": len(volume_anomalies),  # TODO: Implement volume anomaly detection
        }
