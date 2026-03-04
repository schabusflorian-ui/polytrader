"""
Market Efficiency Strategy for Agent 07.

Focuses on trading in inefficient markets while avoiding bot-dominated markets.
Institutional-grade: adaptive mean reversion, volatility/time-decay filters,
multi-horizon alignment, optional orderbook confirmation, priority-based sizing.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Sequence, Tuple

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter
from polytrader.signals.polymarket.stable_regime_provider import StableRegimeProvider

logger = get_logger(__name__)


def _get_time_to_close_hours(market: Market, current_time: Optional[datetime] = None) -> Optional[float]:
    """Hours until market closes; None if no end_date."""
    if not getattr(market, "end_date", None):
        return None
    end = market.end_date
    if isinstance(end, str):
        try:
            from dateutil.parser import parse
            end = parse(end)
        except (ValueError, TypeError, AttributeError):
            return None
    now = current_time or datetime.now(timezone.utc)
    delta = end - now
    return max(0.0, delta.total_seconds() / 3600)


def _recent_volatility_from_bars(bars: list, lookback: int = 20) -> float:
    """Std of returns over last lookback bars. Returns 0 if insufficient data."""
    if not bars or len(bars) < lookback + 1:
        return 0.0
    recent = bars[-lookback:]
    returns = []
    for i in range(1, len(recent)):
        prev = float(getattr(recent[i - 1], "close", 0) or 0)
        curr = float(getattr(recent[i], "close", 0) or 0)
        if prev and prev > 0:
            returns.append((curr - prev) / prev)
    if len(returns) < 2:
        return 0.0
    import statistics
    return float(statistics.stdev(returns))


def _adaptive_threshold_from_bars(bars: list, lookback: int = 20, min_pct: float = 0.02, max_pct: float = 0.10) -> float:
    """Volatility-based deviation threshold (ATR-like). Clamped to [min_pct, max_pct]."""
    vol = _recent_volatility_from_bars(bars, lookback)
    # ~2 sigma move as threshold
    threshold = 2.0 * vol if vol > 0 else min_pct
    return max(min_pct, min(max_pct, threshold))


def _multi_horizon_deviations(bars: list, horizons: Sequence[int]) -> list[Tuple[float, float]]:
    """For each horizon, (sma, deviation) where deviation = (current - sma) / sma. Requires enough bars."""
    if not bars:
        return []
    current = float(getattr(bars[-1], "close", 0) or 0)
    if not current:
        return []
    results = []
    for h in horizons:
        if len(bars) < h:
            continue
        window = bars[-h:]
        prices = [float(getattr(b, "close", 0) or 0) for b in window]
        if not all(prices):
            continue
        sma = sum(prices) / len(prices)
        if sma and sma > 0:
            dev = (current - sma) / sma
            results.append((sma, dev))
    return results


def _orderbook_imbalance_confidence_boost(orderbook: Optional[OrderbookSnapshot], deviation: float) -> float:
    """
    In INEFFICIENT markets, optional confidence boost when orderbook supports direction,
    or reduction when orderbook contradicts direction (for sizing).
    deviation < 0 => expect buy (bid support); deviation > 0 => expect sell (ask pressure).
    Returns multiplier in [0.9, 1.1].
    """
    if not orderbook or deviation == 0:
        return 1.0
    imb = getattr(orderbook, "imbalance_ratio", None)
    if imb is None and getattr(orderbook, "best_bid_size", None) is not None and getattr(orderbook, "best_ask_size", None) is not None:
        try:
            bid_sz = float(orderbook.best_bid_size or 0)
            ask_sz = float(orderbook.best_ask_size or 0)
            imb = (bid_sz / ask_sz) if ask_sz else 1.0
        except (ValueError, TypeError, ZeroDivisionError, AttributeError):
            imb = None
    if imb is None and getattr(orderbook, "bid_depth", None) is not None and getattr(orderbook, "ask_depth", None) is not None:
        try:
            imb = float(orderbook.bid_depth / orderbook.ask_depth) if orderbook.ask_depth else 1.0
        except (ValueError, TypeError, ZeroDivisionError, AttributeError):
            imb = None
    if imb is None:
        return 1.0
    # deviation < 0 => we buy => bid support (imb > 1) is good => boost; ask pressure (imb < 1) => reduce
    if deviation < 0 and imb > 1.1:
        return 1.05
    if deviation < 0 and imb < 0.9:
        return 0.92
    if deviation > 0 and imb < 0.9:
        return 1.05
    if deviation > 0 and imb > 1.1:
        return 0.92
    return 1.0


class MarketEfficiencyStrategy(BaseStrategy):
    """Strategy that targets inefficient markets and avoids bot-dominated ones.
    Uses adaptive mean reversion, volatility/time-decay filters, and priority-based sizing.
    """

    def __init__(
        self,
        name: str = "market_efficiency_strategy",
        version: str = "3.0.0",
        efficiency_threshold: float = 0.50,
        min_priority: float = 0.65,
        min_bars: int = 40,
        horizons: Tuple[int, ...] = (10, 20, 40),
        horizon_weights: Optional[Tuple[float, ...]] = (0.2, 0.5, 0.3),
        min_horizons_agree: Optional[int] = None,
        min_edge_ratio: float = 1.5,
        min_time_to_close_hours: float = 24.0,
        max_time_to_close_hours: float = 96.0,
        max_hold_hours: Optional[float] = 72.0,
        use_volatility_filter: bool = True,
        high_vol_threshold: float = 0.15,
        high_vol_hard_cap: float = 0.25,
        high_vol_confidence_scale: float = 0.7,
        use_orderbook_in_inefficient: bool = True,
        adaptive_threshold_min_pct: float = 0.025,
        adaptive_threshold_max_pct: float = 0.10,
        use_stable_regime: bool = True,
        min_confirmation_minutes: float = 15.0,
        min_consecutive_regime_runs: int = 3,
        min_opportunity_seconds: float = 10.0,
        regime_size_multiplier_semi: float = 0.65,
    ):
        """Initialize Market Efficiency Strategy.

        Args:
            name: Strategy name
            version: Strategy version
            efficiency_threshold: Maximum efficiency score to target (0.50 = only clearly inefficient)
            min_priority: Minimum priority score to trade (0.65 = high-priority only)
            min_bars: Minimum OHLCV bars (for multi-horizon)
            horizons: SMA horizons for alignment (e.g. 10, 20, 40)
            horizon_weights: Weights for weighted deviation (default 0.2, 0.5, 0.3 for 10,20,40)
            min_horizons_agree: Require this many horizons to agree; None = require all
            min_edge_ratio: Require |deviation| >= min_edge_ratio * adaptive_threshold (e.g. 1.5)
            min_time_to_close_hours: Skip if time to close < this (avoid settlement)
            max_time_to_close_hours: Skip if time to close > this (sweet spot 24-96h)
            max_hold_hours: Suggested max hold for risk controls (e.g. 72)
            use_volatility_filter: Scale confidence in high-vol regime
            high_vol_threshold: Volatility above this scales down confidence
            high_vol_hard_cap: No trade if vol >= this (avoid worst regimes)
            high_vol_confidence_scale: Multiplier when vol > high_vol_threshold
            use_orderbook_in_inefficient: Use orderbook for confirmation in INEFFICIENT
            adaptive_threshold_min_pct: Min deviation threshold (adaptive)
            adaptive_threshold_max_pct: Max deviation threshold (adaptive)
            use_stable_regime: Use stable regime (confirm change over 15 min / N runs)
            min_confirmation_minutes: Minutes to confirm regime change
            min_consecutive_regime_runs: Consecutive runs to confirm regime
            min_opportunity_seconds: Skip when arbitrage opportunity < this (HFT-dominated)
            regime_size_multiplier_semi: Size multiplier in SEMI_EFFICIENT (0-1)
        """
        super().__init__()
        self._name = name
        self._version = version
        self.efficiency_threshold = efficiency_threshold
        self.min_priority = min_priority
        self.min_bars = min_bars
        self.horizons = horizons
        self.horizon_weights = horizon_weights if horizon_weights is not None else (1.0 / len(horizons),) * len(horizons)
        self.min_horizons_agree = min_horizons_agree if min_horizons_agree is not None else len(horizons)
        self.min_edge_ratio = min_edge_ratio
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_hours = max_time_to_close_hours
        self.max_hold_hours = max_hold_hours
        self.use_volatility_filter = use_volatility_filter
        self.high_vol_threshold = high_vol_threshold
        self.high_vol_hard_cap = high_vol_hard_cap
        self.high_vol_confidence_scale = high_vol_confidence_scale
        self.use_orderbook_in_inefficient = use_orderbook_in_inefficient
        self.adaptive_threshold_min_pct = adaptive_threshold_min_pct
        self.adaptive_threshold_max_pct = adaptive_threshold_max_pct
        self.use_stable_regime = use_stable_regime
        self.min_confirmation_minutes = min_confirmation_minutes
        self.min_consecutive_regime_runs = min_consecutive_regime_runs
        self.min_opportunity_seconds = min_opportunity_seconds
        self.regime_size_multiplier_semi = regime_size_multiplier_semi
        self.efficiency_scorer = MarketEfficiencyScorer()
        self.arbitrage_filter = AntiArbitrageFilter()
        self._stable_regime_provider = (
            StableRegimeProvider(
                min_confirmation_minutes=min_confirmation_minutes,
                min_consecutive_runs=min_consecutive_regime_runs,
            )
            if use_stable_regime
            else None
        )

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    def get_metadata(self) -> dict:
        """Get strategy metadata."""
        return {
            "name": self.name,
            "version": self.version,
            "description": "Targets inefficient markets; edge concentration, regime sizing, 24-96h window, vol cap",
            "categories_preferred": None,
            "categories_excluded": None,
            "min_volume_24h": Decimal("1000"),
            "max_volume_24h": Decimal("100000"),
            "min_liquidity": Decimal("500"),  # Reduced from 5000 for more market coverage
            "max_liquidity": Decimal("50000"),
            "min_time_to_close_hours": self.min_time_to_close_hours,
            "max_time_to_close_hours": self.max_time_to_close_hours,
            "parameters": {
                "efficiency_threshold": self.efficiency_threshold,
                "min_priority": self.min_priority,
                "horizons": list(self.horizons),
                "horizon_weights": list(self.horizon_weights),
                "min_horizons_agree": self.min_horizons_agree,
                "min_edge_ratio": self.min_edge_ratio,
                "max_hold_hours": self.max_hold_hours,
                "high_vol_hard_cap": self.high_vol_hard_cap,
                "regime_size_multiplier_semi": self.regime_size_multiplier_semi,
            },
        }

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Risk controls aligned with mean-reversion edge: tight stop, target from edge, time exit."""
        controls = []
        max_hold_hours = self.max_hold_hours
        if signal.metadata and signal.metadata.get("max_hold_hours") is not None:
            try:
                max_hold_hours = float(signal.metadata["max_hold_hours"])
            except (TypeError, ValueError):
                pass
        regime_mult = 1.0
        if signal.metadata and signal.metadata.get("regime_size_multiplier"):
            try:
                regime_mult = float(signal.metadata["regime_size_multiplier"])
            except (TypeError, ValueError):
                pass
        # Stop-loss: -7% (mean reversion failure)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.07"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "mean_reversion_failure",
                },
            )
        )
        # Take-profit: +15% (typical mean reversion capture; regime-scaled would use smaller in SEMI)
        target_pct = Decimal("0.15") if regime_mult >= 0.9 else Decimal("0.12")
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=target_pct,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "mean_reversion_capture",
                },
            )
        )
        # Time-based exit: max_hold_hours from entry
        if max_hold_hours is not None and max_hold_hours > 0:
            exit_at = datetime.now(timezone.utc) + timedelta(hours=max_hold_hours)
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TIME_BASED_EXIT,
                    time_based_exit_at=exit_at,
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                    metadata={
                        "strategy": self.name,
                        "strategy_version": self.version,
                        "rationale": "max_hold_window",
                        "max_hold_hours": max_hold_hours,
                    },
                )
            )
        return controls

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for efficiency-based trading opportunity.
        Uses adaptive threshold, multi-horizon alignment, time-to-close and volatility filters,
        optional orderbook confirmation, and priority-based confidence.
        """
        try:
            is_dominated, skip_reason = self.arbitrage_filter.should_skip_market(
                market,
                orderbook=market_data.orderbook if market_data else None,
                orderbook_history=(
                    market_data.orderbook_history if market_data else None
                ),
                min_opportunity_seconds=self.min_opportunity_seconds,
            )
            if is_dominated:
                logger.debug(
                    "market_skipped_arbitrage",
                    market_id=market.id,
                    reason=skip_reason,
                )
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"market_id": market.id, "skipped": True, "reason": skip_reason},
                    timestamp=datetime.now(timezone.utc),
                )

            efficiency_score = self.efficiency_scorer.calculate_efficiency_score(
                market=market,
                orderbook=market_data.orderbook,
                orderbook_history=market_data.orderbook_history,
                ohlcv=market_data.ohlcv,
            )

            logger.info(
                "efficiency_analysis",
                market_id=market.id,
                efficiency=efficiency_score.efficiency_score,
                bot_activity=efficiency_score.bot_activity_score,
                regime=efficiency_score.regime,
                priority=efficiency_score.priority,
            )

            if efficiency_score.efficiency_score > self.efficiency_threshold:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "market_id": market.id,
                        "efficiency_score": efficiency_score.efficiency_score,
                        "reason": "Market too efficient",
                        "regime": str(efficiency_score.regime),
                    },
                    timestamp=datetime.now(timezone.utc),
                )

            if efficiency_score.priority < self.min_priority:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "market_id": market.id,
                        "priority": efficiency_score.priority,
                        "reason": "Priority too low",
                        "regime": str(efficiency_score.regime),
                    },
                    timestamp=datetime.now(timezone.utc),
                )

            # Optional: use stable regime to avoid whipsaw
            regime_to_use = efficiency_score.regime
            if self._stable_regime_provider is not None:
                stable_str = self._stable_regime_provider.get_stable_regime(
                    market.id, efficiency_score.regime
                )
                try:
                    regime_to_use = MarketRegime(stable_str)
                except (ValueError, TypeError):
                    regime_to_use = efficiency_score.regime
                if regime_to_use not in (
                    MarketRegime.INEFFICIENT,
                    MarketRegime.SEMI_EFFICIENT,
                ):
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={},
                        metadata={
                            "market_id": market.id,
                            "reason": "stable_regime_not_tradeable",
                            "stable_regime": stable_str,
                        },
                        timestamp=datetime.now(timezone.utc),
                    )

            # Time-to-close filter (align with Agent 08)
            hours_to_close = _get_time_to_close_hours(market, current_time=context.current_time)
            if hours_to_close is not None:
                if hours_to_close < self.min_time_to_close_hours:
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={},
                        metadata={
                            "market_id": market.id,
                            "reason": "too_close_to_expiry",
                            "hours_to_close": hours_to_close,
                        },
                        timestamp=datetime.now(timezone.utc),
                    )
                if hours_to_close > self.max_time_to_close_hours:
                    return StrategyResult(
                        strategy_name=self.name,
                        signals=[],
                        confidence=0.0,
                        market_conditions={},
                        metadata={
                            "market_id": market.id,
                            "reason": "too_far_from_expiry",
                            "hours_to_close": hours_to_close,
                        },
                        timestamp=datetime.now(timezone.utc),
                    )

            if not market_data.all_outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"market_id": market.id, "error": "No outcomes available"},
                    timestamp=datetime.now(timezone.utc),
                )

            bars = market_data.ohlcv_bars
            if not bars or len(bars) < self.min_bars:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"market_id": market.id, "error": "Insufficient OHLCV data", "bars": len(bars) if bars else 0},
                    timestamp=datetime.now(timezone.utc),
                )

            # Volatility regime
            vol = _recent_volatility_from_bars(bars, lookback=min(20, len(bars) - 1))
            if vol >= self.high_vol_hard_cap:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "market_id": market.id,
                        "reason": "volatility_hard_cap",
                        "volatility": vol,
                        "high_vol_hard_cap": self.high_vol_hard_cap,
                    },
                    timestamp=datetime.now(timezone.utc),
                )
            vol_scale = 1.0
            if self.use_volatility_filter and vol >= self.high_vol_threshold:
                vol_scale = self.high_vol_confidence_scale
                logger.debug(
                    "high_volatility_regime",
                    market_id=market.id,
                    volatility=vol,
                    scale=vol_scale,
                )

            # Adaptive threshold and multi-horizon
            adaptive_thresh = _adaptive_threshold_from_bars(
                bars,
                lookback=min(20, len(bars) - 1),
                min_pct=self.adaptive_threshold_min_pct,
                max_pct=self.adaptive_threshold_max_pct,
            )
            horizon_deviations = _multi_horizon_deviations(bars, self.horizons)
            if not horizon_deviations:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"market_id": market.id, "error": "Could not compute multi-horizon deviations"},
                    timestamp=datetime.now(timezone.utc),
                )

            # Weighted deviation (prefer medium horizon); fallback to median if weights mismatch
            deviations = [d for _, d in horizon_deviations]
            n = len(deviations)
            if n <= len(self.horizon_weights):
                weights = self.horizon_weights[:n]
                w_sum = sum(weights)
                deviation = sum(w * d for w, d in zip(weights, deviations)) / w_sum if w_sum else sum(deviations) / n
            else:
                median_idx = n // 2
                deviation = (deviations[median_idx - 1] + deviations[median_idx]) / 2 if n % 2 == 0 else deviations[median_idx]
            agree_count = sum(1 for d in deviations if (d < 0) == (deviation < 0))
            if agree_count < self.min_horizons_agree:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "market_id": market.id,
                        "reason": "horizons_disagree",
                        "agree_count": agree_count,
                        "required": self.min_horizons_agree,
                    },
                    timestamp=datetime.now(timezone.utc),
                )

            # Edge concentration: require deviation >= min_edge_ratio * adaptive threshold
            effective_thresh = self.min_edge_ratio * adaptive_thresh
            if abs(deviation) < effective_thresh:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "market_id": market.id,
                        "efficiency_score": efficiency_score.efficiency_score,
                        "regime": str(efficiency_score.regime),
                        "priority": efficiency_score.priority,
                        "deviation": deviation,
                        "adaptive_threshold": adaptive_thresh,
                        "min_edge_ratio": self.min_edge_ratio,
                        "reason": "deviation_below_min_edge_ratio_threshold",
                    },
                    timestamp=datetime.now(timezone.utc),
                )

            direction = SignalDirection.LONG if deviation < 0 else SignalDirection.SHORT
            edge_pct = abs(deviation)
            regime_size_multiplier = (
                self.regime_size_multiplier_semi
                if regime_to_use == MarketRegime.SEMI_EFFICIENT
                else 1.0
            )
            # Priority-based confidence; scale by (1 - efficiency), regime, vol, orderbook
            base_conf = min(0.9, efficiency_score.priority * 1.5)
            inefficiency_boost = 0.5 + (1.0 - efficiency_score.efficiency_score) * 0.5
            confidence = base_conf * inefficiency_boost * vol_scale * regime_size_multiplier
            if self.use_orderbook_in_inefficient and efficiency_score.regime == MarketRegime.INEFFICIENT and market_data.orderbook:
                ob_boost = _orderbook_imbalance_confidence_boost(market_data.orderbook, deviation)
                confidence = min(0.95, confidence * ob_boost)
            confidence = max(0.0, min(0.95, confidence))

            sma_ref = horizon_deviations[-1][0] if horizon_deviations else 0.0
            current_price = float(getattr(bars[-1], "close", 0) or 0)

            signal_meta = {
                "efficiency_score": str(efficiency_score.efficiency_score),
                "bot_activity": str(efficiency_score.bot_activity_score),
                "regime": str(efficiency_score.regime),
                "priority": str(efficiency_score.priority),
                "deviation": str(deviation),
                "edge_pct": str(edge_pct),
                "adaptive_threshold": str(adaptive_thresh),
                "min_edge_ratio": str(self.min_edge_ratio),
                "volatility": str(vol),
                "sma": str(sma_ref),
                "horizons_agree": str(agree_count),
                "regime_size_multiplier": str(regime_size_multiplier),
                "reasoning": (
                    f"Inefficient (score={efficiency_score.efficiency_score:.2f}, priority={efficiency_score.priority:.2f}). "
                    f"Dev={deviation:.2%}, thresh={effective_thresh:.2%}, edge_pct={edge_pct:.2%}, vol={vol:.4f}"
                ),
            }
            signal_meta["fair_value"] = str(self.estimate_fair_value(current_price, direction, confidence))
            if self.max_hold_hours is not None:
                signal_meta["max_hold_hours"] = str(self.max_hold_hours)
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.all_outcomes[0].id,
                direction=direction,
                strength=confidence,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata=signal_meta,
            )

            logger.info(
                "efficiency_signal_generated",
                market_id=market.id,
                direction=str(direction),
                confidence=confidence,
                priority=efficiency_score.priority,
                deviation=deviation,
                adaptive_threshold=adaptive_thresh,
            )

            result_metadata = {
                "market_id": market.id,
                "efficiency_score": efficiency_score.efficiency_score,
                "regime": str(efficiency_score.regime),
                "priority": efficiency_score.priority,
                "deviation": deviation,
                "edge_pct": edge_pct,
                "current_price": current_price,
                "sma": sma_ref,
                "adaptive_threshold": adaptive_thresh,
                "volatility": vol,
                "regime_size_multiplier": regime_size_multiplier,
            }
            if self.max_hold_hours is not None:
                result_metadata["max_hold_hours"] = self.max_hold_hours
            return StrategyResult(
                strategy_name=self.name,
                signals=[signal],
                confidence=confidence,
                market_conditions={"regime": str(efficiency_score.regime), "volatility": vol},
                metadata=result_metadata,
                timestamp=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.error(
                "strategy_error",
                strategy=self.name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"market_id": market.id, "error": str(e)},
                timestamp=datetime.now(timezone.utc),
            )
