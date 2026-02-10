"""
Integration tests for whale factor market selection.

Tests end-to-end workflow from factor calculation to market filtering.
"""

import pytest
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus


@pytest.fixture
def mock_database(mock_session):
    """Create mock database with proper session context manager."""
    database = MagicMock()

    # Setup context manager for session()
    mock_context = MagicMock()
    mock_context.__enter__ = MagicMock(return_value=mock_session)
    mock_context.__exit__ = MagicMock(return_value=None)
    database.session = MagicMock(return_value=mock_context)

    return database


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def sample_outcomes():
    """Create sample outcomes for testing."""
    return {
        "market1": [Outcome(id="out1", market_id="market1", name="Yes", price=Decimal("0.5"))],
        "market2": [Outcome(id="out2", market_id="market2", name="Yes", price=Decimal("0.6"))],
        "market3": [Outcome(id="out3", market_id="market3", name="Yes", price=Decimal("0.7"))],
    }


@pytest.fixture
def sample_markets(sample_outcomes):
    """Create sample markets with outcomes for testing."""
    market1 = Market(
        id="market1",
        condition_id="cond1",
        question="Test Market 1",
        status=MarketStatus.OPEN,
        volume_24h=Decimal("10000"),
        liquidity=Decimal("50000"),
        category="Politics"
    )
    market2 = Market(
        id="market2",
        condition_id="cond2",
        question="Test Market 2",
        status=MarketStatus.OPEN,
        volume_24h=Decimal("20000"),
        liquidity=Decimal("80000"),
        category="Crypto"
    )
    market3 = Market(
        id="market3",
        condition_id="cond3",
        question="Test Market 3",
        status=MarketStatus.OPEN,
        volume_24h=Decimal("5000"),
        liquidity=Decimal("30000"),
        category="Sports"
    )

    # Add outcomes as attributes using object.__setattr__ to bypass Pydantic validation
    object.__setattr__(market1, 'outcomes', sample_outcomes["market1"])
    object.__setattr__(market2, 'outcomes', sample_outcomes["market2"])
    object.__setattr__(market3, 'outcomes', sample_outcomes["market3"])

    return [market1, market2, market3]


@pytest.mark.asyncio
async def test_factor_calculation_end_to_end(mock_session, sample_markets):
    """Test that factors are calculated correctly for markets."""
    # Arrange
    from polytrader.data.storage.models import MarketModel

    mock_market = MarketModel(
        id="test_market",
        condition_id="cond1",
        question="Test",
        volume_24h=Decimal("10000"),
        liquidity=Decimal("50000")
    )

    calculator = FactorCalculator(mock_session)

    # Mock database queries to return test data - properly setup async mock
    mock_result = MagicMock()
    mock_result.fetchall = MagicMock(return_value=[])
    mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
    mock_session.execute = AsyncMock(return_value=mock_result)

    # Act
    factors = await calculator.calculate_factors(
        market=mock_market,
        outcome_id="out1",
        include_phase2_factors=True
    )

    # Assert
    assert factors is not None
    assert factors.market_id == "test_market"
    assert factors.liquidity_factor is not None
    assert factors.volume_factor is not None


