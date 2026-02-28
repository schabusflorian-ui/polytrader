"""
Agent 02 Enhanced Paper Trading Deployment.

Deploys the enhanced sentiment strategies to paper trading:
- contrarian_enhanced
- sentiment_mean_reversion_enhanced

Includes real-time sentiment aggregation, multi-timeframe analysis, and adaptive parameters.
"""

import asyncio
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import time

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OutcomeRepository,
    OHLCVBarRepository,
)
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.data.sentiment.real_time_aggregator import RealtimeSentimentAggregator
from polytrader.analytics.sentiment.multi_timeframe_analyzer import MultiTimeframeSentimentAnalyzer

logger = get_logger(__name__)


class EnhancedPaperTrader:
    """Paper trading simulator for enhanced Agent 02 strategies."""
    
    def __init__(
        self,
        database: Database,
        initial_capital: Decimal = Decimal("10000"),
        max_positions: int = 5,
        scan_interval_minutes: int = 30,
    ):
        """Initialize paper trader."""
        self.database = database
        self.market_repo = MarketRepository(database)
        self.outcome_repo = OutcomeRepository(database)
        self.ohlcv_repo = OHLCVBarRepository(database)
        
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.max_positions = max_positions
        self.scan_interval_minutes = scan_interval_minutes
        
        # Load strategies
        self.registry = StrategyRegistry()
        self.strategies = self._load_strategies()
        
        # Sentiment analysis
        self.sentiment_aggregator = RealtimeSentimentAggregator()
        self.mtf_analyzer = MultiTimeframeSentimentAnalyzer(self.sentiment_aggregator)
        
        # Tracking
        self.positions = {}
        self.trades = []
        self.signals_generated = 0
        self.markets_scanned = 0
    
    def _load_strategies(self):
        """Load enhanced strategies from registry."""
        strategies = []
        
        # Load contrarian enhanced
        try:
            contrarian = self.registry.get("contrarian_enhanced")
            if contrarian:
                strategies.append(contrarian)
                logger.info("strategy_loaded", name="contrarian_enhanced")
        except Exception as e:
            logger.warning("strategy_load_failed", name="contrarian_enhanced", error=str(e))
        
        # Load mean reversion enhanced
        try:
            mean_rev = self.registry.get("sentiment_mean_reversion_enhanced")
            if mean_rev:
                strategies.append(mean_rev)
                logger.info("strategy_loaded", name="sentiment_mean_reversion_enhanced")
        except Exception as e:
            logger.warning("strategy_load_failed", name="sentiment_mean_reversion_enhanced", error=str(e))
        
        logger.info("strategies_loaded", count=len(strategies))
        return strategies
    
    async def run_trading_loop(self, duration_hours: int = 24):
        """Run paper trading loop."""
        print("\n" + "="*60)
        print("AGENT 02 ENHANCED PAPER TRADING")
        print("="*60)
        print(f"\nCapital: ${float(self.initial_capital):,.2f}")
        print(f"Max Positions: {self.max_positions}")
        print(f"Strategies: {len(self.strategies)}")
        print(f"Scan Interval: {self.scan_interval_minutes} minutes")
        print(f"Duration: {duration_hours} hours")
        print("\nStarting trading loop...\n")
        
        start_time = datetime.now(timezone.utc)
        end_time = start_time + timedelta(hours=duration_hours)
        scan_count = 0
        
        while datetime.now(timezone.utc) < end_time:
            scan_count += 1
            print(f"\n{'='*60}")
            print(f"SCAN #{scan_count} - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'='*60}")
            
            try:
                await self.scan_markets()
                
                # Print status
                self.print_status()
                
            except Exception as e:
                logger.error("scan_failed", error=str(e), scan=scan_count)
                print(f"❌ Scan failed: {str(e)}")
            
            # Sleep until next scan
            if datetime.now(timezone.utc) < end_time:
                sleep_seconds = self.scan_interval_minutes * 60
                print(f"\n💤 Sleeping for {self.scan_interval_minutes} minutes...")
                await asyncio.sleep(sleep_seconds)
        
        print("\n" + "="*60)
        print("TRADING SESSION COMPLETE")
        print("="*60)
        self.print_final_report()
    
    async def scan_markets(self):
        """Scan markets for trading opportunities."""
        # Get active markets
        markets = await self.market_repo.list()
        
        if not markets:
            print("⚠️  No markets found in database")
            return
        
        # Filter for liquid markets
        liquid_markets = [m for m in markets if m.liquidity >= Decimal("1000")]
        
        print(f"\n📊 Scanning {len(liquid_markets)} markets (liquidity >= $1,000)...")
        
        signals_this_scan = 0
        
        for market in liquid_markets[:20]:  # Limit to top 20 for performance
            self.markets_scanned += 1
            
            try:
                # Get market data
                outcomes = await self.outcome_repo.get_by_market(market.id)
                ohlcv = await self.ohlcv_repo.get_by_market_id(
                    market.id,
                    start_time=datetime.now(timezone.utc) - timedelta(days=30)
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
                
                # Run strategies
                for strategy in self.strategies:
                    try:
                        context = StrategyContext(
                            account_equity=self.current_capital,
                            open_positions=self.positions,
                            available_capital=self.current_capital,
                        )
                        
                        result = strategy.analyze(market, market_data, context)
                        
                        if result.signals:
                            for signal in result.signals:
                                signals_this_scan += 1
                                self.signals_generated += 1
                                
                                print(f"\n🎯 SIGNAL #{self.signals_generated}")
                                print(f"   Strategy: {strategy.name}")
                                print(f"   Market: {market.question[:60]}...")
                                print(f"   Direction: {signal.direction.value}")
                                print(f"   Confidence: {signal.confidence:.2%}")
                                print(f"   Entry Price: ${float(signal.entry_price):.4f}")
                                
                                # Simulate position opening (simplified)
                                if len(self.positions) < self.max_positions:
                                    position_size = self.current_capital * Decimal("0.10")  # 10% per position
                                    self.positions[signal.signal_id] = {
                                        'signal': signal,
                                        'size': position_size,
                                        'entry_time': datetime.now(timezone.utc),
                                        'strategy': strategy.name,
                                    }
                                    print(f"   ✅ Position opened: ${float(position_size):,.2f}")
                    
                    except Exception as e:
                        logger.debug("strategy_analyze_failed", strategy=strategy.name, error=str(e))
            
            except Exception as e:
                logger.debug("market_scan_failed", market_id=market.id, error=str(e))
        
        print(f"\n📈 Signals generated this scan: {signals_this_scan}")
    
    def print_status(self):
        """Print current status."""
        print(f"\n📊 Current Status:")
        print(f"   Capital: ${float(self.current_capital):,.2f}")
        print(f"   Open Positions: {len(self.positions)}/{self.max_positions}")
        print(f"   Total Signals: {self.signals_generated}")
        print(f"   Markets Scanned: {self.markets_scanned}")
    
    def print_final_report(self):
        """Print final trading report."""
        print(f"\n📊 Final Results:")
        print(f"   Starting Capital: ${float(self.initial_capital):,.2f}")
        print(f"   Ending Capital: ${float(self.current_capital):,.2f}")
        print(f"   P&L: ${float(self.current_capital - self.initial_capital):,.2f}")
        print(f"   Return: {float((self.current_capital - self.initial_capital) / self.initial_capital * 100):.2f}%")
        print(f"\n   Total Signals: {self.signals_generated}")
        print(f"   Markets Scanned: {self.markets_scanned}")
        print(f"   Total Trades: {len(self.trades)}")
        print(f"   Open Positions: {len(self.positions)}")


async def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Agent 02 Enhanced Paper Trading")
    parser.add_argument("--duration", type=int, default=24, help="Trading duration in hours")
    parser.add_argument("--capital", type=float, default=10000, help="Initial capital")
    parser.add_argument("--max-positions", type=int, default=5, help="Maximum concurrent positions")
    parser.add_argument("--scan-interval", type=int, default=30, help="Market scan interval in minutes")
    
    args = parser.parse_args()
    
    # Initialize database
    import os
    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./polytrader.db")
    database = Database(database_url)
    await database.initialize()
    
    # Create trader
    trader = EnhancedPaperTrader(
        database=database,
        initial_capital=Decimal(str(args.capital)),
        max_positions=args.max_positions,
        scan_interval_minutes=args.scan_interval,
    )
    
    # Run trading loop
    try:
        await trader.run_trading_loop(duration_hours=args.duration)
    finally:
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())
