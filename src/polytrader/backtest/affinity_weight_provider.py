"""
Affinity-based signal weight provider.

Converts the affinity matrix's per-(strategy, category, regime)
performance data into signal weight multipliers.  Strategies with
proven edge in a given market category/regime get higher weights;
strategies with consistently negative performance get reduced
(but non-zero) weights to maintain exploration.

Usage:
    provider = AffinityWeightProvider(affinity_matrix)
    weights = provider.get_weights(category="crypto", regime="trending_up")
    # weights = {"momentum": 1.8, "mean_reversion": 0.3, ...}

    # Pass to SignalAggregator
    aggregated = aggregator.aggregate(results, strategy_weights=weights)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from polytrader.backtest.affinity_matrix import AffinityMatrix, AffinityQuery
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class WeightProviderConfig:
    """Configuration for the affinity weight provider."""

    # Default weight when no affinity data exists for a strategy
    default_weight: float = 1.0

    # Clamp bounds — prevents any single strategy from dominating
    min_weight: float = 0.1
    max_weight: float = 3.0

    # A strategy needs this many trades before we adjust its weight
    min_trades_for_adjustment: int = 10

    # Minimum confidence score before we trust the affinity data
    min_confidence_for_adjustment: float = 0.2

    # How aggressively Sharpe maps to weight:
    #   weight = default + sharpe * scaling_factor
    # With scaling=1.0: Sharpe=1.0 → weight=2.0, Sharpe=-0.5 → weight=0.5
    sharpe_scaling_factor: float = 1.0

    # Whether to fall back to category-only lookup when
    # no (category, regime) entry exists
    fallback_to_category_only: bool = True


class AffinityWeightProvider:
    """Convert affinity matrix data into per-strategy signal weights.

    The weight formula is::

        raw = default_weight + sharpe_ratio * sharpe_scaling_factor
        weight = clamp(raw, min_weight, max_weight)

    This means:
    - Sharpe = 0  → weight = 1.0 (neutral)
    - Sharpe = 1  → weight = 2.0 (double influence)
    - Sharpe = -1 → weight = 0.1 (near-zero, keeps exploration)

    Strategies without sufficient affinity data get ``default_weight``.
    """

    def __init__(
        self,
        affinity_matrix: AffinityMatrix,
        config: Optional[WeightProviderConfig] = None,
    ) -> None:
        self.affinity_matrix = affinity_matrix
        self.config = config or WeightProviderConfig()

        # Cache: (category, regime) → {strategy_name: weight}
        self._cache: dict[tuple[str, str], dict[str, float]] = {}

    def get_weights(
        self,
        category: str,
        regime: str = "all",
    ) -> dict[str, float]:
        """Get per-strategy weight multipliers for a category/regime.

        Args:
            category: Market category (e.g., "crypto", "politics").
            regime: Market regime (e.g., "trending_up", "all").

        Returns:
            Dict mapping strategy_name → weight multiplier.
            Strategies without affinity data are omitted (caller
            should use ``default_weight`` for missing keys).
        """
        cache_key = (category, regime)
        if cache_key in self._cache:
            return self._cache[cache_key]

        weights = self._compute_weights(category, regime)
        self._cache[cache_key] = weights
        return weights

    def get_weight(
        self,
        strategy_name: str,
        category: str,
        regime: str = "all",
    ) -> float:
        """Get weight for a single strategy in a category/regime.

        Convenience method that returns ``default_weight`` when the
        strategy has no affinity data.
        """
        weights = self.get_weights(category, regime)
        return weights.get(strategy_name, self.config.default_weight)

    def clear_cache(self) -> None:
        """Clear the weight cache (e.g. after affinity matrix updates)."""
        self._cache.clear()

    def _compute_weights(
        self,
        category: str,
        regime: str,
    ) -> dict[str, float]:
        """Compute weights from affinity matrix entries."""
        cfg = self.config

        # Query entries for this (category, regime) pair
        entries = self.affinity_matrix.query(
            AffinityQuery(
                category=category,
                regime=regime,
                min_trades=cfg.min_trades_for_adjustment,
                min_confidence=cfg.min_confidence_for_adjustment,
            )
        )

        # If no regime-specific data, fall back to category-only
        if not entries and cfg.fallback_to_category_only and regime != "all":
            entries = self.affinity_matrix.query(
                AffinityQuery(
                    category=category,
                    regime="all",
                    min_trades=cfg.min_trades_for_adjustment,
                    min_confidence=cfg.min_confidence_for_adjustment,
                )
            )

        weights: dict[str, float] = {}
        for entry in entries:
            raw = cfg.default_weight + entry.sharpe_ratio * cfg.sharpe_scaling_factor
            clamped = max(cfg.min_weight, min(cfg.max_weight, raw))

            # Scale by confidence — low-confidence entries stay closer
            # to the default weight
            blended = (
                cfg.default_weight * (1.0 - entry.confidence_score)
                + clamped * entry.confidence_score
            )
            weights[entry.strategy_name] = round(blended, 4)

        if weights:
            logger.debug(
                "affinity_weights_computed",
                category=category,
                regime=regime,
                strategies=len(weights),
                weights=weights,
            )

        return weights
