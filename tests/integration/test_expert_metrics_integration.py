"""
Integration tests for expert metrics system.

Tests the full flow:
1. Signal generation → Prediction tracking
2. Order execution → Bet tracking
3. Bet resolution → Performance tracking
4. Correlation calculation → Position sizing
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models import Order, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderStatus, SignalDirection
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.expert_repositories import (
    CLVTrackingRepository,
    BetResultsRepository,
    CalibrationRepository,
    PortfolioCorrelationRepository,
)
from polytrader.execution.polymarket.execution_service import PolymarketExecutionService
from polytrader.signals.polymarket.signal_generator import PolymarketSignalGenerator
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def database():
    """Get database instance."""
    return get_database()


@pytest.fixture
def test_market():
    """Create a test market."""
    return Market(
        id="test_market_001",
        question="Will Bitcoin reach $100k in 2026?",
        category="Crypto",
        outcomes=["Yes", "No"],
        outcome_prices=[0.65, 0.35],
        clob_token_ids=["token_yes", "token_no"],
        start_date=datetime.now(timezone.utc) - timedelta(days=30),
        end_date=datetime.now(timezone.utc) + timedelta(days=30),
        status="open",
    )


@pytest.fixture
def test_order():
    """Create a test filled order."""
    return Order(
        id="order_001",
        market_id="test_market_001",
        outcome_id="token_yes",
        side=OrderSide.BUY,
        order_type="limit",
        price=Decimal("0.65"),
        quantity=Decimal("100"),
        filled_quantity=Decimal("100"),
        average_fill_price=Decimal("0.65"),
        status=OrderStatus.FILLED,
        timestamp=datetime.now(timezone.utc),
        metadata={"strategy_name": "trend_follower"},
    )


def test_signal_to_prediction_flow(database, test_market):
    """Test that signal generation tracks predictions in expert metrics."""
    # Generate a signal
    signal_generator = PolymarketSignalGenerator(database)
    
    # Note: This will fail if there's no OHLCV data, but demonstrates the flow
    # In production, this would be called after OHLCV bars exist
    signal = signal_generator.generate_trend_signal(
        market_id=test_market.id,
        outcome_id="token_yes",
        lookback_periods=20,
        min_strength=0.6,
    )
    
    # If signal was generated, verify it was tracked
    if signal:
        with database.session() as session:
            calibration_repo = CalibrationRepository(session)
            
            # Check that strategy_predictions table has an entry
            from polytrader.data.storage.expert_models import StrategyPredictionModel
            
            predictions = session.query(StrategyPredictionModel).filter(
                StrategyPredictionModel.market_id == test_market.id
            ).all()
            
            assert len(predictions) > 0, "Prediction should be tracked"
            assert predictions[0].strategy_name == "trend_analysis"


def test_order_execution_to_bet_tracking_flow(database, test_market, test_order):
    """Test that order execution tracks bets in expert metrics."""
    execution_service = PolymarketExecutionService(database)
    
    # Simulate tracking a filled order
    execution_service._track_bet_for_expert_metrics(test_order, test_market)
    
    # Verify bet was tracked
    with database.session() as session:
        clv_repo = CLVTrackingRepository(session)
        
        # Check that bet_clv_tracking table has an entry
        from polytrader.data.storage.expert_models import BetCLVTrackingModel
        
        bets = session.query(BetCLVTrackingModel).filter(
            BetCLVTrackingModel.bet_id == test_order.id
        ).all()
        
        assert len(bets) > 0, "Bet should be tracked in CLV table"
        assert bets[0].market_id == test_market.id
        assert bets[0].bet_price == 0.65


def test_correlation_db_integration(database):
    """Test that correlation estimator reads/writes to database."""
    config = KellyConfig()
    estimator = CorrelationEstimator(config, database)
    
    # Create test active bets
    active_bets = [
        ActiveBet(
            bet_id="bet_001",
            market_id="market_001",
            outcome_id="outcome_001",
            position_size=100.0,
            entry_price=0.65,
            current_price=0.68,
            edge=0.10,
            variance=0.01,
            category="Crypto",
        ),
        ActiveBet(
            bet_id="bet_002",
            market_id="market_002",
            outcome_id="outcome_002",
            position_size=50.0,
            entry_price=0.45,
            current_price=0.50,
            edge=0.12,
            variance=0.02,
            category="Politics",
        ),
    ]
    
    # Create test markets
    markets = {
        "market_001": Market(
            id="market_001",
            question="Bitcoin $100k?",
            category="Crypto",
            outcomes=["Yes", "No"],
            outcome_prices=[0.68, 0.32],
            clob_token_ids=["token_yes", "token_no"],
        ),
        "market_002": Market(
            id="market_002",
            question="Election Result?",
            category="Politics",
            outcomes=["Yes", "No"],
            outcome_prices=[0.50, 0.50],
            clob_token_ids=["token_yes", "token_no"],
        ),
    }
    
    # Estimate correlations (will calculate and store)
    correlation_matrix = estimator.estimate_correlation_matrix(active_bets, markets)
    
    assert correlation_matrix is not None
    assert correlation_matrix.matrix.shape == (2, 2)
    
    # Verify correlations were stored in database
    with database.session() as session:
        corr_repo = PortfolioCorrelationRepository(session)
        
        recent_correlations = corr_repo.get_recent_correlations(hours=1)
        
        # Should have at least one correlation stored
        assert len(recent_correlations) >= 1, "Correlations should be stored in DB"


def test_end_to_end_expert_metrics_flow(database, test_market, test_order):
    """Test the complete flow from signal to position sizing."""
    # 1. Signal Generation (would track prediction)
    signal = Signal(
        market_id=test_market.id,
        outcome_id="token_yes",
        direction=SignalDirection.LONG,
        strength=0.75,
        source="test_strategy",
    )
    
    # 2. Order Execution (tracks bet)
    execution_service = PolymarketExecutionService(database)
    execution_service._track_bet_for_expert_metrics(test_order, test_market)
    
    # 3. Position Sizing (uses correlations)
    config = KellyConfig()
    estimator = CorrelationEstimator(config, database)
    
    active_bets = [
        ActiveBet(
            bet_id=test_order.id,
            market_id=test_market.id,
            outcome_id="token_yes",
            position_size=100.0,
            entry_price=0.65,
            current_price=0.68,
            edge=0.10,
            variance=0.01,
            category="Crypto",
        ),
    ]
    
    markets = {test_market.id: test_market}
    
    # Estimate correlations (should work without errors)
    correlation_matrix = estimator.estimate_correlation_matrix(active_bets, markets)
    
    assert correlation_matrix is not None
    assert correlation_matrix.matrix.shape == (1, 1)
    assert correlation_matrix.matrix[0, 0] == 1.0  # Self-correlation


def test_performance_tracking_integration(database, test_market, test_order):
    """Test bet resolution and performance tracking."""
    from polytrader.data.metrics.expert_integration_accessor import get_expert_metrics_integration
    
    # Track bet placement
    with database.session() as session:
        integration = get_expert_metrics_integration(session)
        
        integration.on_bet_placed(
            bet_id=test_order.id,
            market_id=test_market.id,
            outcome_id="token_yes",
            bet_price=0.65,
            bet_size=100.0,
            side="buy",
            strategy_name="trend_follower",
            category="Crypto",
        )
        
        session.commit()
    
    # Simulate bet resolution
    with database.session() as session:
        integration = get_expert_metrics_integration(session)
        
        integration.on_bet_resolved(
            bet_id=test_order.id,
            outcome=1,  # Win
            final_price=1.0,
            resolution_timestamp=datetime.now(timezone.utc),
        )
        
        session.commit()
    
    # Verify performance tracking
    with database.session() as session:
        results_repo = BetResultsRepository(session)
        
        from polytrader.data.storage.expert_models import BetResultModel
        
        results = session.query(BetResultModel).filter(
            BetResultModel.bet_id == test_order.id
        ).all()
        
        assert len(results) > 0, "Bet result should be tracked"
        assert results[0].outcome == 1
        assert results[0].profit_loss == pytest.approx(35.0, rel=1e-2)  # (1.0 - 0.65) * 100


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
