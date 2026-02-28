"""
Unit tests for intelligence data models.
"""

import pytest
from datetime import datetime, timedelta, timezone
from polytrader.data.intelligence.models import (
    MarketIntelligence,
    MarketQualityScore,
    TradingOpportunity,
    OpportunityType,
    PriceTrend,
    MarketQuery,
    MarketLifecycleState,
)


class TestMarketIntelligence:
    """Tests for MarketIntelligence model."""

    def test_market_intelligence_creation(self):
        """Test creating market intelligence."""
        intel = MarketIntelligence(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility=0.05,
            spread=0.02,
            volume_24h=50000.0,
            liquidity=100000.0,
            price_trend=PriceTrend.BULLISH,
            last_updated=datetime.now(timezone.utc),
        )

        assert intel.market_id == "test_market"
        assert intel.quality_score == 0.8
        assert intel.price_trend == PriceTrend.BULLISH
        assert isinstance(intel.opportunities, list)
        assert len(intel.opportunities) == 0

    def test_market_intelligence_with_opportunities(self):
        """Test intelligence with opportunities."""
        opp = TradingOpportunity(
            opportunity_id="opp_1",
            type=OpportunityType.MISPRICING,
            market_id="test_market",
            outcome_id="outcome_1",
            confidence=0.85,
            expected_edge=0.05,
            recommended_side="buy",
            current_price=0.45,
            fair_value=0.50,
        )

        intel = MarketIntelligence(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility=0.05,
            spread=0.02,
            volume_24h=50000.0,
            liquidity=100000.0,
            price_trend=PriceTrend.BULLISH,
            last_updated=datetime.now(timezone.utc),
            opportunities=[opp],
        )

        assert len(intel.opportunities) == 1
        assert intel.opportunities[0].type == OpportunityType.MISPRICING


class TestMarketQualityScore:
    """Tests for MarketQualityScore model."""

    def test_quality_score_creation(self):
        """Test creating quality score."""
        score = MarketQualityScore(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility_score=0.70,
            spread_score=0.90,
            volume_score=0.80,
            timestamp=datetime.now(timezone.utc),
        )

        assert score.market_id == "test_market"
        assert score.quality_score == 0.8
        assert 0.0 <= score.quality_score <= 1.0
        assert isinstance(score.components, dict)

    def test_quality_score_components(self):
        """Test quality score with components."""
        components = {
            "liquidity": 0.75,
            "efficiency": 0.85,
            "volatility": 0.70,
            "spread": 0.90,
            "volume": 0.80,
        }

        score = MarketQualityScore(
            market_id="test_market",
            quality_score=0.8,
            liquidity_score=0.75,
            efficiency_score=0.85,
            volatility_score=0.70,
            spread_score=0.90,
            volume_score=0.80,
            timestamp=datetime.now(timezone.utc),
            components=components,
        )

        assert score.components == components
        assert len(score.components) == 5


class TestTradingOpportunity:
    """Tests for TradingOpportunity model."""

    def test_opportunity_creation(self):
        """Test creating trading opportunity."""
        opp = TradingOpportunity(
            opportunity_id="opp_1",
            type=OpportunityType.MISPRICING,
            market_id="test_market",
            outcome_id="outcome_1",
            confidence=0.85,
            expected_edge=0.05,
            recommended_side="buy",
            current_price=0.45,
        )

        assert opp.opportunity_id == "opp_1"
        assert opp.type == OpportunityType.MISPRICING
        assert opp.confidence == 0.85
        assert opp.expected_edge == 0.05
        assert opp.recommended_side == "buy"

    def test_opportunity_with_all_fields(self):
        """Test opportunity with all optional fields."""
        opp = TradingOpportunity(
            opportunity_id="opp_1",
            type=OpportunityType.ARBITRAGE,
            market_id="test_market",
            outcome_id="outcome_1",
            confidence=0.90,
            expected_edge=0.08,
            recommended_side="sell",
            current_price=0.55,
            fair_value=0.50,
            reasons=["Price deviation", "High volume"],
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            metadata={"source": "analyzer"},
        )

        assert opp.fair_value == 0.50
        assert len(opp.reasons) == 2
        assert opp.expires_at is not None
        assert opp.metadata["source"] == "analyzer"

    def test_opportunity_types(self):
        """Test all opportunity types."""
        types = [
            OpportunityType.ARBITRAGE,
            OpportunityType.MISPRICING,
            OpportunityType.MOMENTUM,
            OpportunityType.MEAN_REVERSION,
            OpportunityType.LIQUIDITY,
            OpportunityType.VOLATILITY,
        ]

        for opp_type in types:
            opp = TradingOpportunity(
                opportunity_id=f"opp_{opp_type.value}",
                type=opp_type,
                market_id="test_market",
                outcome_id="outcome_1",
                confidence=0.75,
                expected_edge=0.03,
                recommended_side="buy",
                current_price=0.50,
            )
            assert opp.type == opp_type


class TestMarketQuery:
    """Tests for MarketQuery model."""

    def test_query_defaults(self):
        """Test query with default values."""
        query = MarketQuery()

        assert query.categories is None
        assert query.min_quality_score is None
        assert query.limit == 100
        assert query.offset == 0

    def test_query_with_filters(self):
        """Test query with all filters."""
        query = MarketQuery(
            categories=["Politics", "Economics"],
            min_quality_score=0.7,
            min_liquidity=50000.0,
            min_volume_24h=10000.0,
            max_spread=0.03,
            opportunity_types=[OpportunityType.MISPRICING],
            price_trend=PriceTrend.BULLISH,
            max_time_to_close_hours=168,
            min_time_to_close_hours=1,
            limit=50,
            offset=10,
        )

        assert len(query.categories) == 2
        assert query.min_quality_score == 0.7
        assert query.min_liquidity == 50000.0
        assert query.price_trend == PriceTrend.BULLISH
        assert query.limit == 50
        assert query.offset == 10


class TestMarketLifecycleState:
    """Tests for MarketLifecycleState model."""

    def test_lifecycle_state_creation(self):
        """Test creating lifecycle state."""
        state = MarketLifecycleState(
            market_id="test_market",
            current_state="active",
            previous_state="new",
            days_until_close=5.5,
            activity_level="high",
        )

        assert state.market_id == "test_market"
        assert state.current_state == "active"
        assert state.previous_state == "new"
        assert state.days_until_close == 5.5
        assert state.activity_level == "high"

    def test_lifecycle_state_transitions(self):
        """Test common state transitions."""
        states = ["new", "active", "closing", "closed", "resolved"]

        for i, current_state in enumerate(states):
            previous = states[i - 1] if i > 0 else None
            state = MarketLifecycleState(
                market_id="test_market",
                current_state=current_state,
                previous_state=previous,
            )
            assert state.current_state == current_state
            assert state.previous_state == previous


class TestPriceTrend:
    """Tests for PriceTrend enum."""

    def test_price_trend_values(self):
        """Test price trend enum values."""
        assert PriceTrend.BULLISH.value == "bullish"
        assert PriceTrend.BEARISH.value == "bearish"
        assert PriceTrend.NEUTRAL.value == "neutral"

    def test_price_trend_comparison(self):
        """Test price trend comparisons."""
        trend1 = PriceTrend.BULLISH
        trend2 = PriceTrend.BULLISH
        trend3 = PriceTrend.BEARISH

        assert trend1 == trend2
        assert trend1 != trend3
