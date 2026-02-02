#!/usr/bin/env python3
"""
List all strategies that can be registered in the StrategyRegistry.

Builds a registry using the same registration path as TradePlanner (production)
plus all other register_* modules, then prints name, description, tags, and source.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry


def register_all(registry: StrategyRegistry) -> None:
    """Register all strategies from every register_* module and TradePlanner inline."""
    # 1. TradePlanner production registrations (what the running orchestrator uses)
    try:
        from polytrader.signals.polymarket.strategies.register_orderflow_strategy import (
            register_orderflow_strategy,
        )
        register_orderflow_strategy(registry)
    except Exception as e:
        print(f"  [skip] orderflow: {e}", file=sys.stderr)

    try:
        from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
        registry.register(
            strategy_class=TimeDecayStrategy,
            default_config={
                "min_signal_strength": 0.6,
                "min_time_to_close_hours": 1.0,
                "early_entry_days": 7.0,
                "exit_before_hours": 1.0,
                "time_decay_threshold": 0.6,
                "use_config_thresholds": True,
            },
            description="Agent 08: Time decay and convergence modeling",
            tags=["time-decay", "agent-08"],
        )
    except Exception as e:
        print(f"  [skip] time_decay: {e}", file=sys.stderr)

    # 2. Value Hunter (Agent 01)
    try:
        from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import (
            register_value_hunter_strategies,
        )
        register_value_hunter_strategies(registry)
    except Exception as e:
        print(f"  [skip] value_hunter: {e}", file=sys.stderr)

    # 3. Sentiment (Agent 02)
    try:
        from polytrader.signals.polymarket.strategies.register_sentiment_strategies import (
            register_sentiment_strategies,
        )
        register_sentiment_strategies(registry)
    except Exception as e:
        print(f"  [skip] sentiment: {e}", file=sys.stderr)

    # 4. Arbitrage (Agent 03)
    try:
        from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import (
            register_arbitrage_strategies,
        )
        register_arbitrage_strategies(registry)
    except Exception as e:
        print(f"  [skip] arbitrage: {e}", file=sys.stderr)

    # 5. Information Edge (Agent 04)
    try:
        from polytrader.signals.polymarket.strategies.register_agent04_strategies import (
            register_agent04_strategies,
        )
        register_agent04_strategies(registry)
    except Exception as e:
        print(f"  [skip] agent04: {e}", file=sys.stderr)

    # 6. Technical Execution
    try:
        from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
            register_technical_execution_strategies,
        )
        register_technical_execution_strategies(registry)
    except Exception as e:
        print(f"  [skip] technical_execution: {e}", file=sys.stderr)

    # 7. Agent 06 (Market Maker)
    try:
        from polytrader.signals.polymarket.strategies.register_agent06_strategies import (
            register_agent06_strategies,
        )
        register_agent06_strategies(registry)
    except Exception as e:
        print(f"  [skip] agent06: {e}", file=sys.stderr)

    # 8. Agent 09 (Systematic Portfolio)
    try:
        from polytrader.signals.polymarket.strategies.register_agent09_strategies import (
            register_agent09_strategies,
        )
        register_agent09_strategies(registry)
    except Exception as e:
        print(f"  [skip] agent09: {e}", file=sys.stderr)

    # 9. Microstructure (Agent 15)
    try:
        from polytrader.signals.polymarket.strategies.register_microstructure_strategies import (
            register_microstructure_strategies,
        )
        register_microstructure_strategies(registry)
    except Exception as e:
        print(f"  [skip] microstructure: {e}", file=sys.stderr)


def main() -> None:
    registry = StrategyRegistry()
    register_all(registry)

    strategies = registry.get_all_strategies()
    names = registry.list_all()

    print("=" * 100)
    print("REGISTERED STRATEGIES OVERVIEW")
    print("=" * 100)
    print(f"Total: {len(names)} strategies (unique names; later registrations overwrite same name)")
    print()

    # Sort by name for stable output
    for meta in sorted(strategies, key=lambda m: m.name):
        desc = (meta.description or "")[:70]
        tags = ",".join(meta.tags[:6]) if meta.tags else ""
        print(f"  {meta.name}")
        print(f"    version: {meta.version}")
        print(f"    description: {desc}")
        if tags:
            print(f"    tags: {tags}")
        print()

    print("=" * 100)
    print("TRADE PLANNER (TradingOrchestrator) NOW REGISTERS ALL OF THE ABOVE")
    print("=" * 100)
    print("  trade_planner.py registers: orderflow, time_decay, value_hunter, sentiment,")
    print("  arbitrage, agent04, technical_execution, agent06, agent09, microstructure.")
    print()
    print("Agent 10 (Edge Estimation) and Agent 11 (Correlation Position Sizing) are")
    print("infrastructure agents: they do not register signal strategies. Agent 10")
    print("feeds edge estimates into the Kelly engine; Agent 11 adjusts position sizing")
    print("for correlation. Both are used by the risk/execution stack, not StrategyRegistry.")
    print("=" * 100)


if __name__ == "__main__":
    main()
