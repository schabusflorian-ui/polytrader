"""
Unit tests for PolymarketRiskManager.

- M-007: adjusted_risk scope (undefined when kelly_fraction provided).
- M-008: time_to_close / 3600 TypeError (timedelta vs float seconds).
- M-013: position calculation accounts for order side (BUY add, SELL subtract).
- M-014: validate_order does not mutate order; returns (True, adjusted_quantity).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.core.models import Order, Position
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.core.types import OrderSide, OrderType
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def _make_market() -> Market:
    """Minimal market for position size tests."""
    return Market(
        id="test_market_1",
        question="Test?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        liquidity=Decimal("10000"),
    )


@patch("polytrader.core.config.get_settings")
def test_calculate_position_size_with_kelly_fraction_no_adjusted_risk(mock_get_settings: MagicMock) -> None:
    """Kelly path must set position_size without ever referencing adjusted_risk (M-007 regression)."""
    mock_settings = MagicMock()
    mock_settings.risk_per_trade = Decimal("0.02")
    mock_settings.max_position_size_pct = Decimal("0.10")
    mock_settings.max_position_size = None
    mock_settings.drawdown_protection_enabled = False
    mock_get_settings.return_value = mock_settings

    manager = PolymarketRiskManager(database=None)
    market = _make_market()

    # This path would raise NameError if adjusted_risk were used after the if/else
    result = manager.calculate_position_size(
        signal_strength=0.8,
        account_equity=Decimal("10000"),
        market=market,
        outcome_id="outcome1",
        entry_price=Decimal("0.55"),
        kelly_fraction=0.25,
    )

    assert result >= Decimal("0")
    assert result == Decimal("10000") * Decimal("0.25") * Decimal("0.5")  # fractional_kelly = 0.25 * 0.5
    mock_get_settings.assert_called()


@patch("polytrader.core.config.get_settings")
def test_calculate_position_size_legacy_path_uses_adjusted_risk(mock_get_settings: MagicMock) -> None:
    """Legacy path (no kelly_fraction) uses adjusted_risk and returns valid size."""
    mock_settings = MagicMock()
    mock_settings.risk_per_trade = Decimal("0.02")
    mock_settings.max_position_size_pct = Decimal("0.10")
    mock_settings.max_position_size = None
    mock_settings.drawdown_protection_enabled = False
    mock_get_settings.return_value = mock_settings

    manager = PolymarketRiskManager(database=None)
    market = _make_market()

    result = manager.calculate_position_size(
        signal_strength=0.8,
        account_equity=Decimal("10000"),
        market=market,
        outcome_id="outcome1",
        entry_price=Decimal("0.55"),
        kelly_fraction=None,
    )

    assert result >= Decimal("0")
    # base_risk = 10000 * 0.02 = 200; adjusted_risk = 200 * 0.8 = 160; position_size = 160 / 0.55
    assert result <= Decimal("500")
    mock_get_settings.assert_called()


@patch("polytrader.core.config.get_settings")
def test_calculate_position_size_legacy_with_edge(mock_get_settings: MagicMock) -> None:
    """Legacy path with edge uses adjusted_risk (edge multiplier) and returns valid size."""
    mock_settings = MagicMock()
    mock_settings.risk_per_trade = Decimal("0.02")
    mock_settings.max_position_size_pct = Decimal("0.10")
    mock_settings.max_position_size = None
    mock_settings.drawdown_protection_enabled = False
    mock_get_settings.return_value = mock_settings

    manager = PolymarketRiskManager(database=None)
    market = _make_market()

    result = manager.calculate_position_size(
        signal_strength=0.5,
        account_equity=Decimal("10000"),
        market=market,
        outcome_id="outcome1",
        entry_price=Decimal("0.60"),
        edge=0.1,
        kelly_fraction=None,
    )

    assert result >= Decimal("0")
    assert result <= Decimal("500")
    mock_get_settings.assert_called()


# -----------------------------------------------------------------------------
# M-008: time_to_close / 3600 TypeError (normalize timedelta to seconds)
# -----------------------------------------------------------------------------


class TestCheckTimeDecayRisk:
    """Tests for check_time_decay_risk (time_to_close normalized before / 3600)."""

    def test_reference_time_path_acceptable_hours(self):
        """With reference_time and end_date, time_to_close is seconds (float); > 1 hour is OK."""
        manager = PolymarketRiskManager()
        now = _utc(2026, 2, 22, 12, 0, 0)
        end_date = now + timedelta(hours=2)
        market = Market(
            id="m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("1000"),
            end_date=end_date,
        )
        assert manager.check_time_decay_risk(market, reference_time=now) is True

    def test_reference_time_path_too_close_raises(self):
        """With reference_time and end_date, < 1 hour raises RiskLimitExceededError."""
        manager = PolymarketRiskManager()
        now = _utc(2026, 2, 22, 12, 0, 0)
        end_date = now + timedelta(minutes=30)
        market = Market(
            id="m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("1000"),
            end_date=end_date,
        )
        with pytest.raises(RiskLimitExceededError) as exc_info:
            manager.check_time_decay_risk(market, reference_time=now)
        assert "time decay risk" in str(exc_info.value).lower()

    def test_time_until_close_returns_float_seconds(self):
        """When market.time_until_close() returns float (seconds), no TypeError."""
        manager = PolymarketRiskManager()
        far_future = datetime(2026, 3, 1, 12, 0, 0)  # naive UTC to match model's utcnow()
        market = Market(
            id="m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("1000"),
            end_date=far_future,
        )
        assert manager.check_time_decay_risk(market) is True

    def test_time_until_close_returns_timedelta_no_type_error(self):
        """When time_until_close() returns timedelta (e.g. alternate impl), normalize via total_seconds()."""
        manager = PolymarketRiskManager()
        market = MagicMock(spec=Market)
        market.end_date = _utc(2026, 3, 1, 12, 0, 0)
        market.time_until_close.return_value = timedelta(hours=2)
        market.is_resolved.return_value = False
        assert manager.check_time_decay_risk(market) is True

    def test_time_until_close_returns_timedelta_too_close_raises(self):
        """When time_until_close() returns timedelta < 1 hour, raises RiskLimitExceededError."""
        manager = PolymarketRiskManager()
        market = MagicMock(spec=Market)
        market.id = "test_market"
        market.end_date = None
        market.time_until_close.return_value = timedelta(minutes=30)
        market.is_resolved.return_value = False
        with pytest.raises(RiskLimitExceededError) as exc_info:
            manager.check_time_decay_risk(market)
        assert "time decay risk" in str(exc_info.value).lower()

    def test_none_time_to_close_acceptable(self):
        """When time_to_close is None (no end_date or resolved), return True."""
        manager = PolymarketRiskManager()
        market = Market(
            id="m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            liquidity=Decimal("1000"),
            end_date=None,
        )
        assert manager.check_time_decay_risk(market) is True


# -----------------------------------------------------------------------------
# M-013: validate_order position calculation accounts for order side (BUY add, SELL subtract)
# -----------------------------------------------------------------------------


def _make_order(
    side: OrderSide,
    quantity: Decimal,
    market_id: str = "test_market_1",
    outcome_id: str = "outcome1",
) -> Order:
    """Minimal order for validate_order tests."""
    return Order(
        market_id=market_id,
        outcome_id=outcome_id,
        side=side,
        order_type=OrderType.MARKET,
        quantity=quantity,
    )


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_buy_no_current_position(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-013: BUY with no current position -> check_position_limits called with new_position_size=order.quantity."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=False,
    )
    mock_repo = MagicMock()
    mock_repo.get.return_value = None
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    market = _make_market()
    order = _make_order(OrderSide.BUY, Decimal("100"))

    valid, adj = manager.validate_order(order, market)

    assert valid is True
    assert adj is None
    mock_check_limits.assert_called_once()
    call_kw = mock_check_limits.call_args
    assert call_kw[0][2] == Decimal("100")  # new_position_size


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_buy_with_current_position(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-013: BUY with current position -> new_position_size = current + order.quantity."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=False,
    )
    current = Position(market_id="test_market_1", outcome_id="outcome1", quantity=Decimal("50"))
    mock_repo = MagicMock()
    mock_repo.get.return_value = current
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    market = _make_market()
    order = _make_order(OrderSide.BUY, Decimal("30"))

    valid, _ = manager.validate_order(order, market)

    assert valid is True
    mock_check_limits.assert_called_once()
    assert mock_check_limits.call_args[0][2] == Decimal("80")  # 50 + 30


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_sell_no_current_position(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-013: SELL with no current position -> new_position_size = -order.quantity."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=False,
    )
    mock_repo = MagicMock()
    mock_repo.get.return_value = None
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    market = _make_market()
    order = _make_order(OrderSide.SELL, Decimal("20"))

    valid, _ = manager.validate_order(order, market)

    assert valid is True
    mock_check_limits.assert_called_once()
    assert mock_check_limits.call_args[0][2] == Decimal("-20")


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_sell_with_current_position(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-013: SELL with current position -> new_position_size = current - order.quantity."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=False,
    )
    current = Position(market_id="test_market_1", outcome_id="outcome1", quantity=Decimal("100"))
    mock_repo = MagicMock()
    mock_repo.get.return_value = current
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    market = _make_market()
    order = _make_order(OrderSide.SELL, Decimal("30"))

    valid, _ = manager.validate_order(order, market)

    assert valid is True
    mock_check_limits.assert_called_once()
    assert mock_check_limits.call_args[0][2] == Decimal("70")  # 100 - 30


# -----------------------------------------------------------------------------
# M-014: validate_order does not mutate order; returns (True, adjusted_quantity)
# -----------------------------------------------------------------------------


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_drawdown_reduces_size_no_mutation(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-014: When drawdown reduces size, validate_order returns adjusted_quantity and does not mutate order."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=True,
    )
    mock_repo = MagicMock()
    mock_repo.get.return_value = None
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    manager.drawdown_protection.should_allow_new_positions = MagicMock(return_value=True)
    manager.drawdown_protection.should_reduce_positions = MagicMock(return_value=True)
    manager.drawdown_protection.get_position_size_multiplier = MagicMock(return_value=0.5)
    manager.drawdown_protection.update_equity = MagicMock(
        return_value=MagicMock(current_drawdown=0.1, status=MagicMock(value="warning"))
    )

    market = _make_market()
    order = _make_order(OrderSide.BUY, Decimal("100"))

    valid, adjusted_quantity = manager.validate_order(order, market, current_equity=Decimal("10000"))

    assert valid is True
    assert adjusted_quantity == Decimal("50")
    assert order.quantity == Decimal("100")


@patch("polytrader.core.config.get_settings")
@patch("polytrader.risk.polymarket.risk_manager.PositionRepository")
@patch.object(PolymarketRiskManager, "check_position_limits")
def test_validate_order_no_drawdown_adjusted_quantity_none(
    mock_check_limits: MagicMock,
    mock_repo_class: MagicMock,
    mock_get_settings: MagicMock,
) -> None:
    """M-014: When drawdown does not reduce size, validate_order returns (True, None); order unchanged."""
    mock_get_settings.return_value = MagicMock(
        max_position_size=None,
        drawdown_protection_enabled=True,
    )
    mock_repo = MagicMock()
    mock_repo.get.return_value = None
    mock_repo_class.return_value = mock_repo

    mock_db = MagicMock()
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = []
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_session
    mock_cm.__exit__.return_value = False
    mock_db.session.return_value = mock_cm

    manager = PolymarketRiskManager(database=mock_db)
    manager.drawdown_protection.should_allow_new_positions = MagicMock(return_value=True)
    manager.drawdown_protection.should_reduce_positions = MagicMock(return_value=False)

    market = _make_market()
    order = _make_order(OrderSide.BUY, Decimal("100"))

    valid, adjusted_quantity = manager.validate_order(order, market, current_equity=Decimal("10000"))

    assert valid is True
    assert adjusted_quantity is None
    assert order.quantity == Decimal("100")
