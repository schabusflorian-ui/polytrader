"""
Tests for Portfolio State Machine.

Tests the deterministic state machine for position lifecycle management.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.analytics.regime.portfolio_state_machine import (
    PortfolioStateMachine,
    PositionState,
    PositionContext,
    TransitionTrigger,
    StateTransition,
    StateConfig,
    create_standard_state_machine,
)


class TestPositionState:
    """Tests for PositionState enum."""

    def test_all_states_defined(self):
        """Verify all expected states are defined."""
        expected = [
            "evaluating", "entry", "building", "at_target",
            "reducing", "exit", "closed", "stopped"
        ]
        
        for state_value in expected:
            assert any(s.value == state_value for s in PositionState)


class TestTransitionTrigger:
    """Tests for TransitionTrigger enum."""

    def test_entry_triggers_defined(self):
        """Verify entry-related triggers."""
        assert TransitionTrigger.SIGNAL_CONFIRMED
        assert TransitionTrigger.ENTRY_FILLED

    def test_exit_triggers_defined(self):
        """Verify exit-related triggers."""
        assert TransitionTrigger.TAKE_PROFIT
        assert TransitionTrigger.STOP_LOSS
        assert TransitionTrigger.TIME_EXIT
        assert TransitionTrigger.SIGNAL_REVERSED


class TestPositionContext:
    """Tests for PositionContext dataclass."""

    @pytest.fixture
    def context(self):
        """Create sample context."""
        return PositionContext(
            market_id="test-market",
            position_id="pos-123",
            current_state=PositionState.AT_TARGET,
            state_entered_at=datetime.now(timezone.utc) - timedelta(hours=5),
            side="yes",
            current_size=Decimal("100"),
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.65"),
            unrealized_pnl=Decimal("15"),
            realized_pnl=Decimal("0"),
        )

    def test_time_in_state_hours(self, context):
        """Test time in state calculation."""
        assert context.time_in_state_hours >= 4.9  # Approximately 5 hours

    def test_fill_percentage_at_target(self, context):
        """Test fill percentage when at target."""
        assert context.fill_percentage == 1.0

    def test_fill_percentage_partial(self):
        """Test fill percentage when partially filled."""
        ctx = PositionContext(
            market_id="test-market",
            position_id="pos-123",
            current_state=PositionState.BUILDING,
            state_entered_at=datetime.now(timezone.utc),
            side="yes",
            current_size=Decimal("50"),
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.55"),
            unrealized_pnl=Decimal("2.5"),
            realized_pnl=Decimal("0"),
        )
        assert ctx.fill_percentage == 0.5

    def test_is_profitable(self, context):
        """Test profitability check."""
        assert context.is_profitable is True
        
        context.unrealized_pnl = Decimal("-5")
        assert context.is_profitable is False


class TestPortfolioStateMachine:
    """Tests for PortfolioStateMachine."""

    @pytest.fixture
    def sm(self):
        """Create state machine."""
        return PortfolioStateMachine()

    def test_initialization(self, sm):
        """Test state machine initialization."""
        assert len(sm.state_configs) == len(PositionState)
        assert len(sm._positions) == 0

    def test_create_position(self, sm):
        """Test position creation."""
        ctx = sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            entry_reason="Signal detected",
        )
        
        assert ctx.current_state == PositionState.EVALUATING
        assert ctx.market_id == "test-market"
        assert ctx.position_id == "pos-123"
        assert ctx.side == "yes"
        assert ctx.target_size == Decimal("100")
        assert "pos-123" in sm._positions

    def test_transition_evaluating_to_entry(self, sm):
        """Test transition from EVALUATING to ENTRY."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.SIGNAL_CONFIRMED,
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.ENTRY

    def test_transition_entry_to_building(self, sm):
        """Test transition from ENTRY to BUILDING."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        # EVALUATING -> ENTRY
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        
        # ENTRY -> BUILDING
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.ENTRY_FILLED,
            current_size=Decimal("50"),
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.BUILDING
        assert ctx.current_size == Decimal("50")

    def test_transition_building_to_at_target(self, sm):
        """Test transition from BUILDING to AT_TARGET."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-123", TransitionTrigger.ENTRY_FILLED, current_size=Decimal("50"))
        
        # BUILDING -> AT_TARGET
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.TARGET_REACHED,
            current_size=Decimal("100"),
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.AT_TARGET
        assert ctx.current_size == Decimal("100")

    def test_transition_at_target_to_exit(self, sm):
        """Test transition from AT_TARGET to EXIT."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-123", TransitionTrigger.ENTRY_FILLED, current_size=Decimal("50"))
        sm.transition("pos-123", TransitionTrigger.TARGET_REACHED, current_size=Decimal("100"))
        
        # AT_TARGET -> EXIT
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.TIME_EXIT,
            notes="Resolution approaching",
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.EXIT
        assert "Resolution approaching" in ctx.notes[-1]

    def test_transition_exit_to_closed(self, sm):
        """Test transition from EXIT to CLOSED."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-123", TransitionTrigger.ENTRY_FILLED, current_size=Decimal("50"))
        sm.transition("pos-123", TransitionTrigger.TARGET_REACHED, current_size=Decimal("100"))
        sm.transition("pos-123", TransitionTrigger.TIME_EXIT)
        
        # EXIT -> CLOSED
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.ORDER_FILLED,
            current_size=Decimal("0"),
            realized_pnl=Decimal("20"),
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.CLOSED
        assert ctx.current_size == Decimal("0")
        assert ctx.realized_pnl == Decimal("20")

    def test_invalid_transition_rejected(self, sm):
        """Test that invalid transitions are rejected."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        # Try to go directly to CLOSED (not allowed from EVALUATING)
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.ORDER_FILLED,
            target_state=PositionState.AT_TARGET,  # Invalid
        )
        
        assert ctx is None

    def test_stop_loss_path(self, sm):
        """Test stop loss transition path."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            stop_loss_price=Decimal("0.40"),
        )
        
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-123", TransitionTrigger.ENTRY_FILLED, current_size=Decimal("100"))
        sm.transition("pos-123", TransitionTrigger.TARGET_REACHED)
        
        # Stop loss triggered
        ctx = sm.transition(
            position_id="pos-123",
            trigger=TransitionTrigger.STOP_LOSS,
        )
        
        assert ctx is not None
        assert ctx.current_state == PositionState.STOPPED

    def test_get_position(self, sm):
        """Test position retrieval."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        ctx = sm.get_position("pos-123")
        assert ctx is not None
        assert ctx.position_id == "pos-123"
        
        ctx = sm.get_position("nonexistent")
        assert ctx is None

    def test_get_positions_by_state(self, sm):
        """Test filtering positions by state."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-1",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        sm.create_position(
            market_id="test-market",
            position_id="pos-2",
            side="no",
            target_size=Decimal("50"),
            entry_price=Decimal("0.50"),
        )
        
        # Both should be in EVALUATING
        positions = sm.get_positions_by_state(PositionState.EVALUATING)
        assert len(positions) == 2
        
        # Transition one to ENTRY
        sm.transition("pos-1", TransitionTrigger.SIGNAL_CONFIRMED)
        
        evaluating = sm.get_positions_by_state(PositionState.EVALUATING)
        entry = sm.get_positions_by_state(PositionState.ENTRY)
        
        assert len(evaluating) == 1
        assert len(entry) == 1

    def test_get_active_positions(self, sm):
        """Test getting active (non-closed) positions."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-1",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        sm.create_position(
            market_id="test-market",
            position_id="pos-2",
            side="no",
            target_size=Decimal("50"),
            entry_price=Decimal("0.50"),
        )
        
        active = sm.get_active_positions()
        assert len(active) == 2
        
        # Close one position (go through full lifecycle)
        sm.transition("pos-1", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-1", TransitionTrigger.ORDER_REJECTED)  # Failed entry
        
        active = sm.get_active_positions()
        assert len(active) == 1

    def test_get_transition_history(self, sm):
        """Test transition history tracking."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        sm.transition("pos-123", TransitionTrigger.SIGNAL_CONFIRMED)
        sm.transition("pos-123", TransitionTrigger.ENTRY_FILLED, current_size=Decimal("50"))
        
        history = sm.get_transition_history("pos-123")
        
        assert len(history) == 2
        assert history[0].from_state == PositionState.EVALUATING
        assert history[0].to_state == PositionState.ENTRY
        assert history[1].from_state == PositionState.ENTRY
        assert history[1].to_state == PositionState.BUILDING

    def test_get_allowed_transitions(self, sm):
        """Test getting allowed transitions."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        allowed = sm.get_allowed_transitions("pos-123")
        
        # From EVALUATING, can go to ENTRY or CLOSED
        states = [s for s, _ in allowed]
        assert PositionState.ENTRY in states
        assert PositionState.CLOSED in states

    def test_check_state_timeout(self, sm):
        """Test state timeout detection."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        # No timeout initially
        warning = sm.check_state_timeout("pos-123")
        assert warning is None
        
        # Manually set state time to past max
        ctx = sm._positions["pos-123"]
        ctx.state_entered_at = datetime.now(timezone.utc) - timedelta(hours=30)
        
        # Should now have timeout warning
        warning = sm.check_state_timeout("pos-123")
        assert warning is not None
        assert "pos-123" in warning

    def test_generate_status_report(self, sm):
        """Test status report generation."""
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
            entry_reason="Test entry",
        )
        
        report = sm.generate_status_report("pos-123")
        
        assert report["position_id"] == "pos-123"
        assert report["market_id"] == "test-market"
        assert report["side"] == "yes"
        assert report["current_state"] == "evaluating"
        assert report["entry_reason"] == "Test entry"
        assert "allowed_next_states" in report

    def test_action_handler_registration(self, sm):
        """Test action handler registration and execution."""
        actions_executed = []
        
        def mock_handler(ctx: PositionContext):
            actions_executed.append(f"handler_for_{ctx.position_id}")
        
        sm.register_action_handler("calculate_target_size", mock_handler)
        
        sm.create_position(
            market_id="test-market",
            position_id="pos-123",
            side="yes",
            target_size=Decimal("100"),
            entry_price=Decimal("0.50"),
        )
        
        # Handler should have been called during create_position
        assert "handler_for_pos-123" in actions_executed


class TestCreateStandardStateMachine:
    """Tests for factory function."""

    def test_creates_default_machine(self):
        """Test factory creates default machine."""
        sm = create_standard_state_machine()
        
        assert isinstance(sm, PortfolioStateMachine)
        assert len(sm.state_configs) == len(PositionState)


class TestStateConfig:
    """Tests for StateConfig dataclass."""

    def test_default_values(self):
        """Test default values."""
        config = StateConfig(
            state=PositionState.AT_TARGET,
            allowed_transitions={PositionState.EXIT},
        )
        
        assert config.entry_actions == []
        assert config.monitor_actions == []
        assert config.max_duration_hours is None
        assert config.risk_controls == []
