"""
Unit tests for Reverse Line Movement Detector.

Tests the detection of price movements that diverge from public flow,
indicating sharp/smart money action.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.flow_tracker import (
    ReverseLineMovementDetector,
    ReverseLineMovement,
    ReverseLineMetrics,
)


class TestReverseLineMovement:
    """Tests for ReverseLineMovement dataclass."""
    
    def test_create_reverse_line_movement(self):
        """Test creating a basic reverse line movement."""
        now = datetime.now(timezone.utc)
        rlm = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="UP",
            public_flow_direction="SELL",
            price_change_pct=0.03,
            retail_flow_imbalance=-0.5,
            whale_flow_imbalance=0.7,
            divergence_strength=0.8,
            smart_money_indicator=0.75,
            is_reverse_movement=True,
            confidence=0.85
        )
        
        assert rlm.market_id == "market_1"
        assert rlm.outcome_id == "outcome_1"
        assert rlm.timestamp == now
        assert rlm.price_direction == "UP"
        assert rlm.public_flow_direction == "SELL"
        assert rlm.price_change_pct == 0.03
        assert rlm.retail_flow_imbalance == -0.5
        assert rlm.whale_flow_imbalance == 0.7
        assert rlm.divergence_strength == 0.8
        assert rlm.smart_money_indicator == 0.75
        assert rlm.is_reverse_movement is True
        assert rlm.confidence == 0.85
    
    def test_non_reverse_movement(self):
        """Test creating a non-reverse movement (aligned price and flow)."""
        now = datetime.now(timezone.utc)
        rlm = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="UP",
            public_flow_direction="BUY",  # Aligned with price
            price_change_pct=0.02,
            retail_flow_imbalance=0.4,
            whale_flow_imbalance=0.3,
            divergence_strength=0.0,  # No divergence
            smart_money_indicator=0.3,
            is_reverse_movement=False,
            confidence=0.09
        )
        
        assert rlm.is_reverse_movement is False
        assert rlm.divergence_strength == 0.0


class TestReverseLineMetrics:
    """Tests for ReverseLineMetrics dataclass."""
    
    def test_create_metrics(self):
        """Test creating metrics with all fields."""
        now = datetime.now(timezone.utc)
        metrics = ReverseLineMetrics(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            reverse_movement_count_1h=3,
            reverse_movement_count_24h=12,
            current_divergence=0.45,
            smart_money_direction="YES",
            reverse_line_factor=0.75
        )
        
        assert metrics.market_id == "market_1"
        assert metrics.reverse_movement_count_1h == 3
        assert metrics.reverse_movement_count_24h == 12
        assert metrics.current_divergence == 0.45
        assert metrics.smart_money_direction == "YES"
        assert metrics.reverse_line_factor == 0.75
    
    def test_metrics_defaults(self):
        """Test default values."""
        now = datetime.now(timezone.utc)
        metrics = ReverseLineMetrics(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now
        )
        
        assert metrics.reverse_movement_count_1h == 0
        assert metrics.reverse_movement_count_24h == 0
        assert metrics.current_divergence == 0.0
        assert metrics.smart_money_direction == "NEUTRAL"
        assert metrics.reverse_line_factor == 0.0


class TestReverseLineMovementDetector:
    """Tests for ReverseLineMovementDetector class."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.fixture
    def detector(self, mock_session):
        """Create a detector instance."""
        return ReverseLineMovementDetector(
            session=mock_session,
            price_change_threshold=0.01,
            flow_threshold=0.2,
            whale_size_threshold=1000.0,
            confidence_decay_hours=2.0
        )
    
    def test_initialization(self, detector):
        """Test detector initialization."""
        assert detector.price_change_threshold == 0.01
        assert detector.flow_threshold == 0.2
        assert detector.whale_size_threshold == 1000.0
        assert detector.confidence_decay_hours == 2.0
    
    def test_classify_direction_up(self, detector):
        """Test price direction classification - UP."""
        assert detector._classify_direction(0.03) == "UP"
        assert detector._classify_direction(0.015) == "UP"
    
    def test_classify_direction_down(self, detector):
        """Test price direction classification - DOWN."""
        assert detector._classify_direction(-0.03) == "DOWN"
        assert detector._classify_direction(-0.015) == "DOWN"
    
    def test_classify_direction_flat(self, detector):
        """Test price direction classification - FLAT."""
        assert detector._classify_direction(0.005) == "FLAT"
        assert detector._classify_direction(-0.005) == "FLAT"
        assert detector._classify_direction(0.0) == "FLAT"
    
    def test_classify_flow_direction_buy(self, detector):
        """Test flow direction classification - BUY."""
        assert detector._classify_flow_direction(0.5) == "BUY"
        assert detector._classify_flow_direction(0.25) == "BUY"
    
    def test_classify_flow_direction_sell(self, detector):
        """Test flow direction classification - SELL."""
        assert detector._classify_flow_direction(-0.5) == "SELL"
        assert detector._classify_flow_direction(-0.25) == "SELL"
    
    def test_classify_flow_direction_neutral(self, detector):
        """Test flow direction classification - NEUTRAL."""
        assert detector._classify_flow_direction(0.1) == "NEUTRAL"
        assert detector._classify_flow_direction(-0.1) == "NEUTRAL"
        assert detector._classify_flow_direction(0.0) == "NEUTRAL"
    
    def test_is_reverse_movement_true(self, detector):
        """Test reverse movement detection - positive case."""
        # Price UP, Flow SELL = reverse
        assert detector._is_reverse_movement("UP", "SELL") is True
        # Price DOWN, Flow BUY = reverse
        assert detector._is_reverse_movement("DOWN", "BUY") is True
    
    def test_is_reverse_movement_false(self, detector):
        """Test reverse movement detection - negative case."""
        # Price UP, Flow BUY = aligned (not reverse)
        assert detector._is_reverse_movement("UP", "BUY") is False
        # Price DOWN, Flow SELL = aligned (not reverse)
        assert detector._is_reverse_movement("DOWN", "SELL") is False
        # Flat or neutral = not reverse
        assert detector._is_reverse_movement("FLAT", "BUY") is False
        assert detector._is_reverse_movement("UP", "NEUTRAL") is False
    
    def test_calculate_divergence_strength_opposing(self, detector):
        """Test divergence strength when price and flow oppose."""
        # Price up (+3%), flow selling (-0.5)
        strength = detector._calculate_divergence_strength(0.03, -0.5)
        assert 0 < strength <= 1.0
        
        # Stronger case: price up (+5%), flow heavily selling (-0.8)
        strong_strength = detector._calculate_divergence_strength(0.05, -0.8)
        assert strong_strength > strength
    
    def test_calculate_divergence_strength_aligned(self, detector):
        """Test divergence strength when price and flow align."""
        # Both positive - no divergence
        strength = detector._calculate_divergence_strength(0.03, 0.5)
        assert strength == 0.0
        
        # Both negative - no divergence
        strength = detector._calculate_divergence_strength(-0.03, -0.5)
        assert strength == 0.0
    
    def test_calculate_divergence_strength_boundary(self, detector):
        """Test divergence at maximum values."""
        # Maximum divergence
        strength = detector._calculate_divergence_strength(0.05, -1.0)
        assert strength == 1.0
        
        # Small divergence
        strength = detector._calculate_divergence_strength(0.01, -0.2)
        assert 0 < strength < 0.5
    
    def test_calculate_smart_money_indicator_aligned(self, detector):
        """Test smart money indicator when whales align with price."""
        # Price UP, whales buying (+0.6), significant whale volume (20%)
        indicator = detector._calculate_smart_money_indicator("UP", 0.6, 0.2)
        assert 0 < indicator <= 1.0
        
        # Price DOWN, whales selling (-0.7), high whale volume (30%)
        indicator = detector._calculate_smart_money_indicator("DOWN", -0.7, 0.3)
        assert indicator > 0.5
    
    def test_calculate_smart_money_indicator_not_aligned(self, detector):
        """Test smart money indicator when whales oppose price."""
        # Price UP, whales selling
        indicator = detector._calculate_smart_money_indicator("UP", -0.5, 0.3)
        assert indicator == 0.0
        
        # Price DOWN, whales buying
        indicator = detector._calculate_smart_money_indicator("DOWN", 0.5, 0.3)
        assert indicator == 0.0
    
    def test_calculate_smart_money_indicator_flat(self, detector):
        """Test smart money indicator when price is flat."""
        indicator = detector._calculate_smart_money_indicator("FLAT", 0.5, 0.3)
        assert indicator == 0.0
    
    def test_calculate_confidence_reverse_movement(self, detector):
        """Test confidence calculation for reverse movement."""
        confidence = detector._calculate_confidence(
            divergence_strength=0.8,
            smart_money_indicator=0.7,
            total_volume=10000.0,
            is_reverse=True
        )
        
        # Should be weighted combination
        expected_min = 0.5  # Should be substantial
        assert confidence >= expected_min
        assert confidence <= 1.0
    
    def test_calculate_confidence_non_reverse(self, detector):
        """Test confidence calculation for non-reverse movement."""
        confidence = detector._calculate_confidence(
            divergence_strength=0.0,
            smart_money_indicator=0.5,
            total_volume=5000.0,
            is_reverse=False
        )
        
        # Non-reverse gets reduced confidence (smart_money * 0.3)
        assert confidence == 0.5 * 0.3
    
    def test_calculate_confidence_capped(self, detector):
        """Test that confidence is capped at 1.0."""
        confidence = detector._calculate_confidence(
            divergence_strength=1.0,
            smart_money_indicator=1.0,
            total_volume=100000.0,
            is_reverse=True
        )
        
        assert confidence <= 1.0
    
    @pytest.mark.asyncio
    async def test_detect_reverse_movement_no_price_data(self, detector, mock_session):
        """Test detection when no price data available."""
        # Mock _get_price_change to return None
        detector._get_price_change = AsyncMock(return_value=None)
        
        result = await detector.detect_reverse_movement("market_1", "outcome_1", 30)
        assert result is None
    
    @pytest.mark.asyncio
    async def test_detect_reverse_movement_no_flow_data(self, detector, mock_session):
        """Test detection when no flow data available."""
        # Mock _get_price_change to return valid data
        detector._get_price_change = AsyncMock(return_value={
            "start_price": 0.50,
            "end_price": 0.53,
            "price_change": 0.03,
            "price_change_pct": 0.06
        })
        
        # Mock _get_flow_by_trader_type to return None
        detector._get_flow_by_trader_type = AsyncMock(return_value=None)
        
        result = await detector.detect_reverse_movement("market_1", "outcome_1", 30)
        assert result is None
    
    @pytest.mark.asyncio
    async def test_detect_reverse_movement_success(self, detector, mock_session):
        """Test successful reverse movement detection."""
        # Mock price data - price going UP
        detector._get_price_change = AsyncMock(return_value={
            "start_price": 0.50,
            "end_price": 0.53,
            "price_change": 0.03,
            "price_change_pct": 0.06
        })
        
        # Mock flow data - retail SELLING but whales BUYING
        detector._get_flow_by_trader_type = AsyncMock(return_value={
            "retail_buy": 1000.0,
            "retail_sell": 3000.0,
            "retail_imbalance": -0.5,  # Net selling
            "whale_buy": 5000.0,
            "whale_sell": 1000.0,
            "whale_imbalance": 0.67,  # Net buying
            "whale_volume_pct": 0.4,
            "total_volume": 10000.0
        })
        
        result = await detector.detect_reverse_movement("market_1", "outcome_1", 30)
        
        assert result is not None
        assert result.market_id == "market_1"
        assert result.outcome_id == "outcome_1"
        assert result.price_direction == "UP"
        assert result.public_flow_direction == "SELL"
        assert result.is_reverse_movement is True
        assert result.divergence_strength > 0
        assert result.smart_money_indicator > 0
        assert result.confidence > 0
    
    @pytest.mark.asyncio
    async def test_detect_reverse_movement_aligned(self, detector, mock_session):
        """Test detection when price and flow are aligned (not reverse)."""
        # Mock price data - price going UP
        detector._get_price_change = AsyncMock(return_value={
            "start_price": 0.50,
            "end_price": 0.53,
            "price_change": 0.03,
            "price_change_pct": 0.06
        })
        
        # Mock flow data - retail BUYING (aligned with price)
        detector._get_flow_by_trader_type = AsyncMock(return_value={
            "retail_buy": 5000.0,
            "retail_sell": 1000.0,
            "retail_imbalance": 0.67,  # Net buying
            "whale_buy": 3000.0,
            "whale_sell": 1000.0,
            "whale_imbalance": 0.5,
            "whale_volume_pct": 0.3,
            "total_volume": 10000.0
        })
        
        result = await detector.detect_reverse_movement("market_1", "outcome_1", 30)
        
        assert result is not None
        assert result.is_reverse_movement is False
        assert result.divergence_strength == 0.0  # No divergence when aligned
    
    @pytest.mark.asyncio
    async def test_calculate_reverse_line_factor_no_activity(self, detector, mock_session):
        """Test factor calculation when no reverse line activity."""
        # Mock detect_reverse_movement to return None
        detector.detect_reverse_movement = AsyncMock(return_value=None)
        
        factor = await detector.calculate_reverse_line_factor("market_1", "outcome_1")
        assert factor == 0.0
    
    @pytest.mark.asyncio
    async def test_calculate_reverse_line_factor_with_activity(self, detector, mock_session):
        """Test factor calculation with reverse line activity."""
        now = datetime.now(timezone.utc)
        
        # Create a mock reverse line movement with high confidence
        mock_rlm = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="UP",
            public_flow_direction="SELL",
            price_change_pct=0.05,
            retail_flow_imbalance=-0.6,
            whale_flow_imbalance=0.7,
            divergence_strength=0.8,
            smart_money_indicator=0.75,
            is_reverse_movement=True,
            confidence=0.85
        )
        
        detector.detect_reverse_movement = AsyncMock(return_value=mock_rlm)
        
        factor = await detector.calculate_reverse_line_factor("market_1", "outcome_1")
        
        # Should have a positive factor
        assert factor > 0
        assert factor <= 1.0
    
    @pytest.mark.asyncio
    async def test_get_reverse_line_metrics(self, detector, mock_session):
        """Test getting comprehensive reverse line metrics."""
        now = datetime.now(timezone.utc)
        
        # Create mock RLM for testing
        mock_rlm_15 = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="UP",
            public_flow_direction="SELL",
            price_change_pct=0.03,
            retail_flow_imbalance=-0.4,
            whale_flow_imbalance=0.5,
            divergence_strength=0.6,
            smart_money_indicator=0.5,
            is_reverse_movement=True,
            confidence=0.7
        )
        
        mock_rlm_60 = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="DOWN",
            public_flow_direction="BUY",
            price_change_pct=-0.02,
            retail_flow_imbalance=0.3,
            whale_flow_imbalance=-0.4,
            divergence_strength=0.4,
            smart_money_indicator=0.3,
            is_reverse_movement=True,
            confidence=0.5
        )
        
        # Mock detect_reverse_movement for different windows
        async def mock_detect(market_id, outcome_id, window_minutes):
            if window_minutes == 15:
                return mock_rlm_15
            elif window_minutes == 60:
                return mock_rlm_60
            return None
        
        detector.detect_reverse_movement = AsyncMock(side_effect=mock_detect)
        detector.calculate_reverse_line_factor = AsyncMock(return_value=0.65)
        
        metrics = await detector.get_reverse_line_metrics("market_1", "outcome_1")
        
        assert metrics is not None
        assert metrics.market_id == "market_1"
        assert metrics.outcome_id == "outcome_1"
        assert metrics.reverse_movement_count_1h == 1
        assert metrics.reverse_line_factor == 0.65


