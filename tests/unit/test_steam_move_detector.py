"""
Unit tests for Steam Move Detector.

Tests the detection of rapid price movements indicating sharp money action.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.steam_move_detector import (
    SteamMoveDetector,
    SteamMove,
    SteamMoveType,
    SteamMoveMetrics,
    PricePoint,
)


class TestPricePoint:
    """Tests for PricePoint dataclass."""
    
    def test_create_price_point(self):
        """Test creating a basic price point."""
        now = datetime.now(timezone.utc)
        point = PricePoint(
            timestamp=now,
            price=0.65,
            volume=100.0,
            is_whale=False
        )
        
        assert point.timestamp == now
        assert point.price == 0.65
        assert point.volume == 100.0
        assert point.is_whale is False
    
    def test_price_point_defaults(self):
        """Test default values."""
        now = datetime.now(timezone.utc)
        point = PricePoint(timestamp=now, price=0.50)
        
        assert point.volume == 0.0
        assert point.is_whale is False


class TestSteamMove:
    """Tests for SteamMove dataclass."""
    
    def test_create_steam_move(self):
        """Test creating a steam move."""
        now = datetime.now(timezone.utc)
        move = SteamMove(
            market_id="market123",
            outcome_id="outcome456",
            timestamp=now,
            price_change=0.05,
            price_change_pct=0.10,
            start_price=0.50,
            end_price=0.55,
            time_window_seconds=60,
            velocity=0.05,
            acceleration=0.01,
            direction="YES",
            confidence=0.75,
            volume_backing=1500.0,
            trade_count=5,
            move_type=SteamMoveType.RAPID,
            whale_participation=0.3
        )
        
        assert move.market_id == "market123"
        assert move.direction == "YES"
        assert move.confidence == 0.75
        assert move.move_type == SteamMoveType.RAPID


class TestSteamMoveDetector:
    """Tests for SteamMoveDetector class."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        session = AsyncMock()
        return session
    
    @pytest.fixture
    def detector(self, mock_session):
        """Create a detector instance."""
        return SteamMoveDetector(
            session=mock_session,
            velocity_threshold=0.02,
            min_volume=500.0,
            min_trade_count=3
        )
    
    def test_initialization(self, detector):
        """Test detector initialization."""
        assert detector.velocity_threshold == 0.02
        assert detector.min_volume == 500.0
        assert detector.min_trade_count == 3
        assert detector.time_windows == [60, 300, 900]
    
    def test_calculate_velocity(self, detector):
        """Test velocity calculation."""
        now = datetime.now(timezone.utc)
        prices = [0.50, 0.52, 0.55]
        timestamps = [
            now,
            now + timedelta(seconds=30),
            now + timedelta(seconds=60)
        ]
        
        velocity = detector._calculate_velocity(prices, timestamps)
        
        # Price changed 0.05 in 60 seconds = 0.05 per minute
        assert abs(velocity - 0.05) < 0.001
    
    def test_calculate_velocity_no_data(self, detector):
        """Test velocity with insufficient data."""
        velocity = detector._calculate_velocity([], [])
        assert velocity == 0.0
        
        velocity = detector._calculate_velocity([0.50], [datetime.now(timezone.utc)])
        assert velocity == 0.0
    
    def test_calculate_acceleration(self, detector):
        """Test acceleration calculation."""
        now = datetime.now(timezone.utc)
        
        # Create points with increasing velocity
        points = [
            PricePoint(timestamp=now, price=0.50, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=15), price=0.51, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=30), price=0.52, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=45), price=0.54, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=60), price=0.57, volume=100),
        ]
        
        acceleration = detector._calculate_acceleration(points)
        
        # Second half should have higher velocity than first half
        assert acceleration > 0
    
    def test_calculate_confidence(self, detector):
        """Test confidence calculation."""
        confidence = detector._calculate_confidence(
            velocity=0.04,  # 2x threshold
            volume=2500.0,  # 5x minimum
            trade_count=10,
            whale_participation=0.5,
            window_seconds=60  # Short window = high time score
        )
        
        # Should be high confidence
        assert confidence > 0.5
        assert confidence <= 1.0
    
    def test_calculate_confidence_minimum(self, detector):
        """Test confidence with minimum values."""
        confidence = detector._calculate_confidence(
            velocity=0.02,  # At threshold
            volume=500.0,  # At minimum
            trade_count=3,  # At minimum
            whale_participation=0.0,
            window_seconds=900  # Long window
        )
        
        # Should be lower confidence
        assert confidence > 0
        assert confidence < 0.5
    
    def test_classify_move_type_rapid(self, detector):
        """Test move type classification for rapid moves."""
        move_type = detector._classify_move_type(
            velocity=0.05,
            acceleration=0.0,
            window_seconds=60
        )
        assert move_type == SteamMoveType.RAPID
    
    def test_classify_move_type_accelerating(self, detector):
        """Test move type classification for accelerating moves."""
        move_type = detector._classify_move_type(
            velocity=0.05,
            acceleration=0.02,
            window_seconds=60
        )
        assert move_type == SteamMoveType.ACCELERATING
    
    def test_classify_move_type_sustained(self, detector):
        """Test move type classification for sustained moves."""
        move_type = detector._classify_move_type(
            velocity=0.03,
            acceleration=0.0,
            window_seconds=300
        )
        assert move_type == SteamMoveType.SUSTAINED
    
    def test_classify_move_type_decelerating(self, detector):
        """Test move type classification for decelerating moves."""
        move_type = detector._classify_move_type(
            velocity=0.03,
            acceleration=-0.02,
            window_seconds=300
        )
        assert move_type == SteamMoveType.DECELERATING
    
    def test_detect_moves_in_window(self, detector):
        """Test detecting moves within a time window."""
        now = datetime.now(timezone.utc)
        
        # Create price history with a steam move
        price_history = [
            PricePoint(timestamp=now, price=0.50, volume=200),
            PricePoint(timestamp=now + timedelta(seconds=15), price=0.52, volume=250),
            PricePoint(timestamp=now + timedelta(seconds=30), price=0.54, volume=300),
            PricePoint(timestamp=now + timedelta(seconds=45), price=0.57, volume=350),
            PricePoint(timestamp=now + timedelta(seconds=60), price=0.60, volume=400),
        ]
        
        moves = detector._detect_moves_in_window(
            price_history,
            window_seconds=60,
            market_id="test_market",
            outcome_id="test_outcome"
        )
        
        # Should detect the steam move
        assert len(moves) > 0
        
        # Check the first move
        move = moves[0]
        assert move.direction == "YES"  # Price went up
        assert move.price_change > 0
        assert move.volume_backing > detector.min_volume
    
    def test_detect_moves_no_steam(self, detector):
        """Test with price history that doesn't qualify as steam."""
        now = datetime.now(timezone.utc)
        
        # Create slow price movement
        price_history = [
            PricePoint(timestamp=now, price=0.50, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=30), price=0.50, volume=100),
            PricePoint(timestamp=now + timedelta(seconds=60), price=0.51, volume=100),
        ]
        
        moves = detector._detect_moves_in_window(
            price_history,
            window_seconds=60,
            market_id="test_market",
            outcome_id="test_outcome"
        )
        
        # Should not detect steam move (velocity too low, volume too low)
        assert len(moves) == 0
    
    def test_deduplicate_moves(self, detector):
        """Test deduplication of overlapping moves."""
        now = datetime.now(timezone.utc)
        
        moves = [
            SteamMove(
                market_id="market1",
                outcome_id="outcome1",
                timestamp=now,
                price_change=0.05,
                price_change_pct=0.10,
                start_price=0.50,
                end_price=0.55,
                time_window_seconds=60,
                velocity=0.05,
                acceleration=0.0,
                direction="YES",
                confidence=0.7,
                volume_backing=1000.0,
                trade_count=5
            ),
            # Overlapping move (within 2 minutes)
            SteamMove(
                market_id="market1",
                outcome_id="outcome1",
                timestamp=now + timedelta(seconds=30),
                price_change=0.05,
                price_change_pct=0.10,
                start_price=0.52,
                end_price=0.57,
                time_window_seconds=60,
                velocity=0.05,
                acceleration=0.0,
                direction="YES",
                confidence=0.8,  # Higher confidence
                volume_backing=1200.0,
                trade_count=6
            ),
            # Non-overlapping move
            SteamMove(
                market_id="market1",
                outcome_id="outcome1",
                timestamp=now + timedelta(minutes=5),
                price_change=0.03,
                price_change_pct=0.05,
                start_price=0.57,
                end_price=0.60,
                time_window_seconds=60,
                velocity=0.03,
                acceleration=0.0,
                direction="YES",
                confidence=0.6,
                volume_backing=800.0,
                trade_count=4
            ),
        ]
        
        deduplicated = detector._deduplicate_moves(moves)
        
        # Should have 2 moves (first two are overlapping, keep higher confidence)
        assert len(deduplicated) == 2
        assert deduplicated[0].confidence == 0.7  # First one kept (sorted by time)
        assert deduplicated[1].confidence == 0.6  # Third one kept
    
    def test_deduplicate_empty_list(self, detector):
        """Test deduplication with empty list."""
        result = detector._deduplicate_moves([])
        assert result == []


