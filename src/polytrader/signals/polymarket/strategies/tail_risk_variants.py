"""
Tail Risk Strategy Variants for Paper Trading Comparison.

Variants to test different financing/allocation approaches:
1. TailRiskVolScaled - Vol-regime based position scaling (reduce in calm, increase in stress)
2. FavoriteOverpricingStrategy - Income leg: short overpriced favorites (buy underdog)
3. TailRiskFinanced - Combined: tail + short-favorite financing in one strategy

Compare these in paper trading to find the best Universa-style approach.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import uuid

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


# =============================================================================
# Variant 1: Vol-Scaled Tail Risk
# =============================================================================


class TailRiskVolScaledStrategy(BaseStrategy):
    """Tail risk with vol-regime based position scaling.

    - Low vol (NORMAL): strength *= low_vol_scale (default 0.5) — reduce exposure, less bleed.
    - High vol (HIGH_VOL, CRISIS): strength *= high_vol_scale (default 1.5) — concentrate when tails mispriced.
    - Otherwise: strength unchanged.

    This variant doesn't skip signals in low vol; it just sizes them smaller.
    """

    def __init__(
        self,
        name: str = "tail_risk_vol_scaled",
        version: str = "1.0.0",
        tail_probability_threshold: float = 0.10,
        optionality_multiplier: float = 10.0,
        min_liquidity: Optional[Decimal] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_time_to_close_hours: float = 24.0,
        max_time_to_close_days: float = 90.0,
        min_ohlcv_bars: int = 5,
        base_strength: float = 0.3,
        strength_cap: float = 0.95,
        low_vol_scale: float = 0.5,
        high_vol_scale: float = 1.5,
        max_time_exit_days: float = 60.0,
    ):
        super().__init__()
        self._name = name
        self._version = version
        self.tail_probability_threshold = tail_probability_threshold
        self.optionality_multiplier = optionality_multiplier
        self.min_liquidity = min_liquidity or Decimal("1000")
        self.min_volume_24h = min_volume_24h or Decimal("500")
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_days = max_time_to_close_days
        self.min_ohlcv_bars = min_ohlcv_bars
        self.base_strength = base_strength
        self.strength_cap = strength_cap
        self.low_vol_scale = low_vol_scale
        self.high_vol_scale = high_vol_scale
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
        """Tail risk profile: wide stop, large take-profit, resolution-aware time exit."""
        controls: list[RiskControl] = []
        now = datetime.now(timezone.utc)

        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.25,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": "tail_risk"},
            )
        )
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=1.0,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": "tail_risk"},
            )
        )

        # Resolution-aware time exit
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
            exit_at = min(max_exit, resolution_date - timedelta(days=1))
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
                metadata={"strategy": self.name, "risk_profile": "tail_risk"},
            )
        )
        return controls

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Tail signal with vol-regime based strength scaling."""
        try:
            if not market_data.all_outcomes:
                return StrategyResult.no_signal(reason="no_outcomes", metadata={"market_id": market.id}, strategy_name=self.name)

            liquidity = getattr(market, "liquidity", None) or Decimal("0")
            volume_24h = getattr(market, "volume_24h", None) or Decimal("0")
            if liquidity < self.min_liquidity or volume_24h < self.min_volume_24h:
                return StrategyResult.no_signal(reason="insufficient_liquidity_or_volume", metadata={"market_id": market.id}, strategy_name=self.name)

            # Time filters are optional - skip if no end_date
            now = context.current_time or datetime.now(timezone.utc)
            if market.end_date:
                if isinstance(market.end_date, str):
                    from dateutil.parser import parse as parse_dt
                    end_dt = parse_dt(market.end_date)
                else:
                    end_dt = market.end_date
                time_to_close = (end_dt - now).total_seconds() / 3600.0
                if time_to_close < self.min_time_to_close_hours or time_to_close > self.max_time_to_close_days * 24:
                    return StrategyResult.no_signal(reason="time_filter", metadata={"market_id": market.id}, strategy_name=self.name)

            # Find tail outcome
            outcomes = list(market_data.all_outcomes)
            tail_outcome = None
            tail_price = 1.0
            for o in outcomes:
                p = float(o.price) if o.price is not None else 0.5
                if p <= self.tail_probability_threshold and p < tail_price:
                    tail_price = p
                    tail_outcome = o

            if tail_outcome is None or tail_price <= 0:
                return StrategyResult.no_signal(reason="no_tail_outcome", metadata={"market_id": market.id}, strategy_name=self.name)

            payoff_mult = 1.0 / tail_price
            if payoff_mult < self.optionality_multiplier:
                return StrategyResult.no_signal(reason="optionality_below_threshold", metadata={"market_id": market.id}, strategy_name=self.name)

            # Base strength
            strength = min(self.strength_cap, self.base_strength + 0.1 * (payoff_mult / max(1, self.optionality_multiplier)))

            # Vol-regime scaling
            vol_scale = 1.0
            regime_label = "unknown"
            price_history = self._price_history_from_market_data(market_data)
            if len(price_history) >= self.min_ohlcv_bars:
                regime_metrics = self._vol_detector.detect_regime(price_history=price_history, liquidity=liquidity)
                regime_label = regime_metrics.regime.value
                if regime_metrics.regime in (VolatilityRegime.HIGH_VOL, VolatilityRegime.CRISIS):
                    vol_scale = self.high_vol_scale
                elif regime_metrics.regime == VolatilityRegime.NORMAL:
                    vol_scale = self.low_vol_scale
                # LOW_VOL: even lower scale
                elif regime_metrics.regime == VolatilityRegime.LOW_VOL:
                    vol_scale = self.low_vol_scale * 0.5

            strength = min(self.strength_cap, strength * vol_scale)

            end_date_iso = end_dt.isoformat() if hasattr(end_dt, "isoformat") else str(end_dt)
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
                    "vol_scale": str(vol_scale),
                    "regime": regime_label,
                    "strategy": "tail_risk_vol_scaled",
                    "market_end_date_iso": end_date_iso,
                    "fair_value": str(self.estimate_fair_value(float(tail_price), SignalDirection.LONG, round(strength, 4))),
                },
            )

            logger.info(
                "tail_risk_vol_scaled_signal",
                market_id=market.id,
                tail_price=tail_price,
                payoff_mult=payoff_mult,
                vol_scale=vol_scale,
                regime=regime_label,
                strength=strength,
            )

            return StrategyResult.with_signals(
                signals=[signal],
                confidence=strength,
                market_conditions={"tail_optionality": True, "regime": regime_label, "vol_scale": vol_scale},
                metadata={"market_id": market.id, "tail_price": tail_price, "payoff_multiplier": payoff_mult},
                strategy_name=self.name,
            )

        except Exception as e:
            logger.error("tail_risk_vol_scaled_error", market_id=market.id, error=str(e), exc_info=True)
            return StrategyResult.no_signal(reason=str(e), metadata={"market_id": market.id}, strategy_name=self.name)

    def _price_history_from_market_data(self, market_data: MarketData) -> list[float]:
        if market_data.ohlcv is not None and not market_data.ohlcv.empty:
            if "close" in market_data.ohlcv.columns:
                return market_data.ohlcv["close"].dropna().astype(float).tolist()
        if market_data.ohlcv_bars:
            return [float(b.close) for b in market_data.ohlcv_bars if getattr(b, "close", None) is not None]
        return []


