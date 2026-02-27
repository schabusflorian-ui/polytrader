"""
Technical Pattern Recognition strategy for the Technical Execution Agent.

World-class HF-style: MACD + Stochastic + DI alignment, ex-ante liquidity/volume/time-to-close,
ATR volatility filter, ADX regime band, trailing stop. All filters ex-ante only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.types import RiskControlStatus, RiskControlType
from polytrader.signals.polymarket.indicators.technical import (
    calculate_adx,
    calculate_atr,
    calculate_macd,
    calculate_stochastic,
)
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


def _no_signal(
    strategy_name: str,
    reason: str,
    market_conditions: Optional[dict] = None,
    metadata: Optional[dict] = None,
) -> StrategyResult:
    return StrategyResult(
        strategy_name=strategy_name,
        signals=[],
        confidence=0.0,
        market_conditions=market_conditions or {"filter": reason},
        metadata=metadata or {},
        timestamp=datetime.now(timezone.utc),
    )


class TechnicalPatternStrategy(BaseStrategy):
    """Technical pattern recognition: MACD + Stochastic + DI alignment.

    Stochastic is used only as confirmation (oversold bounce LONG, overbought drop SHORT);
    RSI is intentionally omitted to avoid redundancy with Stochastic and DI.
    Generates signals when:
    - MACD histogram crosses (momentum shift)
    - Optional: Stochastic confirms (oversold bounce for LONG, overbought drop for SHORT)
    - Optional: +DI/-DI aligns with direction
    - ADX in regime band (trending, not exhausted)
    - ATR in tradeable range (optional)
    - Ex-ante: min liquidity, volume, time-to-close

    Risk: moderate stop/take-profit, 7-day time exit, trailing stop after +15%.

    Competition edge:
    - Cost-aware gating: only signal when rough edge minus assumed costs exceeds threshold.
    - Max spread filter: when orderbook available, skip wide-spread markets (execution kills edge).
    - Sizing hint in metadata so Kelly can size up on highest-conviction setups.
    """

    def __init__(
        self,
        technical_signal_threshold: float = 0.7,
        macd_fast_period: int = 12,
        macd_slow_period: int = 26,
        macd_signal_period: int = 9,
        adx_period: int = 14,
        min_adx_trend: float = 15.0,  # Was 22 — allow weaker trend confirmation for prediction markets
        adx_max: float = 60.0,  # Was 45 — allow stronger trending without rejection
        min_histogram_magnitude: Optional[float] = None,
        macd_strength_scale: float = 0.05,
        min_ohlcv_bars: int = 35,
        use_stochastic_confirmation: bool = True,
        use_di_alignment: bool = True,
        stochastic_k_period: int = 14,
        stochastic_d_period: int = 3,
        oversold_threshold: float = 30.0,
        overbought_threshold: float = 70.0,
        min_liquidity: float = 0.0,
        min_volume_24h: float = 0.0,
        min_hours_to_close: float = 1.0,
        max_hours_to_close: float = 2160.0,  # Was 336 (14d) — Polymarket markets resolve over weeks/months
        min_atr_pct: Optional[float] = None,
        max_atr_pct: Optional[float] = None,
        atr_period: int = 14,
        time_exit_days: int = 7,
        trailing_stop_after_pct: float = 0.15,
        trailing_distance_pct: float = 0.05,
        max_spread_bps: Optional[int] = None,
        min_edge_after_cost_pct: Optional[float] = None,
        assumed_cost_pct: float = 0.03,
        edge_for_sizing_scale: float = 0.15,
    ):
        super().__init__()
        self.technical_signal_threshold = technical_signal_threshold
        self.macd_fast_period = macd_fast_period
        self.macd_slow_period = macd_slow_period
        self.macd_signal_period = macd_signal_period
        self.adx_period = adx_period
        self.min_adx_trend = min_adx_trend
        self.adx_max = adx_max
        self.min_histogram_magnitude = min_histogram_magnitude
        self.macd_strength_scale = macd_strength_scale
        self.min_ohlcv_bars = max(min_ohlcv_bars, macd_slow_period + macd_signal_period + 5)
        self.use_stochastic_confirmation = use_stochastic_confirmation
        self.use_di_alignment = use_di_alignment
        self.stochastic_k_period = stochastic_k_period
        self.stochastic_d_period = stochastic_d_period
        self.oversold_threshold = oversold_threshold
        self.overbought_threshold = overbought_threshold
        self.min_liquidity = min_liquidity
        self.min_volume_24h = min_volume_24h
        self.min_hours_to_close = min_hours_to_close
        self.max_hours_to_close = max_hours_to_close
        self.min_atr_pct = min_atr_pct
        self.max_atr_pct = max_atr_pct
        self.atr_period = atr_period
        self.time_exit_days = time_exit_days
        self.trailing_stop_after_pct = trailing_stop_after_pct
        self.trailing_distance_pct = trailing_distance_pct
        self.max_spread_bps = max_spread_bps
        self.min_edge_after_cost_pct = min_edge_after_cost_pct
        self.assumed_cost_pct = assumed_cost_pct
        self.edge_for_sizing_scale = edge_for_sizing_scale

    @property
    def name(self) -> str:
        return "technical_pattern_recognition"

    @property
    def version(self) -> str:
        return "2.2.0"

    @classmethod
    def aggressive_preset(cls) -> "TechnicalPatternStrategy":
        """Preset tuned to maximize returns: cost-aware, spread filter, time-to-close 24–168h.

        - Regime filter: ADX band (min_adx_trend–adx_max) ensures we only trade in
          trending markets, not choppy or exhausted.
        - Time-to-close 24–168h: enough time for the move to play out, not so long
          that noise dominates; tune via walk-forward if needed.
        - Only trade when walk-forward overfitting_score < 1.5 and OOS Sharpe meets your bar.
        """
        return cls(
            technical_signal_threshold=0.75,
            macd_fast_period=10,
            macd_slow_period=22,
            macd_signal_period=7,
            adx_period=14,
        min_adx_trend=22.0,
        adx_max=42.0,
        min_histogram_magnitude=None,
        macd_strength_scale=0.05,
            use_stochastic_confirmation=True,
            use_di_alignment=True,
            min_edge_after_cost_pct=0.03,
            assumed_cost_pct=0.03,
            max_spread_bps=150,
            edge_for_sizing_scale=0.18,
            min_hours_to_close=24.0,
            max_hours_to_close=168.0,
            time_exit_days=5,
            trailing_stop_after_pct=0.12,
            trailing_distance_pct=0.04,
        )

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Technical/medium-risk: stop, take-profit, 7-day time exit, trailing stop."""
        controls: list[RiskControl] = []

        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=-0.10,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "technical_moderate_stop",
                    "risk_profile": "technical",
                },
            )
        )

        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=0.30,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "technical_target",
                    "risk_profile": "technical",
                },
            )
        )

        exit_at = datetime.now(timezone.utc) + timedelta(days=self.time_exit_days)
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
                    "rationale": "technical_time_exit_7d",
                    "risk_profile": "technical",
                },
            )
        )

        if self.trailing_distance_pct > 0:
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TRAILING_STOP,
                    trigger_pnl_pct=self.trailing_stop_after_pct,
                    trailing_distance=Decimal(str(self.trailing_distance_pct)),
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                    metadata={
                        "strategy": self.name,
                        "strategy_version": self.version,
                        "rationale": "trailing_after_profit",
                        "risk_profile": "technical",
                    },
                )
            )

        return controls

    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze with MACD + Stochastic + DI + ATR; ex-ante liquidity/volume/time-to-close."""
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return _no_signal(self.name, "no_ohlcv_data", {"error": "no_ohlcv_data"})

        df = market_data.ohlcv
        for col in ("close", "high", "low"):
            if col not in df.columns:
                return _no_signal(self.name, f"missing_column_{col}", {"error": f"missing_column_{col}"})

        close = df["close"].dropna()
        if len(close) < self.min_ohlcv_bars:
            return _no_signal(
                self.name,
                "insufficient_data",
                {"error": "insufficient_data"},
                {"required": self.min_ohlcv_bars, "available": len(close)},
            )

        # --- Ex-ante: liquidity, volume, time-to-close ---
        if self.min_liquidity > 0 and hasattr(market, "liquidity") and market.liquidity is not None:
            liq = float(market.liquidity) if isinstance(market.liquidity, Decimal) else market.liquidity
            if liq < self.min_liquidity:
                return _no_signal(self.name, "liquidity_too_low", metadata={"liquidity": liq})
        if self.min_volume_24h > 0 and hasattr(market, "volume_24h") and market.volume_24h is not None:
            vol = float(market.volume_24h) if isinstance(market.volume_24h, Decimal) else market.volume_24h
            if vol < self.min_volume_24h:
                return _no_signal(self.name, "volume_24h_too_low", metadata={"volume_24h": vol})
        if hasattr(market, "time_until_close") and callable(market.time_until_close):
            sec = market.time_until_close()
            if sec is not None:
                hours = sec / 3600.0
                if hours < self.min_hours_to_close or hours > self.max_hours_to_close:
                    return _no_signal(
                        self.name,
                        "time_to_close_out_of_range",
                        metadata={"hours_to_close": hours},
                    )

        # --- Max spread filter (execution edge: avoid wide-spread markets) ---
        if self.max_spread_bps is not None and market_data.orderbook is not None:
            ob = market_data.orderbook
            spread = ob.spread if ob.spread is not None else (
                (ob.best_ask_price - ob.best_bid_price) if ob.best_ask_price is not None and ob.best_bid_price is not None else None
            )
            mid = ob.midpoint if ob.midpoint is not None else (
                ((ob.best_bid_price or 0) + (ob.best_ask_price or 0)) / 2
                if ob.best_bid_price is not None and ob.best_ask_price is not None else None
            )
            if spread is not None and mid is not None and float(mid) > 0:
                spread_bps = float(spread) / float(mid) * 10000
                if spread_bps > self.max_spread_bps:
                    return _no_signal(
                        self.name,
                        "spread_too_wide",
                        metadata={"spread_bps": spread_bps, "max_spread_bps": self.max_spread_bps},
                    )

        # --- MACD ---
        macd_result = calculate_macd(
            close,
            fast_period=self.macd_fast_period,
            slow_period=self.macd_slow_period,
            signal_period=self.macd_signal_period,
        )
        histogram = macd_result.get("histogram")
        if histogram is None or len(histogram) < 2:
            return _no_signal(self.name, "macd_insufficient", {"error": "macd_insufficient"})

        hist_curr = float(histogram.iloc[-1])
        hist_prev = float(histogram.iloc[-2])
        current_price = float(close.iloc[-1])

        if self.min_histogram_magnitude is not None and abs(hist_curr) < self.min_histogram_magnitude:
            return _no_signal(
                self.name,
                "histogram_below_min_magnitude",
                metadata={"histogram": hist_curr, "min_histogram_magnitude": self.min_histogram_magnitude},
            )

        scale = self.macd_strength_scale if self.macd_strength_scale > 0 else 0.05
        if hist_curr > 0 and hist_prev <= 0:
            direction = SignalDirection.LONG
            strength = min(1.0, (abs(hist_curr) / scale) if abs(hist_curr) > 0 else 0.5)
        elif hist_curr < 0 and hist_prev >= 0:
            direction = SignalDirection.SHORT
            strength = min(1.0, (abs(hist_curr) / scale) if abs(hist_curr) > 0 else 0.5)
        else:
            return _no_signal(
                self.name,
                "no_crossover",
                {"macd": "no_crossover"},
                {"histogram_current": hist_curr, "histogram_previous": hist_prev},
            )

        high_ = df["high"].dropna()
        low_ = df["low"].dropna()
        n = len(close)
        slice_ = min(self.min_ohlcv_bars, n)
        high_s = high_.iloc[-slice_:]
        low_s = low_.iloc[-slice_:]
        close_s = close.iloc[-slice_:]

        # --- ADX regime band + DI alignment ---
        if slice_ >= self.adx_period * 2:
            adx_result = calculate_adx(high_s, low_s, close_s, period=self.adx_period)
            adx_series = adx_result.get("adx")
            plus_di = adx_result.get("+di")
            minus_di = adx_result.get("-di")
            if adx_series is not None and len(adx_series) > 0:
                adx_val = float(adx_series.iloc[-1])
                if adx_val < self.min_adx_trend:
                    return _no_signal(
                        self.name,
                        "adx_too_low",
                        metadata={"adx": adx_val, "min_adx": self.min_adx_trend},
                    )
                if adx_val > self.adx_max:
                    return _no_signal(
                        self.name,
                        "adx_too_high",
                        metadata={"adx": adx_val, "adx_max": self.adx_max},
                    )
                if self.use_di_alignment and plus_di is not None and minus_di is not None and len(plus_di) > 0:
                    pdi = float(plus_di.iloc[-1])
                    mdi = float(minus_di.iloc[-1])
                    if direction == SignalDirection.LONG and pdi <= mdi:
                        return _no_signal(self.name, "di_not_aligned_long", metadata={"+di": pdi, "-di": mdi})
                    if direction == SignalDirection.SHORT and mdi <= pdi:
                        return _no_signal(self.name, "di_not_aligned_short", metadata={"+di": pdi, "-di": mdi})

        # --- ATR volatility filter ---
        if (self.min_atr_pct is not None or self.max_atr_pct is not None) and slice_ >= self.atr_period:
            atr_series = calculate_atr(high_s, low_s, close_s, period=self.atr_period)
            if atr_series is not None and len(atr_series) > 0 and current_price > 0:
                atr_val = float(atr_series.iloc[-1])
                atr_pct = atr_val / current_price
                if self.min_atr_pct is not None and atr_pct < self.min_atr_pct:
                    return _no_signal(self.name, "atr_too_low", metadata={"atr_pct": atr_pct})
                if self.max_atr_pct is not None and atr_pct > self.max_atr_pct:
                    return _no_signal(self.name, "atr_too_high", metadata={"atr_pct": atr_pct})

        # --- Stochastic confirmation ---
        if self.use_stochastic_confirmation and len(close_s) >= self.stochastic_k_period:
            stoch = calculate_stochastic(
                high_s, low_s, close_s,
                k_period=self.stochastic_k_period,
                d_period=self.stochastic_d_period,
            )
            k_series = stoch.get("k")
            d_series = stoch.get("d")
            if k_series is not None and d_series is not None and len(k_series) >= 2 and len(d_series) >= 2:
                k_curr = float(k_series.iloc[-1])
                k_prev = float(k_series.iloc[-2])
                d_curr = float(d_series.iloc[-1])
                d_prev = float(d_series.iloc[-2])
                if direction == SignalDirection.LONG:
                    if not (k_prev <= d_prev and k_curr > d_curr and k_prev < self.oversold_threshold):
                        return _no_signal(
                            self.name,
                            "stochastic_not_confirm_long",
                            metadata={"k": k_curr, "d": d_curr, "k_prev": k_prev},
                        )
                else:
                    if not (k_prev >= d_prev and k_curr < d_curr and k_prev > self.overbought_threshold):
                        return _no_signal(
                            self.name,
                            "stochastic_not_confirm_short",
                            metadata={"k": k_curr, "d": d_curr, "k_prev": k_prev},
                        )

        if strength < self.technical_signal_threshold:
            return _no_signal(
                self.name,
                "strength_below_threshold",
                metadata={"strength": strength, "technical_signal_threshold": self.technical_signal_threshold},
            )

        # --- Cost-aware gating: only signal when rough edge after costs exceeds threshold ---
        rough_edge_pct = strength * self.edge_for_sizing_scale
        edge_after_cost_pct = rough_edge_pct - self.assumed_cost_pct
        if self.min_edge_after_cost_pct is not None and edge_after_cost_pct < self.min_edge_after_cost_pct:
            return _no_signal(
                self.name,
                "edge_below_cost_threshold",
                metadata={
                    "rough_edge_pct": rough_edge_pct,
                    "edge_after_cost_pct": edge_after_cost_pct,
                    "min_edge_after_cost_pct": self.min_edge_after_cost_pct,
                },
            )

        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return _no_signal(self.name, "no_outcomes", {"error": "no_outcomes"})
        outcome = market_data.all_outcomes[0]

        signal = Signal(
            market_id=market.id,
            outcome_id=outcome.id,
            direction=direction,
            strength=strength,
            source=self.name,
            metadata={
                "macd_histogram": hist_curr,
                "macd_histogram_prev": hist_prev,
                "current_price": current_price,
                "pattern": "macd_crossover",
                "edge_estimate_for_sizing": rough_edge_pct,
                "size_multiplier": strength,
                "fair_value": str(self.estimate_fair_value(current_price, direction, strength)),
            },
        )

        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=strength,
            market_conditions={
                "pattern": "macd_crossover",
                "direction": direction.value,
                "adx_filter": self.min_adx_trend > 0,
            },
            metadata={
                "macd_histogram": hist_curr,
                "macd_histogram_prev": hist_prev,
                "current_price": current_price,
                "technical_signal_threshold": self.technical_signal_threshold,
            },
            timestamp=datetime.now(timezone.utc),
        )
