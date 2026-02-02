#!/usr/bin/env python3
"""
Register Agent 09 - Systematic Portfolio.

Agent 09 implements portfolio-level systematic strategies:
1. Systematic Risk Parity (multi-horizon, ex-ante Sharpe, trailing stop)
2. Regime-Adaptive Systematic (trend/range regime, high-vol scale)
3. Thorp Quantitative (Kelly-style edge proxy)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.register_agent09_strategies import register_agent09_strategies
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry

logger = get_logger(__name__)

STRATEGY_NAMES = [
    "systematic_risk_parity",
    "regime_adaptive_systematic",
    "thorp_quantitative",
]


def register_agent_09() -> None:
    """Register Agent 09 - Systematic Portfolio."""
    print("=" * 80)
    print("Agent 09: Systematic Portfolio Registration")
    print("=" * 80)
    print()

    strategy_registry = StrategyRegistry()
    count = register_agent09_strategies(strategy_registry)
    print(f"✅ Registered {count} strategies")
    print()

    for name in STRATEGY_NAMES:
        meta = strategy_registry.get(name)
        if meta:
            print(f"  ✅ {name}: {meta.description}")
        else:
            print(f"  ❌ {name} - NOT FOUND")
    print()

    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    try:
        agent_registry.register_agent(
            agent_name="systematic_portfolio",
            strategy_names=STRATEGY_NAMES,
            description="Portfolio-level systematic strategies - risk parity and regime-adaptive",
            specialization="systematic",
            substrategies=[
                "Systematic Risk Parity",
                "Online Portfolio Selection",
                "Regime-Adaptive Strategy",
                "Thorp Quantitative",
            ],
        )
        print("✅ Agent 09 (systematic_portfolio) registered successfully")
    except Exception as e:
        print(f"❌ Agent registration failed: {e}")
        logger.error("agent_09_registration_failed", error=str(e), exc_info=True)
        sys.exit(1)

    meta = agent_registry.get_agent_metadata("systematic_portfolio")
    if meta:
        print(f"   Strategies: {', '.join(meta.strategy_names)}")
    print()
    print("=" * 80)


if __name__ == "__main__":
    try:
        register_agent_09()
    except Exception as e:
        print(f"❌ {e}")
        sys.exit(1)
