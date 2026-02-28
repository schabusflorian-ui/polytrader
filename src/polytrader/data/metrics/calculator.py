"""
Market metrics calculation service.

Calculates comprehensive metrics for prediction markets, analogous to fundamental
analysis in stock trading (P/E ratios, volatility, etc.).
"""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.metrics.models import MarketMetrics
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.data.storage.repositories.market_repository import MarketRepository, OutcomeRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository

logger = get_logger(__name__)

# Initialize Prometheus metrics (lazy loaded to avoid circular imports)
_metrics_initialized = False
_metrics_calculations_total = None
_metrics_calculation_duration = None
_metrics_calculation_errors = None
_metrics_last_calculation_timestamp = None


def _init_metrics():
    """Initialize Prometheus metrics (lazy initialization)."""
    global _metrics_initialized, _metrics_calculations_total, _metrics_calculation_duration
    global _metrics_calculation_errors, _metrics_last_calculation_timestamp
    
    if _metrics_initialized:
        return
    
    try:
        from polytrader.observability.metrics import get_counter, get_histogram, get_gauge
        
        _metrics_calculations_total = get_counter(
            "polytrader_metrics_calculations_total",
            "Total number of market metrics calculations"
        )
        _metrics_calculation_duration = get_histogram(
            "polytrader_metrics_calculation_duration_seconds",
            "Duration of market metrics calculations in seconds",
            buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0]
        )
        _metrics_calculation_errors = get_counter(
            "polytrader_metrics_calculation_errors",
            "Total number of market metrics calculation errors"
        )
        _metrics_last_calculation_timestamp = get_gauge(
            "polytrader_metrics_last_calculation_timestamp",
            "Timestamp of last metrics calculation"
        )
        
        _metrics_initialized = True
        logger.debug("metrics_monitoring_initialized")
    except Exception as e:
        logger.warning("metrics_monitoring_init_failed", error=str(e))


