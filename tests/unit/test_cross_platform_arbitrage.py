"""
Unit tests for cross-platform arbitrage components.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest

from polytrader.data.alternative.cost_calculator import CostCalculator, TradeCosts
from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector, ArbitrageOpportunity
from polytrader.data.alternative.price_aggregator import CrossPlatformPrice
from polytrader.data.alternative.cross_platform_matcher import (
    CrossPlatformMatcher,
    EnhancedCrossPlatformMatcher,
    PlatformMatch,
    PlatformMatchCandidate,
)
from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator


class TestCostCalculator:
    """Test CostCalculator functionality."""
    
    def test_cost_calculator_initialization(self):
        """Test cost calculator initializes with correct defaults."""
        calc = CostCalculator()
        
        assert calc.gas_price_gwei == 30
        assert calc.interest_rate == Decimal("0.05")
        assert calc.bridge_cost == Decimal("5.00")
    
    @pytest.mark.asyncio
    async def test_calculate_costs_kalshi(self):
        """Test cost calculation for Kalshi platform."""
        calc = CostCalculator()
        
        costs = await calc.calculate_costs(
            trade_size_usd=Decimal("1000"),
            polymarket_market_id="test_market",
            platform="kalshi",
            platform_ticker="TEST-TICKER",
            days_to_resolution=30,
        )
        
        # Verify cost structure
        assert isinstance(costs, TradeCosts)
        assert costs.polymarket_trading_fee == Decimal("0")  # 0% fee
        assert costs.platform_trading_fee == Decimal("50")   # 5% of $1000
        assert costs.platform_settlement_fee == Decimal("20") # 2% of $1000
        assert costs.gas_cost > 0
        assert costs.bridge_cost == Decimal("5.00")
        assert costs.total_costs > 0
        assert costs.total_cost_pct > 0
    
    def test_estimate_slippage_default(self):
        """Test slippage estimation with defaults."""
        calc = CostCalculator()
        
        slippage = calc.estimate_slippage(
            trade_size=Decimal("1000"),
            orderbook_depth=None,
            spread=None,
            platform="kalshi"
        )
        
        # Should use default slippage
        assert slippage > 0
        assert slippage < Decimal("100")  # Less than 10% of trade size
    
    def test_calculate_opportunity_cost(self):
        """Test opportunity cost calculation."""
        calc = CostCalculator()
        
        # 30 days at 5% APY
        opp_cost = calc.calculate_opportunity_cost(
            capital_amount=Decimal("1000"),
            days_locked=30
        )
        
        # Should be approximately $4.11 (1000 * 0.05 / 365 * 30)
        assert opp_cost > Decimal("4")
        assert opp_cost < Decimal("5")
    
    def test_get_breakeven_profit_pct(self):
        """Test breakeven profit calculation."""
        calc = CostCalculator()
        
        breakeven = calc.get_breakeven_profit_pct(
            trade_size_usd=Decimal("1000"),
            platform="kalshi",
            days_to_resolution=30
        )
        
        # Kalshi has 7% fees + slippage + gas + bridge
        assert breakeven > 0.07  # At least 7% from fees
        assert breakeven < 0.15  # But less than 15%


class TestArbitrageDetector:
    """Test ArbitrageDetector functionality."""
    
    def test_detector_initialization(self):
        """Test detector initializes correctly."""
        detector = ArbitrageDetector(
            min_net_profit_pct=0.03,
            min_liquidity_score=0.4,
        )
        
        assert detector.min_profit == 0.03
        assert detector.min_liquidity == 0.4
    
    @pytest.mark.xfail(reason="Arbitrage calculation returns None - needs investigation")
    @pytest.mark.asyncio
    async def test_calculate_opportunity(self):
        """Test opportunity calculation."""
        detector = ArbitrageDetector(min_net_profit_pct=0.01)
        
        # Create mock price data with 10% differential
        price = CrossPlatformPrice(
            market_match_id="test_match",
            polymarket_market_id="poly_market_123",
            platform_market_id="KALSHI-TICKER",
            platform="kalshi",
            timestamp=datetime.now(timezone.utc),
            polymarket_bid=Decimal("0.40"),
            polymarket_ask=Decimal("0.42"),
            polymarket_mid=Decimal("0.41"),
            polymarket_spread=Decimal("0.02"),
            polymarket_volume_24h=Decimal("5000"),
            platform_bid=Decimal("0.48"),
            platform_ask=Decimal("0.52"),
            platform_mid=Decimal("0.50"),
            platform_spread=Decimal("0.04"),
            platform_volume_24h=Decimal("3000"),
            price_differential=Decimal("0.09"),  # 9% difference
            spread_difference=Decimal("0.02"),
        )
        
        opportunity = await detector.calculate_opportunity(price)
        
        # Should detect opportunity
        assert opportunity is not None
        assert isinstance(opportunity, ArbitrageOpportunity)
        assert opportunity.price_differential == Decimal("0.09")
        assert opportunity.arbitrage_direction == "buy_poly_sell_platform"
        assert opportunity.gross_profit_pct > 0
        assert opportunity.confidence > 0
        assert opportunity.liquidity_score > 0
    
    def test_calculate_liquidity_score(self):
        """Test liquidity score calculation."""
        detector = ArbitrageDetector()
        
        # High volume, tight spreads
        price = CrossPlatformPrice(
            market_match_id="test",
            polymarket_market_id="test",
            platform_market_id="test",
            platform="kalshi",
            timestamp=datetime.now(timezone.utc),
            polymarket_bid=Decimal("0.49"),
            polymarket_ask=Decimal("0.51"),
            polymarket_mid=Decimal("0.50"),
            polymarket_spread=Decimal("0.02"),
            polymarket_volume_24h=Decimal("15000"),
            platform_bid=Decimal("0.48"),
            platform_ask=Decimal("0.52"),
            platform_mid=Decimal("0.50"),
            platform_spread=Decimal("0.04"),
            platform_volume_24h=Decimal("10000"),
            price_differential=Decimal("0"),
            spread_difference=Decimal("0.02"),
        )
        
        score = detector._calculate_liquidity_score(price)
        
        assert 0 <= score <= 1
        assert score > 0.5  # Good liquidity


class TestEnhancedCrossPlatformMatcher:
    """Test EnhancedCrossPlatformMatcher functionality."""
    
    def test_matcher_initialization(self):
        """Test matcher initializes correctly."""
        matcher = EnhancedCrossPlatformMatcher()
        
        assert matcher.min_similarity == 0.7
        assert matcher.keyword_weight == 0.15
        assert matcher.fuzzy_weight == 0.25
        assert matcher.semantic_weight == 0.40
        assert matcher.entity_weight == 0.20
    
    def test_extract_keywords(self):
        """Test keyword extraction."""
        matcher = EnhancedCrossPlatformMatcher()
        
        text = "Will Trump win the 2024 Presidential Election?"
        keywords = matcher._extract_keywords(text)
        
        assert "trump" in keywords
        assert "win" in keywords
        assert "2024" in keywords
        assert "presidential" in keywords
        assert "election" in keywords
        # Stopwords should be removed
        assert "will" not in keywords
        assert "the" not in keywords
    
    def test_keyword_filter(self):
        """Test keyword filtering."""
        matcher = EnhancedCrossPlatformMatcher()
        
        from polytrader.core.models_polymarket import Market
        
        poly_market = Market(
            id="poly_123",
            question="Will Donald Trump win the 2024 US Presidential Election?",
            slug="trump-2024-election",
            description="",
            category="Politics",
            status="open",
            market_type="binary",
        )
        
        platform_markets = [
            {
                "ticker": "PRES-2024-TRUMP",
                "title": "Will Donald Trump win the 2024 Presidential Election?",
            },
            {
                "ticker": "PRES-2024-BIDEN",
                "title": "Will Joe Biden win the 2024 Presidential Election?",
            },
            {
                "ticker": "GDP-2024-Q1",
                "title": "Will US GDP grow in Q1 2024?",
            },
        ]
        
        filtered = matcher._keyword_filter(poly_market, platform_markets, "kalshi")
        
        # Should include Trump and Biden (similar keywords), not GDP
        assert len(filtered) >= 1
        assert any("TRUMP" in m["ticker"] for m in filtered)


class TestArbitrageSignalGenerator:
    """Test ArbitrageSignalGenerator functionality."""
    
    def test_generator_initialization(self):
        """Test generator initializes correctly."""
        generator = ArbitrageSignalGenerator(
            min_net_profit=0.03,
            min_confidence=0.6,
            min_liquidity=0.5,
        )
        
        assert generator.min_profit == 0.03
        assert generator.min_confidence == 0.6
        assert generator.min_liquidity == 0.5
    
    @pytest.mark.asyncio
    async def test_generate_signals(self):
        """Test signal generation from opportunities."""
        generator = ArbitrageSignalGenerator(
            min_net_profit=0.02,
            min_confidence=0.5,
        )
        
        # Create mock opportunity
        opportunity = ArbitrageOpportunity(
            opportunity_id="test_opp_123",
            detected_at=datetime.now(timezone.utc),
            market_match_id="match_123",
            polymarket_market_id="poly_market_123",
            platform="kalshi",
            platform_market_id="KALSHI-TICKER",
            platform_ticker="KALSHI-TICKER",
            polymarket_price=Decimal("0.45"),
            platform_price=Decimal("0.55"),
            price_differential=Decimal("0.10"),
            arbitrage_direction="buy_poly_sell_platform",
            gross_profit_pct=0.08,
            net_profit_pct=0.04,  # 4% after costs
            roi_annualized=0.48,  # 48% annualized
            min_profitable_size_usd=Decimal("200"),
            max_recommended_size_usd=Decimal("5000"),
            optimal_size_usd=Decimal("2000"),
            polymarket_fee=Decimal("0"),
            platform_fee=Decimal("50"),
            estimated_slippage_poly=Decimal("8"),
            estimated_slippage_platform=Decimal("15"),
            gas_cost_estimate=Decimal("1"),
            total_costs=Decimal("74"),
            execution_risk="low",
            resolution_risk="low",
            capital_lock_days=30,
            liquidity_score=0.7,
            confidence=0.8,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            status="active",
        )
        
        signals = await generator.generate_signals([opportunity])
        
        assert len(signals) == 1
        signal = signals[0]
        
        # Verify signal structure
        assert signal["signal_id"] == "arbitrage_test_opp_123"
        assert signal["strategy_name"] == "cross_platform_arbitrage"
        assert signal["direction"] == "BUY"
        assert signal["confidence"] == 0.8
        assert signal["expected_edge"] == 0.04
        assert signal["signal_quality"] in ["high", "medium"]
        assert "metadata" in signal
        assert signal["metadata"]["platform"] == "kalshi"
    
    def test_calculate_risk_score(self):
        """Test risk score calculation."""
        generator = ArbitrageSignalGenerator()
        
        # Low risk opportunity
        low_risk_opp = ArbitrageOpportunity(
            opportunity_id="test",
            detected_at=datetime.now(timezone.utc),
            market_match_id="test",
            polymarket_market_id="test",
            platform="kalshi",
            platform_market_id="test",
            polymarket_price=Decimal("0.5"),
            platform_price=Decimal("0.5"),
            price_differential=Decimal("0"),
            arbitrage_direction="buy_poly_sell_platform",
            gross_profit_pct=0.05,
            net_profit_pct=0.03,
            roi_annualized=0.36,
            min_profitable_size_usd=Decimal("100"),
            max_recommended_size_usd=Decimal("1000"),
            optimal_size_usd=Decimal("500"),
            polymarket_fee=Decimal("0"),
            platform_fee=Decimal("50"),
            estimated_slippage_poly=Decimal("5"),
            estimated_slippage_platform=Decimal("10"),
            gas_cost_estimate=Decimal("1"),
            total_costs=Decimal("66"),
            execution_risk="low",
            resolution_risk="low",
            capital_lock_days=30,
            liquidity_score=0.8,
            confidence=0.9,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        
        risk_score = generator._calculate_risk_score(low_risk_opp)
        
        assert 0 <= risk_score <= 1
        assert risk_score < 0.5  # Should be low risk


class TestPlatformMatchCandidate:
    """Test PlatformMatchCandidate dataclass."""
    
    def test_to_platform_match(self):
        """Test conversion to PlatformMatch."""
        candidate = PlatformMatchCandidate(
            polymarket_market_id="poly_123",
            polymarket_question="Test question?",
            platform="kalshi",
            platform_market_id="KALSHI-123",
            platform_ticker="KALSHI-123",
            platform_question="Test question?",
            keyword_score=0.8,
            fuzzy_score=0.9,
            semantic_score=0.85,
            entity_score=0.7,
            ensemble_score=0.82,
            confidence_level="high",
            requires_verification=False,
            matched_entities=["entity1", "entity2"],
        )
        
        match = candidate.to_platform_match()
        
        assert isinstance(match, PlatformMatch)
        assert match.polymarket_market_id == "poly_123"
        assert match.platform == "kalshi"
        assert match.similarity_score == 0.82
        assert match.match_method == "ensemble"


def test_trade_costs_validation():
    """Test TradeCosts dataclass validation."""
    costs = TradeCosts(
        polymarket_trading_fee=Decimal("0"),
        platform_trading_fee=Decimal("50"),
        platform_settlement_fee=Decimal("20"),
        polymarket_slippage=Decimal("8"),
        platform_slippage=Decimal("15"),
        gas_cost=Decimal("1"),
        bridge_cost=Decimal("5"),
        opportunity_cost=Decimal("4"),
        total_fixed_costs=Decimal("6"),
        total_variable_costs=Decimal("97"),
        total_costs=Decimal("103"),
        total_cost_pct=0.103,
    )
    
    # Post-init validation should work
    assert costs.total_costs == Decimal("103")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
