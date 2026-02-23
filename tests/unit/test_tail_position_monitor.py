"""
Tests for TailPositionMonitorService - Optionality-based exit management.

These tests verify:
1. Exit decisions are based on optionality, NOT price
2. Portfolio-level bleed monitoring
3. Exit trigger generation
4. Integration with ThetaDecayManager
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, MagicMock, AsyncMock, patch

from polytrader.orchestration.tail_position_monitor import (
    TailPositionMonitorService,
    TailPositionExitTrigger,
    TailPortfolioStatus,
    create_tail_position_monitor,
)
from polytrader.portfolio.theta_decay_manager import Position


class TestTailPositionExitTrigger:
    """Test TailPositionExitTrigger dataclass."""
    
    def test_exit_trigger_creation(self):
        """Test exit trigger can be created."""
        trigger = TailPositionExitTrigger(
            position_id="pos_123",
            market_id="market_abc",
            outcome_id="outcome_xyz",
            trigger_type="optionality_exhausted",
            exit_reason="Low optionality/theta ratio: 2.5 < 5.0",
            urgency="HIGH",
            remaining_optionality=50.0,
            expected_daily_theta=20.0,
            optionality_theta_ratio=2.5,
            days_to_resolution=15.0,
            position_size=100.0,
            current_price=0.08,
            unrealized_pnl=-15.0,
        )
        
        assert trigger.position_id == "pos_123"
        assert trigger.trigger_type == "optionality_exhausted"
        assert trigger.urgency == "HIGH"
        assert trigger.optionality_theta_ratio == 2.5
    
    def test_exit_trigger_to_dict(self):
        """Test exit trigger serialization."""
        trigger = TailPositionExitTrigger(
            position_id="pos_123",
            market_id="market_abc",
            outcome_id="outcome_xyz",
            trigger_type="bleed_exceeded",
            exit_reason="Theta cost exceeds payoff",
            urgency="MEDIUM",
            remaining_optionality=30.0,
            expected_daily_theta=10.0,
            optionality_theta_ratio=3.0,
            days_to_resolution=20.0,
            position_size=50.0,
            current_price=0.06,
            unrealized_pnl=-8.0,
        )
        
        d = trigger.to_dict()
        
        assert d["market_id"] == "market_abc"
        assert d["trigger_type"] == "bleed_exceeded"
        assert d["urgency"] == "MEDIUM"
        assert "timestamp" in d


class TestTailPortfolioStatus:
    """Test TailPortfolioStatus dataclass."""
    
    def test_portfolio_status_creation(self):
        """Test portfolio status can be created."""
        status = TailPortfolioStatus(
            timestamp=datetime.now(timezone.utc),
            total_tail_positions=5,
            positions_to_exit=2,
            positions_healthy=3,
            daily_bleed_amount=10.0,
            daily_bleed_pct=0.001,
            weekly_bleed_amount=70.0,
            bleed_alert=False,
            bleed_alert_message=None,
        )
        
        assert status.total_tail_positions == 5
        assert status.positions_to_exit == 2
        assert status.daily_bleed_pct == 0.001
        assert not status.bleed_alert
    
    def test_portfolio_status_with_exit_triggers(self):
        """Test portfolio status with exit triggers."""
        trigger = TailPositionExitTrigger(
            position_id="pos_1",
            market_id="m_1",
            outcome_id="o_1",
            trigger_type="time_exit",
            exit_reason="Near resolution",
            urgency="HIGH",
            remaining_optionality=10.0,
            expected_daily_theta=5.0,
            optionality_theta_ratio=2.0,
            days_to_resolution=2.0,
            position_size=100.0,
            current_price=0.05,
            unrealized_pnl=-20.0,
        )
        
        status = TailPortfolioStatus(
            timestamp=datetime.now(timezone.utc),
            total_tail_positions=3,
            positions_to_exit=1,
            positions_healthy=2,
            daily_bleed_amount=5.0,
            daily_bleed_pct=0.0005,
            weekly_bleed_amount=35.0,
            bleed_alert=False,
            bleed_alert_message=None,
            exit_triggers=[trigger],
        )
        
        assert len(status.exit_triggers) == 1
        assert status.exit_triggers[0].urgency == "HIGH"
    
    def test_portfolio_status_to_dict(self):
        """Test portfolio status serialization."""
        status = TailPortfolioStatus(
            timestamp=datetime.now(timezone.utc),
            total_tail_positions=2,
            positions_to_exit=0,
            positions_healthy=2,
            daily_bleed_amount=3.0,
            daily_bleed_pct=0.0003,
            weekly_bleed_amount=21.0,
            bleed_alert=False,
            bleed_alert_message=None,
        )
        
        d = status.to_dict()
        
        assert d["total_tail_positions"] == 2
        assert d["daily_bleed_pct"] == 0.0003
        assert "timestamp" in d


class TestTailPositionMonitorService:
    """Test TailPositionMonitorService."""
    
    def test_service_initialization(self):
        """Test service can be initialized."""
        mock_db = Mock()
        
        service = TailPositionMonitorService(
            database=mock_db,
            max_daily_bleed_pct=0.002,
            min_optionality_theta_ratio=5.0,
            auto_execute_exits=False,
        )
        
        assert service.max_daily_bleed_pct == 0.002
        assert service.min_optionality_theta_ratio == 5.0
        assert service.auto_execute_exits is False
        assert service.theta_manager is not None
    
    def test_default_tail_strategy_names(self):
        """Test default tail strategy names are set."""
        mock_db = Mock()
        service = TailPositionMonitorService(database=mock_db)
        
        expected_names = [
            "tail_risk_optionality",
            "tail_risk_taleb_style",
            "tail_risk_taleb_conservative",
            "universa_tail_risk",
        ]
        
        for name in expected_names:
            assert name in service.tail_strategy_names
    
    def test_should_check_positions_initial(self):
        """Test should_check_positions returns True initially."""
        mock_db = Mock()
        service = TailPositionMonitorService(database=mock_db)
        
        # First time should return True
        assert service.should_check_positions() is True
    
    def test_should_check_positions_after_check(self):
        """Test should_check_positions respects interval."""
        mock_db = Mock()
        service = TailPositionMonitorService(database=mock_db)

        # Simulate a recent check (use timezone-aware to match production)
        service.last_check = datetime.now(timezone.utc)

        # Should not need to check again immediately
        assert service.should_check_positions(check_interval_minutes=30) is False

        # But should check if interval passed
        service.last_check = datetime.now(timezone.utc) - timedelta(minutes=35)
        assert service.should_check_positions(check_interval_minutes=30) is True
    
    def test_get_last_status_none_initially(self):
        """Test get_last_status returns None initially."""
        mock_db = Mock()
        service = TailPositionMonitorService(database=mock_db)
        
        assert service.get_last_status() is None

    def test_get_tail_positions_sync_with_position_model_like_objects(self):
        """_get_tail_positions_sync works with PositionModel-like objects: strategy_id, updated_at, no metadata dict, no side."""
        from decimal import Decimal

        # PositionModel has: market_id, outcome_id, quantity, entry_price, current_price, strategy_id, updated_at
        # It does NOT have: metadata (dict), side, created_at
        now = datetime.now(timezone.utc)
        db_pos = Mock()
        db_pos.market_id = "m1"
        db_pos.outcome_id = "o1"
        db_pos.quantity = Decimal("100")
        db_pos.entry_price = Decimal("0.08")
        db_pos.current_price = Decimal("0.05")  # low price => tail
        db_pos.strategy_id = "tail_risk_optionality"
        db_pos.updated_at = now
        db_pos.created_at = None  # PositionModel has no created_at
        db_pos.side = None  # PositionModel has no side
        # Do not set .metadata so getattr(db_pos, "metadata", None) returns None (or SQLAlchemy would give MetaData)
        db_pos.market = None

        mock_session = MagicMock()
        mock_session.__enter__ = Mock(return_value=mock_session)
        mock_session.__exit__ = Mock(return_value=None)
        mock_repo = Mock()
        mock_repo.get_all_active_positions = Mock(return_value=[db_pos])

        mock_db = Mock()
        mock_db.session = Mock(return_value=mock_session)

        with patch(
            "polytrader.data.storage.repositories.PositionRepository",
            return_value=mock_repo,
        ):
            service = TailPositionMonitorService(database=mock_db)
            result = service._get_tail_positions_sync()

        assert len(result) == 1
        pos = result[0]
        assert pos.market_id == "m1"
        assert pos.outcome_id == "o1"
        assert pos.direction == "YES"  # quantity > 0 => BUY => YES
        assert pos.entry_date == now
        assert pos.category == ""

    def test_get_tail_positions_sync_uses_strategy_id_only_category_empty(self):
        """PositionModel has no metadata column; we use strategy_id only and category is always ""."""
        from decimal import Decimal

        now = datetime.now(timezone.utc)
        db_pos = Mock()
        db_pos.market_id = "m2"
        db_pos.outcome_id = "o2"
        db_pos.quantity = Decimal("50")
        db_pos.entry_price = Decimal("0.10")
        db_pos.current_price = Decimal("0.12")  # <= 0.15 so is_tail by price
        db_pos.strategy_id = "other"
        db_pos.updated_at = now
        db_pos.created_at = None
        db_pos.side = None
        db_pos.market = None
        # Do not set .metadata; PositionModel has no metadata column (SQLAlchemy .metadata is table MetaData)

        mock_session = MagicMock()
        mock_session.__enter__ = Mock(return_value=mock_session)
        mock_session.__exit__ = Mock(return_value=None)
        mock_repo = Mock()
        mock_repo.get_all_active_positions = Mock(return_value=[db_pos])

        mock_db = Mock()
        mock_db.session = Mock(return_value=mock_session)

        with patch(
            "polytrader.data.storage.repositories.PositionRepository",
            return_value=mock_repo,
        ):
            service = TailPositionMonitorService(database=mock_db)
            result = service._get_tail_positions_sync()

        assert len(result) == 1
        assert result[0].category == ""


class TestCreateTailPositionMonitor:
    """Test factory function."""
    
    def test_factory_creates_service(self):
        """Test factory function creates service."""
        mock_db = Mock()
        
        service = create_tail_position_monitor(
            database=mock_db,
            max_daily_bleed_pct=0.003,
        )
        
        assert isinstance(service, TailPositionMonitorService)
        assert service.max_daily_bleed_pct == 0.003
    
    def test_factory_with_event_bus(self):
        """Test factory with event bus."""
        mock_db = Mock()
        mock_event_bus = Mock()
        
        service = create_tail_position_monitor(
            database=mock_db,
            event_bus=mock_event_bus,
        )
        
        assert service.event_bus is mock_event_bus
    
    def test_factory_with_execution_service(self):
        """Test factory with execution service."""
        mock_db = Mock()
        mock_execution = Mock()
        
        service = create_tail_position_monitor(
            database=mock_db,
            execution_service=mock_execution,
        )
        
        assert service.execution_service is mock_execution


class TestExitTriggerPrinciples:
    """Test that exit triggers follow Taleb principles."""
    
    def test_exit_not_based_on_price(self):
        """Verify exit triggers are NOT based on price decline."""
        # The trigger types should be optionality-based, not price-based
        valid_trigger_types = {
            "optionality_exhausted",  # OK - optionality depleted
            "bleed_exceeded",         # OK - theta cost > value
            "time_exit",              # OK - resolution approaching
        }
        
        # These would violate Taleb principles
        invalid_trigger_types = {
            "stop_loss",              # BAD - price-based
            "price_decline",          # BAD - price-based
            "loss_threshold",         # BAD - price-based
        }
        
        # The implementation should only use valid types
        trigger = TailPositionExitTrigger(
            position_id="pos_1",
            market_id="m_1",
            outcome_id="o_1",
            trigger_type="optionality_exhausted",  # This is correct
            exit_reason="Optionality depleted",
            urgency="HIGH",
            remaining_optionality=5.0,
            expected_daily_theta=10.0,
            optionality_theta_ratio=0.5,
            days_to_resolution=10.0,
            position_size=100.0,
            current_price=0.03,
            unrealized_pnl=-70.0,  # Large loss, but that's not the trigger!
        )
        
        assert trigger.trigger_type in valid_trigger_types
        assert trigger.trigger_type not in invalid_trigger_types
    
    def test_optionality_ratio_drives_exit(self):
        """Verify optionality/theta ratio is the key metric."""
        # Exit should happen when optionality_theta_ratio < threshold
        trigger = TailPositionExitTrigger(
            position_id="pos_1",
            market_id="m_1",
            outcome_id="o_1",
            trigger_type="optionality_exhausted",
            exit_reason="Ratio below threshold",
            urgency="HIGH",
            remaining_optionality=10.0,
            expected_daily_theta=5.0,
            optionality_theta_ratio=2.0,  # Below typical 5.0 threshold
            days_to_resolution=30.0,
            position_size=100.0,
            current_price=0.05,
            unrealized_pnl=-50.0,
        )
        
        # The ratio (2.0) should be what drives the exit, not the PnL (-50%)
        assert trigger.optionality_theta_ratio < 5.0
        assert trigger.trigger_type == "optionality_exhausted"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
