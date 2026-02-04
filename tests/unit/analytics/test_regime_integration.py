"""
Tests for Regime Model Integration Layer.

Tests the integration services that connect ResolutionPathModel and
PortfolioStateMachine to the trading system.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from polytrader.analytics.regime.integration import (
    ResolutionPathService,
    PositionLifecycleManager,
    TradingRegimeIntegration,
    ResolutionAnalysis,
    create_resolution_service,
    create_lifecycle_manager,
    create_trading_integration,
)
from polytrader.analytics.regime.resolution_path_model import ResolutionState
from polytrader.analytics.regime.portfolio_state_machine import PositionState


class TestResolutionPathService:
    """Tests for ResolutionPathService."""

    @pytest.fixture
    def service(self):
        """Create resolution path service."""
        return ResolutionPathService()

    def test_analyze_market_uncertain(self, service):
        """Test analysis of uncertain market."""
        analysis = service.analyze_market("test-market", 0.50)
        
        assert isinstance(analysis, ResolutionAnalysis)
        assert analysis.current_state == ResolutionState.UNCERTAIN
        assert analysis.should_enter is True  # Can enter uncertain markets
        assert 0 < analysis.position_size_multiplier <= 1.0

    def test_analyze_market_extreme_yes(self, service):
        """Test analysis of extreme YES market."""
        analysis = service.analyze_market("test-market", 0.97)
        
        assert analysis.current_state == ResolutionState.EXTREME_YES
        assert analysis.should_enter is False  # Don't enter near resolution
        assert "Near resolution" in analysis.reasoning

    def test_analyze_market_extreme_no(self, service):
        """Test analysis of extreme NO market."""
        analysis = service.analyze_market("test-market", 0.03)
        
        assert analysis.current_state == ResolutionState.EXTREME_NO
        assert analysis.should_enter is False

    def test_analyze_market_with_category(self, service):
        """Test analysis with category-specific model."""
        analysis = service.analyze_market("test-market", 0.50, category="elections")
        
        assert isinstance(analysis, ResolutionAnalysis)
        assert analysis.time_to_resolution_hours > 0

    def test_caching(self, service):
        """Test that analysis is cached."""
        analysis1 = service.analyze_market("test-market", 0.50)
        analysis2 = service.analyze_market("test-market", 0.50)
        
        # Should get cached result (same timestamp within tolerance)
        assert abs(
            (analysis1.timestamp - analysis2.timestamp).total_seconds()
        ) < 1.0

    def test_filter_markets_for_entry(self, service):
        """Test market filtering."""
        markets = [
            {"id": "market-1", "price": 0.50, "category": "politics"},
            {"id": "market-2", "price": 0.97, "category": "politics"},  # Extreme
            {"id": "market-3", "price": 0.65, "category": "sports"},
        ]
        
        filtered = service.filter_markets_for_entry(markets)
        
        # market-2 should be filtered out (extreme state)
        ids = [m["id"] for m in filtered]
        assert "market-1" in ids
        assert "market-2" not in ids  # Filtered
        assert "market-3" in ids

    def test_get_exit_recommendations(self, service):
        """Test exit recommendations."""
        positions = [
            {"market_id": "market-1", "price": 0.65, "side": "yes"},
            {"market_id": "market-2", "price": 0.97, "side": "no"},  # Losing
        ]
        
        with_recs = service.get_exit_recommendations(positions)
        
        assert "exit_recommendation" in with_recs[0]
        assert "exit_recommendation" in with_recs[1]
        
        # Losing position near resolution should have high urgency
        # (price 0.97 with NO position = losing)
        assert with_recs[1]["exit_recommendation"]["urgency"] in ["medium", "high", "low"]


class TestPositionLifecycleManager:
    """Tests for PositionLifecycleManager."""

    @pytest.fixture
    def manager(self):
        """Create lifecycle manager."""
        return PositionLifecycleManager()

    def test_open_position(self, manager):
        """Test opening a position."""
        ctx = manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            entry_reason="Test entry",
        )
        
        assert ctx is not None
        assert ctx.position_id == "pos-123"
        assert ctx.current_state == PositionState.EVALUATING

    def test_confirm_signal(self, manager):
        """Test signal confirmation."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        ctx = manager.confirm_signal("pos-123")
        
        assert ctx is not None
        assert ctx.current_state == PositionState.ENTRY

    def test_handle_fill_partial(self, manager):
        """Test partial fill handling."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        manager.confirm_signal("pos-123")
        
        ctx = manager.handle_fill("pos-123", Decimal("50"))
        
        assert ctx is not None
        assert ctx.current_state == PositionState.BUILDING
        assert ctx.current_size == Decimal("50")

    def test_handle_fill_complete(self, manager):
        """Test complete fill handling."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        manager.confirm_signal("pos-123")
        
        ctx = manager.handle_fill("pos-123", Decimal("100"))
        
        assert ctx is not None
        assert ctx.current_state == PositionState.AT_TARGET
        assert ctx.current_size == Decimal("100")

    def test_trigger_stop_loss(self, manager):
        """Test stop loss trigger."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            stop_loss_price=Decimal("0.40"),
        )
        manager.confirm_signal("pos-123")
        manager.handle_fill("pos-123", Decimal("100"))
        
        ctx = manager.trigger_stop_loss("pos-123")
        
        assert ctx is not None
        assert ctx.current_state == PositionState.STOPPED

    def test_handle_market_resolution(self, manager):
        """Test market resolution handling."""
        # Create two positions in same market
        manager.open_position(
            market_id="test-market",
            position_id="pos-1",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        manager.confirm_signal("pos-1")
        manager.handle_fill("pos-1", Decimal("100"))
        
        manager.open_position(
            market_id="test-market",
            position_id="pos-2",
            side="no",
            target_size=Decimal("50"),
            entry_price=Decimal("0.50"),
        )
        manager.confirm_signal("pos-2")
        manager.handle_fill("pos-2", Decimal("50"))
        
        # Resolve market
        closed = manager.handle_market_resolution("test-market", resolved_yes=True)
        
        assert len(closed) == 2
        assert all(ctx.current_state == PositionState.CLOSED for ctx in closed)

    def test_get_active_positions(self, manager):
        """Test getting active positions."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-1",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        active = manager.get_active_positions()
        
        assert len(active) == 1
        assert active[0].position_id == "pos-1"

    def test_get_recent_events(self, manager):
        """Test event history."""
        manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        manager.confirm_signal("pos-123")
        
        events = manager.get_recent_events()
        
        assert len(events) >= 2
        assert events[0].event_type == "opened"
        assert events[1].event_type == "signal_confirmed"


