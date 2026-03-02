from __future__ import annotations

"""
Enhanced Agent 5 Strategy with Phase 1 Improvements.

Integrates all Phase 1 enhancements using pre-loaded factor data:
1. Smart Money Validation (via context.factor_scores)
2. Market Quality Filtering (via context.factor_scores)
3. Ensemble Signal Combination (Agent05Ensemble)
4. Confidence Calibration (agreement-based scaling)

All steps are synchronous — no async DB queries needed.
"""

from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

# Import Agent 5 strategies
from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
from polytrader.signals.polymarket.strategies.temporal_pattern_strategy import TemporalPatternStrategy
from polytrader.signals.polymarket.strategies.optimal_timing_strategy import OptimalTimingStrategy

# Ensemble (already sync)
from polytrader.signals.polymarket.ensembles.agent_05_ensemble import Agent05Ensemble

logger = get_logger(__name__)


def _signal_aligns_with_flow(signal: Signal, flow_imbalance: float) -> bool:
    """Check if signal direction aligns with whale flow.

    Neutral flow (|imbalance| < 0.1) allows all signals.
    """
    if abs(flow_imbalance) < 0.1:
        return True  # Neutral flow — allow all signals
    flow_direction = 1 if flow_imbalance > 0 else -1
    return signal.direction == flow_direction or signal.direction == 0