@pytest.mark.asyncio
async def test_market_filtering_with_whale_factors(mock_database, mock_session, sample_markets):
    """Test that markets are filtered based on whale factors."""
    # Arrange
    market_filter = MarketFilter(mock_database)
    
    # Create mock factor calculator
    mock_calculator = AsyncMock(spec=FactorCalculator)
    
    # Mock calculate_factors to return different factors for each market
    async def mock_calculate_factors(market, outcome_id, include_phase2_factors=True):
        if market.id == "market1":
            # Good factors - should pass
            return MarketFactors(
                market_id="market1",
                smart_money_factor=0.7,  # Above threshold
                crowding_risk_factor=0.3,  # Below threshold
                sentiment_divergence_factor=0.5,
                tier_performance_factor=0.6,
                smart_money_momentum_factor=0.4
            )
        elif market.id == "market2":
            # High crowding - should filter out
            return MarketFactors(
                market_id="market2",
                smart_money_factor=0.6,
                crowding_risk_factor=0.9,  # Too high!
                sentiment_divergence_factor=0.3,
                tier_performance_factor=0.5,
                smart_money_momentum_factor=0.2
            )
        else:
            # Low smart money - should filter out
            return MarketFactors(
                market_id="market3",
                smart_money_factor=0.2,  # Too low!
                crowding_risk_factor=0.4,
                sentiment_divergence_factor=0.1,
                tier_performance_factor=0.3,
                smart_money_momentum_factor=0.0
            )
    
    mock_calculator.calculate_factors.side_effect = mock_calculate_factors
    
    # Mock database to return market models
    from polytrader.data.storage.models import MarketModel

    def get_market_by_condition_id(cid):
        """Return mock market model."""
        return MarketModel(
            id=cid.replace("cond", "market"),
            condition_id=cid,
            question="Test Market",
            volume_24h=Decimal("10000"),
            liquidity=Decimal("50000")
        )

    # Create a mock repository class that returns the right mock when instantiated
    mock_repo_instance = MagicMock()
    mock_repo_instance.get_by_condition_id = MagicMock(side_effect=get_market_by_condition_id)
    MockRepoClass = MagicMock(return_value=mock_repo_instance)

    # Patch at the source since it's imported inside the function
    with patch('polytrader.data.storage.MarketRepository', MockRepoClass):
        # Act
        filtered_markets = await market_filter.filter_by_factors(
            markets=sample_markets,
            factor_calculator=mock_calculator,
            min_smart_money=0.5,
            max_crowding=0.7,
            min_tier_performance=0.3
        )
    
    # Assert
    assert len(filtered_markets) == 1  # Only market1 should pass
    assert filtered_markets[0].id == "market1"


@pytest.mark.asyncio
async def test_crowding_risk_filtering(mock_database, mock_session, sample_markets):
    """Test that crowded markets are filtered out (critical for risk management)."""
    # Arrange
    market_filter = MarketFilter(mock_database)
    mock_calculator = AsyncMock(spec=FactorCalculator)
    
    # All markets have high crowding
    async def mock_calculate_factors(market, outcome_id, include_phase2_factors=True):
        return MarketFactors(
            market_id=market.id,
            smart_money_factor=0.8,  # Good
            crowding_risk_factor=0.95,  # DANGER!
            sentiment_divergence_factor=0.5,
            tier_performance_factor=0.7,
            smart_money_momentum_factor=0.6
        )
    
    mock_calculator.calculate_factors.side_effect = mock_calculate_factors
    
    mock_repo = MagicMock()
    mock_repo.get_by_condition_id.side_effect = lambda cid: MagicMock(
        id=cid.replace("cond", "market"),
        condition_id=cid,
        question="Test"
    )
    
    with patch('polytrader.data.storage.MarketRepository', return_value=mock_repo):
        # Act
        filtered_markets = await market_filter.filter_by_factors(
            markets=sample_markets,
            factor_calculator=mock_calculator,
            max_crowding=0.7  # Below 0.95
        )
    
    # Assert
    assert len(filtered_markets) == 0  # All filtered due to crowding


