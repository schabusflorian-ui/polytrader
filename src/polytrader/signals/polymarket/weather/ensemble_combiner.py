"""
Multi-Model Ensemble Combiner for Weather Forecasts.

Combines GFS (31 members) and ECMWF IFS (51 members) ensemble forecasts
into a single calibrated probability distribution over temperature buckets.

Approach: weighted member pooling with horizon-dependent confidence scaling.
ECMWF IFS gets slightly higher weight due to better calibration in tropical
and European regions.

For v1 we use simple member pooling (not EMOS/MOS post-processing).
Statistical post-processing can be added later if Phase 0 shows systematic bias.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.alternative.weather_forecast_collector import (
    EnsembleForecast,
    MarketBucket,
    NWPModel,
)

logger = get_logger(__name__)


# Model weights: ECMWF generally better calibrated than GFS
MODEL_WEIGHTS: dict[NWPModel, float] = {
    NWPModel.GFS: 1.0,
    NWPModel.ECMWF_IFS: 1.2,
}

# Confidence scaling by forecast horizon (hours ahead)
# Shorter horizons = higher confidence
HORIZON_CONFIDENCE: list[tuple[float, float]] = [
    (24.0, 1.0),    # 0-24h: full confidence
    (72.0, 0.9),    # 24-72h: slightly reduced
    (120.0, 0.7),   # 72-120h: moderate reduction
    (float('inf'), 0.5),  # 120h+: low confidence
]


@dataclass
class CombinedForecast:
    """Result of combining multiple NWP model forecasts."""
    station_id: str
    forecast_date: datetime
    models_used: list[str]
    total_members: int
    combined_mean_f: float
    combined_std_f: float
    bucket_probabilities: dict[str, float]  # market_id -> probability
    model_agreement: float                   # 0.0 to 1.0
    forecast_horizon_hours: float
    horizon_confidence: float


class EnsembleCombiner:
    """Combines GFS + ECMWF IFS ensemble forecasts into calibrated probabilities.

    Method: Weighted member pooling.
    - All ensemble members from all models are pooled together
    - Each model's members are weighted by MODEL_WEIGHTS
    - Bucket probabilities are computed from the weighted pool
    - Probabilities are normalized to sum to 1.0
    """

    def combine_forecasts(
        self,
        forecasts: dict[NWPModel, EnsembleForecast],
        buckets: list[MarketBucket],
        market_unit: str,
    ) -> Optional[CombinedForecast]:
        """Combine forecasts from multiple models into a single probability distribution.

        Args:
            forecasts: Dict mapping model to EnsembleForecast.
            buckets: Market bucket definitions with bounds.
            market_unit: "F" or "C" — unit of bucket boundaries.

        Returns:
            CombinedForecast or None if no valid forecasts.
        """
        if not forecasts:
            return None

        # Pool all members with weights
        weighted_members: list[float] = []
        models_used: list[str] = []

        for model, forecast in forecasts.items():
            if not forecast.members_f:
                continue

            weight = MODEL_WEIGHTS.get(model, 1.0)
            models_used.append(model.value)

            # Weighted pooling: repeat members proportional to weight
            # For weight 1.0 → 1 copy, for weight 1.2 → each member copied ~1.2x
            # We achieve this by computing weighted probabilities directly
            # instead of duplicating members (more numerically stable)
            weighted_members.extend(
                (temp, weight) for temp in forecast.members_f
            )

        if not weighted_members:
            return None

        # Compute weighted bucket probabilities
        bucket_probs = self._compute_weighted_bucket_probs(
            weighted_members, buckets, market_unit,
        )

        # Compute combined statistics
        all_temps = [temp for temp, _ in weighted_members]
        total_weight = sum(w for _, w in weighted_members)
        combined_mean = sum(temp * w for temp, w in weighted_members) / total_weight
        variance = sum(w * (temp - combined_mean) ** 2 for temp, w in weighted_members) / total_weight
        combined_std = math.sqrt(variance) if variance > 0 else 0.0

        # Assess model agreement
        model_agreement = self.assess_model_agreement(forecasts, buckets, market_unit)

        # Compute forecast horizon
        first_forecast = next(iter(forecasts.values()))
        horizon_hours = self._compute_horizon_hours(first_forecast)
        horizon_conf = self._get_horizon_confidence(horizon_hours)

        return CombinedForecast(
            station_id=first_forecast.station_id,
            forecast_date=first_forecast.forecast_date,
            models_used=models_used,
            total_members=len(weighted_members),
            combined_mean_f=combined_mean,
            combined_std_f=combined_std,
            bucket_probabilities=bucket_probs,
            model_agreement=model_agreement,
            forecast_horizon_hours=horizon_hours,
            horizon_confidence=horizon_conf,
        )

    def assess_model_agreement(
        self,
        forecasts: dict[NWPModel, EnsembleForecast],
        buckets: list[MarketBucket],
        market_unit: str,
    ) -> float:
        """Assess agreement between models on the most likely temperature bucket.

        Compares the top-probability bucket across models.
        1.0 = all models agree on same bucket, 0.0 = complete disagreement.

        Args:
            forecasts: Dict mapping model to EnsembleForecast.
            buckets: Market bucket definitions.
            market_unit: "F" or "C".

        Returns:
            Agreement score between 0.0 and 1.0.
        """
        if len(forecasts) < 2:
            return 1.0  # Single model always agrees with itself

        # Get top bucket for each model
        top_buckets: list[Optional[str]] = []
        for model, forecast in forecasts.items():
            if not forecast.members_f:
                continue
            probs = self._compute_single_model_probs(forecast.members_f, buckets, market_unit)
            if probs:
                top_bucket = max(probs, key=probs.get)
                top_buckets.append(top_bucket)

        if len(top_buckets) < 2:
            return 1.0

        # Agreement = fraction of models that agree on the most common top bucket
        from collections import Counter
        counts = Counter(top_buckets)
        most_common_count = counts.most_common(1)[0][1]
        return most_common_count / len(top_buckets)

    @staticmethod
    def _compute_weighted_bucket_probs(
        weighted_members: list[tuple[float, float]],
        buckets: list[MarketBucket],
        market_unit: str,
    ) -> dict[str, float]:
        """Compute probability per bucket from weighted ensemble members.

        Args:
            weighted_members: List of (temperature_f, weight) tuples.
            buckets: Market bucket definitions.
            market_unit: "F" or "C".

        Returns:
            Dict mapping market_id to probability.
        """
        from polytrader.data.alternative.weather_forecast_collector import celsius_to_fahrenheit

        total_weight = sum(w for _, w in weighted_members)
        if total_weight == 0:
            return {}

        probs: dict[str, float] = {}

        for bucket in buckets:
            # Convert bucket bounds to Fahrenheit for comparison
            if market_unit == "C":
                lower_f = celsius_to_fahrenheit(bucket.lower_bound) if math.isfinite(bucket.lower_bound) else float('-inf')
                upper_f = celsius_to_fahrenheit(bucket.upper_bound) if math.isfinite(bucket.upper_bound) else float('inf')
            else:
                lower_f = bucket.lower_bound
                upper_f = bucket.upper_bound

            # Weighted count of members in this bucket
            bucket_weight = sum(w for temp, w in weighted_members if lower_f <= temp <= upper_f)
            probs[bucket.market_id] = bucket_weight / total_weight

        # Normalize to sum=1.0
        total = sum(probs.values())
        if total > 0 and abs(total - 1.0) > 0.001:
            for k in probs:
                probs[k] /= total

        return probs

    @staticmethod
    def _compute_single_model_probs(
        members_f: list[float],
        buckets: list[MarketBucket],
        market_unit: str,
    ) -> dict[str, float]:
        """Compute bucket probabilities for a single model (unweighted)."""
        from polytrader.data.alternative.weather_forecast_collector import celsius_to_fahrenheit

        if not members_f:
            return {}

        n = len(members_f)
        probs: dict[str, float] = {}

        for bucket in buckets:
            if market_unit == "C":
                lower_f = celsius_to_fahrenheit(bucket.lower_bound) if math.isfinite(bucket.lower_bound) else float('-inf')
                upper_f = celsius_to_fahrenheit(bucket.upper_bound) if math.isfinite(bucket.upper_bound) else float('inf')
            else:
                lower_f = bucket.lower_bound
                upper_f = bucket.upper_bound

            count = sum(1 for m in members_f if lower_f <= m <= upper_f)
            probs[bucket.market_id] = count / n

        return probs

    @staticmethod
    def _compute_horizon_hours(forecast: EnsembleForecast) -> float:
        """Compute forecast horizon in hours from now."""
        now = datetime.now(timezone.utc)
        target = datetime(
            forecast.forecast_date.year,
            forecast.forecast_date.month,
            forecast.forecast_date.day,
            12, 0, tzinfo=timezone.utc,
        )
        delta = target - now
        return max(0.0, delta.total_seconds() / 3600.0)

    @staticmethod
    def _get_horizon_confidence(horizon_hours: float) -> float:
        """Get confidence scaling factor based on forecast horizon."""
        for threshold, confidence in HORIZON_CONFIDENCE:
            if horizon_hours <= threshold:
                return confidence
        return 0.5
