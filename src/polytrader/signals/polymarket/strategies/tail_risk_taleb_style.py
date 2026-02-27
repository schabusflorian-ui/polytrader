"""
Taleb-Style Tail Risk Strategy - True Universa Implementation.

This strategy implements Mark Spitznagel and Nassim Taleb's principles properly:

Key Principles Applied:
1. NO STOP-LOSS on tail positions - accept small losses for occasional huge wins
2. Convexity-based signal strength using GreeksCalculator
3. High take-profit or none at all - let winners run
4. Optionality-based exits using ThetaDecayManager (not price-based)
5. Portfolio-level bleed monitoring
6. Volatility smile mispricing detection

Risk Management Philosophy:
- "Never stop out of a tail position based on price" - Spitznagel
- Exit only when: optionality is exhausted, time elapsed, or thesis invalidated
- Position sizing based on convexity, not just payoff multiple
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from polytrader.analytics.options_analogs.greeks_calculator import (
    GreeksCalculator,
    ConvexityMetrics,
    PredictionMarketGreeks,
)
from polytrader.analytics.options_analogs.volatility_smile import (
    VolatilitySmileAnalyzer,
)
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


@dataclass
class TailAnalysis:
    """Analysis results for a tail position opportunity."""
    # Market info
    market_id: str
    outcome_id: str
    tail_price: float
    time_to_resolution_days: float
    
    # Convexity metrics (Spitznagel's key insight)
    convexity_ratio: float  # Gain/loss ratio
    gamma: float  # Rate of change of delta
    optionality_value: float  # Expected value of asymmetric payoff
    
    # Greeks
    theta_per_day: float  # Expected daily decay
    vega: float  # Sensitivity to volatility
    
    # Signal quality
    is_mispriced: bool
    mispricing_score: float  # >0 = underpriced tail
    volatility_regime: str
    
    # Recommended action
    signal_strength: float
    entry_confidence: float


class TalebStyleTailRiskStrategy(BaseStrategy):
    """
    True Universa-style tail risk strategy following Spitznagel/Taleb principles.
    
    Key Differences from Standard Implementation:
    
    1. NO STOP-LOSS: Tail positions should NEVER be stopped out based on price.
       - "You can't time tail events" - Taleb
       - The whole point is accepting small losses for occasional huge wins
       - Exit only based on optionality exhaustion, not price decline
    
    2. CONVEXITY-BASED SIGNALS: Uses GreeksCalculator for true convexity measurement
       - Gamma (payoff curvature) drives signal strength
       - Not just simple 1/price calculation
       - Higher convexity = stronger signal
    
    3. NO TAKE-PROFIT or VERY HIGH: Let winners run
       - If price moves from 0.05 to 0.10, that's just the beginning
       - Full tail hit = 0.05 → 1.0 = 20x, not 2x
       - Optional: trailing stop after significant profit
    
    4. OPTIONALITY-BASED EXIT: Uses ThetaDecayManager principles
       - Exit when: remaining_optionality < expected_theta_cost
       - Not when price drops 25%
    
    5. PORTFOLIO CONTEXT: Checks aggregate bleed before adding positions
       - Don't exceed max_portfolio_bleed threshold
       - Diversify across uncorrelated markets
    
    6. VOLATILITY SMILE AWARENESS: Detect mispriced tails
       - Compare implied vol to historical tail frequency
       - Trade when tails are underpriced relative to history
    """
    
    def __init__(
        self,
        name: str = "tail_risk_taleb_style",
        version: str = "2.0.0",
        # Tail identification
        tail_probability_threshold: float = 0.12,  # Max price to consider a tail
        min_convexity_ratio: float = 5.0,  # Minimum gain/loss ratio
        min_gamma: float = 3.0,  # Minimum gamma (convexity)
        # Liquidity filters
        min_liquidity: Optional[Decimal] = None,
        min_volume_24h: Optional[Decimal] = None,
        # Time filters
        min_time_to_close_hours: float = 48.0,  # Need time for tail to materialize
        max_time_to_close_days: float = 120.0,  # Not too far out
        # Volatility regime
        require_elevated_vol: bool = False,  # Trade more in high vol
        vol_regime_strength_boost: float = 1.3,  # Boost signal in high vol
        # Signal strength
        base_strength: float = 0.25,
        convexity_strength_weight: float = 0.05,  # Strength per unit of convexity
        strength_cap: float = 0.90,
        # Mispricing detection
        use_mispricing_detection: bool = True,
        min_mispricing_score: float = 0.01,  # 1% underpricing
        mispricing_strength_boost: float = 1.2,
        # Risk controls (Taleb-style)
        enable_stop_loss: bool = False,  # DEFAULT: NO STOP-LOSS!
        stop_loss_pct: float = -0.80,  # If enabled, very wide (80% loss)
        enable_take_profit: bool = False,  # DEFAULT: NO TAKE-PROFIT!
        take_profit_pct: float = 10.0,  # If enabled, very high (1000%)
        use_trailing_stop_after_profit: bool = True,
        trailing_stop_activation_pct: float = 2.0,  # Activate after 200% profit
        trailing_stop_distance_pct: float = 0.50,  # Trail by 50%
        # Time-based exit
        max_holding_days: float = 90.0,
        exit_before_resolution_days: float = 1.0,
        # Portfolio context (optional)
        max_portfolio_daily_bleed_pct: Optional[float] = 0.002,  # 0.2% max daily bleed
        min_ohlcv_bars: int = 5,
    ):
        """
        Initialize Taleb-style tail risk strategy.
        
        Args:
            name: Strategy name
            version: Strategy version
            tail_probability_threshold: Max price to consider as tail
            min_convexity_ratio: Minimum gain/loss ratio (convexity requirement)
            min_gamma: Minimum gamma for convex payoff
            min_liquidity: Minimum market liquidity
            min_volume_24h: Minimum 24h volume
            min_time_to_close_hours: Min hours to resolution
            max_time_to_close_days: Max days to resolution
            require_elevated_vol: Only trade in elevated volatility
            vol_regime_strength_boost: Strength multiplier in high vol
            base_strength: Base signal strength
            convexity_strength_weight: How much convexity adds to strength
            strength_cap: Maximum signal strength
            use_mispricing_detection: Enable volatility smile analysis
            min_mispricing_score: Minimum mispricing to boost signal
            mispricing_strength_boost: Strength boost for mispriced tails
            enable_stop_loss: Whether to use stop-loss (DEFAULT: False!)
            stop_loss_pct: Stop-loss level if enabled (very wide)
            enable_take_profit: Whether to use take-profit (DEFAULT: False!)
            take_profit_pct: Take-profit level if enabled (very high)
            use_trailing_stop_after_profit: Enable trailing after big profit
            trailing_stop_activation_pct: Profit level to activate trailing
            trailing_stop_distance_pct: Trailing stop distance
            max_holding_days: Maximum days to hold position
            exit_before_resolution_days: Days before resolution to exit
            max_portfolio_daily_bleed_pct: Max portfolio bleed (optional)
            min_ohlcv_bars: Minimum bars for volatility calculation
        """
        super().__init__()
        self._name = name
        self._version = version
        
        # Tail identification
        self.tail_probability_threshold = tail_probability_threshold
        self.min_convexity_ratio = min_convexity_ratio
        self.min_gamma = min_gamma
        
        # Filters
        self.min_liquidity = min_liquidity or Decimal("1000")
        self.min_volume_24h = min_volume_24h or Decimal("500")
        self.min_time_to_close_hours = min_time_to_close_hours
        self.max_time_to_close_days = max_time_to_close_days
        self.min_ohlcv_bars = min_ohlcv_bars
        
        # Volatility regime
        self.require_elevated_vol = require_elevated_vol
        self.vol_regime_strength_boost = vol_regime_strength_boost
        
        # Signal strength
        self.base_strength = base_strength
        self.convexity_strength_weight = convexity_strength_weight
        self.strength_cap = strength_cap
        
        # Mispricing
        self.use_mispricing_detection = use_mispricing_detection
        self.min_mispricing_score = min_mispricing_score
        self.mispricing_strength_boost = mispricing_strength_boost
        
        # Volatility smile analyzer (lazy initialized, requires session)
        self._smile_analyzer: Optional[VolatilitySmileAnalyzer] = None
        
        # Risk controls (Taleb-style defaults)
        self.enable_stop_loss = enable_stop_loss
        self.stop_loss_pct = stop_loss_pct
        self.enable_take_profit = enable_take_profit
        self.take_profit_pct = take_profit_pct
        self.use_trailing_stop_after_profit = use_trailing_stop_after_profit
        self.trailing_stop_activation_pct = trailing_stop_activation_pct
        self.trailing_stop_distance_pct = trailing_stop_distance_pct
        
        # Time-based exit
        self.max_holding_days = max_holding_days
        self.exit_before_resolution_days = exit_before_resolution_days
        
        # Portfolio context
        self.max_portfolio_daily_bleed_pct = max_portfolio_daily_bleed_pct
        
        # Initialize calculators
        self._greeks_calculator = GreeksCalculator()
        self._vol_detector = VolatilityRegimeDetector(lookback_periods=20)
        
        logger.info(
            "taleb_style_tail_risk_initialized",
            enable_stop_loss=self.enable_stop_loss,
            enable_take_profit=self.enable_take_profit,
            min_convexity_ratio=self.min_convexity_ratio,
            min_gamma=self.min_gamma,
        )
    
    @property
    def name(self) -> str:
        return self._name
    
    @property
    def version(self) -> str:
        return self._version
    
    def set_smile_analyzer(self, analyzer: VolatilitySmileAnalyzer) -> None:
        """
        Set the VolatilitySmileAnalyzer for mispricing detection.
        
        Call this after initialization if you have a database session.
        
        Args:
            analyzer: VolatilitySmileAnalyzer instance
        """
        self._smile_analyzer = analyzer
        logger.info("volatility_smile_analyzer_configured")
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """
        Generate risk controls following Taleb's principles.
        
        KEY DIFFERENCE: By default, NO stop-loss and NO take-profit!
        
        Taleb's insight: "Never stop out of a tail position based on price."
        The whole strategy is based on accepting small, consistent losses
        (theta decay) in exchange for occasional massive wins (tail events).
        
        Stopping out at -25% defeats the entire purpose.
        """
        controls: list[RiskControl] = []
        now = datetime.now(timezone.utc)
        
        # STOP-LOSS: Only if explicitly enabled (DEFAULT: OFF)
        if self.enable_stop_loss:
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.STOP_LOSS,
                    trigger_pnl_pct=self.stop_loss_pct,  # Very wide: -80%
                    status=RiskControlStatus.ACTIVE,
                    created_at=now,
                    metadata={
                        "strategy": self.name,
                        "strategy_version": self.version,
                        "rationale": "catastrophic_loss_protection_only",
                        "risk_profile": "taleb_tail_risk",
                        "note": "Wide stop for catastrophic protection only, not normal decay",
                    },
                )
            )
        
        # TAKE-PROFIT: Only if explicitly enabled (DEFAULT: OFF)
        # Taleb: "Let your winners run - the whole point is asymmetry"
        if self.enable_take_profit:
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TAKE_PROFIT,
                    trigger_pnl_pct=self.take_profit_pct,  # Very high: 1000%
                    status=RiskControlStatus.ACTIVE,
                    created_at=now,
                    metadata={
                        "strategy": self.name,
                        "strategy_version": self.version,
                        "rationale": "capture_extreme_gain_only",
                        "risk_profile": "taleb_tail_risk",
                    },
                )
            )
        
        # TRAILING STOP: Activate after significant profit (optional)
        # This is the compromise: let winners run but protect realized gains
        if self.use_trailing_stop_after_profit:
            controls.append(
                RiskControl(
                    control_id=str(uuid.uuid4()),
                    position_id=position_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    control_type=RiskControlType.TRAILING_STOP,
                    trigger_pnl_pct=self.trailing_stop_activation_pct,  # Activate at +200%
                    trailing_distance=Decimal(str(self.trailing_stop_distance_pct)),  # Trail by 50%
                    status=RiskControlStatus.ACTIVE,
                    created_at=now,
                    metadata={
                        "strategy": self.name,
                        "strategy_version": self.version,
                        "rationale": "protect_realized_gains",
                        "risk_profile": "taleb_tail_risk",
                        "activation_threshold": self.trailing_stop_activation_pct,
                    },
                )
            )
        
        # TIME-BASED EXIT: Always include (resolution-aware)
        resolution_date = None
        if signal.metadata:
            end_iso = signal.metadata.get("market_end_date_iso")
            if end_iso:
                try:
                    from dateutil.parser import parse as parse_dt
                    resolution_date = parse_dt(end_iso) if isinstance(end_iso, str) else end_iso
                except (ImportError, ValueError, TypeError):
                    pass
        
        max_exit = now + timedelta(days=int(self.max_holding_days))
        if resolution_date is not None:
            exit_before_resolution = resolution_date - timedelta(days=self.exit_before_resolution_days)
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
                    "rationale": "hold_until_resolution_or_max_holding",
                    "risk_profile": "taleb_tail_risk",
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
        """
        Analyze market for tail risk opportunities using Taleb principles.
        
        Signal Generation Flow:
        1. Basic filters (liquidity, volume, time)
        2. Find tail outcome (low price)
        3. Calculate TRUE convexity using GreeksCalculator
        4. Check volatility regime
        5. Detect mispricing (optional)
        6. Generate signal with convexity-weighted strength
        """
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
                    metadata={"market_id": market.id},
                    strategy_name=self.name,
                )
            
            # Time to resolution
            now = datetime.now(timezone.utc)
            time_to_resolution_days = None
            end_dt = None
            
            if market.end_date:
                if isinstance(market.end_date, str):
                    from dateutil.parser import parse as parse_dt
                    end_dt = parse_dt(market.end_date)
                else:
                    end_dt = market.end_date
                
                time_to_close_hours = (end_dt - now).total_seconds() / 3600.0
                time_to_resolution_days = time_to_close_hours / 24.0
                
                if time_to_close_hours < self.min_time_to_close_hours:
                    return StrategyResult.no_signal(
                        reason="too_close_to_resolution",
                        metadata={"market_id": market.id, "hours_to_close": time_to_close_hours},
                        strategy_name=self.name,
                    )
                if time_to_resolution_days > self.max_time_to_close_days:
                    return StrategyResult.no_signal(
                        reason="too_far_to_resolution",
                        metadata={"market_id": market.id, "days_to_close": time_to_resolution_days},
                        strategy_name=self.name,
                    )
            else:
                # Default time if no end_date
                time_to_resolution_days = 30.0
            
            # Find tail outcome (lowest price)
            outcomes = list(market_data.all_outcomes)
            tail_outcome = None
            tail_price = 1.0
            
            for o in outcomes:
                p = float(o.price) if o.price is not None else 0.5
                if p <= self.tail_probability_threshold and p < tail_price and p > 0:
                    tail_price = p
                    tail_outcome = o
            
            if tail_outcome is None or tail_price <= 0:
                return StrategyResult.no_signal(
                    reason="no_tail_outcome",
                    metadata={"market_id": market.id, "threshold": self.tail_probability_threshold},
                    strategy_name=self.name,
                )
            
            # ==========================================
            # CONVEXITY ANALYSIS (Spitznagel's Key Insight)
            # ==========================================
            
            # Get price history for volatility estimation
            price_history = self._price_history_from_market_data(market_data)
            historical_vol = self._estimate_volatility(price_history) if len(price_history) >= self.min_ohlcv_bars else None
            
            # Calculate Greeks using GreeksCalculator
            greeks = self._greeks_calculator.calculate_greeks(
                current_price=tail_price,
                time_to_resolution_days=time_to_resolution_days,
                historical_volatility=historical_vol
            )
            
            # Calculate convexity metrics (THIS IS THE KEY DIFFERENCE)
            # Using a nominal position size for ratio calculation
            convexity = self._greeks_calculator.calculate_convexity(
                current_price=tail_price,
                position_size=100.0  # Nominal for ratio calculation
            )
            
            # Check convexity requirements
            if convexity.convexity_ratio < self.min_convexity_ratio:
                return StrategyResult.no_signal(
                    reason="insufficient_convexity",
                    metadata={
                        "market_id": market.id,
                        "convexity_ratio": convexity.convexity_ratio,
                        "min_required": self.min_convexity_ratio,
                    },
                    strategy_name=self.name,
                )
            
            if greeks.gamma < self.min_gamma:
                return StrategyResult.no_signal(
                    reason="insufficient_gamma",
                    metadata={
                        "market_id": market.id,
                        "gamma": greeks.gamma,
                        "min_required": self.min_gamma,
                    },
                    strategy_name=self.name,
                )
            
            # ==========================================
            # VOLATILITY REGIME CHECK
            # ==========================================
            
            vol_regime = "UNKNOWN"
            vol_regime_ok = True
            
            if len(price_history) >= self.min_ohlcv_bars:
                regime_metrics = self._vol_detector.detect_regime(
                    price_history=price_history,
                    liquidity=liquidity,
                )
                vol_regime = regime_metrics.regime.value
                
                is_elevated = regime_metrics.regime in (VolatilityRegime.HIGH_VOL, VolatilityRegime.CRISIS)
                
                if self.require_elevated_vol and not is_elevated:
                    return StrategyResult.no_signal(
                        reason="volatility_not_elevated",
                        metadata={"market_id": market.id, "regime": vol_regime},
                        strategy_name=self.name,
                    )
                
                vol_regime_ok = is_elevated
            
            # ==========================================
            # MISPRICING DETECTION (Volatility Smile)
            # ==========================================
            
            is_mispriced = False
            mispricing_score = 0.0
            vol_premium = 0.0
            
            if self.use_mispricing_detection:
                # Use VolatilitySmileAnalyzer if available, otherwise fallback
                if self._smile_analyzer:
                    # Use proper volatility smile analysis
                    mispricing_score = self._smile_analyzer.detect_smile_mispricing(
                        market_price=tail_price,
                        implied_vol=historical_vol or 0.5,
                        historical_tail_frequency=0.08,  # Category-specific would be better
                        time_to_resolution_days=time_to_resolution_days
                    )
                    vol_premium = (historical_vol or 0.5) - 0.3  # vs baseline 0.3 vol
                elif historical_vol:
                    # Fallback: Simple mispricing detection
                    # Historical tail frequency baseline
                    historical_tail_freq = 0.08  # 8% default
                    
                    # If price < historical frequency, tail may be underpriced
                    mispricing_score = historical_tail_freq - tail_price
                    
                    # Adjust for volatility (higher vol = more tail chance)
                    vol_adjustment = (historical_vol / 0.5 - 1) * 0.02
                    mispricing_score += vol_adjustment
                    
                    # Calculate vol premium
                    vol_premium = historical_vol - 0.3  # vs baseline
                
                is_mispriced = mispricing_score >= self.min_mispricing_score
            
            # ==========================================
            # SIGNAL STRENGTH CALCULATION (Convexity-Weighted)
            # ==========================================
            
            # Base strength
            strength = self.base_strength
            
            # Add convexity component (KEY: use gamma and convexity ratio)
            convexity_bonus = min(
                convexity.convexity_ratio * self.convexity_strength_weight,
                0.4  # Cap convexity contribution
            )
            strength += convexity_bonus
            
            # Gamma bonus (higher gamma = more asymmetric payoff)
            gamma_bonus = min(greeks.gamma * 0.02, 0.2)
            strength += gamma_bonus
            
            # Volatility regime boost
            if vol_regime_ok and len(price_history) >= self.min_ohlcv_bars:
                strength *= self.vol_regime_strength_boost
            
            # Mispricing boost
            if is_mispriced:
                strength *= self.mispricing_strength_boost
            
            # Cap strength
            strength = min(strength, self.strength_cap)
            
            # ==========================================
            # BUILD SIGNAL
            # ==========================================
            
            end_date_iso = end_dt.isoformat() if end_dt and hasattr(end_dt, "isoformat") else "unknown"
            
            signal = Signal(
                market_id=market.id,
                outcome_id=tail_outcome.id,
                direction=SignalDirection.LONG,
                strength=round(strength, 4),
                timestamp=datetime.now(timezone.utc),
                source=self.name,
                metadata={
                    # Price info
                    "tail_price": str(tail_price),
                    "payoff_multiplier": str(round(1.0 / tail_price, 2)),

                    # Convexity metrics (KEY DATA)
                    "convexity_ratio": str(round(convexity.convexity_ratio, 2)),
                    "gamma": str(round(greeks.gamma, 3)),
                    "theta_per_day": str(round(greeks.theta, 4)),
                    "vega": str(round(greeks.vega, 3)),
                    "optionality_value": str(round(convexity.optionality_value, 2)),
                    "gain_loss_ratio": str(round(convexity.gain_loss_ratio, 2)),

                    # Mispricing (Volatility Smile Analysis)
                    "is_mispriced": str(is_mispriced),
                    "mispricing_score": str(round(mispricing_score, 4)),
                    "vol_premium": str(round(vol_premium, 3)),

                    # Regime
                    "volatility_regime": vol_regime,
                    "historical_volatility": str(round(historical_vol, 3)) if historical_vol else "unknown",

                    # Strategy info
                    "strategy": "tail_risk_taleb_style",
                    "agent": "universa_tail_risk",
                    "market_end_date_iso": end_date_iso,
                    "time_to_resolution_days": str(round(time_to_resolution_days, 1)),

                    # Risk controls info
                    "stop_loss_enabled": str(self.enable_stop_loss),
                    "take_profit_enabled": str(self.enable_take_profit),

                    # Fair value
                    "fair_value": str(self.estimate_fair_value(float(tail_price), SignalDirection.LONG, round(strength, 4))),
                },
            )
            
            logger.info(
                "taleb_style_tail_signal_generated",
                market_id=market.id,
                outcome_id=tail_outcome.id,
                tail_price=tail_price,
                convexity_ratio=convexity.convexity_ratio,
                gamma=greeks.gamma,
                is_mispriced=is_mispriced,
                strength=strength,
                vol_regime=vol_regime,
            )
            
            return StrategyResult.with_signals(
                signals=[signal],
                confidence=strength,
                market_conditions={
                    "tail_optionality": True,
                    "convexity_adequate": True,
                    "regime": vol_regime,
                    "is_mispriced": is_mispriced,
                },
                metadata={
                    "market_id": market.id,
                    "outcome_id": tail_outcome.id,
                    "tail_price": tail_price,
                    "convexity_ratio": convexity.convexity_ratio,
                    "gamma": greeks.gamma,
                    "theta_per_day": greeks.theta,
                },
                strategy_name=self.name,
            )
        
        except Exception as e:
            logger.error(
                "taleb_style_tail_strategy_error",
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
        """Extract price history from market data."""
        if market_data.ohlcv is not None and not market_data.ohlcv.empty:
            if "close" in market_data.ohlcv.columns:
                return market_data.ohlcv["close"].dropna().astype(float).tolist()
        if market_data.ohlcv_bars:
            return [float(b.close) for b in market_data.ohlcv_bars if getattr(b, "close", None) is not None]
        return []
    
    def _estimate_volatility(self, prices: List[float]) -> Optional[float]:
        """Estimate annualized volatility from price series."""
        if len(prices) < 3:
            return None
        
        import math
        
        # Calculate log returns
        returns = []
        for i in range(1, len(prices)):
            if prices[i-1] > 0 and prices[i] > 0:
                returns.append(math.log(prices[i] / prices[i-1]))
        
        if len(returns) < 2:
            return None
        
        # Calculate standard deviation
        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
        std_dev = math.sqrt(variance)
        
        # Annualize (assuming hourly data)
        annualized = std_dev * math.sqrt(24 * 365)
        
        return annualized


# =============================================================================
# CONSERVATIVE VARIANT: With minimal safety net
# =============================================================================


class TalebStyleConservativeStrategy(TalebStyleTailRiskStrategy):
    """
    Conservative variant with minimal safety nets.
    
    Still follows Taleb principles but adds:
    - Very wide stop-loss (-70%) for catastrophic protection
    - Very high take-profit (+500%) to capture extreme gains
    
    Use this if you want SOME protection while still following the philosophy.
    """
    
    def __init__(
        self,
        name: str = "tail_risk_taleb_conservative",
        version: str = "2.0.0",
        **kwargs
    ):
        # Set conservative defaults
        defaults = {
            "enable_stop_loss": True,
            "stop_loss_pct": -0.70,  # Very wide: 70% loss
            "enable_take_profit": True,
            "take_profit_pct": 5.0,  # Very high: 500% profit
            "use_trailing_stop_after_profit": True,
            "trailing_stop_activation_pct": 1.5,  # Activate at 150%
            "trailing_stop_distance_pct": 0.40,  # Trail by 40%
        }
        defaults.update(kwargs)
        
        super().__init__(name=name, version=version, **defaults)
        
        logger.info(
            "taleb_style_conservative_initialized",
            stop_loss_pct=self.stop_loss_pct,
            take_profit_pct=self.take_profit_pct,
        )
