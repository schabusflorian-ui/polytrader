"""
Strategy comparison and performance analysis framework.

Provides live backtesting, risk-adjusted metrics, drawdown analysis,
factor attribution, and regime detection for strategy selection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import stdev
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class StrategyMetrics:
    """Comprehensive risk-adjusted performance metrics for a strategy."""
    
    strategy_name: str
    lookback_days: int
    
    # Basic performance
    total_trades: int
    win_rate: float  # 0-1
    total_pnl: Decimal
    avg_pnl_per_trade: Decimal
    
    # Risk-adjusted returns
    sharpe_ratio: float  # Annualized
    sortino_ratio: float  # Only downside volatility
    calmar_ratio: float  # Return / max drawdown
    
    # Drawdown metrics
    max_drawdown: float  # Worst peak-to-trough decline
    avg_drawdown: float  # Average of all drawdowns
    max_drawdown_duration_days: int  # Longest drawdown period
    recovery_days: int  # Days to recover from max drawdown
    
    # Trade characteristics
    profit_factor: float  # Gross profit / gross loss
    avg_win: Decimal
    avg_loss: Decimal
    largest_win: Decimal
    largest_loss: Decimal
    avg_hold_time_hours: float
    
    # Factor attribution
    factor_attribution: dict[str, float] = field(default_factory=dict)
    
    # Statistical significance
    pnl_std: float = 0.0
    pnl_t_stat: float = 0.0
    pnl_p_value: float = 1.0
    
    # Metadata
    first_trade_date: Optional[datetime] = None
    last_trade_date: Optional[datetime] = None
    calculation_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MarketRegime:
    """Market regime classification for adaptive strategy selection."""
    
    regime_type: str  # "TRENDING", "MEAN_REVERTING", "VOLATILE", "QUIET"
    confidence: float  # 0-1
    duration_hours: int  # How long this regime has persisted
    indicators: dict[str, float]  # Individual regime indicators
    
    # Regime characteristics
    avg_volatility: float
    trend_strength: float
    mean_reversion_score: float
    liquidity_score: float
    
    detection_timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class StrategyComparison:
    """Live strategy performance comparison."""
    
    lookback_days: int
    regime: MarketRegime
    strategies: dict[str, StrategyMetrics]  # strategy_name -> metrics
    
    # Rankings
    best_strategy: str  # By Sharpe ratio
    best_by_win_rate: str
    best_by_calmar: str
    most_trades: str
    
    # Confidence metrics
    comparison_confidence: float  # 0-1, how confident in the comparison
    sample_size_adequate: bool  # Whether we have enough data
    regime_stable: bool  # Whether regime has been stable
    
    # Recommendations
    recommended_weights: dict[str, float]  # Suggested portfolio weights
    avoid_strategies: list[str]  # Strategies to avoid
    
    calculation_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class StrategyComparisonEngine:
    """Engine for comparing strategy performance and generating recommendations."""
    
    def __init__(
        self,
        database: Optional[Database] = None,
        min_trades_for_evaluation: int = 10,
        lookback_days: int = 30,
    ):
        """Initialize comparison engine.
        
        Args:
            database: Database instance.
            min_trades_for_evaluation: Minimum trades needed for valid metrics.
            lookback_days: Default lookback period for analysis.
        """
        self.database = database or get_database()
        self.min_trades_for_evaluation = min_trades_for_evaluation
        self.lookback_days = lookback_days
    
    def compare_strategies_live(
        self,
        strategy_names: list[str],
        lookback_days: Optional[int] = None,
    ) -> StrategyComparison:
        """Compare strategy performance over recent period.
        
        Args:
            strategy_names: List of strategy names to compare.
            lookback_days: Optional override for lookback period.
            
        Returns:
            StrategyComparison with comprehensive analysis.
        """
        lookback = lookback_days or self.lookback_days
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback)
        
        # Calculate metrics for each strategy
        strategy_metrics = {}
        for name in strategy_names:
            metrics = self.calculate_strategy_metrics(name, lookback)
            if metrics:
                strategy_metrics[name] = metrics
        
        if not strategy_metrics:
            logger.warning("no_strategy_metrics_available", strategies=strategy_names)
            # Return empty comparison
            return self._create_empty_comparison(lookback)
        
        # Detect current market regime
        regime = self.detect_regime_shift(lookback_days=7)
        
        # Rank strategies
        best_strategy = self._rank_by_sharpe(strategy_metrics)
        best_by_win_rate = self._rank_by_win_rate(strategy_metrics)
        best_by_calmar = self._rank_by_calmar(strategy_metrics)
        most_trades = self._rank_by_trade_count(strategy_metrics)
        
        # Calculate comparison confidence
        comparison_confidence = self._calculate_comparison_confidence(
            strategy_metrics, regime
        )
        
        # Check sample adequacy
        sample_size_adequate = all(
            m.total_trades >= self.min_trades_for_evaluation
            for m in strategy_metrics.values()
        )
        
        # Check regime stability
        regime_stable = regime.confidence > 0.7 and regime.duration_hours > 12
        
        # Generate recommendations
        recommended_weights = self.recommend_strategy_mix(
            strategy_metrics, regime
        )
        
        avoid_strategies = self._identify_underperformers(strategy_metrics)
        
        return StrategyComparison(
            lookback_days=lookback,
            regime=regime,
            strategies=strategy_metrics,
            best_strategy=best_strategy,
            best_by_win_rate=best_by_win_rate,
            best_by_calmar=best_by_calmar,
            most_trades=most_trades,
            comparison_confidence=comparison_confidence,
            sample_size_adequate=sample_size_adequate,
            regime_stable=regime_stable,
            recommended_weights=recommended_weights,
            avoid_strategies=avoid_strategies,
        )
    
    def calculate_strategy_metrics(
        self,
        strategy_name: str,
        lookback_days: int
    ) -> Optional[StrategyMetrics]:
        """Calculate comprehensive metrics for a strategy.
        
        Args:
            strategy_name: Name of strategy to analyze.
            lookback_days: Number of days to look back.
            
        Returns:
            StrategyMetrics or None if insufficient data.
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        try:
            # Query trade outcomes from database
            with self.database.session() as session:
                # Query from live_strategy_metrics or trade_outcomes
                query = """
                    SELECT
                        pnl,
                        is_profitable,
                        timestamp,
                        EXTRACT(EPOCH FROM (exit_timestamp - entry_timestamp)) / 3600.0 as hold_hours
                    FROM trade_outcomes
                    WHERE strategy_name = :strategy_name
                    AND timestamp >= :cutoff_date
                    ORDER BY timestamp ASC
                """
                
                result = session.execute(
                    query,
                    {"strategy_name": strategy_name, "cutoff_date": cutoff_date}
                )
                trades = result.fetchall()
            
            if len(trades) < 2:
                logger.debug(
                    "insufficient_trade_data",
                    strategy=strategy_name,
                    trades=len(trades)
                )
                return None
            
            # Extract metrics
            pnls = [float(t[0]) for t in trades]
            profitable = [t[1] for t in trades]
            timestamps = [t[2] for t in trades]
            hold_times = [t[3] for t in trades if t[3] is not None]
            
            total_trades = len(trades)
            wins = sum(1 for p in profitable if p)
            win_rate = wins / total_trades
            
            total_pnl = Decimal(str(sum(pnls)))
            avg_pnl_per_trade = total_pnl / total_trades
            
            # Calculate risk metrics
            sharpe_ratio = self._calculate_sharpe_ratio(pnls)
            sortino_ratio = self._calculate_sortino_ratio(pnls)
            
            # Calculate drawdown metrics
            max_dd, avg_dd, dd_duration, recovery = self._calculate_drawdown_metrics(pnls, timestamps)
            
            # Calmar ratio
            calmar_ratio = 0.0
            if max_dd > 0:
                annual_return = float(total_pnl) / lookback_days * 365
                calmar_ratio = annual_return / max_dd
            
            # Profit factor
            gross_profit = sum(p for p in pnls if p > 0)
            gross_loss = abs(sum(p for p in pnls if p < 0))
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
            
            # Win/loss statistics
            winning_trades = [p for p in pnls if p > 0]
            losing_trades = [p for p in pnls if p < 0]
            
            avg_win = Decimal(str(sum(winning_trades) / len(winning_trades))) if winning_trades else Decimal("0")
            avg_loss = Decimal(str(sum(losing_trades) / len(losing_trades))) if losing_trades else Decimal("0")
            largest_win = Decimal(str(max(winning_trades))) if winning_trades else Decimal("0")
            largest_loss = Decimal(str(min(losing_trades))) if losing_trades else Decimal("0")
            
            # Hold time
            avg_hold_time_hours = sum(hold_times) / len(hold_times) if hold_times else 0.0
            
            # Factor attribution
            factor_attribution = self.calculate_factor_attribution(strategy_name, lookback_days)
            
            # Statistical significance
            pnl_std = stdev(pnls) if len(pnls) > 1 else 0.0
            pnl_t_stat = (sum(pnls) / len(pnls)) / (pnl_std / (len(pnls) ** 0.5)) if pnl_std > 0 else 0.0
            # Approximate p-value (two-tailed t-test)
            import math
            pnl_p_value = 2 * (1 - self._t_cdf(abs(pnl_t_stat), len(pnls) - 1))
            
            return StrategyMetrics(
                strategy_name=strategy_name,
                lookback_days=lookback_days,
                total_trades=total_trades,
                win_rate=win_rate,
                total_pnl=total_pnl,
                avg_pnl_per_trade=avg_pnl_per_trade,
                sharpe_ratio=sharpe_ratio,
                sortino_ratio=sortino_ratio,
                calmar_ratio=calmar_ratio,
                max_drawdown=max_dd,
                avg_drawdown=avg_dd,
                max_drawdown_duration_days=dd_duration,
                recovery_days=recovery,
                profit_factor=profit_factor,
                avg_win=avg_win,
                avg_loss=avg_loss,
                largest_win=largest_win,
                largest_loss=largest_loss,
                avg_hold_time_hours=avg_hold_time_hours,
                factor_attribution=factor_attribution,
                pnl_std=pnl_std,
                pnl_t_stat=pnl_t_stat,
                pnl_p_value=pnl_p_value,
                first_trade_date=timestamps[0] if timestamps else None,
                last_trade_date=timestamps[-1] if timestamps else None,
            )
            
        except Exception as e:
            logger.error(
                "strategy_metrics_calculation_failed",
                strategy=strategy_name,
                error=str(e),
                exc_info=True
            )
            return None
    
    def detect_regime_shift(
        self,
        lookback_days: int = 7
    ) -> MarketRegime:
        """Detect current market regime.
        
        Classifies market as:
        - TRENDING: Persistent directional movement
        - MEAN_REVERTING: Oscillating around mean
        - VOLATILE: High variance, no clear direction
        - QUIET: Low activity, tight ranges
        
        Args:
            lookback_days: Days to analyze for regime detection.
            
        Returns:
            MarketRegime classification.
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        try:
            # Aggregate market data for regime detection
            with self.database.session() as session:
                # Get price changes and volumes
                from sqlalchemy import text
                query = text("""
                    SELECT
                        timestamp,
                        ABS(close - open) / NULLIF(open, 0) as price_change,
                        volume
                    FROM ohlcv_bars
                    WHERE timestamp >= :cutoff_date
                    ORDER BY timestamp ASC
                """)
                
                result = session.execute(query, {"cutoff_date": cutoff_date})
                data = result.fetchall()
            
            if len(data) < 10:
                # Not enough data, return neutral regime
                return MarketRegime(
                    regime_type="QUIET",
                    confidence=0.3,
                    duration_hours=0,
                    indicators={},
                    avg_volatility=0.0,
                    trend_strength=0.0,
                    mean_reversion_score=0.0,
                    liquidity_score=0.0
                )
            
            # Calculate indicators
            price_changes = [float(d[1]) for d in data]
            volumes = [float(d[2]) for d in data]
            
            # 1. Volatility
            avg_volatility = stdev(price_changes) if len(price_changes) > 1 else 0.0
            
            # 2. Trend strength (directional consistency)
            trend_strength = self._calculate_trend_strength(price_changes)
            
            # 3. Mean reversion score (Hurst exponent approximation)
            mean_reversion_score = self._calculate_mean_reversion_score(price_changes)
            
            # 4. Liquidity score
            liquidity_score = sum(volumes) / len(volumes) if volumes else 0.0
            liquidity_score = min(liquidity_score / 10000.0, 1.0)  # Normalize
            
            # Classify regime
            indicators = {
                "volatility": avg_volatility,
                "trend_strength": trend_strength,
                "mean_reversion": mean_reversion_score,
                "liquidity": liquidity_score
            }
            
            regime_type, confidence = self._classify_regime(
                avg_volatility,
                trend_strength,
                mean_reversion_score,
                liquidity_score
            )
            
            # Calculate regime duration
            duration_hours = self._calculate_regime_duration(
                regime_type, lookback_days
            )
            
            return MarketRegime(
                regime_type=regime_type,
                confidence=confidence,
                duration_hours=duration_hours,
                indicators=indicators,
                avg_volatility=avg_volatility,
                trend_strength=trend_strength,
                mean_reversion_score=mean_reversion_score,
                liquidity_score=liquidity_score
            )
            
        except Exception as e:
            logger.error(
                "regime_detection_failed",
                error=str(e),
                exc_info=True
            )
            # Return neutral regime on error
            return MarketRegime(
                regime_type="QUIET",
                confidence=0.3,
                duration_hours=0,
                indicators={},
                avg_volatility=0.0,
                trend_strength=0.0,
                mean_reversion_score=0.0,
                liquidity_score=0.0
            )
    
    def recommend_strategy_mix(
        self,
        strategy_metrics: dict[str, StrategyMetrics],
        regime: MarketRegime
    ) -> dict[str, float]:
        """Recommend portfolio weights for strategies based on performance and regime.
        
        Args:
            strategy_metrics: Metrics for each strategy.
            regime: Current market regime.
            
        Returns:
            Dictionary of strategy_name -> weight (sums to 1.0).
        """
        if not strategy_metrics:
            return {}
        
        # Calculate base weights from Sharpe ratios (risk-adjusted)
        sharpe_ratios = {
            name: max(metrics.sharpe_ratio, 0.0)
            for name, metrics in strategy_metrics.items()
        }
        
        total_sharpe = sum(sharpe_ratios.values())
        
        if total_sharpe == 0:
            # Equal weight if no positive Sharpe
            equal_weight = 1.0 / len(strategy_metrics)
            return {name: equal_weight for name in strategy_metrics.keys()}
        
        base_weights = {
            name: sharpe / total_sharpe
            for name, sharpe in sharpe_ratios.items()
        }
        
        # Adjust weights based on regime
        adjusted_weights = {}
        for name, weight in base_weights.items():
            metrics = strategy_metrics[name]
            adjustment = self._get_regime_adjustment(name, metrics, regime)
            adjusted_weights[name] = weight * adjustment
        
        # Normalize to sum to 1.0
        total_weight = sum(adjusted_weights.values())
        if total_weight > 0:
            adjusted_weights = {
                name: weight / total_weight
                for name, weight in adjusted_weights.items()
            }
        
        # Apply minimum threshold (5%)
        adjusted_weights = {
            name: weight
            for name, weight in adjusted_weights.items()
            if weight >= 0.05
        }
        
        # Re-normalize after filtering
        total_weight = sum(adjusted_weights.values())
        if total_weight > 0:
            adjusted_weights = {
                name: weight / total_weight
                for name, weight in adjusted_weights.items()
            }
        
        return adjusted_weights
    
    def calculate_factor_attribution(
        self,
        strategy_name: str,
        lookback_days: int
    ) -> dict[str, float]:
        """Calculate factor attribution for strategy returns.
        
        Analyzes which market factors (whale activity, sentiment, etc.)
        drive the strategy's performance.
        
        Args:
            strategy_name: Strategy to analyze.
            lookback_days: Lookback period.
            
        Returns:
            Dictionary of factor_name -> attribution_pct.
        """
        # This is a placeholder - full implementation would require
        # regression analysis of returns vs factors
        
        # For now, return default attribution based on strategy type
        default_attributions = {
            "trend": 0.0,
            "whale_activity": 0.0,
            "sentiment": 0.0,
            "liquidity": 0.0,
            "time_decay": 0.0,
            "orderbook": 0.0,
            "residual": 1.0  # Unexplained variance
        }
        
        # Adjust based on strategy name patterns
        name_lower = strategy_name.lower()
        
        if "trend" in name_lower:
            default_attributions["trend"] = 0.6
            default_attributions["residual"] = 0.4
        elif "whale" in name_lower or "informed" in name_lower:
            default_attributions["whale_activity"] = 0.5
            default_attributions["residual"] = 0.5
        elif "orderbook" in name_lower or "imbalance" in name_lower:
            default_attributions["orderbook"] = 0.6
            default_attributions["residual"] = 0.4
        elif "time" in name_lower or "decay" in name_lower:
            default_attributions["time_decay"] = 0.5
            default_attributions["residual"] = 0.5
        
        return default_attributions
    
    # ========================================
    # Helper Methods
    # ========================================
    
    def _calculate_sharpe_ratio(self, pnls: list[float]) -> float:
        """Calculate annualized Sharpe ratio."""
        if len(pnls) < 2:
            return 0.0
        
        avg_return = sum(pnls) / len(pnls)
        std_return = stdev(pnls)
        
        if std_return == 0:
            return 0.0
        
        # Annualize (assuming daily trades)
        sharpe = (avg_return / std_return) * (365 ** 0.5)
        
        return sharpe
    
    def _calculate_sortino_ratio(self, pnls: list[float]) -> float:
        """Calculate annualized Sortino ratio (only downside volatility)."""
        if len(pnls) < 2:
            return 0.0
        
        avg_return = sum(pnls) / len(pnls)
        downside_returns = [p for p in pnls if p < 0]
        
        if not downside_returns:
            return float('inf')
        
        downside_std = stdev(downside_returns) if len(downside_returns) > 1 else abs(downside_returns[0])
        
        if downside_std == 0:
            return 0.0
        
        # Annualize
        sortino = (avg_return / downside_std) * (365 ** 0.5)
        
        return sortino
    
    def _calculate_drawdown_metrics(
        self,
        pnls: list[float],
        timestamps: list[datetime]
    ) -> tuple[float, float, int, int]:
        """Calculate drawdown metrics: (max_dd, avg_dd, dd_duration_days, recovery_days)."""
        if len(pnls) < 2:
            return 0.0, 0.0, 0, 0
        
        # Calculate cumulative PnL
        cumulative = [sum(pnls[:i+1]) for i in range(len(pnls))]
        
        # Find drawdowns
        peak = cumulative[0]
        drawdowns = []
        current_dd = 0.0
        dd_start_idx = 0
        
        for i, cum_pnl in enumerate(cumulative):
            if cum_pnl > peak:
                # New peak
                if current_dd < 0:
                    # Record completed drawdown
                    dd_duration = (timestamps[i] - timestamps[dd_start_idx]).days
                    drawdowns.append((abs(current_dd), dd_duration))
                peak = cum_pnl
                current_dd = 0.0
            else:
                # In drawdown
                dd = cum_pnl - peak
                if dd < current_dd:
                    current_dd = dd
                    if current_dd == dd:  # New drawdown starting
                        dd_start_idx = i
        
        # Handle ongoing drawdown
        if current_dd < 0:
            dd_duration = (timestamps[-1] - timestamps[dd_start_idx]).days
            drawdowns.append((abs(current_dd), dd_duration))
        
        if not drawdowns:
            return 0.0, 0.0, 0, 0
        
        max_dd = max(dd[0] for dd in drawdowns)
        avg_dd = sum(dd[0] for dd in drawdowns) / len(drawdowns)
        max_dd_duration = max(dd[1] for dd in drawdowns)
        
        # Recovery time (from max drawdown to new peak)
        # Find max drawdown occurrence
        max_dd_idx = 0
        for i, cum_pnl in enumerate(cumulative):
            if (peak - cum_pnl) == max_dd:
                max_dd_idx = i
                break
        
        # Find recovery
        recovery_idx = max_dd_idx
        for i in range(max_dd_idx, len(cumulative)):
            if cumulative[i] >= peak:
                recovery_idx = i
                break
        
        recovery_days = (timestamps[recovery_idx] - timestamps[max_dd_idx]).days
        
        return max_dd, avg_dd, max_dd_duration, recovery_days
    
    def _calculate_trend_strength(self, price_changes: list[float]) -> float:
        """Calculate trend strength (0-1)."""
        if len(price_changes) < 2:
            return 0.0
        
        # Count consecutive moves in same direction
        consecutive_moves = []
        current_streak = 1
        
        for i in range(1, len(price_changes)):
            if (price_changes[i] > 0) == (price_changes[i-1] > 0):
                current_streak += 1
            else:
                consecutive_moves.append(current_streak)
                current_streak = 1
        
        consecutive_moves.append(current_streak)
        
        avg_streak = sum(consecutive_moves) / len(consecutive_moves)
        
        # Normalize (streak of 5+ is strong trend)
        trend_strength = min(avg_streak / 5.0, 1.0)
        
        return trend_strength
    
    def _calculate_mean_reversion_score(self, price_changes: list[float]) -> float:
        """Calculate mean reversion tendency (0-1)."""
        if len(price_changes) < 3:
            return 0.5
        
        # Count direction reversals
        reversals = 0
        for i in range(2, len(price_changes)):
            # Check if direction changed
            if (price_changes[i] > 0) != (price_changes[i-1] > 0):
                reversals += 1
        
        reversal_rate = reversals / (len(price_changes) - 2)
        
        return reversal_rate
    
    def _classify_regime(
        self,
        volatility: float,
        trend_strength: float,
        mean_reversion: float,
        liquidity: float
    ) -> tuple[str, float]:
        """Classify market regime and return confidence."""
        
        # Decision tree for regime classification
        if volatility < 0.01:
            return "QUIET", 0.8
        
        if volatility > 0.05:
            if trend_strength > 0.6:
                return "TRENDING", 0.85
            else:
                return "VOLATILE", 0.75
        
        if trend_strength > 0.7:
            return "TRENDING", 0.9
        
        if mean_reversion > 0.6:
            return "MEAN_REVERTING", 0.8
        
        # Default to mean reverting with lower confidence
        return "MEAN_REVERTING", 0.5
    
    def _calculate_regime_duration(
        self,
        regime_type: str,
        lookback_days: int
    ) -> int:
        """Calculate how long current regime has persisted."""
        # Simplified: assume regime persisted for half the lookback period
        # Full implementation would track regime changes in database
        return int(lookback_days * 12)  # Convert to hours
    
    def _get_regime_adjustment(
        self,
        strategy_name: str,
        metrics: StrategyMetrics,
        regime: MarketRegime
    ) -> float:
        """Get regime-based weight adjustment for strategy."""
        name_lower = strategy_name.lower()
        
        adjustments = {
            "TRENDING": {
                "trend": 1.3,
                "momentum": 1.3,
                "breakout": 1.2,
                "reversion": 0.7,
                "mean_reversion": 0.7,
            },
            "MEAN_REVERTING": {
                "reversion": 1.3,
                "mean_reversion": 1.3,
                "imbalance": 1.2,
                "trend": 0.7,
                "momentum": 0.7,
            },
            "VOLATILE": {
                "volatility": 1.3,
                "options": 1.2,
                "trend": 0.8,
                "reversion": 0.8,
            },
            "QUIET": {
                "liquidity": 1.2,
                "arbitrage": 1.2,
                "market_making": 1.3,
                "trend": 0.6,
            }
        }
        
        regime_adjustments = adjustments.get(regime.regime_type, {})
        
        # Check if strategy name matches any adjustment pattern
        for pattern, adjustment in regime_adjustments.items():
            if pattern in name_lower:
                return adjustment
        
        return 1.0  # No adjustment
    
    def _rank_by_sharpe(self, metrics: dict[str, StrategyMetrics]) -> str:
        """Return strategy with highest Sharpe ratio."""
        return max(metrics.items(), key=lambda x: x[1].sharpe_ratio)[0]
    
    def _rank_by_win_rate(self, metrics: dict[str, StrategyMetrics]) -> str:
        """Return strategy with highest win rate."""
        return max(metrics.items(), key=lambda x: x[1].win_rate)[0]
    
    def _rank_by_calmar(self, metrics: dict[str, StrategyMetrics]) -> str:
        """Return strategy with highest Calmar ratio."""
        return max(metrics.items(), key=lambda x: x[1].calmar_ratio)[0]
    
    def _rank_by_trade_count(self, metrics: dict[str, StrategyMetrics]) -> str:
        """Return strategy with most trades."""
        return max(metrics.items(), key=lambda x: x[1].total_trades)[0]
    
    def _calculate_comparison_confidence(
        self,
        metrics: dict[str, StrategyMetrics],
        regime: MarketRegime
    ) -> float:
        """Calculate confidence in strategy comparison."""
        if not metrics:
            return 0.0
        
        # Factors:
        # 1. Sample size (all strategies have enough trades)
        min_trades = min(m.total_trades for m in metrics.values())
        sample_confidence = min(min_trades / 30.0, 1.0)  # 30 trades = 100% confidence
        
        # 2. Statistical significance (p-values)
        avg_p_value = sum(m.pnl_p_value for m in metrics.values()) / len(metrics)
        significance_confidence = 1.0 - avg_p_value
        
        # 3. Regime confidence
        regime_confidence = regime.confidence
        
        # Combine
        overall_confidence = (
            sample_confidence * 0.4 +
            significance_confidence * 0.3 +
            regime_confidence * 0.3
        )
        
        return overall_confidence
    
    def _identify_underperformers(
        self,
        metrics: dict[str, StrategyMetrics]
    ) -> list[str]:
        """Identify strategies to avoid."""
        avoid = []
        
        for name, m in metrics.items():
            # Avoid if:
            # 1. Negative total PnL
            if m.total_pnl < 0:
                avoid.append(name)
                continue
            
            # 2. Win rate < 40%
            if m.win_rate < 0.4:
                avoid.append(name)
                continue
            
            # 3. Sharpe ratio < 0
            if m.sharpe_ratio < 0:
                avoid.append(name)
                continue
            
            # 4. Max drawdown > 30%
            if m.max_drawdown > 0.3:
                avoid.append(name)
                continue
        
        return avoid
    
    def _create_empty_comparison(self, lookback_days: int) -> StrategyComparison:
        """Create empty comparison when no data available."""
        return StrategyComparison(
            lookback_days=lookback_days,
            regime=MarketRegime(
                regime_type="QUIET",
                confidence=0.0,
                duration_hours=0,
                indicators={},
                avg_volatility=0.0,
                trend_strength=0.0,
                mean_reversion_score=0.0,
                liquidity_score=0.0
            ),
            strategies={},
            best_strategy="",
            best_by_win_rate="",
            best_by_calmar="",
            most_trades="",
            comparison_confidence=0.0,
            sample_size_adequate=False,
            regime_stable=False,
            recommended_weights={},
            avoid_strategies=[]
        )
    
    def _t_cdf(self, t: float, df: int) -> float:
        """Approximate t-distribution CDF (for p-value calculation)."""
        # Simplified approximation using normal distribution for large df
        if df > 30:
            # Use normal approximation
            import math
            return 0.5 * (1 + math.erf(t / math.sqrt(2)))
        
        # For small df, use rough approximation
        # (Full implementation would use scipy.stats.t.cdf)
        import math
        x = df / (df + t * t)
        cdf = 1 - 0.5 * (x ** (df/2))
        
        return max(0.0, min(1.0, cdf))