class TestReverseLineMovementDetectorEdgeCases:
    """Edge case tests for ReverseLineMovementDetector."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.fixture
    def detector(self, mock_session):
        """Create a detector instance."""
        return ReverseLineMovementDetector(session=mock_session)
    
    def test_divergence_zero_price_change(self, detector):
        """Test divergence with zero price change."""
        strength = detector._calculate_divergence_strength(0.0, -0.5)
        assert strength == 0.0
    
    def test_divergence_zero_flow(self, detector):
        """Test divergence with zero flow imbalance."""
        strength = detector._calculate_divergence_strength(0.05, 0.0)
        assert strength == 0.0
    
    def test_smart_money_low_whale_volume(self, detector):
        """Test smart money indicator with very low whale volume."""
        # Even with aligned flow, low volume = lower indicator
        low_vol_indicator = detector._calculate_smart_money_indicator("UP", 0.7, 0.05)
        high_vol_indicator = detector._calculate_smart_money_indicator("UP", 0.7, 0.3)
        
        assert low_vol_indicator < high_vol_indicator
    
    def test_confidence_low_volume(self, detector):
        """Test confidence with very low total volume."""
        confidence = detector._calculate_confidence(
            divergence_strength=0.8,
            smart_money_indicator=0.7,
            total_volume=100.0,  # Very low
            is_reverse=True
        )
        
        # Still should be positive but lower due to volume
        assert 0 < confidence < 0.9
    
    def test_custom_thresholds(self, mock_session):
        """Test detector with custom thresholds."""
        detector = ReverseLineMovementDetector(
            session=mock_session,
            price_change_threshold=0.02,  # Higher threshold
            flow_threshold=0.3,  # Higher threshold
            whale_size_threshold=5000.0,  # Larger whale threshold
        )
        
        # 1.5% should be flat with 2% threshold
        assert detector._classify_direction(0.015) == "FLAT"
        
        # 25% imbalance should be neutral with 30% threshold
        assert detector._classify_flow_direction(0.25) == "NEUTRAL"


class TestIntegrationWithFactorCalculator:
    """Tests for integration with FactorCalculator."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.mark.asyncio
    async def test_factor_output_range(self, mock_session):
        """Test that factor output is in valid range [0, 1]."""
        detector = ReverseLineMovementDetector(session=mock_session)
        
        now = datetime.now(timezone.utc)
        mock_rlm = ReverseLineMovement(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            price_direction="UP",
            public_flow_direction="SELL",
            price_change_pct=0.10,  # Large move
            retail_flow_imbalance=-0.9,  # Heavy selling
            whale_flow_imbalance=0.9,  # Heavy buying
            divergence_strength=0.95,
            smart_money_indicator=0.9,
            is_reverse_movement=True,
            confidence=0.95
        )
        
        detector.detect_reverse_movement = AsyncMock(return_value=mock_rlm)
        
        factor = await detector.calculate_reverse_line_factor("market_1", "outcome_1")
        
        # Factor must be capped at 1.0
        assert 0.0 <= factor <= 1.0
