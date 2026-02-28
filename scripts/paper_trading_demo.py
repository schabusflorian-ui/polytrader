#!/usr/bin/env python3
"""
Paper Trading Demo with Markov Chain Models

Demonstrates the full trading lifecycle using:
- Resolution Path Model for entry/exit decisions
- Portfolio State Machine for position lifecycle tracking

This simulates a realistic trading session with multiple markets.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
import random
import time

from polytrader.analytics.regime import (
    create_trading_integration,
    TradingRegimeIntegration,
)
from polytrader.analytics.regime.portfolio_state_machine import PositionState
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# Simulated market data
SIMULATED_MARKETS = [
    {
        "id": "will-btc-reach-100k-feb",
        "question": "Will BTC reach $100k in February 2026?",
        "category": "crypto",
        "yes_price": 0.35,
        "volume_24h": 150000,
        "hours_to_resolution": 72,
    },
    {
        "id": "superbowl-chiefs-win",
        "question": "Will the Chiefs win Super Bowl 2026?",
        "category": "sports",
        "yes_price": 0.52,
        "volume_24h": 500000,
        "hours_to_resolution": 168,
    },
    {
        "id": "fed-rate-cut-march",
        "question": "Will the Fed cut rates in March 2026?",
        "category": "economics",
        "yes_price": 0.68,
        "volume_24h": 250000,
        "hours_to_resolution": 720,
    },
    {
        "id": "eth-flip-btc-market-cap",
        "question": "Will ETH flip BTC market cap in Q1 2026?",
        "category": "crypto",
        "yes_price": 0.12,
        "volume_24h": 80000,
        "hours_to_resolution": 1440,
    },
    {
        "id": "trump-approval-above-50",
        "question": "Trump approval rating above 50% on Feb 15?",
        "category": "politics",
        "yes_price": 0.45,
        "volume_24h": 320000,
        "hours_to_resolution": 264,
    },
    {
        "id": "nvidia-earnings-beat",
        "question": "Will NVIDIA beat Q4 earnings estimates?",
        "category": "finance",
        "yes_price": 0.78,
        "volume_24h": 180000,
        "hours_to_resolution": 48,
    },
    {
        "id": "rain-in-nyc-tomorrow",
        "question": "Will it rain in NYC tomorrow?",
        "category": "weather",
        "yes_price": 0.92,  # Very high probability - near resolution
        "volume_24h": 5000,
        "hours_to_resolution": 12,
    },
    {
        "id": "oscars-best-picture-prediction",
        "question": "Will 'Anora' win Best Picture at Oscars 2026?",
        "category": "entertainment",
        "yes_price": 0.28,
        "volume_24h": 95000,
        "hours_to_resolution": 336,
    },
]


class PaperTradingSimulator:
    """Simulates paper trading with Markov chain models."""
    
    def __init__(self, starting_balance: Decimal = Decimal("10000")):
        self.integration = create_trading_integration()
        self.balance = starting_balance
        self.starting_balance = starting_balance
        self.positions: Dict[str, dict] = {}
        self.trade_history: List[dict] = []
        self.market_prices: Dict[str, float] = {}
        
    def print_header(self, title: str):
        """Print a formatted header."""
        print("\n" + "="*70)
        print(f"  {title}")
        print("="*70)
    
    def print_market_analysis(self, market: dict, analysis):
        """Print market analysis results."""
        status = "✅ ENTER" if analysis.should_enter else "❌ SKIP"
        print(f"\n  [{status}] {market['question'][:50]}...")
        print(f"      Market ID: {market['id']}")
        print(f"      Category: {market['category']}")
        print(f"      YES Price: ${market['yes_price']:.2f}")
        print(f"      Hours to Resolution: {market['hours_to_resolution']}")
        print(f"      Resolution State: {analysis.current_state.value}")
        print(f"      Size Multiplier: {analysis.position_size_multiplier:.2f}x")
        if analysis.reasoning:
            print(f"      Reasoning: {analysis.reasoning}")
    
    def print_position_state(self, position_id: str, ctx):
        """Print position state."""
        state_emoji = {
            PositionState.EVALUATING: "🔍",
            PositionState.ENTRY: "📥",
            PositionState.BUILDING: "🏗️",
            PositionState.AT_TARGET: "🎯",
            PositionState.REDUCING: "📉",
            PositionState.EXIT: "📤",
            PositionState.STOPPED: "🛑",
            PositionState.CLOSED: "✅",
        }
        emoji = state_emoji.get(ctx.current_state, "❓")
        print(f"      {emoji} State: {ctx.current_state.value}")
        print(f"         Size: {ctx.current_size}/{ctx.target_size}")
        print(f"         Entry: ${ctx.entry_price}")
        if ctx.unrealized_pnl:
            pnl_sign = "+" if ctx.unrealized_pnl >= 0 else ""
            print(f"         Unrealized P&L: {pnl_sign}${ctx.unrealized_pnl:.2f}")
    
    def simulate_price_movement(self, market_id: str, current_price: float) -> float:
        """Simulate realistic price movement."""
        # Random walk with mean reversion
        volatility = 0.02  # 2% volatility
        mean_reversion = 0.1  # Pull towards 0.5
        
        random_move = random.gauss(0, volatility)
        reversion = (0.5 - current_price) * mean_reversion * 0.1
        
        new_price = current_price + random_move + reversion
        # Clamp to valid range
        return max(0.01, min(0.99, new_price))
    
    def run_market_screening(self) -> List[dict]:
        """Screen markets for entry opportunities."""
        self.print_header("📊 MARKET SCREENING PHASE")
        print(f"\n  Analyzing {len(SIMULATED_MARKETS)} markets...")
        
        opportunities = []
        
        for market in SIMULATED_MARKETS:
            analysis = self.integration.analyze_before_entry(
                market_id=market['id'],
                price=market['yes_price'],
                category=market['category'],
            )
            
            self.print_market_analysis(market, analysis)
            
            if analysis.should_enter:
                opportunities.append({
                    "market": market,
                    "analysis": analysis,
                })
        
        print(f"\n  📈 Found {len(opportunities)} entry opportunities")
        return opportunities
    
    def execute_entries(self, opportunities: List[dict], max_positions: int = 3):
        """Execute entries for selected opportunities."""
        self.print_header("📥 ENTRY EXECUTION PHASE")
        
        # Sort by size multiplier (prefer higher conviction)
        opportunities.sort(key=lambda x: x['analysis'].position_size_multiplier, reverse=True)
        
        entries_executed = 0
        position_size_base = Decimal("500")  # Base position size
        
        for opp in opportunities[:max_positions]:
            market = opp['market']
            analysis = opp['analysis']
            
            # Calculate position size
            size = position_size_base * Decimal(str(analysis.position_size_multiplier))
            entry_price = Decimal(str(market['yes_price']))
            
            print(f"\n  Entering: {market['question'][:45]}...")
            print(f"      Size: ${size:.2f}")
            print(f"      Entry Price: ${entry_price:.2f}")
            
            # Use integration to open position
            position_id = f"pos_{market['id']}"
            ctx = self.integration.open_position(
                market_id=market['id'],
                position_id=position_id,
                side="yes",
                target_size=size,
                entry_price=entry_price,
                category=market['category'],
                entry_reason=f"Resolution path analysis: {analysis.current_state.value}",
            )
            
            if ctx:
                # Simulate fill
                self.integration.lifecycle_manager.handle_fill(
                    position_id, size, entry_price
                )
                
                self.positions[position_id] = {
                    "market": market,
                    "size": size,
                    "entry_price": entry_price,
                    "entry_time": datetime.now(timezone.utc),
                }
                self.market_prices[market['id']] = market['yes_price']
                self.balance -= size * entry_price
                
                # Get updated context
                ctx = self.integration.lifecycle_manager.get_position(position_id)
                self.print_position_state(position_id, ctx)
                
                entries_executed += 1
                
                self.trade_history.append({
                    "type": "ENTRY",
                    "market_id": market['id'],
                    "position_id": position_id,
                    "size": float(size),
                    "price": float(entry_price),
                    "time": datetime.now(timezone.utc).isoformat(),
                })
            else:
                print(f"      ❌ Entry blocked by resolution analysis")
        
        print(f"\n  ✅ Executed {entries_executed} entries")
        return entries_executed
    
    def simulate_trading_period(self, periods: int = 5):
        """Simulate price movements and position monitoring."""
        self.print_header("⏰ TRADING PERIOD SIMULATION")
        
        for period in range(1, periods + 1):
            print(f"\n  --- Period {period}/{periods} ---")
            
            # Simulate price movements
            for position_id, pos_data in list(self.positions.items()):
                market_id = pos_data['market']['id']
                old_price = self.market_prices[market_id]
                new_price = self.simulate_price_movement(market_id, old_price)
                self.market_prices[market_id] = new_price
                
                # Check exit conditions
                exit_result = self.integration.check_exit_conditions(
                    position_id=position_id,
                    current_price=new_price,
                    category=pos_data['market']['category'],
                )
                
                # Calculate unrealized P&L
                current_value = pos_data['size'] * Decimal(str(new_price))
                entry_value = pos_data['size'] * pos_data['entry_price']
                unrealized_pnl = current_value - entry_value
                
                # Get position context
                ctx = self.integration.lifecycle_manager.get_position(position_id)
                
                price_change = (new_price - old_price) / old_price * 100
                pnl_pct = float(unrealized_pnl / entry_value) * 100
                
                print(f"\n      {pos_data['market']['question'][:40]}...")
                print(f"         Price: ${old_price:.3f} → ${new_price:.3f} ({price_change:+.1f}%)")
                print(f"         P&L: ${unrealized_pnl:.2f} ({pnl_pct:+.1f}%)")
                
                if ctx:
                    state_str = ctx.current_state.value
                    print(f"         State: {state_str}")
                
                should_exit = exit_result.get("should_exit", False)
                if should_exit:
                    print(f"         ⚠️ EXIT SIGNAL: {exit_result.get('reason', 'Unknown')}")
            
            # Small delay to simulate time passing
            time.sleep(0.5)
    
    def simulate_market_resolution(self):
        """Simulate some markets resolving."""
        self.print_header("🏁 MARKET RESOLUTION SIMULATION")
        
        if not self.positions:
            print("\n  No positions to resolve")
            return
        
        # Pick a random position to resolve
        position_id = random.choice(list(self.positions.keys()))
        pos_data = self.positions[position_id]
        market = pos_data['market']
        
        # Simulate resolution (50/50 win/loss for demo)
        resolved_yes = random.random() > 0.5
        resolution_price = Decimal("1.0") if resolved_yes else Decimal("0.0")
        
        print(f"\n  Market Resolved: {market['question'][:50]}...")
        print(f"      Outcome: {'YES ✅' if resolved_yes else 'NO ❌'}")
        print(f"      Resolution Price: ${resolution_price}")
        
        # Calculate final P&L
        entry_value = pos_data['size'] * pos_data['entry_price']
        exit_value = pos_data['size'] * resolution_price
        realized_pnl = exit_value - entry_value
        
        print(f"      Entry Value: ${entry_value:.2f}")
        print(f"      Exit Value: ${exit_value:.2f}")
        print(f"      Realized P&L: ${realized_pnl:+.2f}")
        
        # Handle resolution in lifecycle manager
        closed = self.integration.lifecycle_manager.handle_market_resolution(
            market_id=market['id'],
            resolved_yes=resolved_yes,
        )
        
        print(f"      Positions Closed: {len(closed)}")
        
        # Update balance
        self.balance += exit_value
        
        # Record trade
        self.trade_history.append({
            "type": "RESOLUTION",
            "market_id": market['id'],
            "position_id": position_id,
            "resolved_yes": resolved_yes,
            "entry_price": float(pos_data['entry_price']),
            "exit_price": float(resolution_price),
            "pnl": float(realized_pnl),
            "time": datetime.now(timezone.utc).isoformat(),
        })
        
        # Remove from active positions
        del self.positions[position_id]
    
    def print_portfolio_summary(self):
        """Print portfolio summary."""
        self.print_header("📊 PORTFOLIO SUMMARY")
        
        # Calculate total unrealized P&L
        total_unrealized = Decimal("0")
        total_position_value = Decimal("0")
        
        print("\n  Active Positions:")
        if not self.positions:
            print("      (none)")
        else:
            for position_id, pos_data in self.positions.items():
                market_id = pos_data['market']['id']
                current_price = Decimal(str(self.market_prices.get(market_id, pos_data['entry_price'])))
                current_value = pos_data['size'] * current_price
                entry_value = pos_data['size'] * pos_data['entry_price']
                unrealized = current_value - entry_value
                
                total_unrealized += unrealized
                total_position_value += current_value
                
                ctx = self.integration.lifecycle_manager.get_position(position_id)
                state = ctx.current_state.value if ctx else "unknown"
                
                print(f"      • {pos_data['market']['question'][:35]}...")
                print(f"        State: {state} | Value: ${current_value:.2f} | P&L: ${unrealized:+.2f}")
        
        # Calculate total P&L from resolved trades
        realized_pnl = sum(
            t['pnl'] for t in self.trade_history 
            if t['type'] == 'RESOLUTION'
        )
        
        total_pnl = Decimal(str(realized_pnl)) + total_unrealized
        total_value = self.balance + total_position_value
        
        print(f"\n  Cash Balance: ${self.balance:.2f}")
        print(f"  Position Value: ${total_position_value:.2f}")
        print(f"  Total Portfolio Value: ${total_value:.2f}")
        print(f"\n  Realized P&L: ${realized_pnl:+.2f}")
        print(f"  Unrealized P&L: ${total_unrealized:+.2f}")
        print(f"  Total P&L: ${total_pnl:+.2f}")
        
        pnl_pct = (total_value - self.starting_balance) / self.starting_balance * 100
        print(f"\n  Return: {pnl_pct:+.2f}%")
    
    def print_lifecycle_events(self):
        """Print recent lifecycle events."""
        self.print_header("📜 POSITION LIFECYCLE EVENTS")
        
        events = self.integration.lifecycle_manager.get_recent_events(limit=10)
        
        if not events:
            print("\n  No events recorded")
            return
        
        print(f"\n  Recent {len(events)} events:")
        for event in events:
            print(f"\n      [{event.timestamp.strftime('%H:%M:%S')}] {event.event_type.upper()}")
            print(f"         Position: {event.position_id}")
            if event.from_state:
                print(f"         Transition: {event.from_state.value} → {event.to_state.value}")
            else:
                print(f"         State: {event.to_state.value}")
            print(f"         Trigger: {event.trigger.value}")
    
    def run_full_demo(self):
        """Run the full paper trading demo."""
        print("\n" + "="*70)
        print("  🚀 MARKOV CHAIN PAPER TRADING DEMO")
        print("  " + "="*66)
        print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  Starting Balance: ${self.starting_balance:.2f}")
        print("="*70)
        
        # Phase 1: Market Screening
        opportunities = self.run_market_screening()
        
        if not opportunities:
            print("\n  ❌ No entry opportunities found. Demo complete.")
            return
        
        # Phase 2: Execute Entries
        self.execute_entries(opportunities)
        
        # Phase 3: Trading Period
        self.simulate_trading_period(periods=3)
        
        # Phase 4: Market Resolution
        self.simulate_market_resolution()
        
        # Phase 5: Summary
        self.print_portfolio_summary()
        
        # Phase 6: Lifecycle Events
        self.print_lifecycle_events()
        
        print("\n" + "="*70)
        print("  ✅ DEMO COMPLETE")
        print("="*70)
        print(f"  Ended: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*70 + "\n")


def main():
    """Run the paper trading demo."""
    simulator = PaperTradingSimulator(starting_balance=Decimal("10000"))
    simulator.run_full_demo()


if __name__ == "__main__":
    main()
