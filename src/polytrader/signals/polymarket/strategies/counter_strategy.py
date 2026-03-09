"""Counter Strategy — Exploit predictable participant behavior.

Three signal types:
1. MOMENTUM_FADE: Counter momentum bots in non-trending regimes.
2. CROWDING_UNWIND: Fade overcrowded strategies when squeeze risk > 0.5.
3. CASCADE_EXHAUSTION: Fade bot-driven cascades at the EXHAUSTED stage.

CRITICAL: Signals 1 and 2 require regime confirmation. Momentum bots are
correct in trending markets — only fade them when conditions favour mean
reversion. CASCADE_EXHAUSTION is gated by cascade stage + bot score instead.

Data contract (what must be pre-populated before analyze is called):

    market_data.external_data["strategy_concentration"] = {
        "distribution":     dict[StrategyArchetype, float],  # sums ~1.0
        "dominant_archetype": StrategyArchetype,
        "dominant_share":   float,
        "hhi":              float,
    }

    # Optional enrichments (graceful fallback when absent)
    market_data.external_data["cascade_stage"]       = "EXHAUSTED" | ...
    market_data.external_data["bot_activity_score"]  = float 0-1
    context.exploitability_metrics.squeeze_risk      = float 0-1
    context.exploitability_metrics.cascade_stage     = str

This contract is fulfilled by the Phase 4 integration in factor_calculator.py.
For standalone testing, populate market_data.external_data directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.analytics.factors.strategy_fingerprinter import StrategyArchetype
from polytrader.signals.polymarket.strategies.adaptive_parameters import (
    AdaptiveParameterOptimizer,
    MarketRegime,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Regime sets
# ---------------------------------------------------------------------------

# Regimes where momentum strategies are likely to lose → safe to fade
_MOMENTUM_FADE_REGIMES = {
    MarketRegime.MEAN_REVERTING,
    MarketRegime.QUIET,
    MarketRegime.CHOPPY,
}

# Regimes with squeeze risk where crowded positions may unwind rapidly
_CROWDING_UNWIND_REGIMES = {
    MarketRegime.HIGH_VOLATILITY,
}


# ---------------------------------------------------------------------------
# Counter Strategy
# ---------------------------------------------------------------------------


class CounterStrategy(BaseStrategy):
    """
    Generates counter-signals exploiting predictable participant behaviour.

    Signal types (stored in Signal.metadata["counter_type"]):
    - MOMENTUM_FADE     — fade momentum bots in non-trending regimes
    - CROWDING_UNWIND   — fade the dominant archetype when squeeze risk is high
    - CASCADE_EXHAUSTION — fade bot-driven cascades at the EXHAUSTED stage

    Risk profile: contrarian, conservative sizing, tight time exit.
    """

    # Signal type tags
    MOMENTUM_FADE = "MOMENTUM_FADE"
    CROWDING_UNWIND = "CROWDING_UNWIND"
    CASCADE_EXHAUSTION = "CASCADE_EXHAUSTION"

    # Risk parameters (contrarian = higher uncertainty → tighter controls)
    STOP_LOSS_PCT = 0.08
    TAKE_PROFIT_PCT = 0.15
    MAX_HOLD_HOURS = 24

    # Condition thresholds
    MOMENTUM_DOMINANCE_THRESHOLD = 0.30   # momentum share to trigger fade check
    CROWDING_THRESHOLD = 0.60             # mirrors StrategyConcentrationMonitor
    SQUEEZE_RISK_THRESHOLD = 0.50
    CASCADE_BOT_SCORE_THRESHOLD = 0.70
    MIN_PRICE_TREND_BARS = 3

    def __init__(
        self,
        min_confidence: float = 0.55,
        regime_confirmation_required: bool = True,
        param_optimizer: Optional[AdaptiveParameterOptimizer] = None,
    ) -> None:
        """
        Args:
            min_confidence: Minimum signal confidence to emit (default 0.55).
            regime_confirmation_required: If False, suppress the regime gate
                (useful in tests). Default True.
            param_optimizer: Optional pre-built optimizer; creates a new one
                if not provided (lazy, used only when OHLCV is available).
        """
        self.min_confidence = min_confidence
        self.regime_confirmation_required = regime_confirmation_required
        self._param_optimizer = param_optimizer or AdaptiveParameterOptimizer()

    # ------------------------------------------------------------------
    # BaseStrategy interface
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return "counter_strategy"

    @property
    def version(self) -> str:
        return "1.0.0"

    def analyze(
        self,
        market: object,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """
        Evaluate a market for counter-trading opportunities.

        Flow:
        1. Read strategy concentration from external_data (pre-populated by pipeline)
        2. Detect price trend direction from OHLCV
        3. Detect regime from OHLCV via AdaptiveParameterOptimizer
        4. Check MOMENTUM_FADE, CROWDING_UNWIND, CASCADE_EXHAUSTION conditions
        5. Return the highest-confidence qualifying signal
        """
        # ---- Concentration data (required) --------------------------------
        concentration = self._get_concentration(market_data)
        if concentration is None:
            return self._empty_result(
                "concentration_data_unavailable",
                metadata={"hint": "populate market_data.external_data['strategy_concentration']"},
            )

        # ---- Basic OHLCV checks ------------------------------------------
        if market_data.ohlcv is None or len(market_data.ohlcv) < self.MIN_PRICE_TREND_BARS:
            return self._empty_result("insufficient_ohlcv")

        if "close" not in market_data.ohlcv.columns:
            return self._empty_result("no_close_prices")

        if not market_data.all_outcomes or len(market_data.all_outcomes) < 2:
            return self._empty_result("insufficient_outcomes")

        # ---- Regime (optional; gating only if confirmation required) ------
        regime: Optional[MarketRegime] = None
        if len(market_data.ohlcv) >= self.MIN_PRICE_TREND_BARS:
            try:
                params = self._param_optimizer.get_optimal_parameters_from_df(
                    self.name, market_data.ohlcv, market
                )
                regime = params.regime
            except Exception as e:
                logger.debug("regime_detection_failed", error=str(e))

        # ---- Price trend direction ----------------------------------------
        trending_up = self._is_trending_up(market_data)

        # ---- Collect all qualifying signals --------------------------------
        signals: list[Signal] = []

        sig = self._check_momentum_fade(
            market=market,
            market_data=market_data,
            concentration=concentration,
            regime=regime,
            trending_up=trending_up,
        )
        if sig:
            signals.append(sig)

        sig = self._check_crowding_unwind(
            market=market,
            market_data=market_data,
            concentration=concentration,
            regime=regime,
            trending_up=trending_up,
            context=context,
        )
        if sig:
            signals.append(sig)

        sig = self._check_cascade_exhaustion(
            market=market,
            market_data=market_data,
            context=context,
            trending_up=trending_up,
        )
        if sig:
            signals.append(sig)

        if not signals:
            return self._empty_result(
                "no_counter_conditions_met",
                metadata={
                    "dominant_archetype": str(concentration["dominant_archetype"]),
                    "dominant_share": concentration["dominant_share"],
                    "regime": regime.value if regime else None,
                },
            )

        # Return highest-confidence signal
        signals.sort(key=lambda s: s.strength, reverse=True)
        best = signals[0]

        return StrategyResult(
            strategy_name=self.name,
            signals=[best],
            confidence=best.strength,
            market_conditions={
                "regime": regime.value if regime else None,
                "dominant_archetype": str(concentration["dominant_archetype"]),
                "hhi": concentration["hhi"],
            },
            metadata={
                "counter_type": best.metadata.get("counter_type"),
                "dominant_share": concentration["dominant_share"],
                "all_signals_count": len(signals),
            },
            timestamp=datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------
    # Signal generators
    # ------------------------------------------------------------------

    def _check_momentum_fade(
        self,
        market: object,
        market_data: MarketData,
        concentration: dict,
        regime: Optional[MarketRegime],
        trending_up: Optional[bool],
    ) -> Optional[Signal]:
        """
        MOMENTUM_FADE: Counter momentum bots in non-trending regimes.

        Conditions:
        - Momentum archetype share > 30% of market volume
        - Regime is MEAN_REVERTING, QUIET, or CHOPPY (not TRENDING_UP/DOWN)
        - Price has been trending (bots are positioned)
        """
        distribution = concentration.get("distribution", {})
        momentum_share = distribution.get(StrategyArchetype.MOMENTUM, 0.0)

        if momentum_share < self.MOMENTUM_DOMINANCE_THRESHOLD:
            return None

        if self.regime_confirmation_required:
            if regime is None or regime not in _MOMENTUM_FADE_REGIMES:
                logger.debug(
                    "momentum_fade_regime_mismatch",
                    regime=regime.value if regime else None,
                    momentum_share=momentum_share,
                )
                return None

        if trending_up is None:
            return None

        # Counter the trend direction
        outcome_direction = "NO" if trending_up else "YES"
        direction = SignalDirection.LONG

        # Confidence: scales with dominance excess and regime clarity
        regime_boost = 0.10 if regime in {MarketRegime.MEAN_REVERTING, MarketRegime.QUIET} else 0.0
        confidence = min(
            0.88,
            0.50 + (momentum_share - self.MOMENTUM_DOMINANCE_THRESHOLD) * 1.5 + regime_boost,
        )

        if confidence < self.min_confidence:
            return None

        return Signal(
            market_id=str(market.id),
            outcome_id=self._get_outcome_id(market_data, outcome_direction),
            outcome_direction=outcome_direction,
            direction=direction,
            strength=confidence,
            source=self.name,
            metadata={
                "counter_type": self.MOMENTUM_FADE,
                "momentum_share": momentum_share,
                "regime": regime.value if regime else None,
                "stop_loss_pct": self.STOP_LOSS_PCT,
                "take_profit_pct": self.TAKE_PROFIT_PCT,
                "max_hold_hours": self.MAX_HOLD_HOURS,
            },
        )

    def _check_crowding_unwind(
        self,
        market: object,
        market_data: MarketData,
        concentration: dict,
        regime: Optional[MarketRegime],
        trending_up: Optional[bool],
        context: StrategyContext,
    ) -> Optional[Signal]:
        """
        CROWDING_UNWIND: Fade overcrowded strategies when squeeze risk is high.

        Conditions:
        - Single archetype > 60% of market volume
        - squeeze_risk from ExploitabilityScore > 0.5
        - Regime is HIGH_VOLATILITY (where squeezes materialise)
        """
        dominant_share = concentration.get("dominant_share", 0.0)
        dominant_archetype = concentration.get("dominant_archetype")

        if dominant_share < self.CROWDING_THRESHOLD:
            return None

        squeeze_risk = self._get_squeeze_risk(context)
        if squeeze_risk < self.SQUEEZE_RISK_THRESHOLD:
            return None

        if self.regime_confirmation_required:
            if regime is None or regime not in _CROWDING_UNWIND_REGIMES:
                logger.debug(
                    "crowding_unwind_regime_mismatch",
                    regime=regime.value if regime else None,
                    dominant_share=dominant_share,
                )
                return None

        if trending_up is None:
            return None

        outcome_direction = "NO" if trending_up else "YES"
        direction = SignalDirection.LONG

        # Confidence scales with crowding severity and squeeze risk
        confidence = min(
            0.85,
            0.45
            + (dominant_share - self.CROWDING_THRESHOLD) * 1.2
            + squeeze_risk * 0.20,
        )

        if confidence < self.min_confidence:
            return None

        return Signal(
            market_id=str(market.id),
            outcome_id=self._get_outcome_id(market_data, outcome_direction),
            outcome_direction=outcome_direction,
            direction=direction,
            strength=confidence,
            source=self.name,
            metadata={
                "counter_type": self.CROWDING_UNWIND,
                "dominant_archetype": str(dominant_archetype),
                "dominant_share": dominant_share,
                "squeeze_risk": squeeze_risk,
                "regime": regime.value if regime else None,
                "stop_loss_pct": self.STOP_LOSS_PCT,
                "take_profit_pct": self.TAKE_PROFIT_PCT,
                "max_hold_hours": self.MAX_HOLD_HOURS,
            },
        )

    def _check_cascade_exhaustion(
        self,
        market: object,
        market_data: MarketData,
        context: StrategyContext,
        trending_up: Optional[bool],
    ) -> Optional[Signal]:
        """
        CASCADE_EXHAUSTION: Fade bot-driven cascades at the EXHAUSTED stage.

        Conditions:
        - Cascade stage = EXHAUSTED (from external_data or exploitability_metrics)
        - bot_activity_score > 0.7
        - Price has been trending in the cascade direction

        No regime confirmation required: cascade exhaustion is a microstructure
        signal — regime context is already embedded in the cascade state.
        """
        cascade_stage = self._get_cascade_stage(market_data, context)
        if cascade_stage != "EXHAUSTED":
            return None

        bot_score = self._get_bot_activity_score(market_data, context)
        if bot_score < self.CASCADE_BOT_SCORE_THRESHOLD:
            return None

        if trending_up is None:
            return None

        outcome_direction = "NO" if trending_up else "YES"
        direction = SignalDirection.LONG

        # Confidence boosted by bot score excess (more bots = more predictable overshoot)
        confidence = min(
            0.88,
            0.52 + (bot_score - self.CASCADE_BOT_SCORE_THRESHOLD) * 1.2,
        )

        if confidence < self.min_confidence:
            return None

        return Signal(
            market_id=str(market.id),
            outcome_id=self._get_outcome_id(market_data, outcome_direction),
            outcome_direction=outcome_direction,
            direction=direction,
            strength=confidence,
            source=self.name,
            metadata={
                "counter_type": self.CASCADE_EXHAUSTION,
                "cascade_stage": cascade_stage,
                "bot_activity_score": bot_score,
                "stop_loss_pct": self.STOP_LOSS_PCT,
                "take_profit_pct": self.TAKE_PROFIT_PCT,
                "max_hold_hours": self.MAX_HOLD_HOURS,
            },
        )

    # ------------------------------------------------------------------
    # Data accessors (all with graceful fallbacks)
    # ------------------------------------------------------------------

    def _get_concentration(self, market_data: MarketData) -> Optional[dict]:
        """
        Read pre-computed concentration dict from market_data.external_data.

        Expected key: "strategy_concentration"
        Fallback: market_data.factors.strategy_distribution (Phase 4 path)
        """
        ext = getattr(market_data, "external_data", None) or {}
        concentration = ext.get("strategy_concentration")
        if concentration:
            return concentration

        # Phase 4 fallback: factor_calculator populates factors directly
        factors = getattr(market_data, "factors", None)
        dist = getattr(factors, "strategy_distribution", None) if factors else None
        if dist:
            dominant = max(dist, key=dist.get)
            return {
                "distribution": dist,
                "dominant_archetype": dominant,
                "dominant_share": dist[dominant],
                "hhi": sum(v ** 2 for v in dist.values()),
            }

        return None

    def _get_squeeze_risk(self, context: StrategyContext) -> float:
        """Extract squeeze_risk from ExploitabilityScore in context."""
        metrics = getattr(context, "exploitability_metrics", None)
        return float(getattr(metrics, "squeeze_risk", 0.0))

    def _get_cascade_stage(
        self, market_data: MarketData, context: StrategyContext
    ) -> Optional[str]:
        """
        Extract cascade stage string (EARLY / MIDDLE / LATE / EXHAUSTED).

        Checked in priority order:
        1. market_data.external_data["cascade_stage"]
        2. context.exploitability_metrics.cascade_stage
        3. context.market_context.cascade_stage
        """
        ext = getattr(market_data, "external_data", None) or {}
        stage = ext.get("cascade_stage")
        if stage:
            return str(stage).upper()

        for obj in (
            getattr(context, "exploitability_metrics", None),
            getattr(context, "market_context", None),
        ):
            for attr in ("cascade_stage", "herding_cascade_stage", "cascade_phase"):
                val = getattr(obj, attr, None) if obj else None
                if val is not None:
                    return str(val).upper()

        return None

    def _get_bot_activity_score(
        self, market_data: MarketData, context: StrategyContext
    ) -> float:
        """
        Extract bot activity score (0-1) from external_data or factors.

        Priority:
        1. market_data.external_data["bot_activity_score"]
        2. market_data.factors.bot_activity_score
        3. context.exploitability_metrics.bot_activity_score
        """
        ext = getattr(market_data, "external_data", None) or {}
        score = ext.get("bot_activity_score")
        if score is not None:
            return float(score)

        factors = getattr(market_data, "factors", None)
        for attr in ("bot_activity_score", "bot_score", "bot_activity"):
            val = getattr(factors, attr, None) if factors else None
            if val is not None:
                return float(val)

        metrics = getattr(context, "exploitability_metrics", None)
        for attr in ("bot_activity_score", "bot_score"):
            val = getattr(metrics, attr, None) if metrics else None
            if val is not None:
                return float(val)

        return 0.0

    def _is_trending_up(self, market_data: MarketData) -> Optional[bool]:
        """
        Determine if price is trending up from the last MIN_PRICE_TREND_BARS closes.

        Returns True (trending up), False (trending down), None (insufficient data).
        """
        ohlcv = getattr(market_data, "ohlcv", None)
        if ohlcv is None or len(ohlcv) < self.MIN_PRICE_TREND_BARS:
            return None

        closes = ohlcv["close"].tail(self.MIN_PRICE_TREND_BARS).values
        return float(closes[-1]) > float(closes[0])

    def _get_outcome_id(
        self, market_data: MarketData, outcome_direction: str
    ) -> Optional[str]:
        """
        Get outcome_id for "YES" or "NO" from market_data.all_outcomes.

        Matches by outcome title first; falls back to positional (YES=0, NO=1).
        """
        outcomes = getattr(market_data, "all_outcomes", None)
        if not outcomes:
            return None

        target = outcome_direction.lower()
        for outcome in outcomes:
            title = str(
                getattr(outcome, "title", "") or getattr(outcome, "name", "")
            ).lower()
            if title == target or title.startswith(target):
                return str(
                    getattr(outcome, "id", getattr(outcome, "outcome_id", None))
                )

        # Positional fallback: first outcome = YES, second = NO
        idx = 0 if target == "yes" else 1
        if idx < len(outcomes):
            return str(
                getattr(outcomes[idx], "id", getattr(outcomes[idx], "outcome_id", None))
            )

        return None

    def _empty_result(
        self,
        reason: str,
        metadata: Optional[dict] = None,
    ) -> StrategyResult:
        """Return an empty StrategyResult with a reason tag."""
        return StrategyResult(
            strategy_name=self.name,
            signals=[],
            confidence=0.0,
            market_conditions={"filtered": True, "reason": reason},
            metadata=metadata or {},
            timestamp=datetime.now(timezone.utc),
        )
