"""
Tests for liquidity tier system.
"""

import pytest
from decimal import Decimal
from datetime import datetime, timedelta, timezone

from polytrader.core.liquidity_tiers import (
    LiquidityTier,
    get_liquidity_tier,
    get_tier_config,
    should_filter_market,
    calculate_spread_cost,
    adjust_kelly_for_liquidity,
)
from polytrader.core.liquidity_tier_analyzer import (
    LiquidityTierAnalyzer,
    LiquidityAnalysis,
    PortfolioLiquidityProfile,
)
from polytrader.core.models_polymarket import Market, MarketType, MarketStatus


def create_test_market(liquidity: Decimal, market_id: str = "test_market") -> Market:
    """Helper to create a test market with specific liquidity."""
    return Market(
        id=market_id,
        question="Test Market",
        market_type=MarketType.BINARY,
        status=MarketStatus.OPEN,
        category="test",
        liquidity=liquidity,
        volume_24h=liquidity,  # Set volume same as liquidity for simplicity
        end_date=datetime.now(timezone.utc) + timedelta(days=7),
    )


class TestLiquidityTierClassification:
    """Test liquidity tier classification."""
    
    def test_high_liquidity_tier(self):
        """Test high liquidity tier classification."""
        market = create_test_market(Decimal("100000"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.HIGH
    
    def test_medium_liquidity_tier(self):
        """Test medium liquidity tier classification."""
        market = create_test_market(Decimal("25000"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.MEDIUM
    
    def test_low_liquidity_tier(self):
        """Test low liquidity tier classification."""
        market = create_test_market(Decimal("2000"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.LOW
    
    def test_filter_tier(self):
        """Test filter tier classification.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        market = create_test_market(Decimal("0.50"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.FILTER
    
    def test_boundary_high_medium(self):
        """Test boundary between HIGH and MEDIUM."""
        market = create_test_market(Decimal("50000"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.HIGH
        
        market = create_test_market(Decimal("49999"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.MEDIUM
    
    def test_boundary_medium_low(self):
        """Test boundary between MEDIUM and LOW."""
        market = create_test_market(Decimal("5000"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.MEDIUM
        
        market = create_test_market(Decimal("4999"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.LOW
    
    def test_boundary_low_filter(self):
        """Test boundary between LOW and FILTER.

        NOTE: Thresholds temporarily lowered to $1 while market data
        collection is being fixed. Original threshold was $500.
        """
        market = create_test_market(Decimal("1"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.LOW

        market = create_test_market(Decimal("0.99"))
        tier = get_liquidity_tier(market)
        assert tier == LiquidityTier.FILTER

    def test_should_filter_market(self):
        """Test market filtering function.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        high_liq_market = create_test_market(Decimal("100000"))
        assert not should_filter_market(high_liq_market)

        # Markets with < $1 liquidity should be filtered
        very_low_liq_market = create_test_market(Decimal("0.50"))
        assert should_filter_market(very_low_liq_market)


class TestTierConfigurations:
    """Test tier configuration retrieval."""
    
    def test_high_tier_config(self):
        """Test HIGH tier configuration."""
        config = get_tier_config(LiquidityTier.HIGH)
        assert config.tier == LiquidityTier.HIGH
        assert config.kelly_multiplier == 1.0
        assert config.min_edge_threshold == 0.01
        assert config.allow_market_orders is True
        assert config.use_stop_losses is True
    
    def test_medium_tier_config(self):
        """Test MEDIUM tier configuration.

        NOTE: Values raised for paper trading (kelly 0.5->0.7, edge 3%->2%).
        """
        config = get_tier_config(LiquidityTier.MEDIUM)
        assert config.tier == LiquidityTier.MEDIUM
        assert config.kelly_multiplier == 0.7
        assert config.min_edge_threshold == 0.02
        assert config.allow_market_orders is False
        assert config.use_stop_losses is False

    def test_low_tier_config(self):
        """Test LOW tier configuration.

        NOTE: Values raised for paper trading (kelly 0.2->0.4, edge 10%->5%).
        max_position_size removed — Kelly max_bet_fraction + safety pct limits handle sizing.
        """
        config = get_tier_config(LiquidityTier.LOW)
        assert config.tier == LiquidityTier.LOW
        assert config.kelly_multiplier == 0.4
        assert config.min_edge_threshold == 0.05
        assert config.max_position_size is None
        assert config.allow_market_orders is False
        assert config.use_stop_losses is False
    
    def test_filter_tier_config_raises(self):
        """Test that FILTER tier config raises error."""
        with pytest.raises(ValueError, match="Cannot get config for FILTER tier"):
            get_tier_config(LiquidityTier.FILTER)


class TestSpreadCostCalculation:
    """Test spread cost calculation."""
    
    def test_spread_cost_tight_spread(self):
        """Test spread cost with tight spread."""
        bid = 0.50
        ask = 0.51
        spread_cost = calculate_spread_cost(bid, ask)
        # Mid = 0.505, spread = 0.01, cost = 0.01/0.505 = ~0.0198 = 1.98%
        assert 0.019 < spread_cost < 0.020
    
    def test_spread_cost_wide_spread(self):
        """Test spread cost with wide spread."""
        bid = 0.40
        ask = 0.60
        spread_cost = calculate_spread_cost(bid, ask)
        # Mid = 0.50, spread = 0.20, cost = 0.20/0.50 = 0.40 = 40%
        assert abs(spread_cost - 0.40) < 0.01
    
    def test_spread_cost_zero_prices(self):
        """Test spread cost with zero prices."""
        spread_cost = calculate_spread_cost(0.0, 0.0)
        assert spread_cost == 0.0
    
    def test_spread_cost_negative_spread(self):
        """Test spread cost doesn't go negative (crossed market)."""
        bid = 0.60
        ask = 0.40
        spread_cost = calculate_spread_cost(bid, ask)
        assert spread_cost >= 0.0


class TestKellyAdjustment:
    """Test Kelly fraction adjustment for liquidity."""
    
    def test_high_tier_no_adjustment(self):
        """Test HIGH tier with no spread penalty."""
        market = create_test_market(Decimal("100000"))
        kelly_fraction = 0.5
        
        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=None,
        )
        
        assert tier == LiquidityTier.HIGH
        assert adjusted == kelly_fraction  # No adjustment
        assert len(warnings) == 0
    
    def test_medium_tier_kelly_reduction(self):
        """Test MEDIUM tier Kelly reduction.

        NOTE: Multiplier raised from 0.5 to 0.7 for paper trading.
        """
        market = create_test_market(Decimal("25000"))
        kelly_fraction = 0.5

        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=None,
        )

        assert tier == LiquidityTier.MEDIUM
        assert adjusted == 0.35  # 0.5 * 0.7 multiplier
        assert any("70%" in w for w in warnings)

    def test_low_tier_kelly_reduction(self):
        """Test LOW tier Kelly reduction.

        NOTE: Multiplier raised from 0.2 to 0.4 for paper trading.
        """
        market = create_test_market(Decimal("2000"))
        kelly_fraction = 0.5

        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=None,
        )

        assert tier == LiquidityTier.LOW
        assert adjusted == 0.2  # 0.5 * 0.4 multiplier
        assert any("40%" in w for w in warnings)

    def test_filter_tier_zero_kelly(self):
        """Test FILTER tier sets Kelly to zero.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        market = create_test_market(Decimal("0.50"))
        kelly_fraction = 0.5

        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=None,
        )

        assert tier == LiquidityTier.FILTER
        assert adjusted == 0.0
        assert any("filtered" in w.lower() for w in warnings)
    
    def test_spread_penalty_high_tier(self):
        """Test spread penalty on HIGH tier."""
        market = create_test_market(Decimal("100000"))
        kelly_fraction = 0.5
        spread_cost = 0.10  # 10% spread cost
        
        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=spread_cost,
        )
        
        assert tier == LiquidityTier.HIGH
        # penalty_factor = 5.0 for HIGH tier
        # penalty = 1.0 - (0.10 * 5.0) = 0.5
        # adjusted = 0.5 * 0.5 = 0.25
        assert abs(adjusted - 0.25) < 0.01
        assert any("spread cost" in w.lower() for w in warnings)
    
    def test_spread_penalty_low_tier(self):
        """Test spread penalty on LOW tier (more tolerant).

        NOTE: Multiplier raised from 0.2 to 0.4 for paper trading.
        """
        market = create_test_market(Decimal("2000"))
        kelly_fraction = 0.5
        spread_cost = 0.10  # 10% spread cost

        adjusted, tier, warnings = adjust_kelly_for_liquidity(
            kelly_fraction=kelly_fraction,
            market=market,
            spread_cost=spread_cost,
        )

        assert tier == LiquidityTier.LOW
        # Tier multiplier = 0.4, penalty_factor = 1.0 for LOW tier
        # penalty = 1.0 - (0.10 * 1.0) = 0.90
        # adjusted = 0.5 * 0.4 * 0.90 = 0.18
        assert abs(adjusted - 0.18) < 0.01


class TestLiquidityTierAnalyzer:
    """Test liquidity tier analyzer service."""
    
    def test_analyze_high_liquidity_market(self):
        """Test analyzing high liquidity market."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("100000"))
        
        analysis = analyzer.analyze_market(market)
        
        assert analysis.market_id == market.id
        assert analysis.tier == LiquidityTier.HIGH
        assert analysis.is_tradeable
        assert not analysis.requires_caution
        assert analysis.config is not None
        assert analysis.recommended_max_size > 0
    
    def test_analyze_low_liquidity_market(self):
        """Test analyzing low liquidity market."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("2000"))
        
        analysis = analyzer.analyze_market(market)
        
        assert analysis.tier == LiquidityTier.LOW
        assert analysis.is_tradeable
        assert analysis.requires_caution
        assert len(analysis.warnings) > 0
        assert analysis.recommended_max_size <= Decimal("500")
    
    def test_analyze_filter_tier_market(self):
        """Test analyzing filtered market.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("0.50"))

        analysis = analyzer.analyze_market(market)

        assert analysis.tier == LiquidityTier.FILTER
        assert not analysis.is_tradeable
        assert analysis.recommended_max_size == Decimal("0")
    
    def test_recommended_max_size_high_tier(self):
        """Test recommended max size for HIGH tier (10% of liquidity)."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("100000"))
        
        analysis = analyzer.analyze_market(market)
        
        # Should be 10% of liquidity = $10,000
        assert analysis.recommended_max_size == Decimal("10000")
    
    def test_recommended_max_size_medium_tier(self):
        """Test recommended max size for MEDIUM tier (5% of liquidity)."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("20000"))
        
        analysis = analyzer.analyze_market(market)
        
        # Should be 5% of liquidity = $1,000
        assert analysis.recommended_max_size == Decimal("1000")
    
    def test_recommended_max_size_low_tier_capped(self):
        """Test recommended max size for LOW tier (capped at $500)."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("50000"))  # High liquidity but LOW tier threshold
        
        # Force LOW tier by setting liquidity in LOW range
        market.liquidity = Decimal("2000")
        market.volume_24h = Decimal("2000")
        
        analysis = analyzer.analyze_market(market)
        
        # Should be 2% of liquidity ($40) or config max ($500), whichever is lower
        assert analysis.recommended_max_size <= Decimal("500")
    
    def test_portfolio_analysis_empty(self):
        """Test portfolio analysis with no markets."""
        analyzer = LiquidityTierAnalyzer()
        profile = analyzer.analyze_portfolio([])
        
        assert profile.total_markets == 0
        assert profile.total_liquidity == Decimal("0")
        assert profile.filter_rate == 0.0
    
    def test_portfolio_analysis_mixed_tiers(self):
        """Test portfolio analysis with mixed liquidity tiers.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        analyzer = LiquidityTierAnalyzer()
        markets = [
            create_test_market(Decimal("100000"), "market_1"),  # HIGH
            create_test_market(Decimal("50000"), "market_2"),   # HIGH
            create_test_market(Decimal("25000"), "market_3"),   # MEDIUM
            create_test_market(Decimal("2000"), "market_4"),    # LOW
            create_test_market(Decimal("0.50"), "market_5"),    # FILTER
        ]

        profile = analyzer.analyze_portfolio(markets)

        assert profile.total_markets == 5
        assert profile.tier_distribution[LiquidityTier.HIGH] == 2
        assert profile.tier_distribution[LiquidityTier.MEDIUM] == 1
        assert profile.tier_distribution[LiquidityTier.LOW] == 1
        assert profile.tier_distribution[LiquidityTier.FILTER] == 1
        assert profile.filtered_count == 1
        assert profile.filter_rate == 0.2  # 1/5
        assert profile.high_liquidity_rate == 0.4  # 2/5
    
    def test_get_tradeable_markets(self):
        """Test filtering tradeable markets.

        NOTE: FILTER threshold temporarily lowered to < $1.
        """
        analyzer = LiquidityTierAnalyzer()
        markets = [
            create_test_market(Decimal("100000"), "market_1"),  # HIGH - tradeable
            create_test_market(Decimal("2000"), "market_2"),    # LOW - tradeable
            create_test_market(Decimal("0.50"), "market_3"),    # FILTER - not tradeable
            create_test_market(Decimal("0.25"), "market_4"),    # FILTER - not tradeable
        ]

        tradeable = analyzer.get_tradeable_markets(markets)

        assert len(tradeable) == 2
        assert all(m.liquidity >= 1 for m in tradeable)
    
    def test_analyzer_caching(self):
        """Test analysis result caching."""
        analyzer = LiquidityTierAnalyzer()
        market = create_test_market(Decimal("100000"))
        
        # First call
        analysis1 = analyzer.analyze_market(market, cache=True)
        
        # Second call should return cached result
        analysis2 = analyzer.analyze_market(market, cache=True)
        
        assert analysis1 is analysis2  # Same object reference
        
        # Clear cache and analyze again
        analyzer.clear_cache()
        analysis3 = analyzer.analyze_market(market, cache=True)
        
        assert analysis1 is not analysis3  # Different object reference


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