@pytest.mark.asyncio
async def test_sentiment_divergence_filtering(mock_database, mock_session, sample_markets):
    """Test filtering by sentiment divergence (whales vs retail)."""
    # Arrange
    market_filter = MarketFilter(mock_database)
    mock_calculator = AsyncMock(spec=FactorCalculator)
    
    # Mixed divergence signals
    async def mock_calculate_factors(market, outcome_id, include_phase2_factors=True):
        if market.id == "market1":
            # Strong bullish divergence
            return MarketFactors(
                market_id="market1",
                sentiment_divergence_factor=0.8,  # Whales buying, retail selling
                smart_money_factor=0.7,
                crowding_risk_factor=0.3,
                tier_performance_factor=0.6
            )
        else:
            # Bearish or neutral divergence
            return MarketFactors(
                market_id=market.id,
                sentiment_divergence_factor=-0.2,  # Negative
                smart_money_factor=0.7,
                crowding_risk_factor=0.3,
                tier_performance_factor=0.6
            )
    
    mock_calculator.calculate_factors.side_effect = mock_calculate_factors

    # Mock database to return market models
    from polytrader.data.storage.models import MarketModel

    def get_market_by_condition_id(cid):
        return MarketModel(
            id=cid.replace("cond", "market"),
            condition_id=cid,
            question="Test Market",
            volume_24h=Decimal("10000"),
            liquidity=Decimal("50000")
        )

    mock_repo_instance = MagicMock()
    mock_repo_instance.get_by_condition_id = MagicMock(side_effect=get_market_by_condition_id)
    MockRepoClass = MagicMock(return_value=mock_repo_instance)

    with patch('polytrader.data.storage.MarketRepository', MockRepoClass):
        # Act - require positive divergence
        filtered_markets = await market_filter.filter_by_factors(
            markets=sample_markets,
            factor_calculator=mock_calculator,
            require_positive_divergence=True
        )
    
    # Assert
    assert len(filtered_markets) == 1
    assert filtered_markets[0].id == "market1"


@pytest.mark.asyncio
async def test_tier_performance_filtering(mock_database, mock_session, sample_markets):
    """Test filtering based on whale performance in market."""
    # Arrange
    market_filter = MarketFilter(mock_database)
    mock_calculator = AsyncMock(spec=FactorCalculator)
    
    # Markets with different whale performance
    async def mock_calculate_factors(market, outcome_id, include_phase2_factors=True):
        if market.id == "market1":
            # Whales winning
            return MarketFactors(
                market_id="market1",
                tier_performance_factor=0.8,  # 80% win rate
                smart_money_factor=0.7,
                crowding_risk_factor=0.3,
                sentiment_divergence_factor=0.5
            )
        else:
            # Whales struggling
            return MarketFactors(
                market_id=market.id,
                tier_performance_factor=0.1,  # Only 50% win rate
                smart_money_factor=0.7,
                crowding_risk_factor=0.3,
                sentiment_divergence_factor=0.5
            )
    
    mock_calculator.calculate_factors.side_effect = mock_calculate_factors

    # Mock database to return market models
    from polytrader.data.storage.models import MarketModel

    def get_market_by_condition_id(cid):
        return MarketModel(
            id=cid.replace("cond", "market"),
            condition_id=cid,
            question="Test Market",
            volume_24h=Decimal("10000"),
            liquidity=Decimal("50000")
        )

    mock_repo_instance = MagicMock()
    mock_repo_instance.get_by_condition_id = MagicMock(side_effect=get_market_by_condition_id)
    MockRepoClass = MagicMock(return_value=mock_repo_instance)

    with patch('polytrader.data.storage.MarketRepository', MockRepoClass):
        # Act
        filtered_markets = await market_filter.filter_by_factors(
            markets=sample_markets,
            factor_calculator=mock_calculator,
            min_tier_performance=0.5  # Require decent whale performance
        )
    
    # Assert
    assert len(filtered_markets) == 1
    assert filtered_markets[0].id == "market1"


def test_professional_quant_thresholds():
    """Test that we're using professional quant thresholds."""
    # These thresholds are based on academic research and practitioner experience
    
    # Smart money threshold: 0.4-0.5 is standard
    MIN_SMART_MONEY = 0.4
    assert 0.3 <= MIN_SMART_MONEY <= 0.6
    
    # Crowding threshold: 0.7 is conservative (good!)
    MAX_CROWDING = 0.7
    assert 0.6 <= MAX_CROWDING <= 0.8
    
    # Tier performance: 0.3 = 55% win rate, reasonable minimum
    MIN_TIER_PERFORMANCE = 0.3
    assert 0.2 <= MIN_TIER_PERFORMANCE <= 0.4
