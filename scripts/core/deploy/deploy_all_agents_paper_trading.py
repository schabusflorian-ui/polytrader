#!/usr/bin/env python3
"""
Deploy All Agents for Paper Trading

Deploys all agents (1-6) for paper trading and monitors their performance.

Usage:
    python scripts/core/deploy/deploy_all_agents_paper_trading.py [--duration-minutes MINUTES]
    python scripts/core/deploy/deploy_all_agents_paper_trading.py --debug-signals   # verbose signal logs

Parse health per cycle from a log file:
    python scripts/monitoring/parse_paper_trading_log.py paper_trading_YYYYMMDD_HHMM.log
    python scripts/monitoring/parse_paper_trading_log.py --watch paper_trading_YYYYMMDD_HHMM.log  # refresh every 30s

Signal-generation monitoring:
    Each cycle prints a "Signal generation health" block: markets with/without outcomes,
    strategy call counts, and result breakdown (with signals / empty / None). Use this to
    spot past issues: missing all_outcomes (markets without outcomes), or strategies
    returning empty signals. For per-call logging set SIG_GEN_DEBUG=1 or --debug-signals.
"""

import asyncio
import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from decimal import Decimal
from typing import Optional

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
import sqlalchemy as sa

setup_logging()
logger = get_logger(__name__)

# Set by main() when --debug-signals; must be defined for run_agent_strategies
DEBUG_SIGNALS = False