# =============================================================================
# Variant 2: Favorite Overpricing (Income Leg)
# =============================================================================


class FavoriteOverpricingStrategy(BaseStrategy):
    """Income strategy: buy underdog when favorite is overpriced.

    In a binary market, if favorite price > favorite_overpricing_threshold (e.g. 0.88),
    we assume the favorite may be overpriced (due to retail flow, favorite-longshot bias).
    We buy the underdog (low-price outcome) as a "financing" position.

    This is NOT a tail bet (no 10x multiplier required); it's a value/income play.
    Risk controls: tighter stop (-15%), moderate take-profit (+50%), shorter hold.
    """

    def __init__(
        self,
        name: str = "favorite_overpricing",
        version: str = "1.0.0",
        favorite_overpricing_threshold: float = 0.88,
        min_underdog_price: float = 0.05,
        max_underdog_price: float = 0.20,
        min_liquidity: Optional[Decimal] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_time_to_close_hours: float = 24.0,
        max_time_to_close_days: float = 60.0,
        base_strength: float = 0.4,
        strength_cap: float = 0.8,
        max_time_exit_days: float = 30.0,
    ):
        super().__init__()
        self._name = name
        self._version = version
        self.favorite_overpricing_threshold = favorite_overpricing_threshold
        self.min_underdog_price = min_underdog_price
        self.max_underdog_price = max_underdog_price
        self.min_liquidity = min_liquidity or Decimal("1000")
        self.min_volume_24h = min_volume_24h or Decimal("500")
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_days = max_time_to_close_days
        self.base_strength = base_strength
        self.strength_cap = strength_cap
        self.max_time_exit_days = max_time_exit_days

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
        """Income profile: tighter stop, moderate take-profit, shorter hold."""
        controls: list[RiskControl] = []
        now = datetime.now(timezone.utc)

        # Tighter stop: -10% (was -15%; income bets with 14d max hold need fast cuts)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": "income"},
            )
        )
        # Moderate take-profit: +50%
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.5,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": "income"},
            )
        )
        # Shorter hold: max 30 days or resolution - 1 day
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
            exit_at = min(max_exit, resolution_date - timedelta(days=1))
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
                metadata={"strategy": self.name, "risk_profile": "income"},
            )
        )
        return controls

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Buy underdog if favorite is overpriced."""
        try:
            if not market_data.all_outcomes or len(market_data.all_outcomes) < 2:
                return StrategyResult.no_signal(reason="need_two_outcomes", metadata={"market_id": market.id}, strategy_name=self.name)

            liquidity = getattr(market, "liquidity", None) or Decimal("0")
            volume_24h = getattr(market, "volume_24h", None) or Decimal("0")
            if liquidity < self.min_liquidity or volume_24h < self.min_volume_24h:
                return StrategyResult.no_signal(reason="insufficient_liquidity_or_volume", metadata={"market_id": market.id}, strategy_name=self.name)

            # Time filters are optional - skip if no end_date
            now = context.current_time or datetime.now(timezone.utc)
            if market.end_date:
                if isinstance(market.end_date, str):
                    from dateutil.parser import parse as parse_dt
                    end_dt = parse_dt(market.end_date)
                else:
                    end_dt = market.end_date
                time_to_close = (end_dt - now).total_seconds() / 3600.0
                if time_to_close < self.min_time_to_close_hours or time_to_close > self.max_time_to_close_days * 24:
                    return StrategyResult.no_signal(reason="time_filter", metadata={"market_id": market.id}, strategy_name=self.name)

            # Find favorite and underdog
            outcomes = list(market_data.all_outcomes)
            prices = [(o, float(o.price) if o.price is not None else 0.5) for o in outcomes]
            prices.sort(key=lambda x: x[1], reverse=True)  # highest first
            favorite, favorite_price = prices[0]
            underdog, underdog_price = prices[-1]

            # Check if favorite is overpriced
            if favorite_price < self.favorite_overpricing_threshold:
                return StrategyResult.no_signal(
                    reason="favorite_not_overpriced",
                    metadata={"market_id": market.id, "favorite_price": favorite_price, "threshold": self.favorite_overpricing_threshold},
                    strategy_name=self.name,
                )

            # Check underdog price is in range
            if underdog_price < self.min_underdog_price or underdog_price > self.max_underdog_price:
                return StrategyResult.no_signal(
                    reason="underdog_price_out_of_range",
                    metadata={"market_id": market.id, "underdog_price": underdog_price},
                    strategy_name=self.name,
                )

            # Edge estimate: favorite_price + underdog_price should sum to ~1; if >1, underdog is "cheap"
            prob_sum = favorite_price + underdog_price
            edge_estimate = prob_sum - 1.0  # positive if favorite overpriced (sum > 1)

            # Strength based on edge
            strength = min(self.strength_cap, self.base_strength + edge_estimate * 2)
            strength = max(0.1, strength)

            end_date_iso = end_dt.isoformat() if hasattr(end_dt, "isoformat") else str(end_dt)
            signal = Signal(
                market_id=market.id,
                outcome_id=underdog.id,
                direction=SignalDirection.LONG,
                strength=round(strength, 4),
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    "underdog_price": str(underdog_price),
                    "favorite_price": str(favorite_price),
                    "prob_sum": str(round(prob_sum, 4)),
                    "edge_estimate": str(round(edge_estimate, 4)),
                    "strategy": "favorite_overpricing",
                    "market_end_date_iso": end_date_iso,
                    "fair_value": str(self.estimate_fair_value(float(underdog_price), SignalDirection.LONG, round(strength, 4))),
                },
            )

            logger.info(
                "favorite_overpricing_signal",
                market_id=market.id,
                underdog_price=underdog_price,
                favorite_price=favorite_price,
                edge_estimate=edge_estimate,
                strength=strength,
            )

            return StrategyResult.with_signals(
                signals=[signal],
                confidence=strength,
                market_conditions={"favorite_overpriced": True, "prob_sum": prob_sum},
                metadata={"market_id": market.id, "underdog_price": underdog_price, "favorite_price": favorite_price},
                strategy_name=self.name,
            )

        except Exception as e:
            logger.error("favorite_overpricing_error", market_id=market.id, error=str(e), exc_info=True)
            return StrategyResult.no_signal(reason=str(e), metadata={"market_id": market.id}, strategy_name=self.name)


# =============================================================================
# Variant 3: Financed Tail Risk (Tail + Income Combined)
# =============================================================================


class TailRiskFinancedStrategy(BaseStrategy):
    """Combined strategy: tail bets + financing from short-favorites.

    On each market:
    - If tail signal conditions met: emit tail signal (LONG low-price outcome, 10x+ payoff).
    - If favorite overpricing conditions met (and no tail signal): emit financing signal (LONG underdog).

    This creates a self-financing structure where income from overpriced favorites offsets tail bleed.
    """

    def __init__(
        self,
        name: str = "tail_risk_financed",
        version: str = "1.0.0",
        # Tail parameters
        tail_probability_threshold: float = 0.10,
        optionality_multiplier: float = 10.0,
        # Financing parameters
        favorite_overpricing_threshold: float = 0.88,
        min_underdog_price: float = 0.05,
        max_underdog_price: float = 0.25,
        # Common parameters
        min_liquidity: Optional[Decimal] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_time_to_close_hours: float = 24.0,
        max_time_to_close_days: float = 90.0,
        base_strength_tail: float = 0.3,
        base_strength_financing: float = 0.4,
        strength_cap: float = 0.95,
        max_time_exit_days_tail: float = 60.0,
        max_time_exit_days_financing: float = 30.0,
    ):
        super().__init__()
        self._name = name
        self._version = version
        self.tail_probability_threshold = tail_probability_threshold
        self.optionality_multiplier = optionality_multiplier
        self.favorite_overpricing_threshold = favorite_overpricing_threshold
        self.min_underdog_price = min_underdog_price
        self.max_underdog_price = max_underdog_price
        self.min_liquidity = min_liquidity or Decimal("1000")
        self.min_volume_24h = min_volume_24h or Decimal("500")
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_days = max_time_to_close_days
        self.base_strength_tail = base_strength_tail
        self.base_strength_financing = base_strength_financing
        self.strength_cap = strength_cap
        self.max_time_exit_days_tail = max_time_exit_days_tail
        self.max_time_exit_days_financing = max_time_exit_days_financing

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
        """Risk controls based on signal type (tail vs financing)."""
        controls: list[RiskControl] = []
        now = datetime.now(timezone.utc)

        signal_type = signal.metadata.get("signal_type", "tail") if signal.metadata else "tail"
        if signal_type == "tail":
            stop_pnl, tp_pnl, max_days = -0.25, 1.0, self.max_time_exit_days_tail
            profile = "tail_risk"
        else:
            stop_pnl, tp_pnl, max_days = -0.15, 0.5, self.max_time_exit_days_financing
            profile = "income"

        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=stop_pnl,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": profile, "signal_type": signal_type},
            )
        )
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=tp_pnl,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={"strategy": self.name, "risk_profile": profile, "signal_type": signal_type},
            )
        )

        max_exit = now + timedelta(days=int(max_days))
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
            exit_at = min(max_exit, resolution_date - timedelta(days=1))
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
                metadata={"strategy": self.name, "risk_profile": profile, "signal_type": signal_type},
            )
        )
        return controls

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Emit tail signal if conditions met, else financing signal if favorite overpriced."""
        try:
            if not market_data.all_outcomes or len(market_data.all_outcomes) < 2:
                return StrategyResult.no_signal(reason="need_two_outcomes", metadata={"market_id": market.id}, strategy_name=self.name)

            liquidity = getattr(market, "liquidity", None) or Decimal("0")
            volume_24h = getattr(market, "volume_24h", None) or Decimal("0")
            if liquidity < self.min_liquidity or volume_24h < self.min_volume_24h:
                return StrategyResult.no_signal(reason="insufficient_liquidity_or_volume", metadata={"market_id": market.id}, strategy_name=self.name)

            # Time filters are optional - skip if no end_date
            now = context.current_time or datetime.now(timezone.utc)
            end_dt = None
            if market.end_date:
                if isinstance(market.end_date, str):
                    from dateutil.parser import parse as parse_dt
                    end_dt = parse_dt(market.end_date)
                else:
                    end_dt = market.end_date
                time_to_close = (end_dt - now).total_seconds() / 3600.0
                if time_to_close < self.min_time_to_close_hours or time_to_close > self.max_time_to_close_days * 24:
                    return StrategyResult.no_signal(reason="time_filter", metadata={"market_id": market.id}, strategy_name=self.name)

            end_date_iso = end_dt.isoformat() if end_dt and hasattr(end_dt, "isoformat") else "unknown"

            # Get prices
            outcomes = list(market_data.all_outcomes)
            prices = [(o, float(o.price) if o.price is not None else 0.5) for o in outcomes]
            prices.sort(key=lambda x: x[1])  # lowest first

            # Check for tail signal first
            tail_outcome, tail_price = prices[0]
            if tail_price <= self.tail_probability_threshold and tail_price > 0:
                payoff_mult = 1.0 / tail_price
                if payoff_mult >= self.optionality_multiplier:
                    # Tail signal
                    strength = min(self.strength_cap, self.base_strength_tail + 0.1 * (payoff_mult / max(1, self.optionality_multiplier)))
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
                            "signal_type": "tail",
                            "strategy": "tail_risk_financed",
                            "market_end_date_iso": end_date_iso,
                            "fair_value": str(self.estimate_fair_value(float(tail_price), SignalDirection.LONG, round(strength, 4))),
                        },
                    )
                    logger.info("tail_risk_financed_tail_signal", market_id=market.id, tail_price=tail_price, payoff_mult=payoff_mult)
                    return StrategyResult.with_signals(
                        signals=[signal],
                        confidence=strength,
                        market_conditions={"signal_type": "tail", "tail_optionality": True},
                        metadata={"market_id": market.id, "tail_price": tail_price},
                        strategy_name=self.name,
                    )

            # Check for financing signal (favorite overpriced)
            favorite_outcome, favorite_price = prices[-1]
            underdog_outcome, underdog_price = prices[0]
            if favorite_price >= self.favorite_overpricing_threshold:
                if self.min_underdog_price <= underdog_price <= self.max_underdog_price:
                    prob_sum = favorite_price + underdog_price
                    edge_estimate = prob_sum - 1.0
                    strength = min(self.strength_cap, self.base_strength_financing + edge_estimate * 2)
                    strength = max(0.1, strength)
                    signal = Signal(
                        market_id=market.id,
                        outcome_id=underdog_outcome.id,
                        direction=SignalDirection.LONG,
                        strength=round(strength, 4),
                        timestamp=datetime.now(timezone.utc),
                        source=self.name,
                        metadata={
                            "underdog_price": str(underdog_price),
                            "favorite_price": str(favorite_price),
                            "edge_estimate": str(round(edge_estimate, 4)),
                            "signal_type": "financing",
                            "strategy": "tail_risk_financed",
                            "market_end_date_iso": end_date_iso,
                            "fair_value": str(self.estimate_fair_value(float(underdog_price), SignalDirection.LONG, round(strength, 4))),
                        },
                    )
                    logger.info("tail_risk_financed_financing_signal", market_id=market.id, underdog_price=underdog_price, favorite_price=favorite_price)
                    return StrategyResult.with_signals(
                        signals=[signal],
                        confidence=strength,
                        market_conditions={"signal_type": "financing", "favorite_overpriced": True},
                        metadata={"market_id": market.id, "underdog_price": underdog_price},
                        strategy_name=self.name,
                    )

            return StrategyResult.no_signal(reason="no_signal_conditions", metadata={"market_id": market.id}, strategy_name=self.name)

        except Exception as e:
            logger.error("tail_risk_financed_error", market_id=market.id, error=str(e), exc_info=True)
            return StrategyResult.no_signal(reason=str(e), metadata={"market_id": market.id}, strategy_name=self.name)
