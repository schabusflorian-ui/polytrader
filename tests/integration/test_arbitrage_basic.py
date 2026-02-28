"""
Basic integration tests for cross-platform arbitrage (minimal dependencies).
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest

from tests.integration.conftest import requires_postgres_compatible_db


# Skip all tests in this module if SQLite cannot handle the schema
pytestmark = requires_postgres_compatible_db



class TestCostCalculatorBasic:
    """Basic tests for CostCalculator without external dependencies."""
    
    @pytest.mark.asyncio
    async def test_cost_calculation(self):
        """Test basic cost calculation."""
        from polytrader.data.alternative.cost_calculator import CostCalculator
        
        calc = CostCalculator()
        
        costs = await calc.calculate_costs(
            trade_size_usd=Decimal("1000"),
            polymarket_market_id="test_market",
            platform="kalshi",
            platform_ticker="TEST-TICKER",
            days_to_resolution=30,
        )
        
        # Basic validations
        assert costs.total_costs > 0
        assert costs.total_cost_pct > 0
        assert costs.total_cost_pct < 0.20  # Less than 20%
        
        # Kalshi specific
        assert costs.platform_trading_fee == Decimal("50")  # 5% of $1000
        assert costs.platform_settlement_fee == Decimal("20")  # 2% of $1000
        
        print(f"\n✅ Cost Calculation Test Passed:")
        print(f"   Trade Size: ${float(Decimal('1000')):,.0f}")
        print(f"   Total Costs: ${float(costs.total_costs):,.2f}")
        print(f"   Cost %: {costs.total_cost_pct:.2%}")
        print(f"   Breakdown:")
        print(f"     - Platform Fees: ${float(costs.platform_trading_fee + costs.platform_settlement_fee):,.2f}")
        print(f"     - Slippage: ${float(costs.polymarket_slippage + costs.platform_slippage):,.2f}")
        print(f"     - Gas: ${float(costs.gas_cost):,.2f}")
        print(f"     - Bridge: ${float(costs.bridge_cost):,.2f}")
        print(f"     - Opportunity Cost: ${float(costs.opportunity_cost):,.2f}")


class TestArbitrageDetectorBasic:
    """Basic tests for ArbitrageDetector."""
    
    @pytest.mark.asyncio
    async def test_opportunity_detection(self):
        """Test detecting a clear arbitrage opportunity."""
        from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector
        from polytrader.data.alternative.price_aggregator import CrossPlatformPrice
        
        detector = ArbitrageDetector(min_net_profit_pct=0.01)
        
        # Create a clear arbitrage opportunity (10% price difference)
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
            price_differential=Decimal("0.09"),
            spread_difference=Decimal("0.02"),
        )
        
        opportunity = await detector.calculate_opportunity(price)
        
        assert opportunity is not None
        assert opportunity.price_differential == Decimal("0.09")
        assert opportunity.gross_profit_pct > 0
        assert opportunity.net_profit_pct > 0
        assert 0 < opportunity.confidence <= 1
        assert 0 < opportunity.liquidity_score <= 1
        assert opportunity.optimal_size_usd > 0
        
        print(f"\n✅ Opportunity Detection Test Passed:")
        print(f"   Market: {opportunity.polymarket_market_id}")
        print(f"   Direction: {opportunity.arbitrage_direction}")
        print(f"   Price Differential: {float(opportunity.price_differential):.2%}")
        print(f"   Gross Profit: {opportunity.gross_profit_pct:.2%}")
        print(f"   Net Profit: {opportunity.net_profit_pct:.2%}")
        print(f"   Confidence: {opportunity.confidence:.1%}")
        print(f"   Liquidity Score: {opportunity.liquidity_score:.1%}")
        print(f"   Optimal Size: ${float(opportunity.optimal_size_usd):,.0f}")


class TestSignalGeneratorBasic:
    """Basic tests for ArbitrageSignalGenerator."""
    
    @pytest.mark.asyncio
    async def test_signal_generation(self):
        """Test generating signals from opportunities."""
        from polytrader.data.alternative.arbitrage_detector import ArbitrageOpportunity
        from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator
        
        generator = ArbitrageSignalGenerator(
            min_net_profit=0.02,
            min_confidence=0.5,
        )
        
        # Create a good opportunity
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
            net_profit_pct=0.04,
            roi_annualized=0.48,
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
        
        # Verify essential signal fields
        assert "signal_id" in signal
        assert "strategy_name" in signal
        assert signal["strategy_name"] == "cross_platform_arbitrage"
        assert signal["direction"] == "BUY"
        assert signal["confidence"] == 0.8
        assert signal["expected_edge"] == 0.04
        assert "metadata" in signal
        
        print(f"\n✅ Signal Generation Test Passed:")
        print(f"   Signal ID: {signal['signal_id']}")
        print(f"   Direction: {signal['direction']}")
        print(f"   Confidence: {signal['confidence']:.1%}")
        print(f"   Expected Edge: {signal['expected_edge']:.2%}")
        print(f"   Quality: {signal['signal_quality']}")
        print(f"   Position Size: ${signal['recommended_position_size']:,.0f}")


class TestEndToEnd:
    """End-to-end integration test."""
    
    @pytest.mark.asyncio
    async def test_full_pipeline(self):
        """Test the complete arbitrage detection pipeline."""
        from polytrader.data.alternative.price_aggregator import CrossPlatformPrice
        from polytrader.data.alternative.arbitrage_detector import ArbitrageDetector
        from polytrader.signals.polymarket.arbitrage_signal import ArbitrageSignalGenerator
        
        print("\n" + "="*60)
        print("RUNNING END-TO-END ARBITRAGE PIPELINE TEST")
        print("="*60)
        
        # Step 1: Create price data
        print("\n1️⃣  Creating mock price data...")
        price = CrossPlatformPrice(
            market_match_id="test_match_e2e",
            polymarket_market_id="poly_market_e2e",
            platform_market_id="KALSHI-E2E",
            platform="kalshi",
            timestamp=datetime.now(timezone.utc),
            polymarket_bid=Decimal("0.35"),
            polymarket_ask=Decimal("0.37"),
            polymarket_mid=Decimal("0.36"),
            polymarket_spread=Decimal("0.02"),
            polymarket_volume_24h=Decimal("10000"),
            platform_bid=Decimal("0.43"),
            platform_ask=Decimal("0.47"),
            platform_mid=Decimal("0.45"),
            platform_spread=Decimal("0.04"),
            platform_volume_24h=Decimal("8000"),
            price_differential=Decimal("0.09"),
            spread_difference=Decimal("0.02"),
        )
        print(f"   ✓ Polymarket price: {float(price.polymarket_mid):.2f}")
        print(f"   ✓ Kalshi price: {float(price.platform_mid):.2f}")
        print(f"   ✓ Differential: {float(price.price_differential):.2%}")
        
        # Step 2: Detect arbitrage
        print("\n2️⃣  Detecting arbitrage opportunity...")
        detector = ArbitrageDetector(min_net_profit_pct=0.01)
        opportunity = await detector.calculate_opportunity(price)
        
        assert opportunity is not None
        print(f"   ✓ Opportunity detected!")
        print(f"   ✓ Net profit: {opportunity.net_profit_pct:.2%}")
        print(f"   ✓ Confidence: {opportunity.confidence:.1%}")
        
        # Step 3: Generate signal
        print("\n3️⃣  Generating trading signal...")
        generator = ArbitrageSignalGenerator(min_net_profit=0.01)
        signals = await generator.generate_signals([opportunity])
        
        assert len(signals) == 1
        signal = signals[0]
        print(f"   ✓ Signal generated!")
        print(f"   ✓ Direction: {signal['direction']}")
        print(f"   ✓ Quality: {signal['signal_quality']}")
        
        # Step 4: Verify signal structure
        print("\n4️⃣  Validating signal structure...")
        required_fields = [
            "signal_id", "strategy_name", "market_id", "timestamp",
            "direction", "strength", "confidence", "expected_edge",
            "risk_score", "primary_reason", "metadata"
        ]
        for field in required_fields:
            assert field in signal, f"Missing field: {field}"
        print(f"   ✓ All {len(required_fields)} required fields present")
        
        print("\n" + "="*60)
        print("✅ END-TO-END TEST PASSED!")
        print("="*60)
        print(f"\nPipeline Summary:")
        print(f"  Input: Price differential of {float(price.price_differential):.2%}")
        print(f"  Output: Trading signal with {opportunity.net_profit_pct:.2%} expected edge")
        print(f"  Status: Ready for execution")
        print()


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, "-v", "-s", "--tb=short"])
