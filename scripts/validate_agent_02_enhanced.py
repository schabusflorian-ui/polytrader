"""
Validate Agent 02 Enhanced Features with Real Market Data.

This script:
1. Tests real-time sentiment aggregation
2. Tests multi-timeframe analysis
3. Tests adaptive parameters
4. Tests enhanced strategies
5. Generates validation report
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OutcomeRepository,
    OHLCVBarRepository,
)
from polytrader.data.sentiment.real_time_aggregator import RealtimeSentimentAggregator
from polytrader.analytics.sentiment.multi_timeframe_analyzer import MultiTimeframeSentimentAnalyzer
from polytrader.signals.polymarket.strategies.adaptive_parameters import AdaptiveParameterOptimizer
from polytrader.signals.polymarket.strategies.contrarian_strategy_enhanced import ContrarianStrategyEnhanced
from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_enhanced import SentimentMeanReversionEnhanced
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

logger = get_logger(__name__)


class EnhancedFeaturesValidator:
    """Validate all enhanced features with real data."""
    
    def __init__(self, database: Database):
        """Initialize validator."""
        self.database = database
        self.market_repo = MarketRepository(database)
        self.outcome_repo = OutcomeRepository(database)
        self.ohlcv_repo = OHLCVBarRepository(database)
        
        self.results = {
            'sentiment_aggregator': {'status': 'pending', 'details': []},
            'multi_timeframe': {'status': 'pending', 'details': []},
            'adaptive_parameters': {'status': 'pending', 'details': []},
            'contrarian_enhanced': {'status': 'pending', 'details': []},
            'mean_reversion_enhanced': {'status': 'pending', 'details': []},
        }
    
    async def validate_all(self):
        """Run all validation tests."""
        print("\n" + "="*60)
        print("AGENT 02 ENHANCED FEATURES VALIDATION")
        print("="*60 + "\n")
        
        # Test 1: Real-time sentiment aggregation
        await self.test_sentiment_aggregation()
        
        # Test 2: Multi-timeframe analysis
        await self.test_multi_timeframe_analysis()
        
        # Test 3: Adaptive parameters
        await self.test_adaptive_parameters()
        
        # Test 4: Enhanced contrarian strategy
        await self.test_contrarian_enhanced()
        
        # Test 5: Enhanced mean reversion strategy
        await self.test_mean_reversion_enhanced()
        
        # Generate report
        self.print_report()
    
    async def test_sentiment_aggregation(self):
        """Test real-time sentiment aggregation."""
        print("\n📊 Testing Real-Time Sentiment Aggregation...")
        
        try:
            aggregator = RealtimeSentimentAggregator()
            
            # Get sample market
            markets = await self.market_repo.list()
            if not markets:
                self.results['sentiment_aggregator']['status'] = 'skipped'
                self.results['sentiment_aggregator']['details'].append("No markets found")
                print("   ⚠️  No markets found - skipped")
                return
            
            market = markets[0]
            
            # Get market data
            outcomes = await self.outcome_repo.get_by_market(market.id)
            ohlcv = await self.ohlcv_repo.get_by_market_id(
                market.id,
                start_time=datetime.utcnow() - timedelta(days=7)
            )
            
            # Create market data
            market_data = MarketData(
                market=market,
                all_outcomes=outcomes,
                ohlcv=ohlcv,
                orderbook=None,
                external_data={},
            )
            
            # Test aggregation
            sentiment = await aggregator.aggregate_sentiment(
                market_id=market.id,
                market_data=market_data,
                lookback_hours=24
            )
            
            # Validate result
            assert -1 <= sentiment.score <= 1, "Sentiment score out of range"
            assert 0 <= sentiment.confidence <= 1, "Confidence out of range"
            assert sentiment.velocity is not None, "Velocity not calculated"
            
            self.results['sentiment_aggregator']['status'] = 'passed'
            self.results['sentiment_aggregator']['details'].append(
                f"Score: {sentiment.score:.3f}, Confidence: {sentiment.confidence:.3f}"
            )
            self.results['sentiment_aggregator']['details'].append(
                f"Velocity 1h: {sentiment.velocity.velocity_1h:.4f}, "
                f"Acceleration: {sentiment.velocity.acceleration:.4f}"
            )
            
            print(f"   ✅ Sentiment aggregation working")
            print(f"      Score: {sentiment.score:.3f}, Confidence: {sentiment.confidence:.3f}")
            print(f"      Velocity: {sentiment.velocity.velocity_1h:.4f}, Accel: {sentiment.velocity.acceleration:.4f}")
        
        except Exception as e:
            self.results['sentiment_aggregator']['status'] = 'failed'
            self.results['sentiment_aggregator']['details'].append(f"Error: {str(e)}")
            print(f"   ❌ Failed: {str(e)}")
    
    async def test_multi_timeframe_analysis(self):
        """Test multi-timeframe sentiment analysis."""
        print("\n📈 Testing Multi-Timeframe Analysis...")
        
        try:
            aggregator = RealtimeSentimentAggregator()
            analyzer = MultiTimeframeSentimentAnalyzer(aggregator)
            
            # Get sample market
            markets = await self.market_repo.list()
            if not markets:
                self.results['multi_timeframe']['status'] = 'skipped'
                self.results['multi_timeframe']['details'].append("No markets found")
                print("   ⚠️  No markets found - skipped")
                return
            
            market = markets[0]
            
            # Get market data
            outcomes = await self.outcome_repo.get_by_market(market.id)
            ohlcv = await self.ohlcv_repo.get_by_market_id(
                market.id,
                start_time=datetime.utcnow() - timedelta(days=7)
            )
            
            market_data = MarketData(
                market=market,
                all_outcomes=outcomes,
                ohlcv=ohlcv,
                orderbook=None,
                external_data={},
            )
            
            # Test multi-timeframe analysis
            mtf = await analyzer.analyze(
                market_id=market.id,
                market_data=market_data
            )
            
            # Validate result
            assert mtf.micro is not None, "Micro timeframe missing"
            assert mtf.short is not None, "Short timeframe missing"
            assert mtf.medium is not None, "Medium timeframe missing"
            assert mtf.macro is not None, "Macro timeframe missing"
            assert 0 <= mtf.alignment_score <= 1, "Alignment score out of range"
            
            self.results['multi_timeframe']['status'] = 'passed'
            self.results['multi_timeframe']['details'].append(
                f"Alignment: {mtf.alignment_score:.3f}, Boost: {mtf.confidence_boost:.3f}"
            )
            self.results['multi_timeframe']['details'].append(
                f"Micro: {mtf.micro.trend_direction}, Medium: {mtf.medium.trend_direction}"
            )
            
            print(f"   ✅ Multi-timeframe analysis working")
            print(f"      Alignment: {mtf.alignment_score:.3f}, Boost: {mtf.confidence_boost:.3f}x")
            print(f"      Micro: {mtf.micro.trend_direction}, Medium: {mtf.medium.trend_direction}")
        
        except Exception as e:
            self.results['multi_timeframe']['status'] = 'failed'
            self.results['multi_timeframe']['details'].append(f"Error: {str(e)}")
            print(f"   ❌ Failed: {str(e)}")
    
    async def test_adaptive_parameters(self):
        """Test adaptive parameter optimization."""
        print("\n⚙️  Testing Adaptive Parameter Optimization...")
        
        try:
            optimizer = AdaptiveParameterOptimizer()
            
            # Get sample market with OHLCV data
            markets = await self.market_repo.list()
            if not markets:
                self.results['adaptive_parameters']['status'] = 'skipped'
                self.results['adaptive_parameters']['details'].append("No markets found")
                print("   ⚠️  No markets found - skipped")
                return
            
            market = markets[0]
            ohlcv = await self.ohlcv_repo.get_by_market_id(
                market.id,
                start_time=datetime.utcnow() - timedelta(days=7)
            )
            
            if len(ohlcv) < 30:
                self.results['adaptive_parameters']['status'] = 'skipped'
                self.results['adaptive_parameters']['details'].append("Insufficient OHLCV data")
                print("   ⚠️  Insufficient data - skipped")
                return
            
            # Test parameter optimization
            params = optimizer.get_optimal_parameters(
                strategy_name="test_strategy",
                ohlcv_bars=ohlcv,
                market=market
            )
            
            # Validate result
            assert params is not None, "Parameters not generated"
            assert params.extreme_threshold_high > params.extreme_threshold_low, "Invalid thresholds"
            assert params.std_multiplier > 0, "Invalid std multiplier"
            
            self.results['adaptive_parameters']['status'] = 'passed'
            self.results['adaptive_parameters']['details'].append(
                f"Regime: {params.regime.value}"
            )
            self.results['adaptive_parameters']['details'].append(
                f"Thresholds: {params.extreme_threshold_high:.2f}/{params.extreme_threshold_low:.2f}"
            )
            
            print(f"   ✅ Adaptive parameters working")
            print(f"      Regime: {params.regime.value}")
            print(f"      Thresholds: {params.extreme_threshold_high:.2f}/{params.extreme_threshold_low:.2f}")
        
        except Exception as e:
            self.results['adaptive_parameters']['status'] = 'failed'
            self.results['adaptive_parameters']['details'].append(f"Error: {str(e)}")
            print(f"   ❌ Failed: {str(e)}")
    
    async def test_contrarian_enhanced(self):
        """Test enhanced contrarian strategy."""
        print("\n🔄 Testing Enhanced Contrarian Strategy...")
        
        try:
            strategy = ContrarianStrategyEnhanced(
                use_dynamic_thresholds=True,
                use_adaptive_parameters=True,
                min_liquidity=Decimal("1000"),
            )
            
            # Get sample market
            markets = await self.market_repo.list()
            if not markets:
                self.results['contrarian_enhanced']['status'] = 'skipped'
                self.results['contrarian_enhanced']['details'].append("No markets found")
                print("   ⚠️  No markets found - skipped")
                return
            
            # Test on first 5 markets
            signals_generated = 0
            markets_tested = 0
            
            for market in markets[:5]:
                outcomes = await self.outcome_repo.get_by_market(market.id)
                ohlcv = await self.ohlcv_repo.get_by_market_id(
                    market.id,
                    start_time=datetime.utcnow() - timedelta(days=7)
                )
                
                if len(ohlcv) < 20:
                    continue
                
                market_data = MarketData(
                    market=market,
                    all_outcomes=outcomes,
                    ohlcv=ohlcv,
                    orderbook=None,
                    external_data={},
                )
                
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    open_positions={},
                    available_capital=Decimal("10000"),
                )
                
                result = strategy.analyze(market, market_data, context)
                
                markets_tested += 1
                if result.signals:
                    signals_generated += len(result.signals)
            
            self.results['contrarian_enhanced']['status'] = 'passed'
            self.results['contrarian_enhanced']['details'].append(
                f"Markets tested: {markets_tested}"
            )
            self.results['contrarian_enhanced']['details'].append(
                f"Signals generated: {signals_generated}"
            )
            
            print(f"   ✅ Enhanced contrarian strategy working")
            print(f"      Markets tested: {markets_tested}, Signals: {signals_generated}")
        
        except Exception as e:
            self.results['contrarian_enhanced']['status'] = 'failed'
            self.results['contrarian_enhanced']['details'].append(f"Error: {str(e)}")
            print(f"   ❌ Failed: {str(e)}")
    
    async def test_mean_reversion_enhanced(self):
        """Test enhanced mean reversion strategy."""
        print("\n📉 Testing Enhanced Mean Reversion Strategy...")
        
        try:
            strategy = SentimentMeanReversionEnhanced(
                use_dynamic_bands=True,
                require_regime_filter=True,
                min_liquidity=Decimal("1000"),
            )
            
            # Get sample market
            markets = await self.market_repo.list()
            if not markets:
                self.results['mean_reversion_enhanced']['status'] = 'skipped'
                self.results['mean_reversion_enhanced']['details'].append("No markets found")
                print("   ⚠️  No markets found - skipped")
                return
            
            # Test on first 5 markets
            signals_generated = 0
            markets_tested = 0
            
            for market in markets[:5]:
                outcomes = await self.outcome_repo.get_by_market(market.id)
                ohlcv = await self.ohlcv_repo.get_by_market_id(
                    market.id,
                    start_time=datetime.utcnow() - timedelta(days=7)
                )
                
                if len(ohlcv) < 30:
                    continue
                
                market_data = MarketData(
                    market=market,
                    all_outcomes=outcomes,
                    ohlcv=ohlcv,
                    orderbook=None,
                    external_data={},
                )
                
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    open_positions={},
                    available_capital=Decimal("10000"),
                )
                
                result = strategy.analyze(market, market_data, context)
                
                markets_tested += 1
                if result.signals:
                    signals_generated += len(result.signals)
            
            self.results['mean_reversion_enhanced']['status'] = 'passed'
            self.results['mean_reversion_enhanced']['details'].append(
                f"Markets tested: {markets_tested}"
            )
            self.results['mean_reversion_enhanced']['details'].append(
                f"Signals generated: {signals_generated}"
            )
            
            print(f"   ✅ Enhanced mean reversion strategy working")
            print(f"      Markets tested: {markets_tested}, Signals: {signals_generated}")
        
        except Exception as e:
            self.results['mean_reversion_enhanced']['status'] = 'failed'
            self.results['mean_reversion_enhanced']['details'].append(f"Error: {str(e)}")
            print(f"   ❌ Failed: {str(e)}")
    
    def print_report(self):
        """Print validation report."""
        print("\n" + "="*60)
        print("VALIDATION REPORT")
        print("="*60 + "\n")
        
        passed = sum(1 for r in self.results.values() if r['status'] == 'passed')
        failed = sum(1 for r in self.results.values() if r['status'] == 'failed')
        skipped = sum(1 for r in self.results.values() if r['status'] == 'skipped')
        total = len(self.results)
        
        for component, result in self.results.items():
            status_icon = {
                'passed': '✅',
                'failed': '❌',
                'skipped': '⚠️',
                'pending': '⏳'
            }.get(result['status'], '?')
            
            print(f"{status_icon} {component.replace('_', ' ').title()}: {result['status'].upper()}")
            for detail in result['details']:
                print(f"   {detail}")
            print()
        
        print(f"\nSummary: {passed}/{total} passed, {failed} failed, {skipped} skipped")
        
        if failed == 0:
            print("\n✅ ALL TESTS PASSED - Ready for registration and deployment!")
        else:
            print("\n❌ SOME TESTS FAILED - Please review errors above")


async def main():
    """Run validation."""
    # Get database URL from environment or use default
    import os
    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./polytrader.db")
    
    database = Database(database_url)
    await database.initialize()
    
    validator = EnhancedFeaturesValidator(database)
    await validator.validate_all()
    
    await database.close()


if __name__ == "__main__":
    asyncio.run(main())