class Agent05Enhanced(BaseStrategy):
    """
    Enhanced Agent 5 meta-strategy with Phase 1 improvements.

    This strategy:
    1. Runs all 3 Agent 5 sub-strategies (sync)
    2. Filters out low-quality markets (via pre-loaded factors)
    3. Validates signals against smart money activity (via pre-loaded factors)
    4. Combines signals with ensemble logic (sync)
    5. Calibrates confidence based on sub-strategy agreement (sync)
    """

    def __init__(
        self,
        enable_smart_money: bool = True,
        enable_quality_filter: bool = True,
        enable_ensemble: bool = True,
        enable_calibration: bool = True,
        min_quality_score: float = 0.4,
        # Accept and ignore session for backwards compatibility with registry
        session=None,
        **kwargs,
    ):
        super().__init__()
        self.logger = logger

        # Feature flags
        self.enable_smart_money = enable_smart_money
        self.enable_quality_filter = enable_quality_filter
        self.enable_ensemble = enable_ensemble
        self.enable_calibration = enable_calibration
        self.min_quality_score = min_quality_score

        # Initialize sub-strategies
        self.time_decay = TimeDecayStrategy()
        self.temporal_pattern = TemporalPatternStrategy()
        self.optimal_timing = OptimalTimingStrategy()

        # Ensemble (sync — pure Python logic)
        self.ensemble = Agent05Ensemble() if self.enable_ensemble else None

    @property
    def name(self) -> str:
        return "agent_05_enhanced"

    @property
    def version(self) -> str:
        return "3.0.0"

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Analyze market with enhanced Agent 5 pipeline (fully synchronous).

        Uses pre-loaded factor_scores from context instead of async DB queries.
        Gracefully degrades when factors are unavailable.
        """
        market_id = market_data.market.id

        # Step 1: Market Quality Filter (sync — uses pre-loaded factors)
        if self.enable_quality_filter:
            quality = self._get_quality_score(context, market_data)
            if quality is not None and quality < self.min_quality_score:
                return StrategyResult.no_signal(
                    "low_quality",
                    strategy_name=self.name,
                    metadata={"quality_score": quality},
                )

        # Step 2: Run all sub-strategies (all sync)
        results = {}

        for strategy_name, strategy in [
            ("time_decay_strategy", self.time_decay),
            ("temporal_pattern_strategy", self.temporal_pattern),
            ("optimal_timing_strategy", self.optimal_timing),
        ]:
            try:
                result = strategy.analyze(market, market_data, context)
                if result.signals:
                    results[strategy_name] = result
            except Exception as e:
                self.logger.error(
                    f"{strategy_name}_failed",
                    market_id=market_id,
                    error=str(e),
                )

        if not results:
            return StrategyResult.no_signal(
                "no_signals_generated",
                strategy_name=self.name,
            )

        # Step 3: Smart Money Validation (sync — uses pre-loaded factors)
        if self.enable_smart_money:
            results = self._validate_with_smart_money(results, context, market_id)
            if not results:
                return StrategyResult.no_signal(
                    "all_signals_rejected_by_smart_money",
                    strategy_name=self.name,
                )

        # Step 4: Ensemble Combination (sync)
        if self.enable_ensemble and self.ensemble and len(results) >= 2:
            ensemble_result = self.ensemble.combine_results(results, market_id)

            if ensemble_result.combined_signal is None:
                return StrategyResult.no_signal(
                    "conflicting_signals",
                    strategy_name=self.name,
                    metadata={"agreement_score": ensemble_result.agreement_score},
                )

            combined_signal = ensemble_result.combined_signal
        else:
            combined_signal = list(results.values())[0].signals[0]

        # Step 5: Confidence Calibration (sync — agreement-based scaling)
        final_signal = self._calibrate_confidence(combined_signal, len(results))

        return StrategyResult(
            strategy_name=self.name,
            signals=[final_signal],
            confidence=final_signal.strength,
            market_conditions={
                "quality_filtered": False,
                "smart_money_validated": self.enable_smart_money,
                "ensemble_combined": self.enable_ensemble,
                "confidence_calibrated": self.enable_calibration,
            },
            metadata={
                "num_contributing_strategies": len(results),
                "strategy_names": list(results.keys()),
            },
            timestamp=datetime.now(timezone.utc),
        )

    def _get_quality_score(
        self, context: StrategyContext, market_data: MarketData
    ) -> Optional[float]:
        """Extract quality score from pre-loaded factors or market_data."""
        if context.factor_scores and getattr(context.factor_scores, "quality_factor", None) is not None:
            return float(context.factor_scores.quality_factor)
        if market_data.market_quality and hasattr(market_data.market_quality, "overall_score"):
            return float(market_data.market_quality.overall_score)
        return None  # No quality data — skip filter (graceful degradation)

    def _validate_with_smart_money(
        self,
        results: dict[str, StrategyResult],
        context: StrategyContext,
        market_id: str,
    ) -> dict[str, StrategyResult]:
        """Filter signals that conflict with whale flow direction."""
        if not context.factor_scores:
            return results  # No factors — skip validation

        smart_money = getattr(context.factor_scores, "smart_money_factor", None)
        flow_imbalance = getattr(context.factor_scores, "flow_imbalance_factor", None)

        # Reject if smart money presence is very low
        if smart_money is not None and smart_money < 0.3:
            self.logger.debug(
                "low_smart_money_presence",
                market_id=market_id,
                smart_money_factor=smart_money,
            )
            return {}

        # Filter signals conflicting with whale flow
        if flow_imbalance is not None:
            validated = {}
            for strategy_name, result in results.items():
                aligned_signals = [
                    s for s in result.signals
                    if _signal_aligns_with_flow(s, flow_imbalance)
                ]
                if aligned_signals:
                    validated[strategy_name] = StrategyResult(
                        strategy_name=result.strategy_name,
                        signals=aligned_signals,
                        confidence=result.confidence,
                        market_conditions=result.market_conditions,
                        metadata=result.metadata,
                        timestamp=result.timestamp,
                    )
            return validated

        return results  # No flow data — keep all (graceful degradation)

    def _calibrate_confidence(self, signal: Signal, num_strategies: int) -> Signal:
        """Scale confidence by sub-strategy agreement."""
        if not self.enable_calibration:
            return signal

        # More agreeing strategies = higher confidence
        agreement_bonus = min(0.15, (num_strategies - 1) * 0.075)
        calibrated_strength = min(0.95, signal.strength + agreement_bonus)

        return Signal(
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            direction=signal.direction,
            strength=calibrated_strength,
            source=signal.source,
            metadata={
                **(signal.metadata or {}),
                "calibrated": True,
                "original_confidence": signal.strength,
                "num_contributing": num_strategies,
            },
        )