class TestSteamMoveMetrics:
    """Tests for SteamMoveMetrics dataclass."""
    
    def test_create_metrics(self):
        """Test creating steam move metrics."""
        now = datetime.now(timezone.utc)
        metrics = SteamMoveMetrics(
            market_id="market123",
            outcome_id="outcome456",
            timestamp=now,
            steam_move_count_1h=3,
            steam_move_count_24h=10,
            net_steam_direction=0.5,
            current_velocity=0.03,
            avg_velocity_1h=0.02,
            max_velocity_1h=0.05,
            steam_move_factor=0.7
        )
        
        assert metrics.steam_move_count_1h == 3
        assert metrics.net_steam_direction == 0.5
        assert metrics.steam_move_factor == 0.7
    
    def test_metrics_defaults(self):
        """Test default values for metrics."""
        now = datetime.now(timezone.utc)
        metrics = SteamMoveMetrics(
            market_id="market123",
            outcome_id="outcome456",
            timestamp=now
        )
        
        assert metrics.steam_move_count_1h == 0
        assert metrics.net_steam_direction == 0.0
        assert metrics.steam_move_factor == 0.0


class TestSteamMoveType:
    """Tests for SteamMoveType enum."""
    
    def test_enum_values(self):
        """Test enum values."""
        assert SteamMoveType.RAPID.value == "rapid"
        assert SteamMoveType.SUSTAINED.value == "sustained"
        assert SteamMoveType.ACCELERATING.value == "accelerating"
        assert SteamMoveType.DECELERATING.value == "decelerating"


