"""
Thorp Quantitative Strategy for Agent 09 (Systematic Portfolio Agent).

Kelly-style edge proxy from ex-ante data; multi-horizon with medium alignment,
asymmetric risk controls, context-aware. All ex-ante, bias-safe.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, RiskControl
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class ThorpQuantitativeStrategy(BaseStrategy):
    """Agent 09: Thorp/Kelly-style sizing; multi-horizon, medium alignment, asymmetric bands."""

    def __init__(
        self,
        lookback_bars: int = 10,  # Was 20 — prediction markets have fewer bars
        lookback_short: Optional[int] = None,
        lookback_medium: Optional[int] = None,
        min_bars: int = 5,  # Was 10 — allow sparser data
        min_vol: float = 0.01,
        max_strength: float = 0.65,  # Was 0.5 — allow stronger signals for research
        max_strength_high_edge: float = 0.6,
        kelly_fraction: float = 0.25,
        max_edge_for_cap: float = 0.15,
        min_abs_return_for_signal: float = 0.002,  # Was 0.005 — Polymarket has tight spreads, smaller moves
        require_medium_alignment: bool = False,  # Was True — too restrictive for research
        stop_loss_pct: float = -0.10,
        take_profit_pct: float = 0.40,
        time_exit_hours: float = 24.0,
        use_trailing_stop: bool = True,
        trailing_distance_pct: float = 0.08,
        min_capital_pct: float = 0.0,
        max_positions_for_signal: Optional[int] = None,
    ):
        super().__init__()
        self.lookback_bars = lookback_bars
        self.lookback_short = lookback_short if lookback_short is not None else lookback_bars
        self.lookback_medium = lookback_medium if lookback_medium is not None else lookback_bars
        self.min_bars = max(min_bars, self.lookback_medium, self.lookback_short, 1)
        self.min_vol = min_vol
        self.max_strength = max_strength
        self.max_strength_high_edge = max_strength_high_edge
        self.kelly_fraction = kelly_fraction
        self.max_edge_for_cap = max_edge_for_cap
        self.min_abs_return_for_signal = min_abs_return_for_signal
        self.require_medium_alignment = require_medium_alignment
        self.stop_loss_pct = stop_loss_pct
        self.take_profit_pct = take_profit_pct
        self.time_exit_hours = time_exit_hours
        self.use_trailing_stop = use_trailing_stop
        self.trailing_distance_pct = trailing_distance_pct
        self.min_capital_pct = min_capital_pct
        self.max_positions_for_signal = max_positions_for_signal

    @property
    def name(self) -> str:
        return "thorp_quantitative"

    @property
    def version(self) -> str:
        return "1.1.0"

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        controls = []
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal(str(self.stop_loss_pct)),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "strategy_version": self.version},
            )
        )
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal(str(self.take_profit_pct)),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "strategy_version": self.version},
            )
        )
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(hours=self.time_exit_hours),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name, "strategy_version": self.version},
            )
        )
        if self.use_trailing_stop:
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TRAILING_STOP,
                    trigger_price=entry_price * Decimal(str(1.0 + self.stop_loss_pct)),
                    trailing_distance=entry_price * Decimal(str(self.trailing_distance_pct)),
                    status=RiskControlStatus.ACTIVE,
                    created_at=datetime.now(timezone.utc),
                    metadata={"strategy": self.name, "strategy_version": self.version},
                )
            )
        return controls

    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        if market_data.ohlcv is None or len(market_data.ohlcv) == 0:
            return _empty(self.name, market.id, "no_ohlcv_data")
        if context.account_equity and context.account_equity > 0 and self.min_capital_pct > 0 and context.available_capital is not None:
            pct = float(context.available_capital / context.account_equity)
            if pct < self.min_capital_pct:
                return _empty(self.name, market.id, "low_available_capital")
        if self.max_positions_for_signal is not None and len(context.current_positions) >= self.max_positions_for_signal:
            return _empty(self.name, market.id, "max_positions_reached")
        df = market_data.ohlcv
        if "close" not in df.columns:
            return _empty(self.name, market.id, "missing_close_column")
        close = df["close"].dropna()
        if len(close) < self.min_bars:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"error": "insufficient_bars", "n_bars": len(close)},
                metadata={"market_id": market.id},
                timestamp=datetime.now(timezone.utc),
            )
        if not market_data.all_outcomes or len(market_data.all_outcomes) == 0:
            return _empty(self.name, market.id, "no_outcomes")
        outcome = market_data.all_outcomes[0]
        outcome_id = outcome.id

        window_short = close.iloc[-self.lookback_short :]
        window_medium = close.iloc[-self.lookback_medium :]
        ret_short = (window_short.iloc[-1] / window_short.iloc[0]) - 1.0 if window_short.iloc[0] else 0.0
        ret_medium = (window_medium.iloc[-1] / window_medium.iloc[0]) - 1.0 if window_medium.iloc[0] else 0.0
        returns_medium = window_medium.pct_change().dropna()
        if len(returns_medium) < 2:
            return _empty(self.name, market.id, "insufficient_returns")
        vol = max(float(returns_medium.std()), self.min_vol)

        if ret_short >= self.min_abs_return_for_signal:
            direction = SignalDirection.LONG
        elif ret_short <= -self.min_abs_return_for_signal:
            direction = SignalDirection.SHORT
        else:
            return StrategyResult(
                strategy_name=self.name,
                signals=[],
                confidence=0.0,
                market_conditions={"reason": "momentum_below_threshold"},
                metadata={"market_id": market.id},
                timestamp=datetime.now(timezone.utc),
            )
        if self.require_medium_alignment:
            if direction == SignalDirection.LONG and ret_medium < -0.005:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"reason": "medium_horizon_against"},
                    metadata={"market_id": market.id},
                    timestamp=datetime.now(timezone.utc),
                )
            if direction == SignalDirection.SHORT and ret_medium > 0.005:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"reason": "medium_horizon_against"},
                    metadata={"market_id": market.id},
                    timestamp=datetime.now(timezone.utc),
                )

        use_return = ret_medium if self.require_medium_alignment else ret_short
        edge_proxy = abs(use_return) / vol if vol else 0.0
        edge_capped = min(edge_proxy, self.max_edge_for_cap)
        strength = (edge_capped / self.max_edge_for_cap) * self.kelly_fraction * self.max_strength
        effective_cap = self.max_strength
        if edge_proxy >= 0.5 * self.max_edge_for_cap and vol < 2.0 * self.min_vol:
            effective_cap = self.max_strength_high_edge
        strength = min(strength, effective_cap)

        price = float(close.iloc[-1])
        fair_value_estimate = self.estimate_fair_value(price, direction, strength, edge_estimate=abs(edge_proxy))

        signal = Signal(
            market_id=market.id,
            outcome_id=outcome_id,
            direction=direction,
            strength=strength,
            source=self.name,
            metadata={
                "edge_proxy": str(edge_proxy),
                "volatility": str(vol),
                "return_short": str(ret_short),
                "return_medium": str(ret_medium),
                "fair_value": str(fair_value_estimate),
            },
        )
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=strength,
            market_conditions={"edge_proxy": str(edge_proxy), "volatility": str(vol)},
            metadata={"market_id": str(market.id), "outcome_id": str(outcome_id)},
            timestamp=datetime.now(timezone.utc),
        )


def _empty(strategy_name: str, market_id: str, error: str) -> StrategyResult:
    return StrategyResult(
        strategy_name=strategy_name,
        signals=[],
        confidence=0.0,
        market_conditions={"error": error},
        metadata={"market_id": market_id},
        timestamp=datetime.now(timezone.utc),
    )
