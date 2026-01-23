#!/usr/bin/env python3
"""
Comprehensive diagnostic script for all Agent 01 strategies.

Tests all 5 strategies with verbose logging to identify why signals are not being generated.
Follows the framework from PROMPTS/STRATEGY_AGENT_RESEARCH_PROMPT.md.
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from collections import defaultdict
from typing import Dict, List, Any

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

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
from polytrader.core.models_polymarket import MarketStatus
import pandas as pd

setup_logging()
logger = get_logger(__name__)


class StrategyDiagnostic:
    """Diagnostic tool for Agent 01 strategies."""
    
    def __init__(self, sample_size: int = 50):
        """Initialize diagnostic.
        
        Args:
            sample_size: Number of markets to test (default 50).
        """
        self.sample_size = sample_size
        self.database = get_database()
        
        # Load threshold config
        threshold_config = get_threshold_config()
        
        # Initialize all 5 strategies with config thresholds
        self.strategies = {
            "value_based_market_selection": ValueBasedMarketSelection(
                use_config_thresholds=True,
            ),
            "clear_win_detection": ClearWinDetection(
                max_margin=0.15,
                min_probability=threshold_config.get_strategy("clear_win_detection", "min_probability", 0.75),
            ),
            "momentum_value_strategy": MomentumValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("momentum_value_strategy", "min_edge_threshold", 0.005),
                min_liquidity=Decimal(str(threshold_config.get_strategy("momentum_value_strategy", "min_liquidity", 500))),
            ),
            "mean_reversion_value_strategy": MeanReversionValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("mean_reversion_value_strategy", "min_edge_threshold", 0.005),
                min_liquidity=Decimal(str(threshold_config.get_strategy("mean_reversion_value_strategy", "min_liquidity", 500))),
            ),
            "time_decay_value_strategy": TimeDecayValueStrategy(
                min_edge_threshold=threshold_config.get_strategy("time_decay_value_strategy", "min_edge_threshold", 0.005),
                min_liquidity=Decimal(str(threshold_config.get_strategy("time_decay_value_strategy", "min_liquidity", 500))),
            ),
        }
        
        # Diagnostic results
        self.results: Dict[str, Dict[str, Any]] = {
            strategy_name: {
                "signals_generated": 0,
                "markets_tested": 0,
                "rejection_reasons": defaultdict(int),
                "data_availability": defaultdict(int),
                "threshold_checks": defaultdict(int),
                "close_calls": [],  # Markets that almost passed
            }
            for strategy_name in self.strategies.keys()
        }
    
    def check_data_availability(self, market, ohlcv_bars: List) -> Dict[str, Any]:
        """Check what data is available for a market.
        
        Args:
            market: Market instance.
            ohlcv_bars: List of OHLCV bars.
        
        Returns:
            Dictionary with data availability info.
        """
        data_info = {
            "has_outcomes": len(market.outcomes) > 0,
            "outcome_count": len(market.outcomes),
            "ohlcv_bars": len(ohlcv_bars) if ohlcv_bars else 0,
            "has_liquidity": market.liquidity is not None and market.liquidity > 0,
            "liquidity_value": float(market.liquidity) if market.liquidity else 0,
            "has_category": market.category is not None,
            "category": market.category,
            "has_valid_prices": False,
        }
        
        # Check if outcomes have valid prices
        if market.outcomes:
            valid_prices = [
                o for o in market.outcomes 
                if o.price and 0 < float(o.price) < 1
            ]
            data_info["has_valid_prices"] = len(valid_prices) > 0
            data_info["valid_price_count"] = len(valid_prices)
            if valid_prices:
                data_info["primary_price"] = float(valid_prices[0].price)
        
        # Check OHLCV data quality
        if ohlcv_bars and len(ohlcv_bars) > 0:
            data_info["ohlcv_has_close"] = True
            data_info["ohlcv_timespan_hours"] = (
                (ohlcv_bars[-1].timestamp - ohlcv_bars[0].timestamp).total_seconds() / 3600
                if len(ohlcv_bars) > 1 else 0
            )
        else:
            data_info["ohlcv_has_close"] = False
            data_info["ohlcv_timespan_hours"] = 0
        
        return data_info
    
    def diagnose_strategy(
        self,
        strategy_name: str,
        strategy,
        market,
        market_data: MarketData,
        context: StrategyContext,
        data_info: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Diagnose a single strategy on a single market.
        
        Args:
            strategy_name: Name of the strategy.
            strategy: Strategy instance.
            market: Market to test.
            market_data: Market data container.
            context: Strategy context.
            data_info: Data availability info.
        
        Returns:
            Diagnostic result dictionary.
        """
        result_info = {
            "strategy": strategy_name,
            "market_id": market.id,
            "signal_generated": False,
            "rejection_reason": None,
            "data_info": data_info,
            "thresholds": {},
            "close_call": False,
            "edge_value": None,
            "confidence_value": None,
        }
        
        # Record data availability
        self.results[strategy_name]["data_availability"]["has_outcomes"] += int(data_info["has_outcomes"])
        self.results[strategy_name]["data_availability"]["has_ohlcv"] += int(data_info["ohlcv_bars"] > 0)
        self.results[strategy_name]["data_availability"]["has_liquidity"] += int(data_info["has_liquidity"])
        self.results[strategy_name]["data_availability"]["has_valid_prices"] += int(data_info["has_valid_prices"])
        
        # Get strategy thresholds
        if hasattr(strategy, "min_edge_threshold"):
            result_info["thresholds"]["min_edge"] = strategy.min_edge_threshold
        if hasattr(strategy, "min_confidence"):
            result_info["thresholds"]["min_confidence"] = strategy.min_confidence
        if hasattr(strategy, "min_liquidity"):
            result_info["thresholds"]["min_liquidity"] = float(strategy.min_liquidity)
        
        # Check basic data requirements
        if not data_info["has_outcomes"]:
            result_info["rejection_reason"] = "no_outcomes"
            self.results[strategy_name]["rejection_reasons"]["no_outcomes"] += 1
            return result_info
        
        # Check if we can get price from OHLCV as fallback
        has_price_from_ohlcv = False
        if not data_info["has_valid_prices"] and market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            if "close" in market_data.ohlcv.columns:
                latest_close = market_data.ohlcv["close"].iloc[-1]
                if 0 < latest_close < 1:
                    has_price_from_ohlcv = True
                    logger.debug(
                        "using_ohlcv_price_fallback",
                        market_id=market.id,
                        strategy=strategy_name,
                        ohlcv_price=latest_close,
                    )
        
        if not data_info["has_valid_prices"] and not has_price_from_ohlcv:
            result_info["rejection_reason"] = "invalid_prices"
            self.results[strategy_name]["rejection_reasons"]["invalid_prices"] += 1
            return result_info
        
        # Note: Let strategies handle liquidity checks themselves
        # They've been made more lenient to allow None/0 liquidity for testing
        # We'll track liquidity but not pre-filter
        
        # Strategy-specific data requirements
        if strategy_name in ["momentum_value_strategy", "mean_reversion_value_strategy", "time_decay_value_strategy"]:
            min_bars = getattr(strategy, "lookback_period", 20)
            if data_info["ohlcv_bars"] < min_bars:
                result_info["rejection_reason"] = f"insufficient_ohlcv_bars (need {min_bars}, have {data_info['ohlcv_bars']})"
                result_info["close_call"] = data_info["ohlcv_bars"] >= min_bars * 0.7
                self.results[strategy_name]["rejection_reasons"]["insufficient_ohlcv_bars"] += 1
                if result_info["close_call"]:
                    self.results[strategy_name]["close_calls"].append({
                        "market_id": market.id,
                        "reason": "ohlcv_bars",
                        "value": data_info["ohlcv_bars"],
                        "threshold": min_bars,
                    })
                return result_info
        
        # Run strategy analysis
        try:
            result = strategy.analyze(market, market_data, context)
            
            if result.signals and len(result.signals) > 0:
                result_info["signal_generated"] = True
                result_info["edge_value"] = result.signals[0].metadata.get("edge") if result.signals[0].metadata else None
                result_info["confidence_value"] = result.confidence
                self.results[strategy_name]["signals_generated"] += 1
            else:
                # Check why no signal
                if hasattr(result, "market_conditions") and result.market_conditions:
                    error = result.market_conditions.get("error")
                    if error:
                        result_info["rejection_reason"] = error
                        self.results[strategy_name]["rejection_reasons"][error] += 1
                    elif "confidence" in result.market_conditions:
                        result_info["rejection_reason"] = "low_confidence"
                        result_info["confidence_value"] = result.confidence
                        result_info["close_call"] = result.confidence > result_info["thresholds"].get("min_confidence", 0) * 0.8
                        self.results[strategy_name]["rejection_reasons"]["low_confidence"] += 1
                        if result_info["close_call"]:
                            self.results[strategy_name]["close_calls"].append({
                                "market_id": market.id,
                                "reason": "confidence",
                                "value": result.confidence,
                                "threshold": result_info["thresholds"].get("min_confidence", 0),
                            })
                    elif "edge" in result.market_conditions:
                        result_info["rejection_reason"] = "insufficient_edge"
                        edge = result.market_conditions.get("edge", 0)
                        result_info["edge_value"] = edge
                        result_info["close_call"] = edge > result_info["thresholds"].get("min_edge", 0) * 0.8
                        self.results[strategy_name]["rejection_reasons"]["insufficient_edge"] += 1
                        if result_info["close_call"]:
                            self.results[strategy_name]["close_calls"].append({
                                "market_id": market.id,
                                "reason": "edge",
                                "value": edge,
                                "threshold": result_info["thresholds"].get("min_edge", 0),
                            })
                else:
                    result_info["rejection_reason"] = "unknown"
                    self.results[strategy_name]["rejection_reasons"]["unknown"] += 1
                    
        except Exception as e:
            result_info["rejection_reason"] = f"exception: {str(e)}"
            self.results[strategy_name]["rejection_reasons"][f"exception: {type(e).__name__}"] += 1
            logger.error(
                "strategy_diagnostic_failed",
                strategy=strategy_name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
        
        return result_info
    
    def run_diagnostics(self):
        """Run diagnostics on all strategies."""
        print("=" * 80)
        print("AGENT 01 STRATEGY DIAGNOSTIC INVESTIGATION")
        print("=" * 80)
        print()
        print(f"Testing {len(self.strategies)} strategies on {self.sample_size} markets")
        print()
        
        # Get markets
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            
            from polytrader.data.storage.models import MarketModel
            
            markets = session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).limit(self.sample_size).all()
            
            print(f"✅ Found {len(markets)} open markets")
            print()
            
            if len(markets) == 0:
                print("⚠️  No markets found!")
                return
            
            # Create context
            from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits
            
            context = StrategyContext(
                account_equity=Decimal("10000"),
                available_capital=Decimal("10000"),
                current_positions={},
                risk_limits=RiskLimits(
                    max_position_size=Decimal("1000"),
                    max_category_exposure=Decimal("5000"),
                    risk_per_trade=Decimal("0.02"),
                    max_drawdown=Decimal("0.20"),
                ),
                market_conditions=None,
            )
            
            # Test each market with each strategy
            for i, market in enumerate(markets, 1):
                if i % 10 == 0:
                    print(f"  Processing market {i}/{len(markets)}...")
                
                # Get OHLCV data - need to specify an outcome_id or get first outcome
                # For diagnostic purposes, get bars for first outcome if available
                outcome_id = None
                if market.outcomes and len(market.outcomes) > 0:
                    outcome_id = market.outcomes[0].id
                
                ohlcv_bars = ohlcv_repo.get_recent(
                    market_id=market.id,
                    outcome_id=outcome_id,
                    limit=100,
                ) if outcome_id else []
                
                # Convert to DataFrame
                ohlcv_data = None
                if ohlcv_bars and len(ohlcv_bars) > 0:
                    ohlcv_data = pd.DataFrame([{
                        'timestamp': bar.timestamp,
                        'open': float(bar.open),
                        'high': float(bar.high),
                        'low': float(bar.low),
                        'close': float(bar.close),
                        'volume': float(bar.volume),
                    } for bar in ohlcv_bars])
                
                # Check data availability
                data_info = self.check_data_availability(market, ohlcv_bars)
                
                # Prepare market data
                market_data = MarketData(
                    market=market,
                    all_outcomes=list(market.outcomes),
                    ohlcv=ohlcv_data,
                )
                
                # Test each strategy
                for strategy_name, strategy in self.strategies.items():
                    self.results[strategy_name]["markets_tested"] += 1
                    
                    result_info = self.diagnose_strategy(
                        strategy_name,
                        strategy,
                        market,
                        market_data,
                        context,
                        data_info,
                    )
        
        # Print summary
        self.print_summary()
    
    def print_summary(self):
        """Print diagnostic summary."""
        print()
        print("=" * 80)
        print("DIAGNOSTIC SUMMARY")
        print("=" * 80)
        print()
        
        for strategy_name, results in self.results.items():
            print(f"\n{'─' * 80}")
            print(f"Strategy: {strategy_name.upper().replace('_', ' ')}")
            print(f"{'─' * 80}")
            print(f"Markets Tested: {results['markets_tested']}")
            print(f"Signals Generated: {results['signals_generated']}")
            print(f"Signal Rate: {results['signals_generated'] / results['markets_tested'] * 100:.2f}%")
            print()
            
            print("Data Availability:")
            data_avail = results["data_availability"]
            total = results["markets_tested"]
            print(f"  Has Outcomes: {data_avail['has_outcomes']}/{total} ({data_avail['has_outcomes']/total*100:.1f}%)")
            print(f"  Has OHLCV: {data_avail['has_ohlcv']}/{total} ({data_avail['has_ohlcv']/total*100:.1f}%)")
            print(f"  Has Liquidity: {data_avail['has_liquidity']}/{total} ({data_avail['has_liquidity']/total*100:.1f}%)")
            print(f"  Has Valid Prices: {data_avail['has_valid_prices']}/{total} ({data_avail['has_valid_prices']/total*100:.1f}%)")
            print()
            
            print("Rejection Reasons:")
            if results["rejection_reasons"]:
                for reason, count in sorted(results["rejection_reasons"].items(), key=lambda x: x[1], reverse=True):
                    pct = count / total * 100
                    print(f"  {reason}: {count} ({pct:.1f}%)")
            else:
                print("  (none)")
            print()
            
            if results["close_calls"]:
                print(f"Close Calls (almost passed): {len(results['close_calls'])}")
                for call in results["close_calls"][:5]:  # Show first 5
                    print(f"  Market {call['market_id'][:16]}...: {call['reason']} "
                          f"(value={call['value']:.4f}, threshold={call['threshold']:.4f})")
                if len(results["close_calls"]) > 5:
                    print(f"  ... and {len(results['close_calls']) - 5} more")
                print()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Diagnose Agent 01 strategies")
    parser.add_argument(
        "--sample-size",
        type=int,
        default=50,
        help="Number of markets to test (default: 50)",
    )
    
    args = parser.parse_args()
    
    diagnostic = StrategyDiagnostic(sample_size=args.sample_size)
    diagnostic.run_diagnostics()


if __name__ == "__main__":
    main()
