"""
Market Efficiency Scorer - Identifies inefficient markets and avoids bot-dominated markets.

This module scores markets by efficiency to help route capital to winnable markets
and avoid efficiency traps where bots dominate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot

logger = get_logger(__name__)


class MarketRegime(str, Enum):
    """Market regime classification."""

    BOT_DOMINATED = "bot_dominated"  # Avoid completely
    EFFICIENT = "efficient"  # Avoid unless exceptional edge
    SEMI_EFFICIENT = "semi_efficient"  # Selective trading
    INEFFICIENT = "inefficient"  # Target (our edge works here)
    MANIPULATED = "manipulated"  # Avoid (whale control)


@dataclass
class EfficiencyScore:
    """Market efficiency scoring result."""

    market_id: str
    timestamp: datetime

    # Overall scores (0.0 = inefficient, 1.0 = efficient)
    efficiency_score: float
    bot_activity_score: float

    # Component scores
    spread_efficiency: float
    arbitrage_tightness: float
    trading_pattern_score: float
    price_efficiency: float

    # Regime classification
    regime: MarketRegime
    priority: float  # 0.0 (avoid) to 1.0 (target heavily)

    # Reasoning
    efficiency_reasons: list[str]
    bot_indicators: list[str]
    recommendations: list[str]


@dataclass
class BotActivityScore:
    """Bot activity detection result."""

    score: float  # 0.0 (no bots) to 1.0 (dominated)
    confidence: float

    # Evidence scores
    timing_score: float
    size_score: float
    execution_score: float
    wallet_score: float

    # Bot types detected
    arbitrage_bots: bool
    hft_bots: bool
    copy_bots: bool
    market_making_bots: bool


class MarketEfficiencyScorer:
    """Score markets by efficiency to find real edges."""

    def __init__(self):
        """Initialize the efficiency scorer."""
        self.logger = logger

        # Thresholds (configurable)
        self.efficient_threshold = 0.7  # Score > 0.7 = too efficient
        self.bot_threshold = 0.6  # Score > 0.6 = bot-dominated
        self.tight_spread_bps = 30  # < 30 bps = very tight
        self.wide_spread_bps = 200  # > 200 bps = inefficient

    def calculate_efficiency_score(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot] = None,
        orderbook_history: Optional[list[OrderbookSnapshot]] = None,
    ) -> EfficiencyScore:
        """
        Calculate comprehensive efficiency score for a market.

        Args:
            market: Market to analyze.
            orderbook: Current orderbook snapshot.
            orderbook_history: Recent orderbook snapshots for trend analysis.

        Returns:
            Efficiency score with breakdown and recommendations.
        """
        timestamp = datetime.utcnow()
        efficiency_reasons = []
        bot_indicators = []
        recommendations = []

        # Component 1: Spread Analysis
        spread_efficiency = self._analyze_spread(
            market, orderbook, orderbook_history, efficiency_reasons
        )

        # Component 2: Arbitrage Monitoring
        arbitrage_tightness = self._analyze_arbitrage(
            market, orderbook, efficiency_reasons
        )

        # Component 3: Trading Pattern Analysis
        trading_pattern_score = self._analyze_trading_patterns(
            market, orderbook_history, bot_indicators
        )

        # Component 4: Price Behavior
        price_efficiency = self._analyze_price_behavior(
            market, orderbook_history, efficiency_reasons
        )

        # Calculate bot activity score
        bot_score = self._calculate_bot_activity(
            market, orderbook_history, bot_indicators
        )

        # Overall efficiency score (weighted average)
        efficiency_score = (
            spread_efficiency * 0.3
            + arbitrage_tightness * 0.3
            + trading_pattern_score * 0.2
            + price_efficiency * 0.2
        )

        # Classify market regime
        regime = self._classify_regime(efficiency_score, bot_score.score)

        # Calculate priority (inverse of efficiency for most cases)
        priority = self._calculate_priority(
            efficiency_score, bot_score.score, market, regime
        )

        # Generate recommendations
        recommendations = self._generate_recommendations(
            efficiency_score, bot_score, regime, market
        )

        return EfficiencyScore(
            market_id=market.id,
            timestamp=timestamp,
            efficiency_score=efficiency_score,
            bot_activity_score=bot_score.score,
            spread_efficiency=spread_efficiency,
            arbitrage_tightness=arbitrage_tightness,
            trading_pattern_score=trading_pattern_score,
            price_efficiency=price_efficiency,
            regime=regime,
            priority=priority,
            efficiency_reasons=efficiency_reasons,
            bot_indicators=bot_indicators,
            recommendations=recommendations,
        )

    def _analyze_spread(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot],
        orderbook_history: Optional[list[OrderbookSnapshot]],
        reasons: list[str],
    ) -> float:
        """
        Analyze bid-ask spread for efficiency signals.

        Returns:
            Spread efficiency score (0.0 = wide/inefficient, 1.0 = tight/efficient).
        """
        if not orderbook or not orderbook.best_bid or not orderbook.best_ask:
            reasons.append("No orderbook data available")
            return 0.5  # Unknown

        # Calculate current spread
        spread = float(orderbook.best_ask - orderbook.best_bid)
        mid_price = float((orderbook.best_ask + orderbook.best_bid) / 2)
        spread_bps = (spread / mid_price) * 10000 if mid_price > 0 else 10000

        # Score based on spread width
        if spread_bps < self.tight_spread_bps:
            score = 1.0  # Very tight = efficient
            reasons.append(f"Very tight spread ({spread_bps:.1f} bps) - likely bot-arbitraged")
        elif spread_bps < 100:
            score = 0.7  # Moderately tight
            reasons.append(f"Moderate spread ({spread_bps:.1f} bps)")
        elif spread_bps > self.wide_spread_bps:
            score = 0.2  # Wide = inefficient (opportunity!)
            reasons.append(f"Wide spread ({spread_bps:.1f} bps) - inefficient, opportunity")
        else:
            score = 0.5  # Average
            reasons.append(f"Average spread ({spread_bps:.1f} bps)")

        # Analyze spread stability (if history available)
        if orderbook_history and len(orderbook_history) > 5:
            spreads = []
            for ob in orderbook_history[-10:]:
                if ob.best_bid and ob.best_ask:
                    s = float(ob.best_ask - ob.best_bid)
                    m = float((ob.best_ask + ob.best_bid) / 2)
                    if m > 0:
                        spreads.append((s / m) * 10000)

            if spreads:
                import statistics

                spread_std = statistics.stdev(spreads) if len(spreads) > 1 else 0
                if spread_std < 5:  # Very stable spread
                    score = min(1.0, score + 0.2)  # Increase efficiency score
                    reasons.append("Spread very stable - automated market making")
                elif spread_std > 50:  # Volatile spread
                    score = max(0.0, score - 0.2)  # Decrease efficiency score
                    reasons.append("Spread volatile - uncertain/opportunity")

        return score

    def _analyze_arbitrage(
        self,
        market: Market,
        orderbook: Optional[OrderbookSnapshot],
        reasons: list[str],
    ) -> float:
        """
        Analyze arbitrage tightness (YES + NO should sum to $1.00).

        Returns:
            Arbitrage tightness score (0.0 = loose, 1.0 = perfectly arbitraged).
        """
        if not orderbook or not orderbook.best_bid or not orderbook.best_ask:
            return 0.5  # Unknown

        # Calculate implied NO price from YES price
        # In a perfect market: YES_bid + NO_ask = 1.00
        # and: YES_ask + NO_bid = 1.00
        
        # For now, check if best_bid + best_ask is close to 1.00
        # (This is a simplification - in reality we'd need both YES and NO orderbooks)
        sum_prices = float(orderbook.best_bid + orderbook.best_ask)
        
        # Calculate deviation from 1.00
        deviation = abs(sum_prices - 1.0)
        
        if deviation < 0.02:  # Within 2 cents
            score = 1.0
            reasons.append(f"Tight arbitrage (deviation: ${deviation:.3f}) - well arbitraged")
        elif deviation < 0.05:  # Within 5 cents
            score = 0.7
            reasons.append(f"Moderate arbitrage (deviation: ${deviation:.3f})")
        elif deviation > 0.10:  # More than 10 cents
            score = 0.2
            reasons.append(f"Loose arbitrage (deviation: ${deviation:.3f}) - opportunity")
        else:
            score = 0.5
            reasons.append(f"Average arbitrage (deviation: ${deviation:.3f})")

        return score

    def _analyze_trading_patterns(
        self,
        market: Market,
        orderbook_history: Optional[list[OrderbookSnapshot]],
        bot_indicators: list[str],
    ) -> float:
        """
        Analyze trading patterns for bot activity.

        Returns:
            Pattern score (0.0 = irregular/human, 1.0 = regular/bot).
        """
        if not orderbook_history or len(orderbook_history) < 10:
            return 0.5  # Unknown

        # Analyze update frequency
        timestamps = [ob.timestamp for ob in orderbook_history[-20:]]
        if len(timestamps) > 1:
            import statistics

            intervals = []
            for i in range(1, len(timestamps)):
                interval = (timestamps[i] - timestamps[i - 1]).total_seconds()
                intervals.append(interval)

            if intervals:
                avg_interval = statistics.mean(intervals)
                interval_std = statistics.stdev(intervals) if len(intervals) > 1 else 0

                # Regular intervals = bots
                if interval_std < 1.0 and avg_interval < 10:  # Very regular, frequent updates
                    bot_indicators.append(
                        f"Regular updates every {avg_interval:.1f}s - bot activity"
                    )
                    return 0.9
                elif interval_std < 5.0:  # Moderately regular
                    bot_indicators.append("Moderately regular updates")
                    return 0.6
                else:  # Irregular = humans
                    bot_indicators.append("Irregular updates - human-like")
                    return 0.3

        return 0.5

    def _analyze_price_behavior(
        self,
        market: Market,
        orderbook_history: Optional[list[OrderbookSnapshot]],
        reasons: list[str],
    ) -> float:
        """
        Analyze price movement behavior for efficiency signals.

        Returns:
            Price efficiency score (0.0 = overreactive/inefficient, 1.0 = smooth/efficient).
        """
        if not orderbook_history or len(orderbook_history) < 10:
            return 0.5  # Unknown

        # Calculate price changes
        mid_prices = []
        for ob in orderbook_history[-20:]:
            if ob.best_bid and ob.best_ask:
                mid = float((ob.best_bid + ob.best_ask) / 2)
                mid_prices.append(mid)

        if len(mid_prices) > 2:
            import statistics

            # Calculate volatility
            price_changes = []
            for i in range(1, len(mid_prices)):
                change = abs(mid_prices[i] - mid_prices[i - 1])
                price_changes.append(change)

            if price_changes:
                avg_change = statistics.mean(price_changes)
                
                # Low volatility = efficient (well-arbitraged)
                if avg_change < 0.001:  # Very stable
                    reasons.append("Very stable prices - efficient/bot-dominated")
                    return 0.9
                elif avg_change < 0.005:  # Moderately stable
                    reasons.append("Moderately stable prices")
                    return 0.6
                elif avg_change > 0.02:  # Choppy
                    reasons.append("Choppy price movements - inefficient/opportunity")
                    return 0.3
                else:
                    return 0.5

        return 0.5

    def _calculate_bot_activity(
        self,
        market: Market,
        orderbook_history: Optional[list[OrderbookSnapshot]],
        bot_indicators: list[str],
    ) -> BotActivityScore:
        """
        Calculate comprehensive bot activity score.

        Returns:
            Bot activity score with breakdown.
        """
        # For now, simplified bot detection
        # In production, this would analyze:
        # - Trade timing patterns
        # - Order size clustering
        # - Execution patterns
        # - Wallet analysis

        timing_score = 0.5  # Placeholder
        size_score = 0.5  # Placeholder
        execution_score = 0.5  # Placeholder
        wallet_score = 0.5  # Placeholder

        # Overall bot score
        bot_score = (timing_score + size_score + execution_score + wallet_score) / 4

        return BotActivityScore(
            score=bot_score,
            confidence=0.5,  # Placeholder
            timing_score=timing_score,
            size_score=size_score,
            execution_score=execution_score,
            wallet_score=wallet_score,
            arbitrage_bots=bot_score > 0.7,
            hft_bots=bot_score > 0.8,
            copy_bots=False,  # Placeholder
            market_making_bots=bot_score > 0.6,
        )

    def _classify_regime(self, efficiency_score: float, bot_score: float) -> MarketRegime:
        """
        Classify market into regime based on efficiency and bot activity.

        Args:
            efficiency_score: Overall efficiency score (0-1).
            bot_score: Bot activity score (0-1).

        Returns:
            Market regime classification.
        """
        if bot_score > 0.8:
            return MarketRegime.BOT_DOMINATED
        elif efficiency_score > 0.75:
            return MarketRegime.EFFICIENT
        elif efficiency_score < 0.4:
            return MarketRegime.INEFFICIENT
        elif efficiency_score < 0.6:
            return MarketRegime.SEMI_EFFICIENT
        else:
            return MarketRegime.EFFICIENT

    def _calculate_priority(
        self,
        efficiency_score: float,
        bot_score: float,
        market: Market,
        regime: MarketRegime,
    ) -> float:
        """
        Calculate priority score for capital allocation.

        Args:
            efficiency_score: Efficiency score.
            bot_score: Bot activity score.
            market: Market being analyzed.
            regime: Market regime.

        Returns:
            Priority score (0.0 = avoid, 1.0 = target heavily).
        """
        # Base priority (inverse of efficiency)
        base_priority = 1.0 - efficiency_score

        # Penalize bot activity
        base_priority *= 1.0 - bot_score * 0.5

        # Boost for good liquidity
        if market.liquidity > Decimal("10000"):
            base_priority *= 1.2
        elif market.liquidity < Decimal("1000"):
            base_priority *= 0.8

        # Boost for good volume
        if market.volume_24h > Decimal("50000"):
            base_priority *= 1.1

        # Regime-based adjustments
        if regime == MarketRegime.INEFFICIENT:
            base_priority *= 1.5  # Strong boost
        elif regime == MarketRegime.BOT_DOMINATED:
            base_priority *= 0.1  # Strong penalty
        elif regime == MarketRegime.EFFICIENT:
            base_priority *= 0.5  # Moderate penalty

        # Clamp to [0, 1]
        return max(0.0, min(1.0, base_priority))

    def _generate_recommendations(
        self,
        efficiency_score: float,
        bot_score: BotActivityScore,
        regime: MarketRegime,
        market: Market,
    ) -> list[str]:
        """
        Generate actionable recommendations based on analysis.

        Returns:
            List of recommendations.
        """
        recommendations = []

        if regime == MarketRegime.INEFFICIENT:
            recommendations.append("✅ TARGET: Inefficient market - good opportunity")
            recommendations.append("Strategy: Market making, spread capture")
        elif regime == MarketRegime.BOT_DOMINATED:
            recommendations.append("❌ AVOID: Bot-dominated - too competitive")
            recommendations.append("Reason: HFT bots will front-run orders")
        elif regime == MarketRegime.EFFICIENT:
            recommendations.append("⚠️ CAUTION: Efficient market - limited edge")
            recommendations.append("Strategy: Only trade with strong signals")
        elif regime == MarketRegime.SEMI_EFFICIENT:
            recommendations.append("🤔 SELECTIVE: Semi-efficient - be choosy")
            recommendations.append("Strategy: Wait for temporary inefficiencies")

        # Liquidity recommendations
        if market.liquidity < Decimal("5000"):
            recommendations.append("⚠️ Low liquidity - risk of slippage")

        return recommendations
