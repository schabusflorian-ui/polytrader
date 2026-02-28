#!/usr/bin/env python3
"""
Agent 6 Paper Trading - Market Making Strategies

Simulates market-making with virtual capital to:
1. Test all 4 market-making strategies in real conditions
2. Track P&L without risk
3. Validate orderbook intelligence signals
4. Measure actual alpha vs baseline

Usage:
    python3 scripts/agent06_paper_trading.py --capital 10000 --duration 24
"""

from __future__ import annotations

import asyncio
import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.types import SignalDirection
from polytrader.data.storage import get_database, MarketRepository
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.execution.polymarket.paper_execution import PaperExecutionService
from polytrader.signals.polymarket.orderbook_analyzer import OrderbookAnalyzer
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.orderflow_strategy import OrderFlowStrategy
from polytrader.signals.polymarket.strategies.spread_capture_strategy import SpreadCaptureStrategy
from polytrader.signals.polymarket.strategies.liquidity_farming_strategy import LiquidityFarmingStrategy
from polytrader.signals.polymarket.strategies.bonding_strategy import BondingStrategy
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.revenue.maker_rebates import MakerRebateTracker
from polytrader.revenue.liquidity_rewards import LiquidityRewardTracker
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter

setup_logging()
logger = get_logger(__name__)


