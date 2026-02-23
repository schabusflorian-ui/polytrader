"""Unit tests for Polymarket Execution Service.

Tests order execution, routing, validation, and error handling.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market, OrderbookSnapshot
from polytrader.core.types import OrderSide, OrderStatus, OrderType
from polytrader.core.exceptions import ExecutionError, RiskLimitExceededError
from polytrader.risk.polymarket.risk_enforcer import RiskValidationResult


@pytest.fixture
def mock_database():
    """Create mock database."""
    db = MagicMock()
    session_mock = MagicMock()
    db.session.return_value.__enter__.return_value = session_mock
    db.session.return_value.__exit__.return_value = None
    return db


@pytest.fixture
def mock_settings_paper():
    """Mock settings with paper trading enabled."""
    settings = MagicMock()
    settings.paper_trading = True
    return settings


@pytest.fixture
def mock_paper_service():
    """Mock paper execution service."""
    return MagicMock()


@pytest.fixture
def sample_order():
    """Create sample order."""
    return Order(
        id="order_123",
        market_id="market_abc",
        outcome_id="outcome_yes",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("100"),
        status=OrderStatus.PENDING,
    )


@pytest.fixture
def sample_market():
    """Create sample market."""
    return Market(
        id="market_abc",
        question="Will test pass?",
        category="Testing",
        end_date=datetime.now(timezone.utc),
        status="open",
        volume=Decimal("10000"),
        liquidity=Decimal("5000"),
    )


@pytest.fixture
def sample_orderbook():
    """Create sample orderbook."""
    return OrderbookSnapshot(
        market_id="market_abc",
        outcome_id="outcome_yes",
        timestamp=datetime.now(timezone.utc),
        best_bid_price=Decimal("0.48"),
        best_ask_price=Decimal("0.52"),
        midpoint=Decimal("0.50"),
        spread_bps=400,
    )


class TestPaperTradingMode:
    """Test execution service in paper trading mode."""

    def test_uses_paper_service(self, mock_database, mock_paper_service, mock_settings_paper, sample_order, sample_market, sample_orderbook):
        """Test that paper service is used when paper trading is enabled."""
        with patch('polytrader.execution.polymarket.execution_service.get_settings', return_value=mock_settings_paper):
            with patch('polytrader.execution.polymarket.execution_service.AccountService'):
                with patch('polytrader.execution.polymarket.execution_service.get_slippage_tracker'):
                    with patch('polytrader.execution.polymarket.execution_service.get_latency_tracker'):
                        with patch('polytrader.execution.polymarket.execution_service.get_execution_quality_tracker'):
                            with patch('polytrader.execution.polymarket.execution_service.get_idempotency_manager'):
                                with patch('polytrader.execution.polymarket.execution_service.RiskEnforcer') as mock_risk_enforcer:
                                    mock_risk_enforcer.return_value.validate_order.return_value = RiskValidationResult(
                                        approved=True, reason="Approved", warnings=[], severity="INFO"
                                    )

                                    service = PolymarketExecutionService(
                                        database=mock_database,
                                        paper_service=mock_paper_service,
                                        enable_enhanced_validation=False,  # Skip async validation path
                                    )

                                    filled_order = sample_order
                                    filled_order.status = OrderStatus.FILLED
                                    mock_paper_service.execute_order.return_value = filled_order

                                    result = service.execute_order(sample_order, sample_market, sample_orderbook)

                                    assert mock_paper_service.execute_order.called
                                    assert result.status == OrderStatus.FILLED


class TestRiskValidation:
    """Test risk validation."""

    def test_order_blocked_by_risk(self, mock_database, mock_paper_service, mock_settings_paper, sample_order, sample_market):
        """Test orders blocked by risk validation."""
        with patch('polytrader.execution.polymarket.execution_service.get_settings', return_value=mock_settings_paper):
            with patch('polytrader.execution.polymarket.execution_service.AccountService'):
                with patch('polytrader.execution.polymarket.execution_service.get_slippage_tracker'):
                    with patch('polytrader.execution.polymarket.execution_service.get_latency_tracker'):
                        with patch('polytrader.execution.polymarket.execution_service.get_execution_quality_tracker'):
                            with patch('polytrader.execution.polymarket.execution_service.get_idempotency_manager'):
                                with patch('polytrader.execution.polymarket.execution_service.RiskEnforcer') as mock_risk_enforcer:
                                    with patch('polytrader.execution.polymarket.execution_service.get_risk_event_handler'):
                                        mock_risk_enforcer.return_value.validate_order.return_value = RiskValidationResult(
                                            approved=False, reason="Position limit exceeded", warnings=[], severity="CRITICAL"
                                        )

                                        service = PolymarketExecutionService(
                                            database=mock_database,
                                            paper_service=mock_paper_service,
                                        )

                                        with pytest.raises(RiskLimitExceededError, match="Position limit exceeded"):
                                            service.execute_order(sample_order, sample_market)

                                        assert not mock_paper_service.execute_order.called

    def test_quantity_adjusted(self, mock_database, mock_paper_service, mock_settings_paper, sample_order, sample_market, sample_orderbook):
        """Test quantity adjustment by risk validation."""
        with patch('polytrader.execution.polymarket.execution_service.get_settings', return_value=mock_settings_paper):
            with patch('polytrader.execution.polymarket.execution_service.AccountService'):
                with patch('polytrader.execution.polymarket.execution_service.get_slippage_tracker'):
                    with patch('polytrader.execution.polymarket.execution_service.get_latency_tracker'):
                        with patch('polytrader.execution.polymarket.execution_service.get_execution_quality_tracker'):
                            with patch('polytrader.execution.polymarket.execution_service.get_idempotency_manager'):
                                with patch('polytrader.execution.polymarket.execution_service.RiskEnforcer') as mock_risk_enforcer:
                                    mock_risk_enforcer.return_value.validate_order.return_value = RiskValidationResult(
                                        approved=True,
                                        reason="Approved with reduced size",
                                        warnings=["Position limit approaching"],
                                        severity="WARNING",
                                        adjusted_quantity=Decimal("50"),
                                    )

                                    service = PolymarketExecutionService(
                                        database=mock_database,
                                        paper_service=mock_paper_service,
                                        enable_enhanced_validation=False,  # Disable async validation path
                                    )

                                    filled_order = sample_order
                                    filled_order.status = OrderStatus.FILLED
                                    mock_paper_service.execute_order.return_value = filled_order

                                    result = service.execute_order(sample_order, sample_market, sample_orderbook)

                                    assert sample_order.quantity == Decimal("50")
                                    assert mock_paper_service.execute_order.called


class TestErrorHandling:
    """Test error handling."""

    def test_risk_validation_exception_blocks_order(self, mock_database, mock_paper_service, mock_settings_paper, sample_order, sample_market):
        """Test unexpected risk validation errors block orders."""
        with patch('polytrader.execution.polymarket.execution_service.get_settings', return_value=mock_settings_paper):
            with patch('polytrader.execution.polymarket.execution_service.AccountService'):
                with patch('polytrader.execution.polymarket.execution_service.get_slippage_tracker'):
                    with patch('polytrader.execution.polymarket.execution_service.get_latency_tracker'):
                        with patch('polytrader.execution.polymarket.execution_service.get_execution_quality_tracker'):
                            with patch('polytrader.execution.polymarket.execution_service.get_idempotency_manager'):
                                with patch('polytrader.execution.polymarket.execution_service.RiskEnforcer') as mock_risk_enforcer:
                                    mock_risk_enforcer.return_value.validate_order.side_effect = Exception("Unexpected error")

                                    service = PolymarketExecutionService(
                                        database=mock_database,
                                        paper_service=mock_paper_service,
                                    )

                                    with pytest.raises(RiskLimitExceededError, match="Risk validation failed unexpectedly"):
                                        service.execute_order(sample_order, sample_market)

                                    assert not mock_paper_service.execute_order.called


class TestPaperFallbackConfig:
    """Test paper fallback is controlled by POLYTRADER_ALLOW_PAPER_FALLBACK / fallback_to_paper_on_error."""

    def test_clob_failure_raises_when_fallback_disallowed(
        self,
        mock_database,
        mock_paper_service,
        sample_order,
        sample_market,
        sample_orderbook,
    ) -> None:
        """When fallback_to_paper_on_error is False, CLOB failure raises ExecutionError (no paper fallback)."""
        mock_settings_live = MagicMock()
        mock_settings_live.paper_trading = False
        mock_settings_live.fallback_to_paper_on_error = False
        mock_clob = MagicMock()
        mock_clob.place_order.side_effect = Exception("CLOB unavailable")

        with patch("polytrader.execution.polymarket.execution_service.get_settings", return_value=mock_settings_live):
            with patch("polytrader.execution.polymarket.execution_service.AccountService") as mock_account_svc:
                mock_account_svc.return_value.get_account.return_value = MagicMock(equity=Decimal("10000"))
                with patch("polytrader.execution.polymarket.execution_service.get_slippage_tracker"):
                    with patch("polytrader.execution.polymarket.execution_service.get_latency_tracker"):
                        with patch("polytrader.execution.polymarket.execution_service.get_execution_quality_tracker"):
                            with patch("polytrader.execution.polymarket.execution_service.get_idempotency_manager") as mock_idem:
                                mock_idem.return_value.check_duplicate.return_value = (False, None)
                                mock_idem.return_value.generate_key.return_value = "key"
                                with patch("polytrader.execution.polymarket.execution_service.RiskEnforcer") as mock_risk:
                                    mock_risk.return_value.validate_order.return_value = RiskValidationResult(
                                        approved=True, reason="OK", warnings=[], severity="INFO"
                                    )

                                    service = PolymarketExecutionService(
                                        database=mock_database,
                                        clob_client=mock_clob,
                                        paper_service=mock_paper_service,
                                        enable_enhanced_validation=False,
                                    )

                                    with pytest.raises(ExecutionError, match="paper trading fallback is disabled"):
                                        service.execute_order(sample_order, sample_market, sample_orderbook)

                                    assert not mock_paper_service.execute_order.called

    def test_clob_failure_falls_back_to_paper_when_fallback_allowed(
        self,
        mock_database,
        mock_paper_service,
        sample_order,
        sample_market,
        sample_orderbook,
    ) -> None:
        """When fallback_to_paper_on_error is True, CLOB failure falls back to paper execution."""
        mock_settings_live = MagicMock()
        mock_settings_live.paper_trading = False
        mock_settings_live.fallback_to_paper_on_error = True
        mock_clob = MagicMock()
        mock_clob.place_order.side_effect = Exception("CLOB unavailable")

        with patch("polytrader.execution.polymarket.execution_service.get_settings", return_value=mock_settings_live):
            with patch("polytrader.execution.polymarket.execution_service.AccountService") as mock_account_svc:
                mock_account_svc.return_value.get_account.return_value = MagicMock(equity=Decimal("10000"))
                with patch("polytrader.execution.polymarket.execution_service.get_slippage_tracker"):
                    with patch("polytrader.execution.polymarket.execution_service.get_latency_tracker"):
                        with patch("polytrader.execution.polymarket.execution_service.get_execution_quality_tracker"):
                            with patch("polytrader.execution.polymarket.execution_service.get_idempotency_manager") as mock_idem:
                                mock_idem.return_value.check_duplicate.return_value = (False, None)
                                mock_idem.return_value.generate_key.return_value = "key"
                                with patch("polytrader.execution.polymarket.execution_service.RiskEnforcer") as mock_risk:
                                    mock_risk.return_value.validate_order.return_value = RiskValidationResult(
                                        approved=True, reason="OK", warnings=[], severity="INFO"
                                    )

                                    service = PolymarketExecutionService(
                                        database=mock_database,
                                        clob_client=mock_clob,
                                        paper_service=mock_paper_service,
                                        enable_enhanced_validation=False,
                                    )

                                    filled = sample_order
                                    filled.status = OrderStatus.FILLED
                                    mock_paper_service.execute_order.return_value = filled

                                    result = service.execute_order(
                                        sample_order, sample_market, sample_orderbook
                                    )

                                    assert mock_paper_service.execute_order.called
                                    assert result.status == OrderStatus.FILLED