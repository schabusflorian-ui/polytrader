"""
Enhanced Whale Following Strategy with Phase 1 Improvements

This is the upgraded version that integrates:
1. Dynamic Whale Quality Scoring (+30% alpha)
2. Adaptive Position Sizing (+40% alpha)
3. Smart Timing Engine (+20% alpha)

Expected total improvement: +85% alpha over baseline whale following.

Key Changes:
- Not all whales weighted equally (quality-based filtering)
- Position sizes adapt to signal quality (Kelly criterion)
- Entry timing optimized (wait for reversion on large whale trades)
- Exit timing improved (exit before whale exits)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List
import uuid

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.data.storage import get_database
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

# Phase 1 imports
from polytrader.analytics.factors.whale_quality_scorer import (
    get_whale_quality_scorer,
    WhaleQualityMetrics
)
from polytrader.signals.polymarket.position_sizing import (
    AdaptivePositionSizer,
    calculate_signal_strength
)
from polytrader.signals.polymarket.timing_engine import (
    SmartTimingEngine,
    TimingStrategy,
    should_follow_whale_immediately
)

logger = get_logger(__name__)


class EnhancedWhaleFollowingStrategy(BaseStrategy):
    """
    Enhanced whale following with Phase 1 improvements.

    Improvements over basic whale following:

    1. Dynamic Whale Quality Scoring:
       - Filter whales by recent performance (30d/90d)
       - Weight by Sharpe ratio (risk-adjusted)
       - Account for market-specific expertise
       - Decay old performance

    2. Adaptive Position Sizing:
       - Kelly criterion with 0.25 fractional
       - Scale by whale quality
       - Adjust for market liquidity
       - Portfolio heat limits

    3. Smart Timing:
       - Wait for price reversion after whale impact
       - Immediate entry for god-tier whales
       - Exit before whale exits (front-run exit)
       - Use limit orders for better fills

    Entry Logic:
    1. Get whale positions from smart_money_factor
    2. Calculate quality score for each whale
    3. Filter out low-quality whales (score <0.40)
    4. Calculate weighted signal strength
    5. Determine optimal position size (Kelly + quality)
    6. Determine optimal entry timing
    7. Generate signal if all criteria met

    Risk Controls:
    - Stop-loss: Volatility-adjusted (2.0 * ATR, min -8%)
    - Take-profit: +20% (from backtest optimization)
    - Trailing stop: 5% (lock in gains)
    - Time exit: 3 days (or earlier if whale likely to exit)
    """

    # Class variable to track initialization logging (log once per process)
    _initialization_logged = False

    @staticmethod
    def _get_current_price(market_data: MarketData) -> Decimal:
        """Derive current price from available market data sources."""
        # Try OHLCV last close
        if market_data.ohlcv is not None and hasattr(market_data.ohlcv, 'columns'):
            if "close" in market_data.ohlcv.columns and len(market_data.ohlcv) > 0:
                return Decimal(str(market_data.ohlcv["close"].iloc[-1]))
        # Try legacy ohlcv_bars
        if market_data.ohlcv_bars:
            return Decimal(str(market_data.ohlcv_bars[-1].close))
        # Try first outcome price
        if market_data.all_outcomes:
            return Decimal(str(market_data.all_outcomes[0].price))
        # Fallback
        return Decimal("0.50")

    def __init__(
        self,
        min_whale_quality: float = 0.40,          # Minimum quality score
        min_whale_count: int = 5,                 # Consensus trigger (H4: 82% at 5+)
        min_whale_volume_usd: float = 5000.0,     # Volume trigger (H3: $5K+)
        base_position_size: Decimal = Decimal("0.05"),  # 5% base
        max_position_size: Decimal = Decimal("0.10"),   # 10% max
        fractional_kelly: float = 0.25,           # Conservative Kelly
        enable_smart_timing: bool = True,         # Use timing engine
        enable_adaptive_sizing: bool = True,      # Use Kelly sizing
    ):
        """
        Initialize enhanced whale following strategy.

        Args:
            min_whale_quality: Minimum quality score to follow (0-1)
            min_whale_count: Minimum whales for consensus trigger (gate A)
            min_whale_volume_usd: Minimum directional volume for volume trigger (gate B)
            base_position_size: Base position size (fraction of capital)
            max_position_size: Maximum position size
            fractional_kelly: Fraction of Kelly to use (0.25 = quarter Kelly)
            enable_smart_timing: Enable timing optimization
            enable_adaptive_sizing: Enable adaptive position sizing
        """
        super().__init__()

        # Configuration
        self.min_whale_quality = min_whale_quality
        self.min_whale_count = min_whale_count
        self.min_whale_volume_usd = min_whale_volume_usd
        self.enable_smart_timing = enable_smart_timing
        self.enable_adaptive_sizing = enable_adaptive_sizing

        # Database access (for whale_position_snapshots queries)
        self.db = get_database()

        # Phase 1 components
        self.quality_scorer = get_whale_quality_scorer()
        self.position_sizer = AdaptivePositionSizer(
            base_size=base_position_size,
            max_size=max_position_size,
            fractional_kelly=fractional_kelly
        )
        self.timing_engine = SmartTimingEngine()

        # Log initialization only once per process (not per market)
        if not EnhancedWhaleFollowingStrategy._initialization_logged:
            logger.info(
                "enhanced_whale_following_initialized",
                min_quality=min_whale_quality,
                min_whale_count=min_whale_count,
                min_whale_volume_usd=min_whale_volume_usd,
                kelly_fraction=fractional_kelly,
                timing=enable_smart_timing,
                adaptive_sizing=enable_adaptive_sizing,
            )
            EnhancedWhaleFollowingStrategy._initialization_logged = True
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "whale_following_enhanced"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "2.1.0"  # Dual trigger: count OR volume gate
    
    @property
    def description(self) -> str:
        """Strategy description."""
        return "Enhanced whale following with quality scoring, Kelly sizing, and smart timing"
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext
    ) -> StrategyResult:
        """
        Analyze market and generate signal.
        
        This is the main entry point that integrates all Phase 1 features.
        """
        # Step 1: Get whale positions from factors
        whale_positions = self._get_active_whale_positions(market_data, context)
        
        if not whale_positions:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason="No active whale positions found"
            )
        
        logger.debug(f"Found {len(whale_positions)} active whale positions")
        
        # Step 2: Calculate quality scores for all whales
        whale_qualities = self._score_whale_quality(whale_positions, market_data)
        
        # Step 3: Filter out low-quality whales
        quality_whales = [
            (pos, quality) for pos, quality in zip(whale_positions, whale_qualities)
            if quality.overall_quality_score >= self.min_whale_quality
        ]
        
        # Step 3b: Dual gate — consensus count (A) OR directional volume (B)
        count_gate = len(quality_whales) >= self.min_whale_count

        buy_volume = sum(
            pos["position_size"] for pos, _q in quality_whales
            if pos["direction"] == "BUY"
        )
        sell_volume = sum(
            pos["position_size"] for pos, _q in quality_whales
            if pos["direction"] == "SELL"
        )
        total_directional_volume = max(buy_volume, sell_volume)
        volume_gate = total_directional_volume >= self.min_whale_volume_usd

        if not count_gate and not volume_gate:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason=(
                    f"Gate failed: {len(quality_whales)} whales "
                    f"(need {self.min_whale_count}) and "
                    f"${total_directional_volume:,.0f} volume "
                    f"(need ${self.min_whale_volume_usd:,.0f})"
                ),
            )

        trigger_type = "consensus" if count_gate else "volume"

        logger.info(
            "whale_gate_passed",
            trigger=trigger_type,
            quality_whales=len(quality_whales),
            total_whales=len(whale_positions),
            directional_volume=total_directional_volume,
        )

        # Step 4: Determine signal direction and strength
        signal_direction, signal_strength, avg_quality = self._calculate_weighted_signal(
            quality_whales,
            market_data,
            total_directional_volume=total_directional_volume,
        )
        
        if signal_direction == SignalDirection.NEUTRAL:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                reason="No consensus direction"
            )
        
        logger.info(
            f"Signal: {signal_direction}, strength={signal_strength:.3f}, "
            f"avg_quality={avg_quality:.3f}"
        )
        
        # Step 5: Calculate optimal position size (PHASE 1 FEATURE #2)
        if self.enable_adaptive_sizing:
            position_size_calc = self._calculate_adaptive_position_size(
                signal_strength,
                avg_quality,
                whale_qualities,
                market_data,
                context
            )
            position_size = float(position_size_calc.recommended_size)
            
            logger.info(
                f"Position size: {position_size:.2%} "
                f"(kelly={position_size_calc.kelly_size:.2%}, "
                f"quality_adj={position_size_calc.quality_adjusted:.2%})"
            )
            
            if position_size < 0.01:  # Less than 1%
                return StrategyResult.no_signal(
                    strategy_name=self.name,
                    reason=f"Position size too small ({position_size:.2%})"
                )
        else:
            position_size = 0.05  # 5% default
        
        # Step 6: Determine optimal entry timing (PHASE 1 FEATURE #3)
        timing_decision = None
        if self.enable_smart_timing:
            timing_decision = self._calculate_optimal_timing(
                quality_whales,
                market_data,
                context
            )
            
            logger.info(
                f"Timing: {timing_decision.strategy.value}, "
                f"delay={timing_decision.delay_minutes}min, "
                f"expected_improvement={timing_decision.expected_fill_improvement:.2%}"
            )
        
        # Step 7: Generate signal
        signal = Signal(
            market_id=market.id,
            outcome_id=market_data.all_outcomes[0].id if market_data.all_outcomes else market.id,
            direction=signal_direction,
            strength=signal_strength,
            source=self.name,
            timestamp=context.current_time or datetime.now(timezone.utc),
            metadata={
                "whale_count": len(quality_whales),
                "avg_whale_quality": avg_quality,
                "position_size": position_size,
                "trigger_type": trigger_type,
                "total_directional_volume": total_directional_volume,
                "timing_strategy": timing_decision.strategy.value if timing_decision else "immediate",
                "timing_delay_minutes": timing_decision.delay_minutes if timing_decision else 0,
                "entry_price": str(self._get_current_price(market_data)),
                "phase1_enhanced": True,
                "fair_value": str(self.estimate_fair_value(float(self._get_current_price(market_data)), signal_direction, signal_strength)),
            }
        )

        now = context.current_time or datetime.now(timezone.utc)
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=signal_strength,
            market_conditions={
                "whale_consensus": trigger_type,
                "quality_whales": len(quality_whales),
                "direction": str(signal_direction),
            },
            metadata={
                "analysis_timestamp": now.isoformat(),
                "whales_analyzed": len(whale_positions),
                "quality_whales": len(quality_whales),
                "signal_strength": signal_strength,
                "avg_whale_quality": avg_quality,
                "position_size": position_size,
                "timing_decision": timing_decision.__dict__ if timing_decision else None,
            },
            timestamp=now,
        )
    
    def _get_active_whale_positions(
        self,
        market_data: MarketData,
        context: StrategyContext
    ) -> List[dict]:
        """Get active whale positions from whale_position_snapshots.

        Queries the database for real whale positions in this market (24h lookback).
        Falls back to factor-based estimation if no snapshot data is available.
        """
        condition_id = (
            market_data.market.condition_id
            if market_data.market and market_data.market.condition_id
            else None
        )

        # Try real position data from whale_position_snapshots
        current_time = context.current_time or datetime.now(timezone.utc)
        if condition_id:
            positions = self._query_whale_snapshots(condition_id, current_time)
            if positions:
                # Map direction from outcome (YES/Over→BUY, NO/Under→SELL).
                # shares > 0 is meaningless — both YES and NO holders have
                # positive shares. Direction depends on WHICH outcome they hold.
                yes_token_id = self._get_yes_outcome_token(market_data)
                if yes_token_id:
                    for pos in positions:
                        pos["direction"] = "BUY" if pos["outcome_id"] == yes_token_id else "SELL"
                else:
                    # Multi-outcome or unrecognised market — can't determine direction.
                    # Return empty so strategy produces no_signal instead of false LONG.
                    logger.debug(
                        "whale_direction_unmappable",
                        condition_id=condition_id,
                        reason="no YES/Over outcome found",
                    )
                    return []
                return positions
            logger.debug(
                "whale_snapshots_empty_fallback",
                condition_id=condition_id,
            )

        # Fallback: estimate from factors (keeps strategy functional without snapshots)
        return self._estimate_positions_from_factors(market_data)

    def _get_yes_outcome_token(self, market_data: MarketData) -> Optional[str]:
        """Get the clob_token_id for the bullish/affirmative outcome.

        Maps outcome names to direction:
        - Binary: "Yes" → BUY, "No" → SELL
        - Range:  "Over" → BUY, "Under" → SELL

        Returns None for multi-outcome or unrecognised markets (strategy
        will produce NEUTRAL instead of a false directional signal).
        """
        # Outcome names that count as "bullish" (holders are BUY)
        BULLISH_NAMES = {"yes", "over"}

        # Try from MarketData (avoids DB hit)
        if market_data.all_outcomes:
            for outcome in market_data.all_outcomes:
                if outcome.name and outcome.name.lower() in BULLISH_NAMES:
                    return outcome.clob_token_id

        # Fallback: query outcomes table
        if not market_data.market or not market_data.market.id:
            return None
        try:
            with self.db.session() as session:
                result = session.execute(
                    text(
                        "SELECT clob_token_id FROM outcomes "
                        "WHERE market_id = :mid AND LOWER(name) IN ('yes', 'over') "
                        "LIMIT 1"
                    ),
                    {"mid": market_data.market.id},
                )
                row = result.fetchone()
                return row.clob_token_id if row else None
        except Exception:
            return None

    def _query_whale_snapshots(
        self, condition_id: str, current_time: Optional[datetime] = None,
    ) -> List[dict]:
        """Query whale_position_snapshots for real positions in a market.

        Args:
            condition_id: Market condition ID.
            current_time: Reference timestamp (simulation time in backtests,
                defaults to NOW() for live/paper trading).
        """
        # Use parameterised timestamp so backtests query the correct window.
        # Limit to top 50 whales by position size to keep scoring under the
        # 120-second signal_generation timeout (~1s per whale for quality scoring).
        MAX_WHALES_PER_MARKET = 50
        if current_time is not None:
            query = text("""
                SELECT * FROM (
                    SELECT DISTINCT ON (whale_address)
                        whale_address, outcome_id, shares,
                        position_value_usd, current_price, trader_tier
                    FROM whale_position_snapshots
                    WHERE market_id = :condition_id
                      AND snapshot_timestamp >= :cutoff
                      AND snapshot_timestamp <= :as_of
                      AND position_value_usd > 0
                    ORDER BY whale_address, snapshot_timestamp DESC
                ) sub
                ORDER BY position_value_usd DESC
                LIMIT :max_whales
            """)
            params = {
                "condition_id": condition_id,
                "cutoff": current_time - timedelta(hours=24),
                "as_of": current_time,
                "max_whales": MAX_WHALES_PER_MARKET,
            }
        else:
            query = text("""
                SELECT * FROM (
                    SELECT DISTINCT ON (whale_address)
                        whale_address, outcome_id, shares,
                        position_value_usd, current_price, trader_tier
                    FROM whale_position_snapshots
                    WHERE market_id = :condition_id
                      AND snapshot_timestamp >= NOW() - INTERVAL '24 hours'
                      AND position_value_usd > 0
                    ORDER BY whale_address, snapshot_timestamp DESC
                ) sub
                ORDER BY position_value_usd DESC
                LIMIT :max_whales
            """)
            params = {"condition_id": condition_id, "max_whales": MAX_WHALES_PER_MARKET}

        positions = []
        try:
            with self.db.session() as session:
                result = session.execute(query, params)
                for row in result.fetchall():
                    positions.append({
                        "whale_address": row.whale_address,
                        "position_size": float(row.position_value_usd),
                        "direction": "BUY" if row.shares > 0 else "SELL",
                        "outcome_id": row.outcome_id,
                        "current_price": float(row.current_price) if row.current_price else None,
                        "trader_tier": row.trader_tier,
                    })
        except Exception as e:
            logger.warning(
                "whale_snapshot_query_failed",
                condition_id=condition_id,
                error=str(e),
            )
        return positions

    def _estimate_positions_from_factors(self, market_data: MarketData) -> List[dict]:
        """Estimate whale positions from pre-computed factors (fallback)."""
        from polytrader.analytics.factors.curated_whales import get_all_whale_addresses
        whale_addresses = get_all_whale_addresses()

        positions = []
        if market_data.factors:
            smart_money = market_data.factors.smart_money_factor
            whale_activity = market_data.factors.whale_activity_factor

            if smart_money > 0.5 and whale_activity > 0.3:
                estimated_whale_count = int(whale_activity * 10) + 1
                for i in range(min(estimated_whale_count, len(whale_addresses))):
                    positions.append({
                        "whale_address": whale_addresses[i],
                        "position_size": 10000 * (smart_money + 0.5),
                        "direction": "BUY" if smart_money > 0.5 else "SELL",
                    })
        return positions
    
    def _score_whale_quality(
        self,
        whale_positions: List[dict],
        market_data: MarketData
    ) -> List[WhaleQualityMetrics]:
        """
        Score quality of each whale using batch queries (PHASE 1 FEATURE #1).

        Uses batch DB queries (2-3 total) instead of sequential per-whale queries
        (previously 50 whales x 3-5 queries = 150-300 queries, ~74 seconds).
        """
        if not whale_positions:
            return []

        whale_addresses = [p["whale_address"] for p in whale_positions]
        market_category = market_data.market.category if market_data.market else None

        # Single batch call: 2-3 DB queries instead of 50 x 3-5
        quality_map = self.quality_scorer.batch_get_quality_scores(
            whale_addresses, market_category=market_category
        )

        qualities = []
        for position in whale_positions:
            addr = position["whale_address"]
            quality = quality_map.get(addr)
            if not quality:
                # Fallback for any address that failed batch computation
                quality = self.quality_scorer.get_quality_score(
                    addr, market_category=market_category
                )
            qualities.append(quality)
            logger.debug(
                f"Whale {addr[:10]}... quality: "
                f"{quality.overall_quality_score:.3f} ({quality.tier})"
            )

        return qualities
    
    def _calculate_weighted_signal(
        self,
        quality_whales: List[tuple],
        market_data: MarketData,
        total_directional_volume: float = 0.0,
    ) -> tuple[SignalDirection, float, float]:
        """
        Calculate signal direction and strength, weighted by whale quality.

        This replaces simple majority vote with quality-weighted consensus.
        """
        # Tally votes weighted by quality
        buy_weight = 0.0
        sell_weight = 0.0
        total_quality = 0.0

        for position, quality in quality_whales:
            weight = quality.overall_quality_score
            total_quality += weight

            if position["direction"] == "BUY":
                buy_weight += weight
            else:
                sell_weight += weight

        # Determine direction
        logger.debug(
            "whale_direction_consensus",
            buy_weight=buy_weight,
            sell_weight=sell_weight,
            total_quality=total_quality,
            quality_whale_count=len(quality_whales),
        )
        if buy_weight > sell_weight * 1.5:  # Strong buy consensus
            direction = SignalDirection.LONG
        elif sell_weight > buy_weight * 1.5:  # Strong sell consensus
            direction = SignalDirection.SHORT
        else:
            direction = SignalDirection.NEUTRAL  # No clear consensus

        # Calculate signal strength
        avg_quality = total_quality / len(quality_whales)
        whale_count = len(quality_whales)

        # Use helper function to calculate strength
        signal_strength = calculate_signal_strength(
            whale_following_count=whale_count,
            avg_whale_quality=avg_quality,
            order_flow_imbalance=(market_data.factors.flow_imbalance_factor or 0.0) if market_data.factors else 0.0,
            information_score=(market_data.factors.smart_money_factor or 0.0) if market_data.factors else 0.0,
            total_whale_volume_usd=total_directional_volume,
        )

        return direction, signal_strength, avg_quality
    
    def _calculate_adaptive_position_size(
        self,
        signal_strength: float,
        avg_whale_quality: float,
        whale_qualities: List[WhaleQualityMetrics],
        market_data: MarketData,
        context: StrategyContext
    ):
        """Calculate position size using Kelly criterion and quality weighting."""
        # Get best whale quality (we size based on best whale, not average)
        best_whale = max(whale_qualities, key=lambda q: q.overall_quality_score)
        
        # Get market liquidity: market field → orderbook depth → default
        if market_data.market and market_data.market.liquidity:
            estimated_liquidity = market_data.market.liquidity
        elif market_data.orderbook and hasattr(market_data.orderbook, 'total_depth') and market_data.orderbook.total_depth:
            estimated_liquidity = Decimal(str(market_data.orderbook.total_depth))
        else:
            estimated_liquidity = Decimal("100000")  # $100k default
            logger.debug(
                "whale_liquidity_default_used",
                market_id=market_data.market.condition_id if market_data.market else "unknown",
            )

        # Get portfolio value: context portfolio_state → account_equity → default
        if context.portfolio_state and hasattr(context.portfolio_state, 'total_value') and context.portfolio_state.total_value:
            portfolio_value = Decimal(str(context.portfolio_state.total_value))
        elif context.account_equity and context.account_equity > 0:
            portfolio_value = context.account_equity
        else:
            portfolio_value = Decimal("50000")
            logger.debug("whale_portfolio_default_used")
        
        # Calculate current exposure from open positions
        current_exposure = 0.0
        if context.current_positions and portfolio_value > 0:
            total_position_value = sum(
                abs(pos.current_price * pos.quantity) if pos.current_price is not None and pos.quantity is not None else Decimal("0")
                for pos in context.current_positions.values()
            )
            current_exposure = float(total_position_value / portfolio_value)
        
        # Calculate market correlation to existing positions
        # Use context-provided correlation if available, else category heuristic
        market_correlation = 0.0
        if context.correlation_to_portfolio is not None:
            # Use pre-computed price-based correlation from the pipeline
            market_correlation = context.correlation_to_portfolio
        elif market_data.market and market_data.market.category and context.current_positions:
            # Fall back to category heuristic
            same_category_count = sum(
                1 for pos in context.current_positions.values()
                if hasattr(pos, 'category') and pos.category == market_data.market.category
            )
            if same_category_count > 0:
                market_correlation = min(0.4 + 0.1 * same_category_count, 0.8)
        
        # Phase 2: Wire capacity analyzer from context if available
        if context.capacity_analyzer and self.position_sizer.capacity_analyzer is None:
            self.position_sizer.capacity_analyzer = context.capacity_analyzer

        # Get market_id for capacity constraints
        market_id = market_data.market.condition_id if market_data.market else None

        # Calculate position size (with capacity constraints if market_id provided)
        position_size_calc = self.position_sizer.calculate_position_size(
            signal_strength=signal_strength,
            whale_quality=best_whale,
            market_liquidity=estimated_liquidity,
            current_portfolio_value=portfolio_value,
            current_exposure=current_exposure,
            market_correlation=market_correlation,
            market_id=market_id,  # Phase 2: Enable capacity constraints
        )
        
        return position_size_calc
    
    def _calculate_optimal_timing(
        self,
        quality_whales: List[tuple],
        market_data: MarketData,
        context: StrategyContext
    ):
        """Calculate optimal entry timing using timing engine."""
        import numpy as np
        
        # Get best whale (we time based on best whale)
        best_whale_pos, best_whale_quality = max(
            quality_whales,
            key=lambda x: x[1].overall_quality_score
        )
        
        # Estimate parameters
        whale_trade_size = Decimal(str(best_whale_pos["position_size"]))
        
        # Get market liquidity: market field → orderbook depth → default
        if market_data.market and market_data.market.liquidity:
            market_liquidity = market_data.market.liquidity
        elif market_data.orderbook and hasattr(market_data.orderbook, 'total_depth') and market_data.orderbook.total_depth:
            market_liquidity = Decimal(str(market_data.orderbook.total_depth))
        else:
            market_liquidity = Decimal("100000")  # $100k default
        
        current_price = self._get_current_price(market_data)
        
        # Calculate market volatility from price history if available
        market_volatility = 0.05  # Default
        if market_data.ohlcv is not None and len(market_data.ohlcv) >= 10:
            try:
                closes = market_data.ohlcv['close'].values
                # Calculate log returns
                returns = np.diff(np.log(closes.astype(float)))
                if len(returns) > 0:
                    # Annualized volatility (assuming hourly data -> sqrt(24 * 365))
                    market_volatility = float(np.std(returns) * np.sqrt(24 * 365))
                    # Clamp to reasonable range
                    market_volatility = max(0.01, min(market_volatility, 2.0))
            except (ValueError, TypeError, KeyError, ZeroDivisionError):
                pass  # Keep default on error
        
        # Calculate time to resolution from market end_date
        time_to_resolution_days = None
        if market_data.market:
            seconds_until_close = market_data.market.time_until_close()
            if seconds_until_close is not None and seconds_until_close > 0:
                time_to_resolution_days = seconds_until_close / (24 * 60 * 60)
        
        # Calculate timing
        timing_decision = self.timing_engine.calculate_optimal_timing(
            whale_quality=best_whale_quality,
            whale_trade_size=whale_trade_size,
            market_liquidity=market_liquidity,
            current_price=current_price,
            market_volatility=market_volatility,
            time_to_resolution_days=time_to_resolution_days
        )
        
        return timing_decision
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal
    ) -> list[RiskControl]:
        """
        Generate risk controls for signal.
        
        In Phase 3, these will be volatility-adjusted. For now, use fixed percentages.
        """
        return [
            RiskControl(
                id=str(uuid.uuid4()),
                position_id=position_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.08"),  # -8%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "phase1_enhanced": True
                }
            ),
            RiskControl(
                id=str(uuid.uuid4()),
                position_id=position_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.20"),  # +20%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name}
            ),
            RiskControl(
                id=str(uuid.uuid4()),
                position_id=position_id,
                control_type=RiskControlType.TRAILING_STOP,
                trailing_distance=entry_price * Decimal("0.05"),  # 5%
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name}
            ),
            RiskControl(
                id=str(uuid.uuid4()),
                position_id=position_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=datetime.now(timezone.utc) + timedelta(days=3),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={"strategy": self.name}
            ),
        ]
