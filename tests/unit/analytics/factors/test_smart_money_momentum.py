"""
Unit tests for SmartMoneyMomentumCalculator.

Tests recent whale activity tracking.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from polytrader.analytics.factors.smart_money_momentum import (
    SmartMoneyMomentumCalculator,
    SmartMoneyMomentum,
    PositionChange,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def calculator(mock_session):
    """Create calculator instance."""
    return SmartMoneyMomentumCalculator(mock_session)


@pytest.mark.asyncio
async def test_calculate_momentum_strong_accumulation(calculator, mock_session):
    """Test momentum when whales are accumulating (buying)."""
    # Arrange: Multiple whales increasing positions
    now = datetime.now(timezone.utc)
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            trader_tier="whale",
            size_delta=Decimal("5000"),  # All buying
            timestamp=now - timedelta(hours=i),
            change_type="increase"
        )
        for i in range(5)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    momentum = await calculator.calculate_momentum("test_market", lookback_hours=24)
    
    # Assert
    assert momentum.momentum >= 0.5  # Strong positive momentum (>= since 5 whales = 0.5 confidence)
    assert momentum.increases == 5
    assert momentum.decreases == 0
    assert momentum.consensus > 0.9  # All agree on direction


@pytest.mark.asyncio
async def test_calculate_momentum_strong_distribution(calculator, mock_session):
    """Test momentum when whales are distributing (selling)."""
    # Arrange: Whales selling
    now = datetime.now(timezone.utc)
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            trader_tier="whale",
            size_delta=Decimal("-3000"),  # All selling
            timestamp=now - timedelta(hours=i),
            change_type="decrease"
        )
        for i in range(4)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    momentum = await calculator.calculate_momentum("test_market")
    
    # Assert
    assert momentum.momentum < 0  # Negative momentum (distribution = selling)
    assert momentum.increases == 0
    assert momentum.decreases == 4
    assert momentum.consensus < -0.9  # All selling


@pytest.mark.asyncio
async def test_calculate_momentum_no_activity(calculator, mock_session):
    """Test with no recent whale activity."""
    # Arrange: No position changes
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = []
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    momentum = await calculator.calculate_momentum("test_market")
    
    # Assert
    assert momentum.momentum == 0.0
    assert momentum.confidence == 0.0
    assert momentum.whale_actions == 0


@pytest.mark.asyncio
async def test_calculate_momentum_mixed_signals(calculator, mock_session):
    """Test with mixed whale activity (some buying, some selling)."""
    # Arrange: Mixed signals
    now = datetime.now(timezone.utc)
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id="whale1",
            trader_tier="whale",
            size_delta=Decimal("5000"),
            timestamp=now,
            change_type="increase"
        ),
        MagicMock(
            trader_id="whale2",
            trader_tier="whale",
            size_delta=Decimal("4000"),
            timestamp=now,
            change_type="increase"
        ),
        MagicMock(
            trader_id="whale3",
            trader_tier="whale",
            size_delta=Decimal("-3000"),
            timestamp=now,
            change_type="decrease"
        ),
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    momentum = await calculator.calculate_momentum("test_market")
    
    # Assert
    assert momentum.whale_actions == 3
    assert momentum.increases == 2
    assert momentum.decreases == 1
    assert 0 < momentum.consensus < 1  # Mixed but net positive


@pytest.mark.asyncio
async def test_get_momentum_factor(calculator, mock_session):
    """Test factor calculation for FactorCalculator integration."""
    # Arrange
    now = datetime.now(timezone.utc)
    mock_result = MagicMock()  # fetchall is sync, so use MagicMock
    mock_result.fetchall.return_value = [
        MagicMock(
            trader_id=f"whale{i}",
            trader_tier="whale",
            size_delta=Decimal("10000"),
            timestamp=now,
            change_type="increase"
        )
        for i in range(10)
    ]
    mock_session.execute = AsyncMock(return_value=mock_result)
    
    # Act
    factor = await calculator.get_momentum_factor("test_market")
    
    # Assert
    assert factor is not None
    assert -1.0 <= factor <= 1.0  # Valid range
    assert factor > 0.5  # Strong buying


def test_interpret_momentum():
    """Test momentum interpretation."""
    calculator = SmartMoneyMomentumCalculator(AsyncMock())
    
    # Strong accumulation
    momentum = SmartMoneyMomentum(
        momentum=0.8,
        confidence=0.9,
        net_flow=Decimal("50000"),
        whale_actions=15,
        increases=14,
        decreases=1,
        consensus=0.9
    )
    assert calculator.interpret_momentum(momentum) == "STRONG_ACCUMULATION"
    
    # No clear momentum
    momentum = SmartMoneyMomentum(
        momentum=0.1,
        confidence=0.5,
        net_flow=Decimal("1000"),
        whale_actions=5,
        increases=3,
        decreases=2,
        consensus=0.2
    )
    assert calculator.interpret_momentum(momentum) == "NO_CLEAR_MOMENTUM"


def test_position_change_dataclass():
    """Test PositionChange dataclass."""
    change = PositionChange(
        trader_id="whale1",
        trader_tier="whale",
        size_delta=Decimal("5000"),
        timestamp=datetime.now(timezone.utc),
        change_type="increase"
    )
    
    assert change.trader_id == "whale1"
    assert change.size_delta == Decimal("5000")
    assert change.change_type == "increase"
