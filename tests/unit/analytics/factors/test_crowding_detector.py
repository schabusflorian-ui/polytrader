"""
Unit tests for CrowdingDetector.

Tests position concentration risk detection.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from polytrader.analytics.factors.crowding_detector import (
    CrowdingDetector,
    CrowdingScore,
    WhalePosition,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def detector(mock_session):
    """Create detector instance."""
    return CrowdingDetector(mock_session)


@pytest.mark.asyncio
async def test_calculate_crowding_high_concentration(detector, mock_session):
    """Test crowding when 5 whales all go long (high risk)."""
    # Arrange: All whales on same side with high concentration
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            total_volume=Decimal("10000") if i == 0 else Decimal("2000"),  # One dominant whale
            avg_position_value=Decimal("5000"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG"
        )
        for i in range(5)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    crowding = await detector.calculate_crowding_score("test_market")
    
    # Assert
    assert crowding.score > 0.6  # High crowding
    assert crowding.risk_level in ['MODERATE', 'HIGH']
    assert crowding.whale_count == 5
    assert crowding.direction_ratio > 0.9  # All same direction


@pytest.mark.asyncio
async def test_calculate_crowding_well_distributed(detector, mock_session):
    """Test low crowding with well-distributed positions."""
    # Arrange: Many whales, mixed directions, balanced sizes
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            total_volume=Decimal("3000"),  # Equal sizes
            avg_position_value=Decimal("1500"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG" if i % 2 == 0 else "SHORT"  # Mixed directions
        )
        for i in range(10)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    crowding = await detector.calculate_crowding_score("test_market")
    
    # Assert
    assert crowding.score < 0.4  # Low crowding
    assert crowding.risk_level == 'LOW'
    assert crowding.direction_ratio < 0.3  # Mixed directions


@pytest.mark.asyncio
async def test_calculate_crowding_insufficient_whales(detector, mock_session):
    """Test with insufficient whales (< 3)."""
    # Arrange: Only 2 whales
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id="whale1",
            total_volume=Decimal("5000"),
            avg_position_value=Decimal("2500"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG"
        ),
        MagicMock(
            trader_id="whale2",
            total_volume=Decimal("3000"),
            avg_position_value=Decimal("1500"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG"
        )
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    crowding = await detector.calculate_crowding_score("test_market", min_whale_count=3)
    
    # Assert
    assert crowding.score == 0.0
    assert crowding.risk_level == 'LOW'
    assert crowding.whale_count == 2


@pytest.mark.asyncio
async def test_get_crowding_factor(detector, mock_session):
    """Test factor calculation for FactorCalculator integration."""
    # Arrange
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            total_volume=Decimal("5000"),
            avg_position_value=Decimal("2500"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG"
        )
        for i in range(5)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    factor = await detector.get_crowding_factor("test_market")
    
    # Assert
    assert factor is not None
    assert 0.0 <= factor <= 1.0  # Valid range


@pytest.mark.asyncio
async def test_should_reduce_position_high_crowding(detector, mock_session):
    """Test risk management recommendation."""
    # Arrange: High crowding
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            total_volume=Decimal("10000") if i == 0 else Decimal("1000"),
            avg_position_value=Decimal("5000"),
            last_activity=datetime.now(timezone.utc),
            direction="LONG"
        )
        for i in range(5)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    should_reduce, reason = await detector.should_reduce_position("test_market", threshold=0.6)
    
    # Assert
    assert should_reduce  # Should recommend reduction
    assert "CROWDING" in reason or "HERDING" in reason or "DOMINANCE" in reason


def test_interpret_crowding():
    """Test crowding interpretation."""
    detector = CrowdingDetector(AsyncMock())
    
    # High risk
    crowding = CrowdingScore(
        score=0.8,
        risk_level='HIGH',
        whale_count=5,
        hhi=0.7,
        direction_ratio=0.95,
        top5_concentration=0.9,
        largest_position_pct=0.5
    )
    interpretation = detector.interpret_crowding(crowding)
    assert interpretation['interpretation'] == 'DANGEROUS_CROWDING'
    assert 'REDUCE' in interpretation['recommendation']
    
    # Low risk
    crowding = CrowdingScore(
        score=0.3,
        risk_level='LOW',
        whale_count=10,
        hhi=0.15,
        direction_ratio=0.2,
        top5_concentration=0.4,
        largest_position_pct=0.12
    )
    interpretation = detector.interpret_crowding(crowding)
    assert interpretation['interpretation'] == 'ACCEPTABLE_CROWDING'


def test_whale_position_dataclass():
    """Test WhalePosition dataclass."""
    position = WhalePosition(
        trader_id="whale1",
        volume=Decimal("10000"),
        position_size=Decimal("5000"),
        direction="LONG",
        entry_time=datetime.now(timezone.utc)
    )
    
    assert position.trader_id == "whale1"
    assert position.direction == "LONG"
    assert position.volume == Decimal("10000")