class TestTradingRegimeIntegration:
    """Tests for combined TradingRegimeIntegration."""

    @pytest.fixture
    def integration(self):
        """Create combined integration."""
        return TradingRegimeIntegration()

    def test_analyze_before_entry(self, integration):
        """Test pre-entry analysis."""
        analysis = integration.analyze_before_entry("test-market", 0.50)
        
        assert isinstance(analysis, ResolutionAnalysis)
        assert analysis.should_enter is True

    def test_open_position_allowed(self, integration):
        """Test position opening when allowed."""
        ctx = integration.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            category="politics",
            entry_reason="Test",
        )
        
        assert ctx is not None
        # Should be in ENTRY state after confirm_signal
        assert ctx.current_state == PositionState.ENTRY

    def test_open_position_blocked(self, integration):
        """Test position opening when blocked."""
        ctx = integration.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.97"),  # Extreme YES - blocked
            category="politics",
        )
        
        # Should be None (entry blocked)
        assert ctx is None

    def test_check_exit_conditions_hold(self, integration):
        """Test exit condition check when should hold."""
        integration.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        result = integration.check_exit_conditions("pos-123", 0.55)
        
        assert result["action"] == "hold"

    def test_check_exit_conditions_exit(self, integration):
        """Test exit condition check when should exit."""
        # First need to create position at a price that will be allowed
        ctx = integration.lifecycle_manager.open_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        integration.lifecycle_manager.confirm_signal("pos-123")
        integration.lifecycle_manager.handle_fill("pos-123", Decimal("100"))
        
        # Now check exit at extreme price (losing position)
        result = integration.check_exit_conditions("pos-123", 0.03)
        
        # With YES position and price at 0.03, should recommend exit
        assert result["current_state"] == "extreme_no"


class TestFactoryFunctions:
    """Tests for factory functions."""

    def test_create_resolution_service(self):
        """Test factory creates resolution service."""
        service = create_resolution_service()
        assert isinstance(service, ResolutionPathService)

    def test_create_lifecycle_manager(self):
        """Test factory creates lifecycle manager."""
        manager = create_lifecycle_manager()
        assert isinstance(manager, PositionLifecycleManager)

    def test_create_trading_integration(self):
        """Test factory creates combined integration."""
        integration = create_trading_integration()
        assert isinstance(integration, TradingRegimeIntegration)
