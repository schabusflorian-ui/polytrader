"""
Market Regime Monitor - Observability for market efficiency regimes.

Logs regime distribution across markets and detects regime changes for alerting.
Call from trading loop or a periodic job (e.g. every 5 minutes).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


@dataclass
class RegimeChange:
    """Record of a market's regime transition."""

    market_id: str
    old_regime: str
    new_regime: str
    timestamp: datetime


class MarketRegimeMonitor:
    """
    Monitor and log market regime distribution; detect and report regime changes.

    Use log_market_regimes() from the trading loop or a periodic job to log
    how many markets fall into each regime (BOT_DOMINATED, EFFICIENT, etc.).
    Use detect_regime_changes() after computing a market's current regime to
    detect transitions (e.g. INEFFICIENT -> EFFICIENT when bots arrive).
    """

    def __init__(self):
        """Initialize the monitor. Previous regimes stored in-memory per market_id."""
        self._previous_regime: dict[str, str] = {}

    def log_market_regimes(
        self,
        markets: list[Market],
        efficiency_scores: Optional[dict[str, "EfficiencyScore"]] = None,
        scorer: Optional["MarketEfficiencyScorer"] = None,
        max_markets_to_score: int = 500,
    ) -> None:
        """
        Log the distribution of market regimes (counts and percentages).

        Args:
            markets: Markets to include. If efficiency_scores is None and scorer is set,
                regimes are computed for up to max_markets_to_score markets.
            efficiency_scores: Optional pre-computed scores keyed by market_id.
                If provided, regimes are taken from here and no scoring is done.
            scorer: If efficiency_scores is None and scorer is set, compute efficiency
                (and thus regime) for each market via scorer.identify_market_regime(market).
                Limited to max_markets_to_score to avoid cost.
            max_markets_to_score: When using scorer, cap the number of markets to score.
        """
        from polytrader.signals.polymarket.market_efficiency_scorer import (
            EfficiencyScore,
            MarketEfficiencyScorer,
            MarketRegime,
        )

        regime_counts: dict[str, int] = {
            MarketRegime.BOT_DOMINATED.value: 0,
            MarketRegime.EFFICIENT.value: 0,
            MarketRegime.SEMI_EFFICIENT.value: 0,
            MarketRegime.INEFFICIENT.value: 0,
            MarketRegime.MANIPULATED.value: 0,
        }

        if efficiency_scores is not None:
            for market_id, score in efficiency_scores.items():
                regime = score.regime.value if hasattr(score.regime, "value") else str(score.regime)
                regime_counts[regime] = regime_counts.get(regime, 0) + 1
        elif scorer is not None and markets:
            for i, market in enumerate(markets):
                if i >= max_markets_to_score:
                    break
                try:
                    regime = scorer.identify_market_regime(market)
                    regime_counts[regime.value] = regime_counts.get(regime.value, 0) + 1
                except Exception as e:
                    logger.warning(
                        "market_regime_score_failed",
                        market_id=market.id,
                        error=str(e),
                    )
        else:
            logger.debug(
                "market_regime_monitor_no_data",
                message="No efficiency_scores or scorer provided; skipping distribution log",
            )
            return

        total = sum(regime_counts.values())
        if total == 0:
            return

        percentages = {
            k: (v / total * 100) for k, v in regime_counts.items()
        }
        logger.info(
            "market_regime_distribution",
            total_markets=total,
            counts=regime_counts,
            percentages={k: round(p, 1) for k, p in percentages.items()},
            bot_dominated_pct=round(percentages.get(MarketRegime.BOT_DOMINATED.value, 0), 1),
            efficient_pct=round(percentages.get(MarketRegime.EFFICIENT.value, 0), 1),
            semi_efficient_pct=round(percentages.get(MarketRegime.SEMI_EFFICIENT.value, 0), 1),
            inefficient_pct=round(percentages.get(MarketRegime.INEFFICIENT.value, 0), 1),
            manipulated_pct=round(percentages.get(MarketRegime.MANIPULATED.value, 0), 1),
        )

    def detect_regime_changes(
        self,
        market_id: str,
        current_regime: "MarketRegime",  # noqa: F821
    ) -> Optional[RegimeChange]:
        """
        Check if the market's regime has changed; update stored regime and return change if so.

        Call this after computing the current regime (e.g. from scorer.identify_market_regime).
        If the regime differs from the last stored one, returns a RegimeChange and updates
        the stored regime.

        Args:
            market_id: Market identifier.
            current_regime: Regime from scorer.identify_market_regime(market, ...).

        Returns:
            RegimeChange if regime changed, else None.
        """
        current_str = current_regime.value if hasattr(current_regime, "value") else str(current_regime)
        previous_str = self._previous_regime.get(market_id)

        if previous_str is None:
            self._previous_regime[market_id] = current_str
            return None

        if previous_str == current_str:
            return None

        change = RegimeChange(
            market_id=market_id,
            old_regime=previous_str,
            new_regime=current_str,
            timestamp=datetime.now(timezone.utc),
        )
        self._previous_regime[market_id] = current_str
        logger.info(
            "market_regime_change",
            market_id=market_id,
            old_regime=previous_str,
            new_regime=current_str,
        )
        return change

    def get_previous_regime(self, market_id: str) -> Optional[str]:
        """Return the last stored regime for a market, or None."""
        return self._previous_regime.get(market_id)
