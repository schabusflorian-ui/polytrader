"""
Unit tests for SentimentDivergenceCalculator.

Tests whale vs retail disagreement detection.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.sentiment_divergence import (
    SentimentDivergenceCalculator,
    SentimentDivergence,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    session = AsyncMock()
    return session


@pytest.fixture
def calculator(mock_session):
    """Create calculator instance."""
    return SentimentDivergenceCalculator(mock_session)


@pytest.mark.asyncio
async def test_calculate_divergence_whales_buying_retail_selling(calculator, mock_session):
    """Test divergence when whales buy and retail sells (bullish signal)."""
    # Arrange: Mock whale flow (buying) and retail flow (selling)
    mock_result_whale = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_whale.fetchall.return_value = [
        MagicMock(trader_id="whale1", net_change=Decimal("5000")),  # Whale buying $5k
        MagicMock(trader_id="whale2", net_change=Decimal("3000")),  # Whale buying $3k
    ]
    mock_result_retail = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_retail.fetchall.return_value = [
        MagicMock(trader_id="retail1", net_change=Decimal("-4000")),  # Retail selling $4k
        MagicMock(trader_id="retail2", net_change=Decimal("-2000")),  # Retail selling $2k
    ]
    mock_session.execute = AsyncMock(side_effect=[mock_result_whale, mock_result_retail])
    
    # Act
    divergence = await calculator.calculate_divergence(
        market_id="test_market",
        lookback_hours=24
    )
    
    # Assert
    assert divergence.divergence > 0.5  # Strong bullish signal
    assert divergence.whale_flow == Decimal("8000")  # $8k whale buying
    assert divergence.retail_flow == Decimal("-6000")  # $6k retail selling
    assert divergence.confidence > 0.5  # Reasonable confidence


@pytest.mark.asyncio
async def test_calculate_divergence_whales_selling_retail_buying(calculator, mock_session):
    """Test divergence when whales sell and retail buys (bearish signal)."""
    # Arrange: Mock whale flow (selling) and retail flow (buying)
    mock_result_whale = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_whale.fetchall.return_value = [
        MagicMock(trader_id="whale1", net_change=Decimal("-6000")),  # Whale selling
    ]
    mock_result_retail = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_retail.fetchall.return_value = [
        MagicMock(trader_id="retail1", net_change=Decimal("5000")),  # Retail buying
    ]
    mock_session.execute = AsyncMock(side_effect=[mock_result_whale, mock_result_retail])
    
    # Act
    divergence = await calculator.calculate_divergence("test_market")
    
    # Assert
    assert divergence.divergence < -0.5  # Strong bearish signal


@pytest.mark.asyncio
async def test_calculate_divergence_no_volume(calculator, mock_session):
    """Test divergence with no trading volume."""
    # Arrange: No trades
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = []
    mock_session.execute = AsyncMock(side_effect=[mock_result, mock_result])
    
    # Act
    divergence = await calculator.calculate_divergence("test_market")
    
    # Assert
    assert divergence.divergence == 0.0
    assert divergence.confidence == 0.0
    assert divergence.total_volume == Decimal("0")


@pytest.mark.asyncio
async def test_calculate_divergence_agreement(calculator, mock_session):
    """Test when whales and retail agree (no edge)."""
    # Arrange: Both buying
    mock_result_whale = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_whale.fetchall.return_value = [
        MagicMock(trader_id="whale1", net_change=Decimal("5000")),
    ]
    mock_result_retail = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_retail.fetchall.return_value = [
        MagicMock(trader_id="retail1", net_change=Decimal("5000")),
    ]
    mock_session.execute = AsyncMock(side_effect=[mock_result_whale, mock_result_retail])
    
    # Act
    divergence = await calculator.calculate_divergence("test_market")
    
    # Assert
    assert abs(divergence.divergence) < 0.1  # Near zero (consensus)


@pytest.mark.asyncio
async def test_get_divergence_factor(calculator, mock_session):
    """Test factor calculation for FactorCalculator integration."""
    # Arrange
    mock_result_whale = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_whale.fetchall.return_value = [
        MagicMock(trader_id="whale1", net_change=Decimal("10000")),
    ]
    mock_result_retail = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result_retail.fetchall.return_value = [
        MagicMock(trader_id="retail1", net_change=Decimal("-8000")),
    ]
    mock_session.execute = AsyncMock(side_effect=[mock_result_whale, mock_result_retail])
    
    # Act
    factor = await calculator.get_divergence_factor("test_market")
    
    # Assert
    assert factor is not None
    assert -1.0 <= factor <= 1.0  # Valid range
    assert factor > 0.3  # Should be positive (whales buying, retail selling)


@pytest.mark.asyncio
async def test_interpret_divergence():
    """Test interpretation logic."""
    calculator = SentimentDivergenceCalculator(AsyncMock())
    
    # Strong bullish
    divergence = SentimentDivergence(
        divergence=0.8,
        confidence=0.9,
        whale_flow=Decimal("10000"),
        retail_flow=Decimal("-5000"),
        total_volume=Decimal("15000"),
        whale_count=5,
        retail_count=10
    )
    assert calculator.interpret_divergence(divergence) == "STRONG_BULLISH"
    
    # Consensus
    divergence = SentimentDivergence(
        divergence=0.1,
        confidence=0.8,
        whale_flow=Decimal("1000"),
        retail_flow=Decimal("900"),
        total_volume=Decimal("1900"),
        whale_count=2,
        retail_count=3
    )
    assert calculator.interpret_divergence(divergence) == "CONSENSUS"
    
    # Insufficient data
    divergence = SentimentDivergence(
        divergence=0.9,
        confidence=0.1,  # Low confidence
        whale_flow=Decimal("100"),
        retail_flow=Decimal("-50"),
        total_volume=Decimal("150"),
        whale_count=1,
        retail_count=1
    )
    assert calculator.interpret_divergence(divergence) == "INSUFFICIENT_DATA"


def test_sentiment_divergence_dataclass():
    """Test SentimentDivergence dataclass."""
    divergence = SentimentDivergence(
        divergence=0.5,
        confidence=0.7,
        whale_flow=Decimal("5000"),
        retail_flow=Decimal("-3000"),
        total_volume=Decimal("8000"),
        whale_count=3,
        retail_count=5
    )
    
    assert divergence.divergence == 0.5
    assert divergence.whale_count == 3
    assert divergence.retail_count == 5
