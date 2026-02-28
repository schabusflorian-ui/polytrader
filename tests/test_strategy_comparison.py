"""
Unit tests for Strategy Comparison Engine (Agent 15).

Tests:
- StrategyComparisonEngine
- StrategyMetrics calculation
- MarketRegime detection
- Portfolio weight recommendations
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock, MagicMock, patch

from polytrader.signals.polymarket.strategy_comparison import (
    StrategyComparisonEngine,
    StrategyMetrics,
    MarketRegime,
    StrategyComparison,
)


@pytest.fixture
def mock_database():
    """Mock database for testing."""
    db = Mock()
    db.session = MagicMock()
    return db


@pytest.fixture
def comparison_engine(mock_database):
    """Create StrategyComparisonEngine instance."""
    return StrategyComparisonEngine(
        database=mock_database,
        lookback_days=30,
        min_trades_for_evaluation=10
    )


class TestStrategyMetricsCalculation:
    """Test strategy metrics calculation."""
    
    def test_calculate_sharpe_ratio(self, comparison_engine):
        """Test Sharpe ratio calculation."""
        # Profitable trades with some variance
        pnls = [10.0, -5.0, 15.0, -3.0, 20.0, 8.0, -7.0, 12.0]
        
        sharpe = comparison_engine._calculate_sharpe_ratio(pnls)
        
        # Should have positive Sharpe (more wins than losses)
        assert sharpe > 0
        assert sharpe < 15  # Reasonable range (can be high with low variance)
    
    def test_calculate_sharpe_ratio_no_variance(self, comparison_engine):
        """Test Sharpe with no variance."""
        pnls = [10.0, 10.0, 10.0, 10.0]
        
        sharpe = comparison_engine._calculate_sharpe_ratio(pnls)
        
        assert sharpe == 0  # No variance = undefined Sharpe
    
    def test_calculate_sortino_ratio(self, comparison_engine):
        """Test Sortino ratio calculation."""
        pnls = [10.0, -5.0, 15.0, -3.0, 20.0]
        
        sortino = comparison_engine._calculate_sortino_ratio(pnls)
        
        # Should be positive (profitable overall)
        assert sortino > 0
    
    def test_calculate_sortino_no_losses(self, comparison_engine):
        """Test Sortino with no losses."""
        pnls = [10.0, 15.0, 20.0, 5.0]
        
        sortino = comparison_engine._calculate_sortino_ratio(pnls)
        
        # Should be inf (no downside risk)
        assert sortino == float('inf')
    
    def test_calculate_drawdown_metrics(self, comparison_engine):
        """Test drawdown calculation."""
        # PnLs that create a drawdown
        pnls = [10.0, 5.0, 15.0, -10.0, -5.0, 0.0, 10.0, 20.0]
        timestamps = [
            datetime.now(timezone.utc) - timedelta(days=len(pnls)-i-1)  # Forward in time
            for i in range(len(pnls))
        ]
        
        max_dd, avg_dd, dd_duration, recovery = comparison_engine._calculate_drawdown_metrics(
            pnls, timestamps
        )
        
        assert max_dd > 0  # Should have detected drawdown
        assert avg_dd > 0
        assert dd_duration >= 0
        assert recovery >= 0
    
    def test_calculate_drawdown_no_losses(self, comparison_engine):
        """Test drawdown with no losses."""
        pnls = [10.0, 15.0, 20.0, 25.0]
        timestamps = [datetime.now(timezone.utc) - timedelta(days=len(pnls)-i-1) for i in range(len(pnls))]
        
        max_dd, avg_dd, dd_duration, recovery = comparison_engine._calculate_drawdown_metrics(
            pnls, timestamps
        )
        
        assert max_dd == 0.0
        assert avg_dd == 0.0


class TestRegimeDetection:
    """Test market regime detection."""
    
    def test_classify_regime_quiet(self, comparison_engine):
        """Test classification of QUIET regime."""
        regime_type, confidence = comparison_engine._classify_regime(
            volatility=0.005,  # Very low
            trend_strength=0.3,
            mean_reversion=0.5,
            liquidity=0.8
        )
        
        assert regime_type == "QUIET"
        assert confidence > 0.5
    
    def test_classify_regime_trending(self, comparison_engine):
        """Test classification of TRENDING regime."""
        regime_type, confidence = comparison_engine._classify_regime(
            volatility=0.03,
            trend_strength=0.8,  # High trend strength
            mean_reversion=0.3,
            liquidity=0.7
        )
        
        assert regime_type == "TRENDING"
        assert confidence > 0.5
    
    def test_classify_regime_volatile(self, comparison_engine):
        """Test classification of VOLATILE regime."""
        regime_type, confidence = comparison_engine._classify_regime(
            volatility=0.08,  # High volatility
            trend_strength=0.4,
            mean_reversion=0.4,
            liquidity=0.5
        )
        
        assert regime_type == "VOLATILE"
        assert confidence > 0.5
    
    def test_classify_regime_mean_reverting(self, comparison_engine):
        """Test classification of MEAN_REVERTING regime."""
        regime_type, confidence = comparison_engine._classify_regime(
            volatility=0.03,
            trend_strength=0.3,
            mean_reversion=0.7,  # High mean reversion
            liquidity=0.7
        )
        
        assert regime_type == "MEAN_REVERTING"
        assert confidence > 0.5
    
    def test_calculate_trend_strength(self, comparison_engine):
        """Test trend strength calculation."""
        # Strong trend (all positive)
        trending_changes = [0.01, 0.02, 0.015, 0.03, 0.01, 0.02]
        trend_strength = comparison_engine._calculate_trend_strength(trending_changes)
        assert trend_strength > 0.5
        
        # Choppy (alternating)
        choppy_changes = [0.01, -0.01, 0.02, -0.02, 0.01, -0.01]
        trend_strength = comparison_engine._calculate_trend_strength(choppy_changes)
        assert trend_strength < 0.5
    
    def test_calculate_mean_reversion_score(self, comparison_engine):
        """Test mean reversion score calculation."""
        # High reversion (many direction changes)
        reverting_changes = [0.01, -0.01, 0.02, -0.02, 0.01, -0.01, 0.015, -0.015]
        reversion_score = comparison_engine._calculate_mean_reversion_score(reverting_changes)
        assert reversion_score > 0.5
        
        # Low reversion (persistent direction)
        trending_changes = [0.01, 0.02, 0.015, 0.03, 0.01, 0.02]
        reversion_score = comparison_engine._calculate_mean_reversion_score(trending_changes)
        assert reversion_score < 0.5


class TestPortfolioWeightRecommendations:
    """Test portfolio weight recommendations."""
    
    def test_recommend_strategy_mix_single_positive_sharpe(self, comparison_engine):
        """Test recommendations with one profitable strategy."""
        metrics = {
            "strategy_a": StrategyMetrics(
                strategy_name="strategy_a",
                lookback_days=30,
                total_trades=50,
                win_rate=0.6,
                total_pnl=Decimal("1000"),
                avg_pnl_per_trade=Decimal("20"),
                sharpe_ratio=1.5,
                sortino_ratio=2.0,
                calmar_ratio=1.2,
                max_drawdown=0.15,
                avg_drawdown=0.05,
                max_drawdown_duration_days=5,
                recovery_days=3,
                profit_factor=1.8,
                avg_win=Decimal("50"),
                avg_loss=Decimal("-30"),
                largest_win=Decimal("100"),
                largest_loss=Decimal("-60"),
                avg_hold_time_hours=24.0
            ),
            "strategy_b": StrategyMetrics(
                strategy_name="strategy_b",
                lookback_days=30,
                total_trades=50,
                win_rate=0.4,
                total_pnl=Decimal("-500"),
                avg_pnl_per_trade=Decimal("-10"),
                sharpe_ratio=-0.5,
                sortino_ratio=-1.0,
                calmar_ratio=-0.5,
                max_drawdown=0.25,
                avg_drawdown=0.10,
                max_drawdown_duration_days=10,
                recovery_days=7,
                profit_factor=0.6,
                avg_win=Decimal("30"),
                avg_loss=Decimal("-50"),
                largest_win=Decimal("80"),
                largest_loss=Decimal("-100"),
                avg_hold_time_hours=48.0
            )
        }
        
        regime = MarketRegime(
            regime_type="TRENDING",
            confidence=0.8,
            duration_hours=48,
            indicators={},
            avg_volatility=0.03,
            trend_strength=0.7,
            mean_reversion_score=0.3,
            liquidity_score=0.7
        )
        
        weights = comparison_engine.recommend_strategy_mix(metrics, regime)
        
        # Should allocate to strategy_a only (positive Sharpe)
        assert "strategy_a" in weights
        assert weights["strategy_a"] > 0.9  # Most/all weight
        # strategy_b shouldn't be included (negative Sharpe)
        assert "strategy_b" not in weights or weights["strategy_b"] < 0.1
    
    def test_recommend_strategy_mix_equal_sharpe(self, comparison_engine):
        """Test recommendations with equal Sharpe ratios."""
        metrics = {
            "strategy_a": StrategyMetrics(
                strategy_name="strategy_a",
                lookback_days=30,
                total_trades=50,
                win_rate=0.55,
                total_pnl=Decimal("500"),
                avg_pnl_per_trade=Decimal("10"),
                sharpe_ratio=1.0,
                sortino_ratio=1.5,
                calmar_ratio=1.0,
                max_drawdown=0.10,
                avg_drawdown=0.05,
                max_drawdown_duration_days=5,
                recovery_days=3,
                profit_factor=1.5,
                avg_win=Decimal("30"),
                avg_loss=Decimal("-20"),
                largest_win=Decimal("80"),
                largest_loss=Decimal("-50"),
                avg_hold_time_hours=24.0
            ),
            "strategy_b": StrategyMetrics(
                strategy_name="strategy_b",
                lookback_days=30,
                total_trades=50,
                win_rate=0.55,
                total_pnl=Decimal("500"),
                avg_pnl_per_trade=Decimal("10"),
                sharpe_ratio=1.0,
                sortino_ratio=1.5,
                calmar_ratio=1.0,
                max_drawdown=0.10,
                avg_drawdown=0.05,
                max_drawdown_duration_days=5,
                recovery_days=3,
                profit_factor=1.5,
                avg_win=Decimal("30"),
                avg_loss=Decimal("-20"),
                largest_win=Decimal("80"),
                largest_loss=Decimal("-50"),
                avg_hold_time_hours=24.0
            )
        }
        
        regime = MarketRegime(
            regime_type="QUIET",
            confidence=0.7,
            duration_hours=24,
            indicators={},
            avg_volatility=0.01,
            trend_strength=0.3,
            mean_reversion_score=0.5,
            liquidity_score=0.8
        )
        
        weights = comparison_engine.recommend_strategy_mix(metrics, regime)
        
        # Should allocate roughly equally
        assert abs(weights["strategy_a"] - 0.5) < 0.1
        assert abs(weights["strategy_b"] - 0.5) < 0.1
        assert abs(sum(weights.values()) - 1.0) < 0.01  # Sum to 1.0


class TestUnderperformerIdentification:
    """Test identification of underperforming strategies."""
    
    def test_identify_underperformers_negative_pnl(self, comparison_engine):
        """Test identification of negative PnL strategies."""
        metrics = {
            "loser": StrategyMetrics(
                strategy_name="loser",
                lookback_days=30,
                total_trades=50,
                win_rate=0.3,
                total_pnl=Decimal("-500"),  # Negative
                avg_pnl_per_trade=Decimal("-10"),
                sharpe_ratio=-1.0,
                sortino_ratio=-1.5,
                calmar_ratio=-0.5,
                max_drawdown=0.30,
                avg_drawdown=0.15,
                max_drawdown_duration_days=15,
                recovery_days=10,
                profit_factor=0.5,
                avg_win=Decimal("20"),
                avg_loss=Decimal("-40"),
                largest_win=Decimal("50"),
                largest_loss=Decimal("-100"),
                avg_hold_time_hours=24.0
            )
        }
        
        avoid = comparison_engine._identify_underperformers(metrics)
        
        assert "loser" in avoid
    
    def test_identify_underperformers_low_win_rate(self, comparison_engine):
        """Test identification of low win rate strategies."""
        metrics = {
            "bad_win_rate": StrategyMetrics(
                strategy_name="bad_win_rate",
                lookback_days=30,
                total_trades=50,
                win_rate=0.35,  # < 40%
                total_pnl=Decimal("100"),  # Slightly positive but risky
                avg_pnl_per_trade=Decimal("2"),
                sharpe_ratio=0.3,
                sortino_ratio=0.5,
                calmar_ratio=0.3,
                max_drawdown=0.20,
                avg_drawdown=0.10,
                max_drawdown_duration_days=10,
                recovery_days=7,
                profit_factor=1.1,
                avg_win=Decimal("50"),
                avg_loss=Decimal("-30"),
                largest_win=Decimal("100"),
                largest_loss=Decimal("-70"),
                avg_hold_time_hours=24.0
            )
        }
        
        avoid = comparison_engine._identify_underperformers(metrics)
        
        assert "bad_win_rate" in avoid


class TestDataclasses:
    """Test dataclass creation and attributes."""
    
    def test_strategy_metrics_creation(self):
        """Test StrategyMetrics dataclass."""
        metrics = StrategyMetrics(
            strategy_name="test_strategy",
            lookback_days=30,
            total_trades=100,
            win_rate=0.55,
            total_pnl=Decimal("1000"),
            avg_pnl_per_trade=Decimal("10"),
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=1.2,
            max_drawdown=0.15,
            avg_drawdown=0.05,
            max_drawdown_duration_days=5,
            recovery_days=3,
            profit_factor=1.8,
            avg_win=Decimal("25"),
            avg_loss=Decimal("-15"),
            largest_win=Decimal("100"),
            largest_loss=Decimal("-50"),
            avg_hold_time_hours=24.5
        )
        
        assert metrics.strategy_name == "test_strategy"
        assert metrics.sharpe_ratio == 1.5
        assert metrics.win_rate == 0.55
    
    def test_market_regime_creation(self):
        """Test MarketRegime dataclass."""
        regime = MarketRegime(
            regime_type="TRENDING",
            confidence=0.85,
            duration_hours=48,
            indicators={"volatility": 0.05},
            avg_volatility=0.05,
            trend_strength=0.8,
            mean_reversion_score=0.3,
            liquidity_score=0.7
        )
        
        assert regime.regime_type == "TRENDING"
        assert regime.confidence == 0.85
        assert regime.trend_strength > regime.mean_reversion_score
    
    def test_strategy_comparison_creation(self):
        """Test StrategyComparison dataclass."""
        metrics = {
            "strategy_a": StrategyMetrics(
                strategy_name="strategy_a",
                lookback_days=30,
                total_trades=50,
                win_rate=0.6,
                total_pnl=Decimal("1000"),
                avg_pnl_per_trade=Decimal("20"),
                sharpe_ratio=1.5,
                sortino_ratio=2.0,
                calmar_ratio=1.2,
                max_drawdown=0.15,
                avg_drawdown=0.05,
                max_drawdown_duration_days=5,
                recovery_days=3,
                profit_factor=1.8,
                avg_win=Decimal("50"),
                avg_loss=Decimal("-30"),
                largest_win=Decimal("100"),
                largest_loss=Decimal("-60"),
                avg_hold_time_hours=24.0
            )
        }
        
        regime = MarketRegime(
            regime_type="TRENDING",
            confidence=0.8,
            duration_hours=48,
            indicators={},
            avg_volatility=0.03,
            trend_strength=0.7,
            mean_reversion_score=0.3,
            liquidity_score=0.7
        )
        
        comparison = StrategyComparison(
            lookback_days=30,
            regime=regime,
            strategies=metrics,
            best_strategy="strategy_a",
            best_by_win_rate="strategy_a",
            best_by_calmar="strategy_a",
            most_trades="strategy_a",
            comparison_confidence=0.8,
            sample_size_adequate=True,
            regime_stable=True,
            recommended_weights={"strategy_a": 1.0},
            avoid_strategies=[]
        )
        
        assert comparison.best_strategy == "strategy_a"
        assert comparison.regime.regime_type == "TRENDING"
        assert comparison.sample_size_adequate is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
