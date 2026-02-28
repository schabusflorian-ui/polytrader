"""
Unit tests for trader detection API routes.

Tests the route handlers directly without needing the full server startup.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.fixture
def mock_database():
    """Mock database for route tests."""
    from contextlib import asynccontextmanager
    
    mock_session = AsyncMock()
    mock_db = MagicMock()
    
    @asynccontextmanager
    async def get_session():
        yield mock_session
        
    mock_db.async_session = get_session
    
    return mock_db, mock_session


class TestTraderDetectionModels:
    """Test Pydantic models for API."""
    
    def test_detector_stats_model(self):
        """Test DetectorStats model can be instantiated."""
        from polytrader.api.routes.trader_detection import DetectorStats
        
        stats = DetectorStats(
            polls_completed=10,
            trades_processed=100,
            new_addresses_found=5,
            profiles_completed=3,
            traders_added_to_tracking=2,
            known_addresses=50,
            pending_candidates=1,
            last_poll_time="2026-01-01T00:00:00Z",
            is_running=True,
        )
        
        assert stats.is_running is True
        assert stats.polls_completed == 10
    
    def test_trader_profile_model(self):
        """Test TraderProfile model."""
        from polytrader.api.routes.trader_detection import TraderProfile
        
        profile = TraderProfile(
            address="0x" + "1" * 40,
            total_trades=10,
            total_volume=50000.0,
            total_pnl=1000.0,
            win_rate=0.65,
            tier="whale",
            first_seen="2026-01-01T00:00:00Z",
            last_updated="2026-01-15T00:00:00Z",
            is_fresh_wallet=False,
            wallet_age_hours=None,
        )
        
        assert profile.total_trades == 10
        assert profile.win_rate == 0.65


class TestAlertConnectionManager:
    """Test WebSocket alert manager."""
    
    @pytest.mark.asyncio
    async def test_alert_manager_init(self):
        """Test alert manager initialization."""
        from polytrader.api.routes.trader_detection import AlertConnectionManager
        
        manager = AlertConnectionManager()
        
        assert manager.active_connections == []
    
    @pytest.mark.asyncio
    async def test_broadcast_no_connections(self):
        """Test broadcast with no active connections."""
        from polytrader.api.routes.trader_detection import AlertConnectionManager
        
        manager = AlertConnectionManager()
        
        # Should not raise even with no connections
        await manager.broadcast({"type": "test"})


class TestAlertBroadcastFunctions:
    """Test alert broadcasting helper functions."""
    
    @pytest.mark.asyncio
    async def test_broadcast_new_trader_alert(self):
        """Test new trader alert broadcast."""
        from polytrader.api.routes.trader_detection import (
            broadcast_new_trader_alert,
            alert_manager,
        )
        
        # Clear any existing connections
        alert_manager.active_connections = []
        
        # Should not raise even with no connections
        await broadcast_new_trader_alert(
            address="0x" + "1" * 40,
            trade_size=10000.0,
            market_question="Test Market?",
            side="buy",
        )
    
    @pytest.mark.asyncio
    async def test_broadcast_high_value_trade_alert(self):
        """Test high value trade alert broadcast."""
        from polytrader.api.routes.trader_detection import (
            broadcast_high_value_trade_alert,
            alert_manager,
        )
        
        alert_manager.active_connections = []
        
        await broadcast_high_value_trade_alert(
            address="0x" + "1" * 40,
            trade_size=25000.0,
            market_question="High Stakes Market?",
            wallet_age_hours=24.0,
            is_fresh_wallet=True,
        )
    
    @pytest.mark.asyncio  
    async def test_broadcast_insider_alert(self):
        """Test insider alert broadcast."""
        from polytrader.api.routes.trader_detection import (
            broadcast_insider_alert,
            alert_manager,
        )
        
        alert_manager.active_connections = []
        
        await broadcast_insider_alert(
            address="0x" + "1" * 40,
            suspicion_score=0.85,
            alert_type="fresh_large_bet",
            market_question="Suspicious Market?",
            evidence={"factor": "large_position"},
        )


class TestTokenResolver:
    """Test token resolver functionality."""
    
    @pytest.mark.asyncio
    async def test_token_resolver_initialization(self):
        """Test token resolver can be initialized."""
        from polytrader.analytics.token_resolver import TokenResolver
        
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)
        
        resolver = TokenResolver(mock_session, cache_size=100, cache_ttl_seconds=60)
        
        assert resolver.cache_size == 100
        assert len(resolver._cache) == 0
    
    def test_token_info_short_description(self):
        """Test TokenInfo short description."""
        from polytrader.analytics.token_resolver import TokenInfo
        from datetime import datetime
        
        info = TokenInfo(
            token_id="123456",
            outcome_id="outcome_1",
            market_id="market_1",
            market_question="Will Bitcoin reach $100,000 by end of 2026?",
            market_slug="btc-100k",
            outcome_name="Yes",
            category="Crypto",
            market_type="binary",
            status="open",
            current_price=Decimal("0.45"),
            end_date=None,
            created_at=None,
            resolved_at=datetime.now(timezone.utc),
        )
        
        desc = info.short_description()
        assert "Yes" in desc
        assert "Bitcoin" in desc


class TestFreshWalletAlerter:
    """Test fresh wallet alerter."""

    @pytest.mark.asyncio
    async def test_alerter_initialization(self):
        """Test alerter can be initialized."""
        from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter

        mock_session = AsyncMock()
        alerter = FreshWalletAlerter(mock_session, broadcast_alerts=False)

        # Thresholds lowered to detect smaller suspicious trades
        assert alerter.LARGE_TRADE_USD == Decimal("500")
        assert alerter.VERY_LARGE_TRADE_USD == Decimal("2000")
        assert alerter.FRESH_WALLET_HOURS == 336  # 14 days

    def test_trade_size_score(self):
        """Test trade size scoring.

        Thresholds (based on LARGE=500, VERY_LARGE=2000):
        - >= $4000 (VERY_LARGE * 2): 1.0
        - >= $2000 (VERY_LARGE): 0.85
        - >= $1000 (LARGE * 2): 0.7
        - >= $500 (LARGE): 0.5
        - < $500: 0.3
        """
        from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter

        mock_session = AsyncMock()
        alerter = FreshWalletAlerter(mock_session, broadcast_alerts=False)

        # Below threshold
        assert alerter._calculate_trade_size_score(Decimal("300")) == 0.3

        # At LARGE threshold ($500+)
        assert alerter._calculate_trade_size_score(Decimal("500")) == 0.5

        # At LARGE * 2 threshold ($1000+)
        assert alerter._calculate_trade_size_score(Decimal("1000")) == 0.7

        # At VERY_LARGE threshold ($2000+)
        assert alerter._calculate_trade_size_score(Decimal("2000")) == 0.85

        # At VERY_LARGE * 2 threshold ($4000+)
        assert alerter._calculate_trade_size_score(Decimal("5000")) == 1.0

        # Huge trade
        assert alerter._calculate_trade_size_score(Decimal("75000")) == 1.0


class TestNewTraderDetector:
    """Test new trader detector."""
    
    @pytest.mark.asyncio
    async def test_detector_initialization(self):
        """Test detector can be initialized."""
        from polytrader.analytics.new_trader_detector import NewTraderDetector
        
        mock_session = AsyncMock()
        
        detector = NewTraderDetector(
            session=mock_session,
            poll_interval_seconds=30,
            min_trade_size_usd=Decimal("500"),
        )
        
        assert detector.poll_interval == 30
        assert detector.min_trade_size == Decimal("500")
        assert len(detector.known_addresses) == 0
    
    def test_detected_trade_dataclass(self):
        """Test DetectedTrade dataclass."""
        from polytrader.analytics.new_trader_detector import DetectedTrade
        
        trade = DetectedTrade(
            tx_hash="0x" + "a" * 64,
            trader_address="0x" + "1" * 40,
            market_id="market_123",
            outcome_id="outcome_456",
            side="buy",
            size_usd=Decimal("10000"),
            price=0.65,
            timestamp=datetime.now(timezone.utc),
        )
        
        assert trade.side == "buy"
        assert trade.size_usd == Decimal("10000")
    
    def test_new_trader_candidate_dataclass(self):
        """Test NewTraderCandidate dataclass."""
        from polytrader.analytics.new_trader_detector import NewTraderCandidate, DetectedTrade
        
        # Create a discovery trade first
        discovery_trade = DetectedTrade(
            tx_hash="0x" + "a" * 64,
            trader_address="0x" + "1" * 40,
            market_id="market_1",
            outcome_id="outcome_1",
            side="buy",
            size_usd=Decimal("20000"),
            price=0.65,
            timestamp=datetime.now(timezone.utc),
        )
        
        candidate = NewTraderCandidate(
            address="0x" + "1" * 40,
            discovered_at=datetime.now(timezone.utc),
            discovery_trade=discovery_trade,
            trade_count=3,
            total_volume=Decimal("50000"),
            markets_traded={"market_1", "market_2"},
        )
        
        assert candidate.trade_count == 3
        assert len(candidate.markets_traded) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