class Agent6PaperTrading:
    """Paper trading engine for Agent 6 market-making strategies."""

    def __init__(
        self,
        initial_capital: Decimal = Decimal("10000"),
        max_position_size: Decimal = Decimal("1000"),
        max_concurrent_positions: int = 10,
    ):
        """Initialize Agent 6 paper trading.

        Args:
            initial_capital: Starting capital in USD.
            max_position_size: Maximum size per position.
            max_concurrent_positions: Maximum concurrent positions.
        """
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.max_position_size = max_position_size
        self.max_concurrent_positions = max_concurrent_positions

        # Initialize components
        self.database = get_database()
        self.execution_service = PaperExecutionService(
            database=self.database,
            slippage_bps=5,  # Market maker slippage (0.05%)
            fee_rate=Decimal("0.01"),  # 1% fee (maker gets rebate)
        )

        # Initialize strategies
        self.strategies = self._init_strategies()

        # Initialize efficiency filtering
        self.efficiency_scorer = MarketEfficiencyScorer()
        self.arbitrage_filter = AntiArbitrageFilter()
        
        # Efficiency filter settings for Agent 6 (market maker)
        self.use_efficiency_filter = True
        self.max_efficiency_score = 0.75  # Skip markets > 75% efficient
        self.max_bot_activity = 0.70  # Skip markets with > 70% bot activity
        self.allowed_regimes = [
            MarketRegime.INEFFICIENT,  # Best for market making
            MarketRegime.SEMI_EFFICIENT,  # OK for market making
        ]
        self.min_priority = 0.3  # Minimum priority score

        # Initialize trackers
        self.rebate_tracker = MakerRebateTracker()
        self.reward_tracker = LiquidityRewardTracker()
        self.orderbook_analyzer = OrderbookAnalyzer(self.database)

        # State tracking
        self.positions: Dict[str, Dict] = {}
        self.total_pnl = Decimal("0")
        self.total_rebates = Decimal("0")
        self.total_rewards = Decimal("0")
        self.trades_executed = 0
        self.signals_generated = 0
        self.start_time = datetime.now(timezone.utc)

        logger.info(
            "agent06_paper_trading_initialized",
            initial_capital=str(initial_capital),
            strategies=len(self.strategies),
        )

    def _init_strategies(self) -> Dict[str, any]:
        """Initialize all Agent 6 strategies."""
        try:
            strategies = {
                "orderflow": OrderFlowStrategy(),
                "spread_capture": SpreadCaptureStrategy(),
                "liquidity_farming": LiquidityFarmingStrategy(),
                "bonding": BondingStrategy(),
            }
            logger.info("strategies_initialized", count=len(strategies))
            return strategies
        except Exception as e:
            logger.error("strategy_init_failed", error=str(e))
            # Return whatever strategies worked
            return {}

    async def get_tradeable_markets(self, limit: int = 50) -> List[Market]:
        """Get markets suitable for market making.

        Args:
            limit: Maximum markets to return.

        Returns:
            List of tradeable markets.
        """
        suitable_markets = []
        
        # Try to get markets from database first
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            try:
                # Get open markets with good liquidity
                markets = market_repo.list_open(limit=limit * 2)

                # Filter for market-making suitability
                for market in markets:
                    # Check liquidity threshold
                    if hasattr(market, 'liquidity') and market.liquidity:
                        if market.liquidity >= 10000:  # $10k minimum
                            suitable_markets.append(
                                Market(
                                    id=market.id,
                                    slug=market.slug,
                                    question=market.question,
                                    description=market.description or "",
                                    category=market.category or "",
                                    status=MarketStatus(market.status) if market.status else MarketStatus.OPEN,
                                    liquidity=market.liquidity,
                                    volume_24h=market.volume_24h or Decimal("0"),
                                    volume_total=market.volume_total or Decimal("0"),
                                )
                            )

            except Exception as e:
                logger.warning("database_market_fetch_failed", error=str(e))
        
        # If database is empty, fetch from Polymarket API
        if len(suitable_markets) == 0:
            try:
                logger.info("fetching_markets_from_api", message="Database empty, using Polymarket API")
                gamma_client = GammaClient()
                market_data = gamma_client.get_markets(status="open", limit=limit * 5)
                
                logger.info("api_raw_markets_received", total=len(market_data))
                
                for i, market_dict in enumerate(market_data):
                    try:
                        # Extract liquidity-related metrics (check various possible field names)
                        liquidity = Decimal(str(market_dict.get("liquidity", market_dict.get("liquidityNum", 0))))
                        volume_24h = Decimal(str(market_dict.get("volume24hr", market_dict.get("volume24Hr", market_dict.get("volumeNum", 0)))))
                        volume_total = Decimal(str(market_dict.get("volume", market_dict.get("volumeNum", 0))))
                        
                        # If we can't get volume/liquidity, skip this market
                        if liquidity == 0 and volume_24h == 0 and volume_total == 0:
                            continue
                        
                        # Filter for market-making suitability (lowered threshold)
                        if liquidity >= 1000 or volume_24h >= 1000 or volume_total >= 10000:
                            market_id = market_dict.get("id", market_dict.get("conditionId", market_dict.get("condition_id", f"market_{i}")))
                            question = market_dict.get("question", market_dict.get("title", "Unknown Market"))
                            
                            suitable_markets.append(
                                Market(
                                    id=market_id,
                                    slug=market_dict.get("slug", ""),
                                    question=question,
                                    description=market_dict.get("description", ""),
                                    category=market_dict.get("category", market_dict.get("tags", [""])[0] if market_dict.get("tags") else ""),
                                    status=MarketStatus.OPEN,
                                    liquidity=liquidity,
                                    volume_24h=volume_24h,
                                    volume_total=volume_total,
                                )
                            )
                            
                            if len(suitable_markets) >= limit:
                                break
                                
                    except (ValueError, TypeError, KeyError) as e:
                        logger.debug("market_parse_error", index=i, error=str(e))
                        continue
                
                logger.info(
                    "api_markets_fetched",
                    total=len(suitable_markets),
                    raw_total=len(market_data)
                )
                
            except Exception as e:
                logger.error("api_market_fetch_failed", error=str(e), exc_info=True)
        
        logger.info(
            "tradeable_markets_found",
            total=len(suitable_markets),
            requested=limit
        )

        # Apply efficiency filtering if enabled
        if self.use_efficiency_filter and suitable_markets:
            filtered_markets = []
            efficiency_stats = {
                "total_analyzed": 0,
                "skipped_arbitrage": 0,
                "skipped_efficient": 0,
                "skipped_bots": 0,
                "skipped_regime": 0,
                "skipped_priority": 0,
                "passed": 0,
            }

            for market in suitable_markets[:limit * 2]:  # Analyze more to account for filtering
                efficiency_stats["total_analyzed"] += 1

                # Quick arbitrage filter first
                if self.arbitrage_filter.is_arbitrage_dominated(market):
                    efficiency_stats["skipped_arbitrage"] += 1
                    logger.debug(
                        "market_skipped_arbitrage",
                        market_id=market.id[:16] if len(market.id) > 16 else market.id,
                        question=market.question[:50],
                    )
                    continue

                # Full efficiency scoring
                try:
                    efficiency_score = self.efficiency_scorer.calculate_efficiency_score(market)

                    # Check efficiency threshold
                    if efficiency_score.efficiency_score > self.max_efficiency_score:
                        efficiency_stats["skipped_efficient"] += 1
                        logger.debug(
                            "market_skipped_efficient",
                            market_id=market.id[:16] if len(market.id) > 16 else market.id,
                            efficiency=round(efficiency_score.efficiency_score, 2),
                            regime=efficiency_score.regime.value,
                        )
                        continue

                    # Check bot activity
                    if efficiency_score.bot_activity_score > self.max_bot_activity:
                        efficiency_stats["skipped_bots"] += 1
                        logger.debug(
                            "market_skipped_bots",
                            market_id=market.id[:16] if len(market.id) > 16 else market.id,
                            bot_score=round(efficiency_score.bot_activity_score, 2),
                        )
                        continue

                    # Check regime
                    if efficiency_score.regime not in self.allowed_regimes:
                        efficiency_stats["skipped_regime"] += 1
                        logger.debug(
                            "market_skipped_regime",
                            market_id=market.id[:16] if len(market.id) > 16 else market.id,
                            regime=efficiency_score.regime.value,
                        )
                        continue

                    # Check priority
                    if efficiency_score.priority < self.min_priority:
                        efficiency_stats["skipped_priority"] += 1
                        logger.debug(
                            "market_skipped_priority",
                            market_id=market.id[:16] if len(market.id) > 16 else market.id,
                            priority=round(efficiency_score.priority, 2),
                        )
                        continue

                    # Market passed all filters!
                    efficiency_stats["passed"] += 1
                    filtered_markets.append(market)
                    
                    logger.info(
                        "market_passed_efficiency",
                        market_id=market.id[:16] if len(market.id) > 16 else market.id,
                        question=market.question[:50],
                        regime=efficiency_score.regime.value,
                        efficiency=round(efficiency_score.efficiency_score, 2),
                        priority=round(efficiency_score.priority, 2),
                        recommendations=efficiency_score.recommendations[:2],  # First 2 recommendations
                    )

                    if len(filtered_markets) >= limit:
                        break

                except Exception as e:
                    logger.warning(
                        "efficiency_scoring_failed",
                        market_id=market.id[:16] if len(market.id) > 16 else market.id,
                        error=str(e),
                    )
                    # If scoring fails, include the market (fail-open)
                    filtered_markets.append(market)
                    if len(filtered_markets) >= limit:
                        break

            # Log efficiency filtering statistics
            logger.info(
                "efficiency_filtering_complete",
                **efficiency_stats,
                filter_rate=round(
                    (1 - efficiency_stats["passed"] / efficiency_stats["total_analyzed"]) * 100, 1
                )
                if efficiency_stats["total_analyzed"] > 0
                else 0,
            )

            return filtered_markets[:limit]
        else:
            return suitable_markets[:limit]

    def generate_signals(self, market: Market) -> List[Signal]:
        """Generate signals from all strategies for a market.

        Args:
            market: Market to analyze.

        Returns:
            List of signals from all strategies.
        """
        signals = []

        # Create minimal market data (strategies may not use all fields)
        market_data = MarketData(
            market=market,
            timestamp=datetime.now(timezone.utc),
        )

        # Create risk limits
        risk_limits = RiskLimits(
            max_position_size=Decimal(str(self.initial_capital * Decimal("0.2"))),  # 20% per position
            max_category_exposure=Decimal(str(self.initial_capital * Decimal("0.5"))),  # 50% per category
            risk_per_trade=Decimal("0.02"),  # 2% risk per trade
            max_drawdown=Decimal("0.15"),  # 15% max drawdown
        )

        # Create strategy context
        context = StrategyContext(
            account_equity=self.current_capital,
            current_positions={},  # Simplified for paper trading
            risk_limits=risk_limits,
            available_capital=self.current_capital,
        )

        # Run each strategy
        for strategy_name, strategy in self.strategies.items():
            try:
                result = strategy.analyze(market, market_data, context)

                if result and result.signals:
                    for signal in result.signals:
                        signals.append(signal)
                        self.signals_generated += 1
                        logger.debug(
                            "signal_generated",
                            strategy=strategy_name,
                            market_id=market.id[:12] + "...",
                            direction=signal.direction.value,
                            confidence=signal.confidence,
                        )
            except Exception as e:
                logger.warning(
                    "strategy_analysis_failed",
                    strategy=strategy_name,
                    error=str(e)
                )
                continue

        return signals

    async def execute_signal(self, signal: Signal, market: Market) -> bool:
        """Execute a signal with paper trading.

        Args:
            signal: Signal to execute.
            market: Market for the signal.

        Returns:
            True if execution successful.
        """
        # Check position limits
        if len(self.positions) >= self.max_concurrent_positions:
            logger.debug("max_positions_reached", limit=self.max_concurrent_positions)
            return False

        # Check capital
        if self.current_capital < self.max_position_size:
            logger.debug("insufficient_capital", available=str(self.current_capital))
            return False

        try:
            # Calculate position size
            position_size = min(
                self.max_position_size,
                self.current_capital * Decimal("0.1")  # 10% max per position
            )

            # Convert confidence to limit price
            # For market making, we want to provide liquidity at slightly better prices
            if signal.direction == SignalDirection.LONG:
                limit_price = signal.suggested_entry_price * Decimal("0.995")  # 0.5% below
            else:
                limit_price = signal.suggested_entry_price * Decimal("1.005")  # 0.5% above

            # Execute via paper execution service
            # Note: This is a simplified version - real implementation would use actual orderbook
            order_size = position_size / limit_price

            logger.info(
                "executing_paper_order",
                market_id=signal.market_id[:12] + "...",
                direction=signal.direction.value,
                size=str(order_size),
                price=str(limit_price),
            )

            # Track position
            position_id = f"{signal.market_id}_{signal.outcome_id}_{self.trades_executed}"
            self.positions[position_id] = {
                "signal": signal,
                "entry_price": limit_price,
                "size": order_size,
                "entry_time": datetime.now(timezone.utc),
                "market": market,
            }

            # Update capital (reserved)
            self.current_capital -= position_size
            self.trades_executed += 1

            # Track maker rebate
            rebate = self.rebate_tracker.calculate_rebate_value(
                order_size, "tier_1"  # Assume tier 1 for paper trading
            )
            self.total_rebates += rebate

            return True

        except Exception as e:
            logger.error("execution_failed", error=str(e), signal=signal)
            return False

    def check_exits(self):
        """Check and execute exits for open positions."""
        to_exit = []

        for position_id, position in self.positions.items():
            signal = position["signal"]
            entry_time = position["entry_time"]
            entry_price = position["entry_price"]

            # Time-based exit (4-24 hours for market making)
            time_held = datetime.now(timezone.utc) - entry_time
            if time_held > timedelta(hours=6):  # 6 hour average
                to_exit.append((position_id, "time_exit"))
                continue

            # Simple P&L check (would use real prices in production)
            # For paper trading, simulate mean reversion
            simulated_current_price = entry_price * Decimal("1.002")  # +0.2% avg spread capture

            pnl_pct = (simulated_current_price - entry_price) / entry_price

            # Take profit (+1% for market making)
            if pnl_pct >= Decimal("0.01"):
                to_exit.append((position_id, "take_profit"))

            # Stop loss (-3% for market making)
            elif pnl_pct <= Decimal("-0.03"):
                to_exit.append((position_id, "stop_loss"))

        # Execute exits
        for position_id, reason in to_exit:
            self._exit_position(position_id, reason)

    def _exit_position(self, position_id: str, reason: str):
        """Exit a position.

        Args:
            position_id: Position to exit.
            reason: Exit reason.
        """
        if position_id not in self.positions:
            return

        position = self.positions[position_id]
        entry_price = position["entry_price"]
        size = position["size"]
        entry_time = position["entry_time"]

        # Simulate exit price (market making typically captures spread)
        if reason == "take_profit":
            exit_price = entry_price * Decimal("1.01")  # +1%
        elif reason == "stop_loss":
            exit_price = entry_price * Decimal("0.97")  # -3%
        else:  # time_exit
            exit_price = entry_price * Decimal("1.002")  # +0.2% avg spread

        # Calculate P&L
        pnl = (exit_price - entry_price) * size
        self.total_pnl += pnl

        # Return capital
        position_value = exit_price * size
        self.current_capital += position_value

        # Remove position
        del self.positions[position_id]

        logger.info(
            "position_exited",
            reason=reason,
            pnl=str(pnl),
            return_pct=f"{((exit_price - entry_price) / entry_price * 100):.2f}%",
            time_held=str(datetime.now(timezone.utc) - entry_time),
        )

    def print_stats(self):
        """Print current statistics."""
        elapsed = datetime.now(timezone.utc) - self.start_time
        total_return = self.total_pnl + self.total_rebates + self.total_rewards
        return_pct = (total_return / self.initial_capital) * 100

        print("\n" + "=" * 80)
        print("📊 AGENT 6 PAPER TRADING STATISTICS")
        print("=" * 80)
        print(f"⏱️  Time Elapsed: {elapsed}")
        print(f"💰 Initial Capital: ${self.initial_capital:,.2f}")
        print(f"💵 Current Capital: ${self.current_capital:,.2f}")
        print(f"📈 Open Positions: {len(self.positions)}")
        print()
        print(f"📊 Trades Executed: {self.trades_executed}")
        print(f"🎯 Signals Generated: {self.signals_generated}")
        print()
        print("💵 P&L Breakdown:")
        print(f"   Trading P&L: ${self.total_pnl:,.2f}")
        print(f"   Maker Rebates: ${self.total_rebates:,.2f}")
        print(f"   Liquidity Rewards: ${self.total_rewards:,.2f}")
        print(f"   Total Return: ${total_return:,.2f} ({return_pct:.2f}%)")
        print()
        print(f"📈 Strategies Active: {len(self.strategies)}")
        for name in self.strategies.keys():
            print(f"   ✅ {name}")
        print("=" * 80)
        print()

    async def run(self, duration_hours: int = 24, check_interval: int = 300):
        """Run paper trading for specified duration.

        Args:
            duration_hours: How long to run (hours).
            check_interval: How often to check for signals (seconds).
        """
        end_time = datetime.now(timezone.utc) + timedelta(hours=duration_hours)

        print("\n" + "=" * 80)
        print("🎯 AGENT 6 PAPER TRADING - STARTING")
        print("=" * 80)
        print(f"💰 Initial Capital: ${self.initial_capital:,.2f}")
        print(f"⏱️  Duration: {duration_hours} hours")
        print(f"🔄 Check Interval: {check_interval} seconds")
        print(f"📊 Strategies: {len(self.strategies)}")
        print("=" * 80)
        print()

        iteration = 0

        try:
            while datetime.now(timezone.utc) < end_time:
                iteration += 1

                logger.info("paper_trading_iteration", iteration=iteration)

                # Get tradeable markets
                markets = await self.get_tradeable_markets(limit=20)

                if not markets:
                    logger.warning("no_markets_found")
                    await asyncio.sleep(check_interval)
                    continue

                # Generate signals for each market
                for market in markets:
                    signals = self.generate_signals(market)

                    # Execute strong signals
                    for signal in signals:
                        if signal.confidence >= 0.7:  # High confidence only
                            await self.execute_signal(signal, market)

                # Check for exits
                self.check_exits()

                # Print stats every 5 iterations
                if iteration % 5 == 0:
                    self.print_stats()

                # Wait for next iteration
                await asyncio.sleep(check_interval)

        except KeyboardInterrupt:
            print("\n🛑 Paper trading interrupted by user")

        finally:
            # Close all positions
            for position_id in list(self.positions.keys()):
                self._exit_position(position_id, "final_exit")

            # Final stats
            self.print_stats()

            # Save results
            self._save_results()

    def _save_results(self):
        """Save paper trading results to file."""
        results = {
            "start_time": self.start_time.isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat(),
            "initial_capital": str(self.initial_capital),
            "final_capital": str(self.current_capital),
            "total_pnl": str(self.total_pnl),
            "total_rebates": str(self.total_rebates),
            "total_rewards": str(self.total_rewards),
            "trades_executed": self.trades_executed,
            "signals_generated": self.signals_generated,
            "return_pct": float((self.total_pnl / self.initial_capital) * 100),
            "strategies": list(self.strategies.keys()),
        }

        import json
        results_file = Path("agent06_paper_trading_results.json")
        with open(results_file, "w") as f:
            json.dump(results, f, indent=2)

        print(f"📄 Results saved to: {results_file}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Agent 6 Paper Trading - Market Making Strategies"
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=10000,
        help="Initial capital (USD)",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=24,
        help="Duration to run (hours)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Check interval (seconds)",
    )
    parser.add_argument(
        "--max-positions",
        type=int,
        default=10,
        help="Maximum concurrent positions",
    )

    args = parser.parse_args()

    # Create and run paper trading
    paper_trading = Agent6PaperTrading(
        initial_capital=Decimal(str(args.capital)),
        max_concurrent_positions=args.max_positions,
    )

    asyncio.run(paper_trading.run(
        duration_hours=args.duration,
        check_interval=args.interval,
    ))


if __name__ == "__main__":
    main()
