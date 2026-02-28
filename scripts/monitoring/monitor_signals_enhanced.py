#!/usr/bin/env python3
"""
Enhanced signal monitor using all 5 Agent 01 strategies.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import time
from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.threshold_config import get_threshold_config
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

setup_logging()
logger = get_logger(__name__)


class EnhancedSignalMonitor:
    """Monitor for signals using all enhanced strategies."""
    
    def __init__(
        self,
        min_bars: int = 30,
        check_interval: int = 300,
        signals_file: str = "signals_enhanced.jsonl",
        min_liquidity: int = 1000,
        min_edge: float = 0.05,
        min_confidence: float = 0.70,
    ):
        """Initialize monitor."""
        self.min_bars = min_bars
        self.check_interval = check_interval
        self.signals_file = signals_file
        
        self.database = get_database()
        self.market_repo = MarketRepository(self.database)
        # Note: OHLCVBarRepository needs a session, created on-demand
        
        # Load threshold config
        threshold_config = get_threshold_config()
        
        # Initialize all 5 strategies with config thresholds
        self.strategies = {
            "value_based_market_selection": ValueBasedMarketSelection(
                use_config_thresholds=True,
            ),
            "clear_win_detection": ClearWinDetection(
                max_margin=0.15,
                min_probability=threshold_config.get_strategy("clear_win_detection", "min_probability", min_confidence),
                min_liquidity=Decimal(str(threshold_config.get_strategy("clear_win_detection", "min_liquidity", min_liquidity))),
            ),
            "momentum_value_strategy": MomentumValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("momentum_value_strategy", "min_edge_threshold", min_edge),
                min_liquidity=Decimal(str(threshold_config.get_strategy("momentum_value_strategy", "min_liquidity", min_liquidity))),
            ),
            "mean_reversion_value_strategy": MeanReversionValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("mean_reversion_value_strategy", "min_edge_threshold", min_edge),
                min_liquidity=Decimal(str(threshold_config.get_strategy("mean_reversion_value_strategy", "min_liquidity", min_liquidity))),
            ),
            "time_decay_value_strategy": TimeDecayValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("time_decay_value_strategy", "min_edge_threshold", min_edge),
                min_liquidity=Decimal(str(threshold_config.get_strategy("time_decay_value_strategy", "min_liquidity", min_liquidity))),
            ),
        }
        
        logger.info(
            "enhanced_monitor_initialized",
            strategies=list(self.strategies.keys()),
            min_bars=min_bars,
            check_interval=check_interval,
        )
    
    def scan_markets(self):
        """Scan all open markets for signals."""
        logger.info("starting_market_scan")
        
        total_signals = 0
        strategy_signals = {name: 0 for name in self.strategies.keys()}
        
        # Keep session open for the entire scan
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            
            markets = session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).all()
            
            logger.info("markets_found", count=len(markets))
            
            for market in markets:
                try:
                    # Get OHLCV data (create repo with current session)
                    ohlcv_repo = OHLCVBarRepository(session)
                    ohlcv_bars = ohlcv_repo.get_recent(
                        market_id=market.id,
                        outcome_id=None,
                        limit=100,
                    )
                    
                    # get_recent returns a list, convert to DataFrame
                    if not ohlcv_bars or len(ohlcv_bars) < self.min_bars:
                        continue
                    
                    import pandas as pd
                    ohlcv_data = pd.DataFrame([{
                        'timestamp': bar.timestamp,
                        'open': float(bar.open),
                        'high': float(bar.high),
                        'low': float(bar.low),
                        'close': float(bar.close),
                        'volume': float(bar.volume),
                    } for bar in ohlcv_bars])
                    
                    # Prepare market data
                    market_data = MarketData(
                        market=market,
                        all_outcomes=list(market.outcomes),
                        ohlcv=ohlcv_data,
                    )
                    
                    context = StrategyContext()
                    
                    # Run all strategies
                    for strategy_name, strategy in self.strategies.items():
                        try:
                            result = strategy.analyze(market, market_data, context)
                            
                            if result.signals:
                                for signal in result.signals:
                                    total_signals += 1
                                    strategy_signals[strategy_name] += 1
                                    
                                    logger.info(
                                        "signal_generated",
                                        strategy=strategy_name,
                                        market_id=market.id,
                                        outcome_id=signal.outcome_id,
                                        direction=signal.direction.value,
                                        strength=signal.strength,
                                        edge=signal.metadata.get("edge", 0),
                                        confidence=signal.metadata.get("confidence", 0),
                                    )
                                    
                                    # Save to file
                                    import json
                                    with open(self.signals_file, "a") as f:
                                        f.write(json.dumps({
                                            "timestamp": datetime.now(timezone.utc).isoformat(),
                                            "strategy": strategy_name,
                                            "market_id": market.id,
                                            "outcome_id": signal.outcome_id,
                                            "direction": signal.direction.value,
                                            "strength": signal.strength,
                                            "metadata": signal.metadata,
                                        }, default=str) + "\n")
                        
                        except Exception as e:
                            logger.warning(
                                "strategy_failed",
                                strategy=strategy_name,
                                market_id=market.id,
                                error=str(e),
                            )
                
                except Exception as e:
                    logger.warning(
                        "market_scan_failed",
                        market_id=market.id if hasattr(market, 'id') else "unknown",
                        error=str(e),
                    )
        
            logger.info(
                "scan_complete",
                total_signals=total_signals,
                strategy_breakdown=strategy_signals,
            )
        
        return total_signals
    
    def run(self):
        """Run continuous monitoring."""
        logger.info("enhanced_monitor_starting")
        
        print("\n" + "="*70)
        print("ENHANCED AGENT 01 SIGNAL MONITOR")
        print("="*70)
        print(f"Strategies: {len(self.strategies)}")
        for name in self.strategies.keys():
            print(f"  - {name}")
        print(f"Check interval: {self.check_interval}s")
        print(f"Signals file: {self.signals_file}")
        print("="*70 + "\n")
        
        scan_count = 0
        while True:
            try:
                scan_count += 1
                print(f"\n[{datetime.now(timezone.utc).isoformat()}] Scan #{scan_count}")
                
                signals_found = self.scan_markets()
                
                print(f"✅ Found {signals_found} signals")
                
                print(f"Sleeping for {self.check_interval}s...")
                time.sleep(self.check_interval)
                
            except KeyboardInterrupt:
                logger.info("monitor_stopped_by_user")
                print("\n\n✋ Monitor stopped by user")
                break
            
            except Exception as e:
                logger.error("monitor_error", error=str(e), exc_info=True)
                print(f"\n❌ Error: {str(e)}")
                print(f"Retrying in {self.check_interval}s...")
                time.sleep(self.check_interval)


if __name__ == "__main__":
    monitor = EnhancedSignalMonitor(
        min_bars=30,
        check_interval=300,  # 5 minutes
        min_liquidity=1000,
        min_edge=0.05,
        min_confidence=0.70,
    )
    
    monitor.run()