class MarketMetricsCalculator:
    """Calculates real-time metrics for prediction markets.
    
    Implements 6 categories of metrics:
    1. Liquidity: spread, depth, market impact
    2. Volatility: ATR, historical volatility, momentum
    3. Value: implied probability, edge, value ratio (like P/E)
    4. Efficiency: information ratio, price discovery
    5. Risk: VaR, CVaR, Sharpe, Sortino, Kelly fraction
    6. Resolution: calibration, category win rate
    """

    # Transaction costs (fee rate for prediction markets)
    TRANSACTION_COST_RATE = Decimal("0.02")  # 2% fee
    
    # Thresholds
    MIN_BARS_FOR_VOLATILITY = 30  # Minimum bars for volatility calculation
    MIN_BARS_FOR_RISK = 50  # Minimum bars for risk metrics
    
    def __init__(self, session: Session):
        """Initialize calculator with database session.
        
        Args:
            session: SQLAlchemy session for data access.
        """
        self.session = session
        self.market_repo = MarketRepository(session)
        self.outcome_repo = OutcomeRepository(session)
        self.ohlcv_repo = OHLCVBarRepository(session)

    def calculate_all_metrics(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: str
    ) -> MarketMetrics:
        """Calculate all metrics for a market/outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Timeframe (e.g., '5m', '1h', '1d').
            
        Returns:
            MarketMetrics with all calculated metrics.
        """
        # Initialize metrics monitoring
        _init_metrics()
        
        start_time = datetime.now(timezone.utc)
        
        try:
            logger.info("calculating_metrics", market_id=market_id[:16], outcome_id=outcome_id[:16] if outcome_id else None, timeframe=timeframe)
            
            # Fetch required data
            market = self.market_repo.get(market_id)
            outcome = self.outcome_repo.get(outcome_id) if outcome_id else None
            
            # Get OHLCV bars (last 100 for comprehensive analysis)
            bars = self.ohlcv_repo.get_recent(
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe=timeframe,
                limit=100
            )
            
            # Initialize metrics
            metrics = MarketMetrics(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.now(timezone.utc),
                timeframe=timeframe
            )
            
            # Calculate each category
            if market and outcome:
                # Liquidity metrics
                liquidity_metrics = self._calculate_liquidity_metrics(market, outcome, bars)
                for key, value in liquidity_metrics.items():
                    setattr(metrics, key, value)
                
                # Volatility metrics
                if len(bars) >= self.MIN_BARS_FOR_VOLATILITY:
                    volatility_metrics = self._calculate_volatility_metrics(bars)
                    for key, value in volatility_metrics.items():
                        setattr(metrics, key, value)
                
                # Value metrics
                value_metrics = self._calculate_value_metrics(market, outcome, bars)
                for key, value in value_metrics.items():
                    setattr(metrics, key, value)
                
                # Efficiency metrics
                if len(bars) >= 20:
                    efficiency_metrics = self._calculate_efficiency_metrics(bars)
                    for key, value in efficiency_metrics.items():
                        setattr(metrics, key, value)
                
                # Risk metrics
                if len(bars) >= self.MIN_BARS_FOR_RISK:
                    risk_metrics = self._calculate_risk_metrics(bars, outcome)
                    for key, value in risk_metrics.items():
                        setattr(metrics, key, value)
                
                # Resolution metrics
                resolution_metrics = self._calculate_resolution_metrics(market)
                for key, value in resolution_metrics.items():
                    setattr(metrics, key, value)
            
            # Record success
            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            if _metrics_calculations_total:
                _metrics_calculations_total.inc(labels={'status': 'success', 'timeframe': timeframe})
            if _metrics_calculation_duration:
                _metrics_calculation_duration.observe(duration, labels={'timeframe': timeframe})
            if _metrics_last_calculation_timestamp:
                _metrics_last_calculation_timestamp.set(datetime.now(timezone.utc).timestamp())
            
            logger.info("metrics_calculated", market_id=market_id[:16], has_value_ratio=metrics.value_ratio is not None, duration_ms=int(duration * 1000))
            return metrics
            
        except Exception as e:
            # Record error
            if _metrics_calculations_total:
                _metrics_calculations_total.inc(labels={'status': 'error', 'timeframe': timeframe})
            if _metrics_calculation_errors:
                _metrics_calculation_errors.inc(labels={'error_type': type(e).__name__})
            
            logger.error("metrics_calculation_failed", market_id=market_id[:16], error=str(e), exc_info=True)
            raise

    def _calculate_liquidity_metrics(
        self,
        market: MarketModel,
        outcome: OutcomeModel,
        bars: list
    ) -> dict:
        """Calculate liquidity metrics.
        
        Returns:
            Dictionary with: spread_bps, liquidity_score, market_depth, market_impact_1k
        """
        metrics = {}
        
        # Simplified spread calculation (would need orderbook data for real spread)
        # Estimate from volatility: higher volatility = wider spread
        if bars and len(bars) > 1:
            recent_closes = [float(bar.close) for bar in bars[:10]]
            price_range = max(recent_closes) - min(recent_closes)
            avg_price = statistics.mean(recent_closes)
            
            # Estimate spread as percentage of price range
            if avg_price > 0:
                estimated_spread = (price_range / avg_price) * 0.5  # Half the range
                metrics['spread_bps'] = Decimal(str(estimated_spread * 10000))  # Convert to basis points
        
        # Liquidity score: 0-100 combining spread, volume, and market size
        liquidity_components = []
        
        # Component 1: Spread (lower is better)
        if metrics.get('spread_bps'):
            spread_score = max(0, 100 - float(metrics['spread_bps']) / 10)  # 1000 bps = 0 score
            liquidity_components.append(spread_score * 0.4)  # 40% weight
        
        # Component 2: 24h volume (higher is better)
        if market.volume_24h:
            volume_24h = float(market.volume_24h)
            # Log scale: $10k volume = 50, $100k = 75, $1M = 100
            volume_score = min(100, 50 + 25 * math.log10(max(1, volume_24h / 10000)))
            liquidity_components.append(volume_score * 0.3)  # 30% weight
        
        # Component 3: Market liquidity (higher is better)
        if market.liquidity:
            liquidity_val = float(market.liquidity)
            liquidity_comp = min(100, 50 + 25 * math.log10(max(1, liquidity_val / 1000)))
            liquidity_components.append(liquidity_comp * 0.3)  # 30% weight
        
        if liquidity_components:
            metrics['liquidity_score'] = Decimal(str(round(sum(liquidity_components), 2)))
        
        # Market depth (simplified - would need full orderbook)
        if market.liquidity:
            metrics['market_depth'] = market.liquidity
        
        # Market impact for $1000 trade (simplified estimate)
        if market.liquidity and market.liquidity > 0:
            # Impact proportional to trade size / liquidity
            impact = min(0.1, 1000 / float(market.liquidity))  # Max 10% impact
            metrics['market_impact_1k'] = Decimal(str(impact))
        
        return metrics

    def _calculate_volatility_metrics(self, bars: list) -> dict:
        """Calculate volatility metrics.
        
        Returns:
            Dictionary with: atr_14, volatility_30d, price_velocity, momentum_score
        """
        metrics = {}
        
        if len(bars) < 2:
            return metrics
        
        # Calculate returns
        closes = [float(bar.close) for bar in reversed(bars)]  # Oldest to newest
        returns = []
        for i in range(1, len(closes)):
            if closes[i-1] > 0:
                ret = (closes[i] - closes[i-1]) / closes[i-1]
                returns.append(ret)
        
        # 1. ATR (Average True Range) - 14 periods
        if len(bars) >= 14:
            true_ranges = []
            for i in range(1, min(15, len(bars))):
                bar = bars[i]
                prev_bar = bars[i-1]
                
                tr = max(
                    float(bar.high) - float(bar.low),
                    abs(float(bar.high) - float(prev_bar.close)),
                    abs(float(bar.low) - float(prev_bar.close))
                )
                true_ranges.append(tr)
            
            if true_ranges:
                atr = statistics.mean(true_ranges)
                metrics['atr_14'] = Decimal(str(round(atr, 8)))
        
        # 2. Historical Volatility (30-day annualized)
        if len(returns) >= 30:
            recent_returns = returns[-30:]
            if len(recent_returns) > 1:
                vol = statistics.stdev(recent_returns)
                # Annualize: vol * sqrt(periods per year)
                # For 5-min bars: 252 trading days * 288 bars/day = 72,576 bars/year
                # For simplicity, use sqrt(252) for daily-equivalent
                annualized_vol = vol * math.sqrt(252)
                metrics['volatility_30d'] = Decimal(str(round(annualized_vol, 6)))
        
        # 3. Price Velocity (rate of price change)
        if len(closes) >= 10:
            # Average price change over last 10 periods
            recent_closes = closes[-10:]
            velocity = (recent_closes[-1] - recent_closes[0]) / 10
            metrics['price_velocity'] = Decimal(str(round(velocity, 6)))
        
        # 4. Momentum Score (-100 to +100)
        if len(returns) >= 20:
            # Compare recent returns to overall returns
            recent_ret = sum(returns[-10:]) / 10 if len(returns) >= 10 else 0
            overall_ret = sum(returns) / len(returns)
            
            # Momentum = recent performance vs average
            if overall_ret != 0:
                momentum_raw = (recent_ret / abs(overall_ret)) - 1
            else:
                momentum_raw = recent_ret * 100
            
            # Scale to -100 to +100
            momentum = max(-100, min(100, momentum_raw * 50))
            metrics['momentum_score'] = Decimal(str(round(momentum, 2)))
        
        return metrics

    def _calculate_value_metrics(
        self,
        market: MarketModel,
        outcome: OutcomeModel,
        bars: list
    ) -> dict:
        """Calculate value metrics (like P/E for prediction markets).
        
        Returns:
            Dictionary with: implied_probability, true_probability_estimate, edge, mispricing_score, value_ratio
        """
        metrics = {}
        
        # 1. Implied Probability (current market price)
        if outcome.price:
            metrics['implied_probability'] = outcome.price
        
        # 2. True Probability Estimate (simplified - would use ML model in production)
        # For now, use a simple heuristic: adjust market price based on volatility
        if outcome.price and bars and len(bars) >= 10:
            closes = [float(bar.close) for bar in bars[:10]]
            avg_price = statistics.mean(closes)
            price_std = statistics.stdev(closes) if len(closes) > 1 else 0
            
            # High volatility suggests uncertainty -> regress toward 0.5
            uncertainty_factor = min(1.0, price_std * 10)
            true_prob = avg_price * (1 - uncertainty_factor) + 0.5 * uncertainty_factor
            
            metrics['true_probability_estimate'] = Decimal(str(round(true_prob, 4)))
        
        # 3. Edge (expected return after costs)
        if metrics.get('true_probability_estimate') and metrics.get('implied_probability'):
            true_prob = float(metrics['true_probability_estimate'])
            implied_prob = float(metrics['implied_probability'])
            
            # Edge = true_prob - implied_prob - transaction_costs
            edge = true_prob - implied_prob - float(self.TRANSACTION_COST_RATE)
            metrics['edge'] = Decimal(str(round(edge, 4)))
        
        # 4. Value Ratio (like P/E ratio)
        # value_ratio = true_probability / implied_probability
        # > 1.1: undervalued (good buy), < 0.9: overvalued
        if metrics.get('true_probability_estimate') and metrics.get('implied_probability'):
            true_prob = float(metrics['true_probability_estimate'])
            implied_prob = float(metrics['implied_probability'])
            
            if implied_prob > 0.01:  # Avoid division by very small numbers
                value_ratio = true_prob / implied_prob
                metrics['value_ratio'] = Decimal(str(round(value_ratio, 4)))
        
        # 5. Mispricing Score (confidence in mispricing)
        if metrics.get('value_ratio') and metrics.get('edge'):
            value_ratio = float(metrics['value_ratio'])
            edge = float(metrics['edge'])
            
            # High score if: large value ratio deviation and positive edge
            deviation = abs(value_ratio - 1.0)
            edge_component = max(0, edge * 100)
            
            mispricing = min(100, (deviation * 50 + edge_component) * 2)
            metrics['mispricing_score'] = Decimal(str(round(mispricing, 2)))
        
        return metrics

    def _calculate_efficiency_metrics(self, bars: list) -> dict:
        """Calculate market efficiency metrics.
        
        Returns:
            Dictionary with: information_ratio, price_discovery_speed, arbitrage_opportunity
        """
        metrics = {}
        
        if len(bars) < 10:
            return metrics
        
        closes = [float(bar.close) for bar in reversed(bars)]
        
        # 1. Information Ratio (signal to noise)
        if len(closes) > 1:
            # Trend component (signal)
            x = list(range(len(closes)))
            mean_x = statistics.mean(x)
            mean_y = statistics.mean(closes)
            
            # Simple linear regression slope
            numerator = sum((x[i] - mean_x) * (closes[i] - mean_y) for i in range(len(x)))
            denominator = sum((x[i] - mean_x) ** 2 for i in range(len(x)))
            
            if denominator > 0:
                trend = numerator / denominator
                
                # Noise component (residuals)
                noise = statistics.stdev(closes) if len(closes) > 1 else 1
                
                # Information ratio = trend / noise
                if noise > 0:
                    info_ratio = trend / noise
                    metrics['information_ratio'] = Decimal(str(round(info_ratio, 4)))
        
        # 2. Price Discovery Speed (how quickly price adjusts to changes)
        # Measured by autocorrelation of returns - low autocorrelation = fast discovery
        if len(bars) >= 20:
            returns = []
            for i in range(1, len(closes)):
                if closes[i-1] > 0:
                    returns.append((closes[i] - closes[i-1]) / closes[i-1])
            
            if len(returns) > 10:
                # Calculate lag-1 autocorrelation
                mean_ret = statistics.mean(returns)
                
                numerator = sum(
                    (returns[i] - mean_ret) * (returns[i-1] - mean_ret)
                    for i in range(1, len(returns))
                )
                denominator = sum((r - mean_ret) ** 2 for r in returns)
                
                if denominator > 0:
                    autocorr = numerator / denominator
                    # Speed = 1 - abs(autocorr): high speed means low autocorrelation
                    speed = 1 - abs(autocorr)
                    metrics['price_discovery_speed'] = Decimal(str(round(speed, 6)))
        
        # 3. Arbitrage Opportunity (simplified - would need cross-market data)
        # For now, use price volatility as proxy: high volatility = more arb opportunities
        if len(closes) > 1:
            recent_vol = statistics.stdev(closes[-10:]) if len(closes) >= 10 else statistics.stdev(closes)
            # Normalize to 0-1 scale
            arb_opp = min(1.0, recent_vol * 10)
            metrics['arbitrage_opportunity'] = Decimal(str(round(arb_opp, 6)))
        
        return metrics

    def _calculate_risk_metrics(self, bars: list, outcome: OutcomeModel) -> dict:
        """Calculate risk metrics.
        
        Returns:
            Dictionary with: var_95, cvar_95, sharpe_ratio, sortino_ratio, max_drawdown, kelly_fraction
        """
        metrics = {}
        
        if len(bars) < 2:
            return metrics
        
        closes = [float(bar.close) for bar in reversed(bars)]
        returns = []
        for i in range(1, len(closes)):
            if closes[i-1] > 0:
                returns.append((closes[i] - closes[i-1]) / closes[i-1])
        
        if len(returns) < 10:
            return metrics
        
        # 1. VaR (Value at Risk) - 95th percentile
        sorted_returns = sorted(returns)
        var_idx = int(len(sorted_returns) * 0.05)  # 5th percentile (worst 5%)
        var_95 = abs(sorted_returns[var_idx])
        metrics['var_95'] = Decimal(str(round(var_95, 8)))
        
        # 2. CVaR (Conditional VaR) - expected loss beyond VaR
        tail_losses = [abs(r) for r in sorted_returns[:var_idx + 1]]
        if tail_losses:
            cvar_95 = statistics.mean(tail_losses)
            metrics['cvar_95'] = Decimal(str(round(cvar_95, 8)))
        
        # 3. Sharpe Ratio (risk-adjusted return)
        mean_return = statistics.mean(returns)
        std_return = statistics.stdev(returns) if len(returns) > 1 else 1
        
        if std_return > 0:
            # Annualize: multiply by sqrt(periods)
            sharpe = (mean_return / std_return) * math.sqrt(252)
            # Clamp to NUMERIC(10,4) range to prevent DB overflow
            sharpe = max(-999999.0, min(999999.0, sharpe))
            metrics['sharpe_ratio'] = Decimal(str(round(sharpe, 4)))

        # 4. Sortino Ratio (downside risk-adjusted return)
        downside_returns = [r for r in returns if r < 0]
        if downside_returns and len(downside_returns) > 1:
            downside_std = statistics.stdev(downside_returns)
            if downside_std > 0:
                sortino = (mean_return / downside_std) * math.sqrt(252)
                # Clamp to NUMERIC(10,4) range to prevent DB overflow
                sortino = max(-999999.0, min(999999.0, sortino))
                metrics['sortino_ratio'] = Decimal(str(round(sortino, 4)))
        
        # 5. Maximum Drawdown
        peak = closes[0]
        max_dd = 0
        for price in closes:
            peak = max(peak, price)
            if peak > 0:
                dd = (peak - price) / peak
                max_dd = max(max_dd, dd)
        
        metrics['max_drawdown'] = Decimal(str(round(max_dd, 6)))
        
        # 6. Kelly Fraction (optimal bet size)
        # kelly = (p * (b + 1) - 1) / b, where p = win probability, b = odds ratio
        if outcome.price and outcome.price > 0 and outcome.price < 1:
            implied_prob = float(outcome.price)
            
            # Use mean return as edge indicator
            if mean_return > 0:
                # Estimate win probability (simplified)
                win_prob = 0.5 + mean_return * 10  # Adjust based on returns
                win_prob = max(0.01, min(0.99, win_prob))
                
                # Odds ratio: (1 / price) - 1
                odds_ratio = (1 / implied_prob) - 1
                
                if odds_ratio > 0:
                    kelly = (win_prob * (odds_ratio + 1) - 1) / odds_ratio
                    # Cap Kelly at 0-1 range
                    kelly = max(0, min(1, kelly))
                    metrics['kelly_fraction'] = Decimal(str(round(kelly, 4)))
        
        return metrics

    def _calculate_resolution_metrics(self, market: MarketModel) -> dict:
        """Calculate resolution-related metrics.
        
        Returns:
            Dictionary with: calibration_accuracy, category_win_rate, resolution_confidence, days_to_resolution
        """
        metrics = {}
        
        # 1. Days to Resolution
        if market.end_date:
            end_date_aware = market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date
            days_remaining = (end_date_aware - datetime.now(timezone.utc)).days
            metrics['days_to_resolution'] = max(0, days_remaining)
        
        # 2. Calibration Accuracy (would need historical resolution data)
        # Placeholder - would query historical markets in same category
        # and compare predicted probabilities to actual outcomes
        
        # 3. Category Win Rate (would need historical data)
        # Placeholder - would calculate win rate for markets in this category
        
        # 4. Resolution Confidence (based on days to resolution and market maturity)
        if metrics.get('days_to_resolution') is not None:
            days = metrics['days_to_resolution']
            # Higher confidence as we get closer to resolution
            # But not too high if very far away
            if days > 365:
                confidence = 0.3
            elif days > 90:
                confidence = 0.5
            elif days > 30:
                confidence = 0.7
            elif days > 7:
                confidence = 0.8
            else:
                confidence = 0.9
            
            metrics['resolution_confidence'] = Decimal(str(confidence))
        
        return metrics
