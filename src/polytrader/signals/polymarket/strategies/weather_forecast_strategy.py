"""
Weather Forecast Strategy — Trade daily temperature markets using NWP ensembles.

Compares calibrated GFS+ECMWF ensemble bucket probabilities to Polymarket prices.
Trades when the gap exceeds MIN_EDGE (5%), which provides ~50% margin over the
fee-adjusted break-even of ~3.3%.

Binary markets resolve 0/1 — hold to resolution, no stop-loss or take-profit.

Signal flow:
    1. Category gate → skip non-weather markets
    2. Parse market → city, date, station, bucket bounds
    3. Query forecasts from DB
    4. Staleness check → skip if forecasts > 12h old
    5. Combine forecasts → weighted ensemble probabilities
    6. Per-bucket edge: model_prob - market_price
    7. Select bucket with highest |edge| > MIN_EDGE
    8. Direction: model_prob > market_price → LONG, else → SHORT
    9. Confidence: base * model_agreement * horizon_factor
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import SignalDirection
from polytrader.data.alternative.weather_forecast_collector import (
    EnsembleForecast,
    MarketBucket,
    NWPModel,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.weather.ensemble_combiner import (
    CombinedForecast,
    EnsembleCombiner,
)
from polytrader.signals.polymarket.weather.market_parser import (
    is_weather_market,
    parse_market,
)

logger = get_logger(__name__)


class WeatherForecastStrategy(BaseStrategy):
    """Trade weather markets using NWP ensemble forecasts.

    Compares model-derived bucket probabilities to market prices.
    Generates signals when edge > MIN_EDGE.
    """

    # Strategy constants
    MIN_EDGE = 0.05                    # 5% minimum edge (~50% margin over break-even)
    MIN_LIQUIDITY_USD = 5000.0         # Minimum liquidity per bucket
    MAX_MODEL_STALENESS_HOURS = 12.0   # Skip if latest forecast > 12h old
    MAX_SIMULTANEOUS_POSITIONS = 20    # Max concurrent weather positions

    def __init__(self, database: Any = None) -> None:
        """Initialize weather forecast strategy.

        Args:
            database: Database instance for querying forecasts. If None,
                     will use get_database() on first call.
        """
        self._database = database
        self._combiner = EnsembleCombiner()

    @property
    def database(self) -> Any:
        """Lazy-initialize database connection."""
        if self._database is None:
            from polytrader.data.storage import get_database
            self._database = get_database()
        return self._database

    @property
    def name(self) -> str:
        return "weather_forecast"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def strategy_type(self) -> Optional[str]:
        return "value"

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze a weather market for trading opportunities.

        Args:
            market: The market to analyze.
            market_data: Market data container.
            context: Strategy context with account state.

        Returns:
            StrategyResult with signals (if any).
        """
        # Step 1: Category gate
        if not is_weather_market(market):
            return StrategyResult.no_signal(
                reason="not_weather_market",
                strategy_name=self.name,
            )

        # Step 2: Parse market into weather parameters
        market_info = parse_market(market)
        if not market_info:
            return StrategyResult.no_signal(
                reason="unparseable_weather_market",
                strategy_name=self.name,
            )

        # Update bucket prices from market data
        for bucket in market_info.buckets:
            if bucket.market_id == market.id:
                # For binary markets, use the first outcome price
                if market.outcomes:
                    for outcome in market.outcomes:
                        if outcome.name and outcome.name.lower() == "yes":
                            bucket.yes_price = float(outcome.price or 0)
                            break
                    else:
                        # Default: first outcome
                        bucket.yes_price = float(market.outcomes[0].price or 0)

        # Step 3: Query forecasts from database
        forecasts = self._query_forecasts(
            market_id=market.id,
            station_id=market_info.station_id,
            forecast_date=market_info.target_date,
        )

        if not forecasts:
            return StrategyResult.no_signal(
                reason="no_forecasts_available",
                strategy_name=self.name,
                metadata={
                    "city": market_info.city,
                    "station_id": market_info.station_id,
                    "target_date": market_info.target_date.isoformat(),
                },
            )

        # Step 4: Staleness check
        latest_fetch = max(
            f.init_time for f in forecasts.values()
        )
        staleness_hours = (
            datetime.now(timezone.utc) - latest_fetch
        ).total_seconds() / 3600.0

        if staleness_hours > self.MAX_MODEL_STALENESS_HOURS:
            return StrategyResult.no_signal(
                reason="stale_forecasts",
                strategy_name=self.name,
                metadata={
                    "staleness_hours": round(staleness_hours, 1),
                    "threshold_hours": self.MAX_MODEL_STALENESS_HOURS,
                },
            )

        # Step 5: Combine forecasts (for model_agreement and horizon metadata)
        combined = self._combiner.combine_forecasts(
            forecasts=forecasts,
            buckets=market_info.buckets,
            market_unit=market_info.unit,
        )

        if not combined:
            return StrategyResult.no_signal(
                reason="forecast_combination_failed",
                strategy_name=self.name,
            )

        # Step 5b: Use pre-computed bucket probability from DB
        # The combiner recomputes from members with only 1 bucket, yielding 0/1.
        # The DB stores probabilities computed across ALL sibling buckets (sum=1.0).
        precomputed_prob = self._query_precomputed_prob(
            market_id=market.id,
            station_id=market_info.station_id,
            forecast_date=market_info.target_date,
        )
        if precomputed_prob is not None:
            combined.bucket_probabilities[market.id] = precomputed_prob

        # Step 6: Compute edge for this market's bucket
        signal = self._compute_signal(
            market=market,
            market_info=market_info,
            combined=combined,
        )

        if signal is None:
            return StrategyResult.no_signal(
                reason="edge_below_threshold",
                strategy_name=self.name,
                metadata={
                    "city": market_info.city,
                    "forecast_mean_f": round(combined.combined_mean_f, 1),
                    "model_agreement": round(combined.model_agreement, 2),
                },
            )

        # Build metadata
        bucket = market_info.buckets[0]
        model_prob = combined.bucket_probabilities.get(market.id, 0.0)
        edge = model_prob - bucket.yes_price

        metadata: dict[str, Any] = {
            "edge": round(edge, 4),
            "fair_value": round(model_prob, 4),
            "forecast_probability": round(model_prob, 4),
            "market_price": round(bucket.yes_price, 4),
            "model_agreement": round(combined.model_agreement, 3),
            "forecast_horizon_hours": round(combined.forecast_horizon_hours, 1),
            "models_used": combined.models_used,
            "station_id": market_info.station_id,
            "city": market_info.city,
            "target_date": market_info.target_date.isoformat(),
            "total_members": combined.total_members,
            "combined_mean_f": round(combined.combined_mean_f, 1),
            "combined_std_f": round(combined.combined_std_f, 1),
        }

        logger.info(
            "weather_signal_generated",
            market_id=market.id[:16],
            city=market_info.city,
            direction=signal.direction.value,
            edge=round(edge, 4),
            model_prob=round(model_prob, 4),
            market_price=round(bucket.yes_price, 4),
        )

        return StrategyResult.with_signals(
            signals=[signal],
            confidence=signal.strength,
            market_conditions={
                "forecast_horizon": "short" if combined.forecast_horizon_hours < 24 else "medium",
                "model_agreement": "high" if combined.model_agreement > 0.8 else "moderate",
            },
            metadata=metadata,
            strategy_name=self.name,
        )

    def _compute_signal(
        self,
        market: Market,
        market_info: "WeatherMarketInfo",
        combined: CombinedForecast,
    ) -> Optional[Signal]:
        """Compute trading signal from forecast vs market price.

        Returns Signal if edge > MIN_EDGE, else None.
        """
        bucket = market_info.buckets[0]
        model_prob = combined.bucket_probabilities.get(market.id, 0.0)
        market_price = bucket.yes_price
        edge = model_prob - market_price

        if abs(edge) < self.MIN_EDGE:
            return None

        # Direction: model says higher prob → LONG (buy Yes), else → SHORT (sell Yes)
        if edge > 0:
            direction = SignalDirection.LONG
        else:
            direction = SignalDirection.SHORT

        # Confidence calculation
        base_confidence = min(abs(edge) * 5.0, 1.0)  # 5% edge → 0.25, 20% edge → 1.0
        agreement_factor = combined.model_agreement
        horizon_factor = combined.horizon_confidence

        confidence = base_confidence * agreement_factor * horizon_factor
        confidence = max(0.1, min(confidence, 0.95))  # Clamp to [0.1, 0.95]

        # Find the Yes outcome ID for this binary market
        outcome_id = self._get_yes_outcome_id(market)
        if not outcome_id:
            logger.warning("weather_no_yes_outcome", market_id=market.id[:16])
            return None

        return Signal(
            market_id=market.id,
            outcome_id=outcome_id,
            direction=direction,
            strength=confidence,
            source=self.name,
            metadata={
                "edge": round(edge, 4),
                "fair_value": round(model_prob, 4),
                "market_price": round(market_price, 4),
                "model_agreement": round(combined.model_agreement, 3),
                "horizon_hours": round(combined.forecast_horizon_hours, 1),
            },
        )

    def _query_forecasts(
        self,
        market_id: str,
        station_id: str,
        forecast_date: Any,
    ) -> dict[NWPModel, EnsembleForecast]:
        """Query latest forecasts from database for this market.

        Returns dict mapping model to EnsembleForecast.
        """
        try:
            with self.database.session() as session:
                rows = session.execute(
                    text("""
                        SELECT DISTINCT ON (model)
                            model, init_time, valid_time, forecast_date,
                            temperature_mean_f, temperature_std_f,
                            temperature_members_f, member_count,
                            bucket_probabilities
                        FROM weather_ensemble_forecasts
                        WHERE station_id = :station_id
                          AND forecast_date = :forecast_date
                        ORDER BY model, init_time DESC
                    """),
                    {
                        "station_id": station_id,
                        "forecast_date": forecast_date,
                    },
                ).fetchall()

            forecasts: dict[NWPModel, EnsembleForecast] = {}
            for row in rows:
                try:
                    model = NWPModel(row.model)
                except ValueError:
                    continue

                forecasts[model] = EnsembleForecast(
                    model=model,
                    station_id=station_id,
                    init_time=row.init_time,
                    valid_time=row.valid_time,
                    forecast_date=row.forecast_date,
                    members_f=list(row.temperature_members_f),
                    mean_f=row.temperature_mean_f,
                    std_f=row.temperature_std_f,
                    member_count=row.member_count,
                )

            return forecasts

        except Exception as e:
            logger.error(
                "weather_forecast_query_error",
                station_id=station_id,
                error=str(e),
            )
            return {}

    def _query_precomputed_prob(
        self,
        market_id: str,
        station_id: str,
        forecast_date: Any,
    ) -> Optional[float]:
        """Query pre-computed model probability for a specific market bucket.

        The collector stores bucket_probabilities as JSONB with market_id keys
        covering all sibling buckets in the same event. This gives an accurate
        probability for each individual bucket, unlike recomputing from members
        with only a single bucket (which yields 0.0 or 1.0).

        Returns the model's probability estimate, or None if not available.
        """
        try:
            with self.database.session() as session:
                row = session.execute(
                    text("""
                        SELECT bucket_probabilities
                        FROM weather_ensemble_forecasts
                        WHERE station_id = :station_id
                          AND forecast_date = :forecast_date
                        ORDER BY fetch_timestamp DESC
                        LIMIT 1
                    """),
                    {
                        "station_id": station_id,
                        "forecast_date": forecast_date,
                    },
                ).fetchone()

            if not row:
                return None

            bucket_probs = row.bucket_probabilities
            if isinstance(bucket_probs, str):
                bucket_probs = json.loads(bucket_probs)

            return bucket_probs.get(market_id)

        except Exception as e:
            logger.error(
                "weather_precomputed_prob_query_error",
                market_id=market_id[:16],
                error=str(e),
            )
            return None

    @staticmethod
    def _get_yes_outcome_id(market: Market) -> Optional[str]:
        """Get the outcome ID for the 'Yes' outcome of a binary market."""
        if not market.outcomes:
            return None

        for outcome in market.outcomes:
            if outcome.name and outcome.name.lower() == "yes":
                return outcome.id

        # Fallback: first outcome is typically Yes
        return market.outcomes[0].id if market.outcomes else None
