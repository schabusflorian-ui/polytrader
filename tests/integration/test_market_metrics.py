"""
Integration tests for market metrics system.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.data.metrics.calculator import MarketMetricsCalculator
from polytrader.data.metrics.analyzer import MetricsAnalyzer
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OutcomeRepository,
    OHLCVBarRepository,
)
from polytrader.data.storage.repositories.metrics_repository import MarketMetricsRepository

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



@pytest.fixture
def unique_id():
    """Generate a unique ID for the test."""
    import uuid
    return str(uuid.uuid4())[:8]


@pytest.fixture
def test_market(unique_id):
    """Create a test market with unique ID."""
    return Market(
        id=f"test_market_{unique_id}",
        slug=f"test-market-{unique_id}",
        question="Will this test pass?",
        description="Test market for metrics",
        category="Testing",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        volume_total=Decimal("50000"),
        volume_24h=Decimal("10000"),
        liquidity=Decimal("25000"),
    )


@pytest.fixture
def test_outcome(test_market, unique_id):
    """Create a test outcome with unique ID."""
    return Outcome(
        id=f"test_outcome_{unique_id}",
        market_id=test_market.id,
        name="Yes",
        clob_token_id=f"test_token_{unique_id}",
        price=Decimal("0.65"),
    )


@pytest.fixture
def test_ohlcv_bars(test_market, test_outcome):
    """Create test OHLCV bars."""
    bars = []
    base_time = datetime.now(timezone.utc) - timedelta(hours=5)
    
    # Create 60 bars (5-minute bars for 5 hours)
    for i in range(60):
        timestamp = base_time + timedelta(minutes=i * 5)
        # Simulate price movement
        base_price = 0.60 + (i * 0.001)  # Gradual upward trend
        volatility = 0.02 * (i % 10) / 10  # Some volatility
        
        bar = OHLCVBar(
            market_id=test_market.id,
            outcome_id=test_outcome.id,
            timestamp=timestamp,
            timeframe=Timeframe.MINUTE_5,
            open=Decimal(str(base_price)),
            high=Decimal(str(base_price + volatility)),
            low=Decimal(str(base_price - volatility)),
            close=Decimal(str(base_price + volatility / 2)),
            volume=Decimal("1000.0") + Decimal(str(i * 10)),
        )
        bars.append(bar)
    
    return bars


class TestMarketMetricsCalculator:
    """Test MarketMetricsCalculator functionality."""

    def test_calculate_liquidity_metrics(self, test_market, test_outcome, test_ohlcv_bars):
        """Test liquidity metrics calculation."""
        db = get_database()

        with db.session() as session:
            # Setup: Create market, outcome, and bars
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            session.commit()
            
            # Calculate metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Verify liquidity metrics exist
            assert metrics.liquidity_score is not None
            assert 0 <= float(metrics.liquidity_score) <= 100
            assert metrics.market_depth is not None
            
            # Cleanup
            session.rollback()

    def test_calculate_volatility_metrics(self, test_market, test_outcome, test_ohlcv_bars):
        """Test volatility metrics calculation."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            session.commit()
            
            # Calculate metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Verify volatility metrics
            assert metrics.volatility_30d is not None
            assert metrics.volatility_30d >= 0
            assert metrics.momentum_score is not None
            assert -100 <= float(metrics.momentum_score) <= 100
            
            # Cleanup
            session.rollback()

    def test_calculate_value_metrics(self, test_market, test_outcome, test_ohlcv_bars):
        """Test value metrics calculation (like P/E ratios)."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            session.commit()
            
            # Calculate metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Verify value metrics
            assert metrics.implied_probability is not None
            assert 0 <= float(metrics.implied_probability) <= 1
            assert metrics.value_ratio is not None
            # Value ratio should be positive (true_prob / implied_prob)
            assert metrics.value_ratio > 0
            
            # Cleanup
            session.rollback()

    def test_calculate_risk_metrics(self, test_market, test_outcome, test_ohlcv_bars):
        """Test risk metrics calculation."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            session.commit()
            
            # Calculate metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Verify risk metrics
            assert metrics.var_95 is not None
            assert metrics.var_95 >= 0
            assert metrics.kelly_fraction is not None
            assert 0 <= float(metrics.kelly_fraction) <= 1
            
            # Cleanup
            session.rollback()

    def test_metrics_persistence(self, test_market, test_outcome, test_ohlcv_bars):
        """Test that metrics are saved to database."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            metrics_repo = MarketMetricsRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            session.commit()
            
            # Calculate and save metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            metrics_repo.create(metrics)
            session.commit()
            
            # Retrieve metrics
            saved_metrics = metrics_repo.get_latest(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            assert saved_metrics is not None
            assert saved_metrics.market_id == test_market.id
            assert saved_metrics.outcome_id == test_outcome.id
            assert saved_metrics.liquidity_score is not None
            
            # Cleanup
            session.rollback()


class TestMetricsAnalyzer:
    """Test MetricsAnalyzer high-level interface."""

    def test_get_undervalued_markets(self, test_market, test_outcome, test_ohlcv_bars):
        """Test finding undervalued markets (like low P/E stocks)."""
        db = get_database()

        with db.session() as session:
            # Setup: Create undervalued market
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            metrics_repo = MarketMetricsRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            
            # Calculate and save metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Force it to be undervalued for testing
            metrics.value_ratio = Decimal("1.25")  # 25% undervalued
            metrics.edge = Decimal("0.10")  # 10% edge
            metrics.liquidity_score = Decimal("75")  # Good liquidity
            
            metrics_repo.create(metrics)
            session.commit()
            
            # Use analyzer
            analyzer = MetricsAnalyzer()
            opportunities = analyzer.get_undervalued_markets(
                min_value_ratio=1.15,
                min_liquidity=50.0,
                min_edge=0.05,
                limit=10,
            )
            
            assert len(opportunities) > 0
            assert opportunities[0]['value_ratio'] >= 1.15
            assert opportunities[0]['edge'] >= 0.05
            assert opportunities[0]['question'] == test_market.question
            
            # Cleanup
            session.rollback()

    def test_get_market_dashboard(self, test_market, test_outcome, test_ohlcv_bars):
        """Test market dashboard generation."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            metrics_repo = MarketMetricsRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            
            # Calculate and save metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            metrics_repo.create(metrics)
            session.commit()
            
            # Get dashboard
            analyzer = MetricsAnalyzer()
            dashboard = analyzer.get_market_dashboard(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
            )
            
            assert dashboard is not None
            assert dashboard['market_id'] == test_market.id
            assert dashboard['question'] == test_market.question
            assert 'value_ratio' in dashboard
            assert 'liquidity_score' in dashboard
            assert 'momentum_score' in dashboard
            
            # Cleanup
            session.rollback()

    def test_get_kelly_recommendations(self, test_market, test_outcome, test_ohlcv_bars):
        """Test Kelly criterion recommendations."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            metrics_repo = MarketMetricsRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            for bar in test_ohlcv_bars:
                ohlcv_repo.create(bar)
            
            # Calculate and save metrics
            calculator = MarketMetricsCalculator(session)
            metrics = calculator.calculate_all_metrics(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Force good Kelly fraction for testing
            metrics.kelly_fraction = Decimal("0.15")  # 15% of bankroll
            metrics.edge = Decimal("0.08")  # 8% edge
            metrics.liquidity_score = Decimal("70")
            
            metrics_repo.create(metrics)
            session.commit()
            
            # Get recommendations
            analyzer = MetricsAnalyzer()
            recommendations = analyzer.get_kelly_recommendations(
                max_kelly=0.25,
                min_edge=0.05,
                min_liquidity=50.0,
                limit=10,
            )
            
            assert len(recommendations) > 0
            assert recommendations[0]['kelly_fraction'] > 0
            assert recommendations[0]['kelly_fraction'] <= 0.25
            assert recommendations[0]['edge'] >= 0.05
            
            # Cleanup
            session.rollback()


class TestRealTimeIntegration:
    """Test real-time metrics calculation on OHLCV bar creation."""

    def test_metrics_calculated_on_bar_creation(self, test_market, test_outcome):
        """Test that metrics are automatically calculated when a new bar is created."""
        db = get_database()

        with db.session() as session:
            # Setup
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            metrics_repo = MarketMetricsRepository(session)

            market_repo.create(test_market)
            session.flush()  # Flush market before creating outcome
            outcome_repo.create(test_outcome)
            session.commit()  # Commit market and outcome before creating bars

            # Create multiple bars to have enough data for metrics
            for i in range(60):
                bar = OHLCVBar(
                    market_id=test_market.id,
                    outcome_id=test_outcome.id,
                    timestamp=datetime.now(timezone.utc) - timedelta(minutes=(60 - i) * 5),
                    timeframe=Timeframe.MINUTE_5,
                    open=Decimal("0.65"),
                    high=Decimal("0.67"),
                    low=Decimal("0.63"),
                    close=Decimal("0.66"),
                    volume=Decimal("1000.0"),
                )
                ohlcv_repo.create(bar)
            
            session.commit()
            
            # Check that metrics were created (the trigger should have fired)
            latest_metrics = metrics_repo.get_latest(
                market_id=test_market.id,
                outcome_id=test_outcome.id,
                timeframe="5m"
            )
            
            # Metrics should exist due to automatic calculation
            assert latest_metrics is not None
            assert latest_metrics.market_id == test_market.id
            
            # Cleanup
            session.rollback()