class PaperTradingOrchestrator:
    """Orchestrates paper trading across all agent strategies."""
    
    def __init__(self, initial_capital: Decimal = Decimal("10000")):
        """Initialize orchestrator.
        
        Args:
            initial_capital: Starting capital per agent in USD
        """
        self.initial_capital = initial_capital
        self.database = get_database()
        self.gamma_client = GammaClient()
        self.registry = get_default_registry()
        self.whale_manager = None  # Optional; if set, whale data is loaded for Agents 02/04

        # Track agent portfolios
        self.agent_portfolios = {}
        self.agent_positions = {}
        self.agent_signals = {}
        
        # Performance metrics
        self.start_time = datetime.now()
        self.cycle_count = 0

        # Per-cycle signal-generation diagnostics (reset each cycle, printed at end)
        self._cycle_diagnostics = {
            "markets_total": 0,
            "markets_with_outcomes": 0,
            "markets_without_outcomes": 0,
            "strategy_invocations": 0,
            "result_none": 0,
            "result_empty_signals": 0,
            "result_with_signals": 0,
            "exceptions": 0,
            "exception_messages": [],  # cap at 5
        }
        
    def initialize_agents(self):
        """Initialize all agents with their strategies."""
        print("\n" + "="*70)
        print(" " * 20 + "INITIALIZING AGENTS")
        print("="*70)
        
        # Get all strategies
        all_strategies = self.registry.get_all_strategies()
        
        # Group by agent
        agent_strategy_map = {}
        for metadata in all_strategies:
            # Extract agent tags
            agent_tags = [t for t in metadata.tags if t.startswith('agent')]
            if not agent_tags:
                # Try to infer agent from strategy tags
                if 'value-hunter' in metadata.tags or 'value-based' in metadata.tags:
                    agent_tags = ['agent01']
                elif 'sentiment-trader' in metadata.tags or 'sentiment' in metadata.tags:
                    agent_tags = ['agent02']
                elif 'arbitrage' in metadata.tags:
                    agent_tags = ['agent03']
                elif 'information' in metadata.tags or 'whale' in metadata.tags:
                    agent_tags = ['agent04']
                elif 'timing' in metadata.tags or 'temporal' in metadata.tags:
                    agent_tags = ['agent05']
                elif 'market-making' in metadata.tags or 'liquidity' in metadata.tags:
                    agent_tags = ['agent06']
            
            for tag in agent_tags:
                agent_num = tag.replace('agent', '')
                if agent_num not in agent_strategy_map:
                    agent_strategy_map[agent_num] = []
                agent_strategy_map[agent_num].append(metadata)
        
        # Initialize portfolios for each agent
        agent_names = {
            '01': 'Value Hunter',
            '02': 'Sentiment Trader',
            '03': 'Arbitrage Specialist',
            '04': 'Information Edge',
            '05': 'Timing Master',
            '06': 'Market Maker',
            '07': 'Market Efficiency',
            '08': 'Time Decay / Tail Risk',
            '09': 'Systematic Portfolio',
            '10': 'Technical Execution',
            '15': 'Microstructure',
        }
        
        for agent_num in sorted(agent_strategy_map.keys()):
            agent_name = agent_names.get(agent_num, f'Agent {agent_num}')
            strategies = agent_strategy_map[agent_num]
            
            self.agent_portfolios[agent_num] = {
                'name': agent_name,
                'capital': self.initial_capital,
                'strategies': [m.name for m in strategies],
                'pnl': Decimal("0"),
                'trades': 0,
                'signals_generated': 0,
            }
            self.agent_positions[agent_num] = {}
            self.agent_signals[agent_num] = []
            
            print(f"\n✅ Agent {agent_num} ({agent_name})")
            print(f"   Capital: ${self.initial_capital:,.2f}")
            print(f"   Strategies: {len(strategies)}")
            for m in strategies:
                print(f"     - {m.name}")
        
        print(f"\n📊 Total: {len(agent_strategy_map)} agents, {len(all_strategies)} strategies")
        return agent_strategy_map
    
    async def run_trading_cycle(self, agent_strategy_map: dict):
        """Run one trading cycle across all agents."""
        self.cycle_count += 1
        cycle_start = datetime.now()
        
        print(f"\n{'='*70}")
        print(f" CYCLE {self.cycle_count} - {cycle_start.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*70}")
        
        # Fetch active markets (run in thread to avoid blocking async loop)
        print("\n📊 Fetching markets...")
        sys.stdout.flush()
        
        try:
            # Fetch ALL open markets (API max is 500, which is all available)
            markets = await asyncio.to_thread(
                self.gamma_client.get_markets,
                status='open',
                # No limit needed - API returns max 500 anyway
            )
            print(f"✓ API call completed, processing response...")
            sys.stdout.flush()
        except Exception as e:
            print(f"❌ Error fetching markets: {e}")
            sys.stdout.flush()
            return
        
        if not markets:
            print("⚠️  No active markets found")
            sys.stdout.flush()
            return
        
        print(f"✓ Found {len(markets)} active markets")
        sys.stdout.flush()

        # Reset and populate cycle-level signal-generation diagnostics
        import json as _json
        markets_with_outcomes = 0
        for m in markets:
            outcomes_raw = m.get("outcomes", [])
            clob_raw = m.get("clobTokenIds", [])
            ol = _json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else (outcomes_raw or [])
            tid = _json.loads(clob_raw) if isinstance(clob_raw, str) else (clob_raw or [])
            if ol and tid:
                markets_with_outcomes += 1
        self._cycle_diagnostics = {
            "markets_total": len(markets),
            "markets_with_outcomes": markets_with_outcomes,
            "markets_without_outcomes": len(markets) - markets_with_outcomes,
            "strategy_invocations": 0,
            "result_none": 0,
            "result_empty_signals": 0,
            "result_with_signals": 0,
            "exceptions": 0,
            "exception_messages": [],
        }
        
        # Run each agent's strategies
        for agent_num, strategies in agent_strategy_map.items():
            await self.run_agent_strategies(agent_num, strategies, markets)
        
        # Print signal-generation health (potential issues we've had: missing outcomes, no signals)
        self._print_signal_generation_health()
        
        # Print cycle summary
        cycle_duration = (datetime.now() - cycle_start).total_seconds()
        print(f"\n⏱️  Cycle completed in {cycle_duration:.2f}s")
    
    async def run_agent_strategies(self, agent_num: str, strategies: list, markets: list):
        """Run all strategies for a specific agent."""
        agent = self.agent_portfolios[agent_num]
        agent_name = agent['name']
        
        print(f"\n🤖 Agent {agent_num} ({agent_name})")
        print(f"   Capital: ${agent['capital']:,.2f} | PnL: ${agent['pnl']:,.2f} | Trades: {agent['trades']}")
        
        signals_this_cycle = 0
        
        for metadata in strategies:
            try:
                strategy = self.registry.create_instance(metadata.name)
                
                # Analyze markets with this strategy
                for market_dict in markets[:10]:  # Limit to 10 markets per strategy per cycle
                    try:
                        # Extract market info from dict
                        market_id = market_dict.get('id', market_dict.get('market_id', 'unknown'))
                        question = market_dict.get('question', market_dict.get('title', 'Unknown Market'))
                        
                        # Create simple mock market object for basic strategies
                        class MockMarket:
                            def __init__(self, data):
                                # Core fields
                                self.id = data.get('id', data.get('market_id', 'unknown'))
                                self.question = data.get('question', data.get('title', 'Unknown'))
                                self.description = data.get('description', '')
                                
                                # Numeric fields as Decimal
                                self.volume = Decimal(str(data.get('volume', 0)))
                                self.liquidity = Decimal(str(data.get('liquidity', 0)))
                                self.volume_24h = Decimal(str(data.get('volume_24h', data.get('volume', 0))))
                                
                                # Date fields - convert strings to timezone-naive datetime (UTC)
                                # Strategies use datetime.utcnow() which is timezone-naive
                                end_date_str = data.get('endDate', data.get('end_date'))
                                start_date_str = data.get('startDate', data.get('start_date'))
                                
                                if end_date_str:
                                    dt = datetime.fromisoformat(end_date_str.replace('Z', '+00:00'))
                                    self.end_date = dt.replace(tzinfo=None)  # Make timezone-naive
                                else:
                                    self.end_date = None
                                    
                                self.end_date_iso = end_date_str
                                
                                if start_date_str:
                                    dt = datetime.fromisoformat(start_date_str.replace('Z', '+00:00'))
                                    self.start_date = dt.replace(tzinfo=None)  # Make timezone-naive
                                else:
                                    self.start_date = None
                                
                                # Status fields
                                self.active = data.get('active', True)
                                self.closed = data.get('closed', False)
                                self.archived = data.get('archived', False)
                                
                                # Category
                                self.category = data.get('category', 'unknown')
                                
                                # Outcomes - parse JSON strings if needed
                                import json
                                
                                outcomes_raw = data.get('outcomes', [])
                                clobTokenIds_raw = data.get('clobTokenIds', [])
                                outcomePrices_raw = data.get('outcomePrices', [])
                                
                                # Parse JSON strings
                                outcomes_list = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw
                                token_ids = json.loads(clobTokenIds_raw) if isinstance(clobTokenIds_raw, str) else clobTokenIds_raw
                                prices = json.loads(outcomePrices_raw) if isinstance(outcomePrices_raw, str) else outcomePrices_raw
                                
                                # Create outcome dicts
                                self.outcomes = []
                                if token_ids and outcomes_list:
                                    for i, (tid, name) in enumerate(zip(token_ids, outcomes_list)):
                                        price = prices[i] if prices and i < len(prices) else 0.5
                                        self.outcomes.append({
                                            'id': str(tid),
                                            'name': str(name),
                                            'price': float(price),
                                        })
                                
                                # Prices
                                self.best_ask = Decimal(str(data.get('bestAsk', 0))) if data.get('bestAsk') else None
                                self.best_bid = Decimal(str(data.get('bestBid', 0))) if data.get('bestBid') else None
                                
                                # Add all other fields dynamically
                                for key, value in data.items():
                                    if not hasattr(self, key):
                                        setattr(self, key, value)
                        
                        mock_market = MockMarket(market_dict)
                        
                        # Create market data
                        market_data = MarketData(
                            market=mock_market,
                        )
                        # Ensure whale_activity exists so strategies can safely check (None when not loaded)
                        if not hasattr(market_data, "whale_activity"):
                            market_data.whale_activity = None

                        # CRITICAL FIX: Convert dict outcomes to Outcome objects
                        # This is what ALL strategies check for first!
                        if mock_market.outcomes:
                            from polytrader.core.models_polymarket import Outcome
                            outcome_objects = []
                            for outcome_dict in mock_market.outcomes:
                                # Create proper Outcome object
                                outcome = Outcome(
                                    id=str(outcome_dict.get('id', 'unknown')),
                                    market_id=mock_market.id,
                                    name=outcome_dict.get('name', 'Unknown'),
                                    clob_token_id=outcome_dict.get('id'),  # Token ID
                                    price=Decimal(str(outcome_dict.get('price', 0.5))),
                                )
                                outcome_objects.append(outcome)
                            
                            # SET IT! This is what was missing - enables ALL strategies
                            market_data.all_outcomes = outcome_objects
                            # latest_price for strategies that use it (sentiment_mean_reversion_enhanced, contrarian_enhanced)
                            if outcome_objects:
                                market_data.latest_price = float(outcome_objects[0].price)
                        had_all_outcomes = bool(getattr(market_data, "all_outcomes", None))
                        # Default latest_price from first outcome when no OHLCV (override below when we have OHLCV)
                        if not getattr(market_data, "latest_price", None) and mock_market.outcomes:
                            market_data.latest_price = float(mock_market.outcomes[0].get("price", 0.5))
                        
                        # PHASE 1 FIX: Load OHLCV for timing (Agent 05) and technical (Agent 10) strategies.
                        # Repository requires both market_id and outcome_id to return bars.
                        try:
                            import pandas as pd
                            from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
                            from polytrader.core.types import Timeframe

                            primary_outcome_id = None
                            if mock_market.outcomes:
                                # Use first outcome's id (CLOB token id / outcome id in DB)
                                primary_outcome_id = str(mock_market.outcomes[0].get("id", "")) if isinstance(mock_market.outcomes[0], dict) else str(getattr(mock_market.outcomes[0], "id", ""))
                            with self.database.session() as session:
                                ohlcv_repo = OHLCVBarRepository(session)
                                recent_bars = []
                                if primary_outcome_id:
                                    recent_bars = ohlcv_repo.get_recent(
                                        market_id=mock_market.id,
                                        outcome_id=primary_outcome_id,
                                        timeframe=Timeframe.HOUR_1,
                                        limit=100,
                                    )
                            if recent_bars:
                                # Strategies expect a DataFrame with timestamp, open, high, low, close, volume
                                rows = []
                                ohlcv_bars_list = []  # Bar-like objects for time_decay/temporal/optimal_timing
                                for b in recent_bars:
                                    ts = getattr(b, "timestamp", None) or (b.get("timestamp") if isinstance(b, dict) else None)
                                    o = float(getattr(b, "open", 0) or (b.get("open", 0) if isinstance(b, dict) else 0))
                                    h = float(getattr(b, "high", 0) or (b.get("high", 0) if isinstance(b, dict) else 0))
                                    lo = float(getattr(b, "low", 0) or (b.get("low", 0) if isinstance(b, dict) else 0))
                                    c = float(getattr(b, "close", 0) or (b.get("close", 0) if isinstance(b, dict) else 0))
                                    v = float(getattr(b, "volume", 0) or (b.get("volume", 0) if isinstance(b, dict) else 0))
                                    if ts is not None:
                                        rows.append({"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})
                                        # Bar-like object for strategies that use ohlcv_bars (time_decay, temporal, optimal_timing)
                                        bar = type("Bar", (), {"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})()
                                        ohlcv_bars_list.append(bar)
                                if rows:
                                    market_data.ohlcv = pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
                                    market_data.ohlcv_bars = ohlcv_bars_list
                                    market_data.latest_price = float(rows[-1]["close"])
                            else:
                                # Fallback: minimal OHLCV from current outcome price so strategies see "some" data.
                                # Strategies that need many bars will still no_signal; avoids all failing on None.
                                latest = float(getattr(market_data, "latest_price", 0.5) or 0.5)
                                ts = datetime.utcnow()
                                bar = type("Bar", (), {"timestamp": ts, "open": latest, "high": latest, "low": latest, "close": latest, "volume": 0.0})()
                                market_data.ohlcv = pd.DataFrame([{"timestamp": ts, "open": latest, "high": latest, "low": latest, "close": latest, "volume": 0.0}])
                                market_data.ohlcv_bars = [bar]
                                market_data.latest_price = latest
                        except Exception as e:
                            pass
                        
                        # PHASE 2 FIX: Get whale activity for sentiment/information strategies (Agents 02, 04)
                        if self.whale_manager:
                            try:
                                # Get whale consensus for this market
                                whale_consensus = await asyncio.to_thread(
                                    self.whale_manager.whale_monitor.get_consensus,
                                    mock_market.id
                                )
                                
                                if whale_consensus:
                                    # Add to market data for sentiment strategies
                                    market_data.whale_activity = {
                                        'consensus_direction': whale_consensus.consensus_direction,
                                        'consensus_strength': whale_consensus.consensus_strength,
                                        'bullish_whales': whale_consensus.bullish_whales,
                                        'bearish_whales': whale_consensus.bearish_whales,
                                        'total_size': float(whale_consensus.total_bullish_size + whale_consensus.total_bearish_size),
                                    }
                            except Exception as e:
                                # Silently continue if whale data not available
                                pass
                        
                        # Create risk limits
                        risk_limits = RiskLimits(
                            max_position_size=agent['capital'] * Decimal("0.1"),  # 10% max per position
                            max_category_exposure=agent['capital'] * Decimal("0.3"),  # 30% max per category
                            risk_per_trade=Decimal("0.02"),  # 2% risk per trade
                            max_drawdown=Decimal("0.15"),  # 15% max drawdown
                        )
                        
                        # Create minimal factor_scores for information edge strategies (Agent 04)
                        factor_scores = None
                        whale_act = getattr(market_data, "whale_activity", None)
                        if whale_act:
                            # Create a minimal factor scores object with whale data
                            from dataclasses import dataclass, field
                            
                            @dataclass
                            class MinimalFactorScores:
                                """Minimal factor scores with whale data for Agent 04 strategies."""
                                smart_money_factor: float = 0.0
                                whale_activity_factor: float = 0.0
                                composite_score: float = 0.0
                                
                            factor_scores = MinimalFactorScores(
                                smart_money_factor=whale_act.get("consensus_strength", 0.0),
                                whale_activity_factor=min(whale_act.get("total_size", 0.0) / 100000.0, 1.0),  # Normalize to 0-1
                                composite_score=whale_act.get("consensus_strength", 0.0) * 0.8,  # Weighted score
                            )
                        
                        # Set market_data.factors for strategies that read it (e.g. whale_following_enhanced)
                        market_data.factors = factor_scores
                        
                        # Create context
                        context = StrategyContext(
                            account_equity=agent['capital'],
                            current_positions={},
                            risk_limits=risk_limits,
                            available_capital=agent['capital'],
                            factor_scores=factor_scores,
                        )
                        
                        # Analyze - pass market, market_data, and context
                        import inspect
                        self._cycle_diagnostics["strategy_invocations"] += 1
                        if inspect.iscoroutinefunction(strategy.analyze):
                            result = await strategy.analyze(mock_market, market_data, context)
                        else:
                            result = strategy.analyze(mock_market, market_data, context)
                        
                        # Update signal-generation diagnostics
                        if result is None:
                            self._cycle_diagnostics["result_none"] += 1
                        elif not result.signals:
                            self._cycle_diagnostics["result_empty_signals"] += 1
                        else:
                            self._cycle_diagnostics["result_with_signals"] += 1
                        if DEBUG_SIGNALS:
                            # Rejection reason: no_signal() puts it in market_conditions["error"], others use metadata["reason"]
                            rejection_reason = None
                            if result and not (result.signals):
                                rejection_reason = (result.market_conditions or {}).get("error") or (result.metadata or {}).get("reason")
                                if rejection_reason is None and (result.metadata or {}).get("category"):
                                    rejection_reason = f"category_excluded:{result.metadata.get('category')}"
                            logger.info(
                                "signal_gen_debug",
                                strategy=metadata.name,
                                market_id=market_id,
                                signal_count=len(result.signals) if result and result.signals else 0,
                                had_all_outcomes=had_all_outcomes,
                                rejection_reason=rejection_reason,
                            )
                        
                        # StrategyResult has .signals (list), not .signal (singular)
                        if result and result.signals:
                            for sig in result.signals:
                                from polytrader.core.models import SignalDirection
                                if sig.direction == SignalDirection.NEUTRAL:
                                    continue
                                signals_this_cycle += 1
                                agent['signals_generated'] += 1
                                self.agent_signals[agent_num].append({
                                    'strategy': metadata.name,
                                    'market_id': market_id,
                                    'signal': sig.direction.name,
                                    'confidence': result.confidence,
                                    'timestamp': datetime.now(),
                                })
                                print(f"   📶 {metadata.name[:30]:30} | {question[:40]:40} | {sig.direction.name:4} | {result.confidence:.2f}")
                    
                    except Exception as e:
                        self._cycle_diagnostics["exceptions"] += 1
                        msgs = self._cycle_diagnostics["exception_messages"]
                        if len(msgs) < 5:
                            msgs.append(f"{metadata.name} / {market_id}: {e}")
                        logger.debug("strategy_market_error", strategy=metadata.name, market_id=market_id, error=str(e))
                
            except Exception as e:
                logger.error("strategy_execution_error", 
                           agent=agent_num, 
                           strategy=metadata.name, 
                           error=str(e))
        
        if signals_this_cycle == 0:
            print(f"   ℹ️  No signals generated this cycle")
    
    def _print_signal_generation_health(self):
        """Print per-cycle signal-generation diagnostics to spot missing outcomes / empty results."""
        d = self._cycle_diagnostics
        print("\n📋 Signal generation health:")
        print(f"   Markets: {d['markets_total']} total | {d['markets_with_outcomes']} with outcomes | {d['markets_without_outcomes']} without outcomes")
        if d["markets_without_outcomes"] > 0 and d["markets_total"] > 0:
            print(f"   ⚠️  {d['markets_without_outcomes']} markets have no outcomes (strategies need all_outcomes)")
        print(f"   Strategy calls: {d['strategy_invocations']} | results: {d['result_with_signals']} with signals | {d['result_empty_signals']} empty | {d['result_none']} None")
        if d["exceptions"] > 0:
            print(f"   ❌ Exceptions: {d['exceptions']}")
            for msg in d["exception_messages"][:5]:
                print(f"      - {msg[:80]}")
        if d["strategy_invocations"] > 0 and d["result_with_signals"] == 0 and d["result_none"] == 0:
            print(f"   ℹ️  All results had empty signals (strategies ran but found no opportunities)")
    
    def print_summary(self):
        """Print overall performance summary."""
        runtime = datetime.now() - self.start_time
        
        print("\n" + "="*70)
        print(" " * 25 + "SUMMARY")
        print("="*70)
        
        print(f"\n⏱️  Runtime: {runtime}")
        print(f"🔄 Cycles: {self.cycle_count}")
        
        print(f"\n📊 Agent Performance:")
        print(f"{'Agent':<25} {'Capital':>12} {'PnL':>12} {'Trades':>8} {'Signals':>8}")
        print("-" * 70)
        
        total_capital = Decimal("0")
        total_pnl = Decimal("0")
        total_trades = 0
        total_signals = 0
        
        for agent_num in sorted(self.agent_portfolios.keys()):
            agent = self.agent_portfolios[agent_num]
            name = f"Agent {agent_num} ({agent['name']})"
            
            print(f"{name:<25} ${agent['capital']:>11,.2f} ${agent['pnl']:>11,.2f} {agent['trades']:>8} {agent['signals_generated']:>8}")
            
            total_capital += agent['capital']
            total_pnl += agent['pnl']
            total_trades += agent['trades']
            total_signals += agent['signals_generated']
        
        print("-" * 70)
        print(f"{'TOTAL':<25} ${total_capital:>11,.2f} ${total_pnl:>11,.2f} {total_trades:>8} {total_signals:>8}")
        
        # Recent signals summary
        print(f"\n📶 Recent Signals (last 10):")
        all_signals = []
        for agent_num, signals in self.agent_signals.items():
            for sig in signals[-5:]:  # Last 5 per agent
                all_signals.append((agent_num, sig))
        
        all_signals.sort(key=lambda x: x[1]['timestamp'], reverse=True)
        
        for agent_num, sig in all_signals[:10]:
            agent_name = self.agent_portfolios[agent_num]['name']
            print(f"  Agent {agent_num} ({agent_name}) | {sig['strategy'][:20]:20} | "
                  f"{sig['signal']:4} | Conf: {sig['confidence']:.2f} | "
                  f"{sig['timestamp'].strftime('%H:%M:%S')}")
        
        if not all_signals:
            print("  ℹ️  No signals generated yet")


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Deploy all agents for paper trading")
    parser.add_argument("--duration-minutes", type=int, default=60,
                       help="Duration to run in minutes (default: 60)")
    parser.add_argument("--cycle-interval", type=int, default=5,
                       help="Interval between cycles in minutes (default: 5)")
    parser.add_argument("--capital", type=float, default=10000,
                       help="Initial capital per agent (default: 10000)")
    parser.add_argument("--debug-signals", action="store_true",
                       help="Log every strategy result (strategy, market_id, signal_count, rejection_reason). Or set SIG_GEN_DEBUG=1")
    args = parser.parse_args()
    global DEBUG_SIGNALS
    if args.debug_signals:
        DEBUG_SIGNALS = True
    elif os.environ.get("SIG_GEN_DEBUG", "").strip().lower() in ("1", "true", "yes"):
        DEBUG_SIGNALS = True
        print("   Debug signals enabled via SIG_GEN_DEBUG")
    
    print("\n" + "="*70)
    print(" " * 15 + "PAPER TRADING ORCHESTRATOR")
    print(" " * 20 + "Agents 1-6, 9")
    print("="*70)
    print(f"\n⚙️  Configuration:")
    print(f"   Duration: {args.duration_minutes} minutes")
    print(f"   Cycle Interval: {args.cycle_interval} minutes")
    print(f"   Capital per Agent: ${args.capital:,.2f}")
    if DEBUG_SIGNALS:
        print(f"   Debug signals: on (per-call + rejection_reason)")
    
    # Initialize orchestrator
    orchestrator = PaperTradingOrchestrator(
        initial_capital=Decimal(str(args.capital))
    )
    
    # Register all agents first
    print(f"\n📝 Registering all agents...")
    try:
        from polytrader.signals.polymarket.strategies.register_agent04_strategies import register_agent04_strategies
        from polytrader.signals.polymarket.strategies.register_agent06_strategies import register_agent06_strategies
        from polytrader.signals.polymarket.strategies.register_agent09_strategies import register_agent09_strategies
        from polytrader.signals.polymarket.strategies.register_sentiment_strategies import register_sentiment_strategies
        from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import register_arbitrage_strategies
        from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
        
        registry = orchestrator.registry
        register_agent04_strategies(registry)
        register_agent06_strategies(registry)
        register_agent09_strategies(registry)
        register_sentiment_strategies(registry)
        register_arbitrage_strategies(registry)
        register_value_hunter_strategies(registry)
        print(f"✓ All agents registered")
    except Exception as e:
        print(f"⚠️  Warning: Could not register all agents: {e}")
    
    # Initialize agents
    agent_strategy_map = orchestrator.initialize_agents()
    
    if not agent_strategy_map:
        print("\n❌ No agents registered! Run: python scripts/register_all_agents.py")
        return 1
    
    # Run trading cycles
    end_time = datetime.now() + timedelta(minutes=args.duration_minutes)
    
    print(f"\n🚀 Starting paper trading...")
    print(f"   End time: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"\nPress Ctrl+C to stop early\n")
    
    try:
        while datetime.now() < end_time:
            await orchestrator.run_trading_cycle(agent_strategy_map)
            
            # Wait for next cycle
            next_cycle = datetime.now() + timedelta(minutes=args.cycle_interval)
            wait_seconds = (next_cycle - datetime.now()).total_seconds()
            
            if wait_seconds > 0 and datetime.now() < end_time:
                print(f"\n💤 Waiting {wait_seconds:.0f}s until next cycle...")
                await asyncio.sleep(min(wait_seconds, (end_time - datetime.now()).total_seconds()))
    
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    
    # Print final summary
    orchestrator.print_summary()
    
    print("\n✅ Paper trading session complete!\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
