"""
Tail Risk Optionality Strategy for Universa Tail Risk Agent (Agent 8).

Implements Spitznagel/Taleb-style tail optionality: small bets on low-probability
outcomes with large payoffs. Uses only ex-ante data (liquidity, volume,
time-to-resolution, current prices, realized volatility from OHLCV).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import uuid

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, RiskControl
from polytrader.core.models_polymarket import Market
from polytrader.core.types import SignalDirection, RiskControlType, RiskControlStatus
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.strategies.volatility_regime_detector import (
    VolatilityRegimeDetector,
    VolatilityRegime,
)

logger = get_logger(__name__)


class TailRiskOptionalityStrategy(BaseStrategy):
    """Universa-style tail risk optionality: small positions on extreme outcomes with large payoffs.

    Ex-ante only: tail = low price (low implied prob), optionality = payoff multiplier >= threshold.
    Optional volatility regime filter (e.g. trade in elevated vol).
    """

    def __init__(
        self,
        name: str = "tail_risk_optionality",
        version: str = "1.0.0",
        tail_probability_threshold: float = 0.10,
        optionality_multiplier: float = 10.0,
        min_liquidity: Optional[Decimal] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_time_to_close_hours: float = 24.0,
        max_time_to_close_days: float = 90.0,
        volatility_spike_threshold: Optional[float] = None,
        require_high_vol_regime: bool = False,
        min_ohlcv_bars: int = 5,
        base_strength: float = 0.3,
        strength_cap: float = 0.95,
        strength_vol_bump: float = 1.2,
        min_volatility_percentile: Optional[float] = None,
        max_time_exit_days: float = 60.0,
    ):
        """Initialize tail risk optionality strategy.

        Args:
            name: Strategy name for registry.
            version: Strategy version.
            tail_probability_threshold: Max price (implied prob) to consider outcome a "tail" (default 0.10).
            optionality_multiplier: Min payoff multiplier (1/price) to signal (default 10x).
            min_liquidity: Minimum market liquidity (ex-ante filter).
            min_volume_24h: Minimum 24h volume (ex-ante filter).
            min_time_to_close_hours: Min hours to resolution to enter.
            max_time_to_close_days: Max days to resolution to enter (avoid very long-dated).
            volatility_spike_threshold: If set, optionality strength scaled when vol above this (e.g. 2.0 = 2x baseline).
            require_high_vol_regime: If True, only signal when regime is HIGH_VOL or CRISIS.
            min_ohlcv_bars: Minimum OHLCV bars for volatility (skip if insufficient).
            base_strength: Base signal strength (default 0.3); strength = base + f(payoff_mult).
            strength_cap: Cap on signal strength (default 0.95).
            strength_vol_bump: Multiplier when vol elevated (default 1.2).
            min_volatility_percentile: If set (0-1), only signal when volatility_percentile >= this (ex-ante edge filter).
            max_time_exit_days: Max days for time-based exit when resolution is far (default 60).
            
        Note:
            Timing filters (min/max_time_to_close) are only applied when market has end_date.
            Markets without end_date can still generate signals based on price optionality alone.
        """
        super().__init__()
        self._name = name
        self._version = version
        self.tail_probability_threshold = tail_probability_threshold
        self.optionality_multiplier = optionality_multiplier
        self.min_liquidity = min_liquidity or Decimal("1000")
        self.min_volume_24h = min_volume_24h or Decimal("500")
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_days = max_time_to_close_days
        self.volatility_spike_threshold = volatility_spike_threshold
        self.require_high_vol_regime = require_high_vol_regime
        self.min_ohlcv_bars = min_ohlcv_bars
        self.base_strength = base_strength
        self.strength_cap = strength_cap
        self.strength_vol_bump = strength_vol_bump
        self.min_volatility_percentile = min_volatility_percentile
        self.max_time_exit_days = max_time_exit_days
        self._vol_detector = VolatilityRegimeDetector(lookback_periods=20)

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Tail risk profile: wide stop, large take-profit, time exit until resolution, no trailing stop."""
        controls: list[RiskControl] = []

        # Stop-loss: -15% (tighter than original -25%; shorter hold period
        # means less room needed for decay, and -25% was bleeding too much)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.15,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "tail_room_for_decay",
                    "risk_profile": "tail_risk",
                },
            )
        )

        # Take-profit: +50% (more realistic than +100%; with 14d max hold,
        # capturing +50% quickly is better than waiting for 2x that rarely comes)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.50,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "tail_large_payoff",
                    "risk_profile": "tail_risk",
                },
            )
        )

        # Time-based exit: resolution-aware (hold until just before resolution or max_time_exit_days)
        now = datetime.now(timezone.utc)
        max_exit = now + timedelta(days=int(self.max_time_exit_days))
        resolution_date = None
        if signal.metadata:
            end_iso = signal.metadata.get("market_end_date_iso")
            if end_iso:
                try:
                    from dateutil.parser import parse as parse_dt
                    resolution_date = parse_dt(end_iso) if isinstance(end_iso, str) else end_iso
                except (ImportError, ValueError, TypeError):
                    pass
        if resolution_date is not None:
            # Exit 1 day before resolution to avoid holding into settlement
            exit_before_resolution = resolution_date - timedelta(days=1)
            exit_at = min(max_exit, exit_before_resolution)
            if exit_at <= now:
                exit_at = now + timedelta(days=1)
        else:
            exit_at = max_exit
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "tail_hold_until_resolution",
                    "risk_profile": "tail_risk",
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
        """Identify tail outcomes (low price = high optionality) and emit BUY signal for that outcome."""
        try:
            # Defensive: outcomes required
            if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
                return StrategyResult.no_signal(
                    reason="no_outcomes",
                    metadata={"market_id": market.id},
                    strategy_name=self.name,
                )

            # Ex-ante filters: liquidity, volume
            liquidity = getattr(market, "liquidity", None) or Decimal("0")
            volume_24h = getattr(market, "volume_24h", None) or Decimal("0")
            if liquidity < self.min_liquidity or volume_24h < self.min_volume_24h:
                return StrategyResult.no_signal(
                    reason="insufficient_liquidity_or_volume",
                    metadata={"market_id": market.id, "liquidity": str(liquidity), "volume_24h": str(volume_24h)},
                    strategy_name=self.name,
                )

            # Ex-ante: time to resolution (optional - skip timing filters if no end_date)
            now = context.current_time or market_data.timestamp or datetime.now(timezone.utc)
            time_to_close = None
            has_end_date = bool(market.end_date)
            
            if has_end_date:
                if isinstance(market.end_date, str):
                    from dateutil.parser import parse as parse_dt
                    end_dt = parse_dt(market.end_date)
                else:
                    end_dt = market.end_date
                time_to_close = (end_dt - now).total_seconds() / 3600.0
                
                # Only apply timing filters if we have end_date
                if time_to_close < self.min_time_to_close_hours:
                    return StrategyResult.no_signal(
                        reason="too_close_to_resolution",
                        metadata={"market_id": market.id, "hours_to_close": time_to_close},
                        strategy_name=self.name,
                    )
                if time_to_close > self.max_time_to_close_days * 24:
                    return StrategyResult.no_signal(
                        reason="too_far_to_resolution",
                        metadata={"market_id": market.id, "hours_to_close": time_to_close},
                        strategy_name=self.name,
                    )
            else:
                # No end_date - skip timing filters, proceed with price-based signal
                end_dt = None  # Define when no end_date to avoid UnboundLocalError
                logger.debug(
                    "no_end_date_skipping_timing_filters",
                    market_id=market.id,
                )

            # Volatility regime (optional): from OHLCV if available
            vol_regime_ok = True
            if self.require_high_vol_regime or self.volatility_spike_threshold is not None:
                price_history = self._price_history_from_market_data(market_data)
                if len(price_history) >= self.min_ohlcv_bars:
                    regime_metrics = self._vol_detector.detect_regime(
                        price_history=price_history,
                        liquidity=liquidity,
                    )
                    vol_regime_ok = regime_metrics.regime in (VolatilityRegime.HIGH_VOL, VolatilityRegime.CRISIS)
                    if self.require_high_vol_regime and not vol_regime_ok:
                        return StrategyResult.no_signal(
                            reason="regime_not_high_vol",
                            metadata={"market_id": market.id, "regime": regime_metrics.regime.value},
                            strategy_name=self.name,
                        )
                else:
                    if self.require_high_vol_regime:
                        return StrategyResult.no_signal(
                            reason="insufficient_ohlcv_for_regime",
                            metadata={"market_id": market.id},
                            strategy_name=self.name,
                        )
            # Ex-ante edge filter: require elevated volatility percentile if set (reduces fair-lottery tickets)
            if self.min_volatility_percentile is not None and self.min_volatility_percentile > 0:
                price_history = self._price_history_from_market_data(market_data)
                if len(price_history) >= self.min_ohlcv_bars:
                    regime_metrics = self._vol_detector.detect_regime(
                        price_history=price_history,
                        liquidity=liquidity,
                    )
                    if regime_metrics.volatility_percentile < self.min_volatility_percentile:
                        return StrategyResult.no_signal(
                            reason="volatility_below_edge_threshold",
                            metadata={
                                "market_id": market.id,
                                "volatility_percentile": regime_metrics.volatility_percentile,
                                "min_volatility_percentile": self.min_volatility_percentile,
                            },
                            strategy_name=self.name,
                        )

            # Find tail outcome: lowest price among outcomes (binary: one Yes, one No)
            outcomes = list(market_data.all_outcomes)
            tail_outcome = None
            tail_price = 1.0
            for o in outcomes:
                p = float(o.price) if o.price is not None else 0.5
                if p <= self.tail_probability_threshold and p < tail_price:
                    tail_price = p
                    tail_outcome = o

            if tail_outcome is None or tail_price <= 0:
                return StrategyResult.no_signal(
                    reason="no_tail_outcome",
                    metadata={"market_id": market.id, "tail_probability_threshold": self.tail_probability_threshold},
                    strategy_name=self.name,
                )

            # Optionality: payoff = 1/price (binary pays 1)
            payoff_mult = 1.0 / tail_price if tail_price > 0 else 0.0
            if payoff_mult < self.optionality_multiplier:
                return StrategyResult.no_signal(
                    reason="optionality_below_threshold",
                    metadata={
                        "market_id": market.id,
                        "payoff_multiplier": payoff_mult,
                        "optionality_multiplier": self.optionality_multiplier,
                    },
                    strategy_name=self.name,
                )

            # Signal strength: base + optionality component, capped; optional vol bump (configurable)
            strength = min(
                self.strength_cap,
                self.base_strength + 0.1 * (payoff_mult / max(1, self.optionality_multiplier)),
            )
            if self.volatility_spike_threshold is not None and vol_regime_ok and len(
                self._price_history_from_market_data(market_data)
            ) >= self.min_ohlcv_bars:
                regime_metrics = self._vol_detector.detect_regime(
                    price_history=self._price_history_from_market_data(market_data),
                    liquidity=liquidity,
                )
                if regime_metrics.volatility_percentile >= (self.volatility_spike_threshold - 0.2):
                    strength = min(self.strength_cap, strength * self.strength_vol_bump)

            # Use outcome.id for signal (critical). Pass market end_date for resolution-aware time exit.
            end_date_iso = end_dt.isoformat() if end_dt and hasattr(end_dt, "isoformat") else "unknown"
            signal = Signal(
                market_id=market.id,
                outcome_id=tail_outcome.id,
                direction=SignalDirection.LONG,
                strength=round(strength, 4),
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "tail_price": str(tail_price),
                    "payoff_multiplier": str(round(payoff_mult, 2)),
                    "strategy": "tail_risk_optionality",
                    "agent": "universa_tail_risk",
                    "market_end_date_iso": end_date_iso,
                    "fair_value": str(self.estimate_fair_value(float(tail_price), SignalDirection.LONG, round(strength, 4))),
                },
            )

            logger.info(
                "tail_risk_signal_generated",
                market_id=market.id,
                outcome_id=tail_outcome.id,
                tail_price=tail_price,
                payoff_mult=payoff_mult,
                strength=strength,
            )

            return StrategyResult.with_signals(
                signals=[signal],
                confidence=strength,
                market_conditions={"tail_optionality": True, "regime_ok": vol_regime_ok},
                metadata={
                    "market_id": market.id,
                    "outcome_id": tail_outcome.id,
                    "tail_price": tail_price,
                    "payoff_multiplier": payoff_mult,
                    "hours_to_close": time_to_close,
                },
                strategy_name=self.name,
            )

        except Exception as e:
            logger.error(
                "tail_risk_strategy_error",
                strategy=self.name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
            return StrategyResult.no_signal(
                reason=str(e),
                metadata={"market_id": market.id},
                strategy_name=self.name,
            )

    def _price_history_from_market_data(self, market_data: MarketData) -> list[float]:
        """Extract list of close prices from OHLCV for volatility/regime (ex-ante)."""
        if market_data.ohlcv is not None and not market_data.ohlcv.empty:
            if "close" in market_data.ohlcv.columns:
                return market_data.ohlcv["close"].dropna().astype(float).tolist()
        if market_data.ohlcv_bars:
            return [float(b.close) for b in market_data.ohlcv_bars if getattr(b, "close", None) is not None]
        return []