class TestIntegration:
    """Integration tests for steam move detection."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session with realistic data."""
        session = AsyncMock()
        return session
    
    @pytest.mark.asyncio
    async def test_detect_steam_moves_with_mock_data(self, mock_session):
        """Test detecting steam moves with mocked database."""
        now = datetime.now(timezone.utc)
        
        # Mock the database query results
        mock_rows = [
            MagicMock(
                timestamp=now - timedelta(seconds=60),
                price=0.50,
                volume=200.0,
                is_whale=False
            ),
            MagicMock(
                timestamp=now - timedelta(seconds=45),
                price=0.52,
                volume=300.0,
                is_whale=False
            ),
            MagicMock(
                timestamp=now - timedelta(seconds=30),
                price=0.55,
                volume=400.0,
                is_whale=True
            ),
            MagicMock(
                timestamp=now - timedelta(seconds=15),
                price=0.58,
                volume=350.0,
                is_whale=False
            ),
            MagicMock(
                timestamp=now,
                price=0.62,
                volume=300.0,
                is_whale=False
            ),
        ]
        
        mock_result = MagicMock()
        mock_result.fetchall.return_value = mock_rows
        mock_session.execute.return_value = mock_result
        
        detector = SteamMoveDetector(
            session=mock_session,
            velocity_threshold=0.02,
            min_volume=500.0,
            min_trade_count=3
        )
        
        moves = await detector.detect_steam_moves(
            market_id="test_market",
            outcome_id="test_outcome",
            lookback_hours=1
        )
        
        # Should detect the steam move
        assert len(moves) > 0
    
    @pytest.mark.asyncio
    async def test_calculate_steam_move_factor_no_moves(self, mock_session):
        """Test factor calculation with no moves."""
        # Mock empty results
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result
        
        detector = SteamMoveDetector(session=mock_session)
        
        factor = await detector.calculate_steam_move_factor(
            market_id="test_market",
            outcome_id="test_outcome"
        )
        
        assert factor == 0.0
