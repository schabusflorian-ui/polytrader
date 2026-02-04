"""
Unit tests for TierPerformanceAnalyzer.

Tests tier-based performance analysis.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from polytrader.analytics.factors.tier_performance import (
    TierPerformanceAnalyzer,
    TierStats,
    TierPerformanceAnalysis,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def analyzer(mock_session):
    """Create analyzer instance."""
    return TierPerformanceAnalyzer(mock_session)


def create_mock_result(rows):
    """Helper to create a properly mocked database result."""
    mock_result = MagicMock()
    mock_result.fetchall.return_value = rows
    return mock_result


@pytest.mark.asyncio
async def test_get_tier_performance_whales_winning(analyzer, mock_session):
    """Test tier performance when whales are winning."""
    # Arrange
    rows = [
        MagicMock(
            trader_tier="whale",
            avg_win_rate=0.68,
            avg_pnl=Decimal("15000"),
            trader_count=10,
            total_volume=Decimal("500000"),
            avg_trades=50.0
        ),
        MagicMock(
            trader_tier="profitable",
            avg_win_rate=0.61,
            avg_pnl=Decimal("5000"),
            trader_count=25,
            total_volume=Decimal("300000"),
            avg_trades=30.0
        ),
        MagicMock(
            trader_tier="active",
            avg_win_rate=0.52,
            avg_pnl=Decimal("500"),
            trader_count=50,
            total_volume=Decimal("200000"),
            avg_trades=20.0
        ),
        MagicMock(
            trader_tier="novice",
            avg_win_rate=0.48,
            avg_pnl=Decimal("-500"),
            trader_count=100,
            total_volume=Decimal("100000"),
            avg_trades=10.0
        ),
    ]
    # execute() returns a coroutine that resolves to a result object
    mock_session.execute.return_value = create_mock_result(rows)
    
    # Act
    tier_stats = await analyzer.get_tier_performance(market_id="test_market")
    
    # Assert
    assert "whale" in tier_stats
    assert tier_stats["whale"].avg_win_rate == 0.68
    assert tier_stats["whale"].trader_count == 10
    assert tier_stats["novice"].avg_win_rate < 0.5  # Novices losing


@pytest.mark.asyncio
async def test_analyze_tier_performance_strong_whale_edge(analyzer, mock_session):
    """Test analysis with strong whale edge."""
    # Arrange
    rows = [
        MagicMock(
            trader_tier="whale",
            avg_win_rate=0.70,
            avg_pnl=Decimal("20000"),
            trader_count=8,
            total_volume=Decimal("600000"),
            avg_trades=60.0
        ),
        MagicMock(
            trader_tier="active",
            avg_win_rate=0.50,
            avg_pnl=Decimal("0"),
            trader_count=40,
            total_volume=Decimal("200000"),
            avg_trades=25.0
        ),
    ]
    mock_session.execute.return_value = create_mock_result(rows)
    
    # Act
    analysis = await analyzer.analyze_tier_performance(market_id="test_market")
    
    # Assert
    assert analysis.best_performing_tier == "whale"
    # Whale advantage = (0.70 - 0.50) / 2 = 0.10 (average advantage over other tier)
    assert analysis.whale_advantage >= 0.1 - 1e-9  # Allow floating point tolerance0  # Strong advantage


@pytest.mark.asyncio
async def test_should_trade_market_whales_profitable(analyzer, mock_session):
    """Test trade recommendation when whales are profitable."""
    # Arrange
    rows = [
        MagicMock(
            trader_tier="whale",
            avg_win_rate=0.65,
            avg_pnl=Decimal("10000"),
            trader_count=5,
            total_volume=Decimal("400000"),
            avg_trades=40.0
        ),
    ]
    mock_session.execute.return_value = create_mock_result(rows)
    
    # Act
    should_trade, reason = await analyzer.should_trade_market(market_id="test_market")
    
    # Assert
    assert should_trade
    assert "PROFITABLE" in reason


@pytest.mark.asyncio
async def test_should_trade_market_whales_struggling(analyzer, mock_session):
    """Test trade recommendation when whales are struggling."""
    # Arrange
    rows = [
        MagicMock(
            trader_tier="whale",
            avg_win_rate=0.52,  # Below threshold
            avg_pnl=Decimal("1000"),
            trader_count=4,
            total_volume=Decimal("200000"),
            avg_trades=20.0
        ),
    ]
    mock_session.execute.return_value = create_mock_result(rows)
    
    # Act
    should_trade, reason = await analyzer.should_trade_market(
        market_id="test_market",
        min_whale_win_rate=0.55
    )
    
    # Assert
    assert not should_trade
    assert "STRUGGLING" in reason


@pytest.mark.asyncio
async def test_get_tier_performance_factor(analyzer, mock_session):
    """Test factor calculation for FactorCalculator integration."""
    # Arrange
    rows = [
        MagicMock(
            trader_tier="whale",
            avg_win_rate=0.70,  # Strong performance
            avg_pnl=Decimal("15000"),
            trader_count=5,
            total_volume=Decimal("500000"),
            avg_trades=50.0
        ),
    ]
    mock_session.execute.return_value = create_mock_result(rows)
    
    # Act
    factor = await analyzer.get_tier_performance_factor(market_id="test_market")
    
    # Assert
    assert factor is not None
    assert 0.0 <= factor <= 1.0  # Valid range
    assert factor > 0.3  # Good performance (70% win rate)


def test_interpret_tier_performance():
    """Test tier performance interpretation."""
    analyzer = TierPerformanceAnalyzer(AsyncMock())
    
    # Strong whale edge
    analysis = TierPerformanceAnalysis(
        market_id="test_market",
        category=None,
        tier_stats={
            "whale": TierStats(
                tier="whale",
                avg_win_rate=0.68,
                avg_pnl=Decimal("15000"),
                trader_count=8,
                total_volume=Decimal("500000"),
                avg_trades_per_trader=50.0
            )
        },
        best_performing_tier="whale",
        whale_advantage=0.18,
        lookback_days=90
    )
    interpretation = analyzer.interpret_tier_performance(analysis)
    assert interpretation['interpretation'] == 'STRONG_WHALE_EDGE'
    assert 'INCREASE' in interpretation['recommendation']
    
    # Weak edge
    analysis = TierPerformanceAnalysis(
        market_id="test_market",
        category=None,
        tier_stats={
            "whale": TierStats(
                tier="whale",
                avg_win_rate=0.52,
                avg_pnl=Decimal("1000"),
                trader_count=5,
                total_volume=Decimal("200000"),
                avg_trades_per_trader=20.0
            )
        },
        best_performing_tier="whale",
        whale_advantage=0.02,
        lookback_days=90
    )
    interpretation = analyzer.interpret_tier_performance(analysis)
    assert interpretation['interpretation'] == 'WEAK_OR_NO_EDGE'
    assert 'SKIP' in interpretation['recommendation'] or 'REDUCE' in interpretation['recommendation']


def test_tier_stats_dataclass():
    """Test TierStats dataclass."""
    stats = TierStats(
        tier="whale",
        avg_win_rate=0.65,
        avg_pnl=Decimal("12000"),
        trader_count=10,
        total_volume=Decimal("500000"),
        avg_trades_per_trader=45.0
    )
    
    assert stats.tier == "whale"
    assert stats.avg_win_rate == 0.65
    assert stats.trader_count == 10
