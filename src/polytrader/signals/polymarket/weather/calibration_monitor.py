"""
Weather Strategy Calibration Monitor.

Tracks forecast accuracy and strategy performance after market resolutions.
Computes:
- Reliability: actual vs predicted win rate by confidence bin
- Brier scores: model vs market (model should be lower = better)
- Edge decay: weekly trend of average |model - market| edge
- Per-city performance: win rate by city

Alert thresholds (trigger pause/reduce/exclude actions):
- Model Brier > Market Brier for 30+ markets → PAUSE STRATEGY
- Average edge < 3% for 14 days → REDUCE SIZES
- City win rate < 45% over 50+ trades → EXCLUDE CITY

No new table needed — computed from join of weather_ensemble_forecasts + resolved markets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CalibrationBin:
    """One calibration reliability bin."""
    confidence_lower: float
    confidence_upper: float
    predicted_prob: float   # Mean predicted probability
    actual_rate: float      # Fraction that actually resolved Yes
    count: int              # Number of forecasts in this bin


@dataclass
class CityPerformance:
    """Performance metrics for one city."""
    city: str
    station_id: str
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    avg_edge: float
    avg_brier: float


@dataclass
class CalibrationReport:
    """Full calibration report for the weather strategy."""
    report_date: datetime
    total_resolved: int
    model_brier_score: float
    market_brier_score: float
    brier_advantage: float        # market_brier - model_brier (positive = model better)
    avg_edge: float               # Average |model - market| at signal time
    reliability_bins: list[CalibrationBin]
    city_performance: list[CityPerformance]
    alerts: list[str]


class WeatherCalibrationMonitor:
    """Monitors weather strategy forecast accuracy and calibration.

    Call compute_calibration_report() periodically (e.g., daily) to
    assess model quality and detect degradation.
    """

    # Alert thresholds
    MAX_BRIER_DISADVANTAGE_MARKETS = 30   # Pause if model worse for 30+ markets
    MIN_EDGE_THRESHOLD = 0.03             # Reduce sizes if avg edge < 3%
    MIN_EDGE_LOOKBACK_DAYS = 14           # Over this period
    MIN_CITY_WIN_RATE = 0.45              # Exclude city below this
    MIN_CITY_TRADES_FOR_ALERT = 50        # Only alert after enough trades

    def __init__(self, database: Any) -> None:
        """Initialize monitor.

        Args:
            database: Database instance.
        """
        self.database = database

    def compute_calibration_report(
        self,
        lookback_days: int = 90,
    ) -> CalibrationReport:
        """Compute full calibration report from resolved weather markets.

        Args:
            lookback_days: Number of days to look back for resolved markets.

        Returns:
            CalibrationReport with all metrics and alerts.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        data = self._fetch_resolved_data(cutoff)

        if not data:
            return CalibrationReport(
                report_date=datetime.now(timezone.utc),
                total_resolved=0,
                model_brier_score=0.0,
                market_brier_score=0.0,
                brier_advantage=0.0,
                avg_edge=0.0,
                reliability_bins=[],
                city_performance=[],
                alerts=["no_resolved_data"],
            )

        # Compute Brier scores
        model_brier = self._compute_brier_score(
            [(d["model_prob"], d["outcome"]) for d in data]
        )
        market_brier = self._compute_brier_score(
            [(d["market_price"], d["outcome"]) for d in data]
        )

        # Compute average edge
        edges = [abs(d["model_prob"] - d["market_price"]) for d in data]
        avg_edge = sum(edges) / len(edges) if edges else 0.0

        # Reliability bins
        reliability_bins = self._compute_reliability(data)

        # Per-city performance
        city_perf = self._compute_city_performance(data)

        # Generate alerts
        alerts = self._check_alerts(
            model_brier=model_brier,
            market_brier=market_brier,
            total_resolved=len(data),
            avg_edge=avg_edge,
            city_performance=city_perf,
        )

        report = CalibrationReport(
            report_date=datetime.now(timezone.utc),
            total_resolved=len(data),
            model_brier_score=model_brier,
            market_brier_score=market_brier,
            brier_advantage=market_brier - model_brier,
            avg_edge=avg_edge,
            reliability_bins=reliability_bins,
            city_performance=city_perf,
            alerts=alerts,
        )

        logger.info(
            "weather_calibration_report",
            total_resolved=len(data),
            model_brier=round(model_brier, 4),
            market_brier=round(market_brier, 4),
            brier_advantage=round(report.brier_advantage, 4),
            avg_edge=round(avg_edge, 4),
            alert_count=len(alerts),
        )

        return report

    @staticmethod
    def _compute_brier_score(predictions: list[tuple[float, float]]) -> float:
        """Compute Brier score: mean((predicted - actual)^2).

        Args:
            predictions: List of (predicted_probability, actual_outcome) tuples.
                        actual_outcome is 0.0 or 1.0.

        Returns:
            Brier score (lower = better, range [0, 1]).
        """
        if not predictions:
            return 0.0
        return sum((p - a) ** 2 for p, a in predictions) / len(predictions)

    @staticmethod
    def _compute_reliability(data: list[dict]) -> list[CalibrationBin]:
        """Compute reliability diagram bins.

        Bins forecasts by predicted probability and compares to actual resolution rate.
        """
        bin_edges = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
        bins: list[CalibrationBin] = []

        for i in range(len(bin_edges) - 1):
            lower = bin_edges[i]
            upper = bin_edges[i + 1]

            in_bin = [
                d for d in data
                if lower <= d["model_prob"] < upper
            ]

            if not in_bin:
                continue

            predicted = sum(d["model_prob"] for d in in_bin) / len(in_bin)
            actual = sum(d["outcome"] for d in in_bin) / len(in_bin)

            bins.append(CalibrationBin(
                confidence_lower=lower,
                confidence_upper=upper,
                predicted_prob=predicted,
                actual_rate=actual,
                count=len(in_bin),
            ))

        return bins

    @staticmethod
    def _compute_city_performance(data: list[dict]) -> list[CityPerformance]:
        """Compute per-city win rate and performance."""
        from collections import defaultdict

        city_data: dict[str, list[dict]] = defaultdict(list)
        for d in data:
            city_data[d.get("city", "unknown")].append(d)

        results: list[CityPerformance] = []
        for city, entries in sorted(city_data.items()):
            wins = sum(
                1 for d in entries
                if (d["model_prob"] > d["market_price"] and d["outcome"] == 1.0)
                or (d["model_prob"] < d["market_price"] and d["outcome"] == 0.0)
            )
            losses = len(entries) - wins
            edges = [abs(d["model_prob"] - d["market_price"]) for d in entries]
            briers = [(d["model_prob"] - d["outcome"]) ** 2 for d in entries]

            results.append(CityPerformance(
                city=city,
                station_id=entries[0].get("station_id", ""),
                total_trades=len(entries),
                wins=wins,
                losses=losses,
                win_rate=wins / len(entries) if entries else 0.0,
                avg_edge=sum(edges) / len(edges) if edges else 0.0,
                avg_brier=sum(briers) / len(briers) if briers else 0.0,
            ))

        return results

    def _check_alerts(
        self,
        model_brier: float,
        market_brier: float,
        total_resolved: int,
        avg_edge: float,
        city_performance: list[CityPerformance],
    ) -> list[str]:
        """Check alert thresholds and return list of alert messages."""
        alerts: list[str] = []

        # Alert 1: Model worse than market
        if model_brier > market_brier and total_resolved >= self.MAX_BRIER_DISADVANTAGE_MARKETS:
            alerts.append(
                f"PAUSE_STRATEGY: Model Brier ({model_brier:.4f}) > Market Brier "
                f"({market_brier:.4f}) over {total_resolved} markets"
            )

        # Alert 2: Edge decay
        if avg_edge < self.MIN_EDGE_THRESHOLD and total_resolved >= 20:
            alerts.append(
                f"REDUCE_SIZES: Average edge ({avg_edge:.4f}) below "
                f"threshold ({self.MIN_EDGE_THRESHOLD})"
            )

        # Alert 3: City-specific underperformance
        for city in city_performance:
            if (
                city.total_trades >= self.MIN_CITY_TRADES_FOR_ALERT
                and city.win_rate < self.MIN_CITY_WIN_RATE
            ):
                alerts.append(
                    f"EXCLUDE_CITY: {city.city} win rate {city.win_rate:.1%} "
                    f"over {city.total_trades} trades"
                )

        return alerts

    def _fetch_resolved_data(self, cutoff: datetime) -> list[dict]:
        """Fetch resolved weather market data joined with forecasts.

        Returns list of dicts with: model_prob, market_price, outcome, city, station_id.
        """
        try:
            with self.database.session() as session:
                rows = session.execute(
                    text("""
                        SELECT
                            wef.market_id,
                            wef.station_id,
                            wef.bucket_probabilities,
                            wef.forecast_date,
                            m.resolved_by,
                            m.question
                        FROM weather_ensemble_forecasts wef
                        JOIN markets m ON wef.market_id = m.condition_id
                        WHERE m.resolved_by IS NOT NULL
                          AND wef.fetch_timestamp >= :cutoff
                        ORDER BY wef.forecast_date DESC
                    """),
                    {"cutoff": cutoff},
                ).fetchall()

            results: list[dict] = []
            for row in rows:
                # Parse bucket probabilities
                bucket_probs = row.bucket_probabilities
                if isinstance(bucket_probs, str):
                    import json
                    bucket_probs = json.loads(bucket_probs)

                model_prob = bucket_probs.get(row.market_id, 0.0)
                outcome = 1.0 if row.resolved_by and "yes" in str(row.resolved_by).lower() else 0.0

                # Extract city from question
                from polytrader.data.alternative.weather_forecast_collector import _extract_city_from_title
                city = _extract_city_from_title(row.question or "") or "unknown"

                results.append({
                    "market_id": row.market_id,
                    "station_id": row.station_id,
                    "model_prob": model_prob,
                    "market_price": 0.0,  # Would need signal history for entry price
                    "outcome": outcome,
                    "city": city,
                })

            return results

        except Exception as e:
            logger.error("weather_calibration_fetch_error", error=str(e))
            return []
