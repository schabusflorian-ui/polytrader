"""
Register Universa Tail Risk agent and its strategies.

Run this script to register the tail risk optionality strategy and the
universa_tail_risk agent (e.g. for competition or backtest).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

logger = get_logger(__name__)


def register_universa_tail_risk() -> None:
    """Register Universa Tail Risk agent with tail_risk_optionality strategy.

    Strategy must already be in the default registry (auto-registered on first
    get_default_registry() call). This function registers the agent so it
    appears in the agent competition and can be backtested by agent name.
    """
    strategy_registry = get_default_registry()

    # Ensure strategy is present (registered by auto_register)
    if not strategy_registry.get("tail_risk_optionality"):
        raise ValueError(
            "Strategy 'tail_risk_optionality' not found. Ensure strategies module was imported (get_default_registry() registers it)."
        )

    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    agent_registry.register_agent(
        agent_name="universa_tail_risk",
        strategy_names=["tail_risk_optionality"],
        description="Tail risk and optionality strategies (Spitznagel/Taleb approach). Small bets on extreme outcomes with large payoffs.",
        specialization="tail-risk",
        substrategies=[
            "Tail Risk Optionality",
            "Black Swan Capture",
            "Anti-Fragility Trading",
            "Tail Hedging",
            "Barbell Strategy",
            "Volatility Exploitation",
        ],
    )
    logger.info(
        "agent_registered",
        agent_name="universa_tail_risk",
        strategy_names=["tail_risk_optionality"],
    )

    print("Universa Tail Risk agent registered successfully!")
    print("  Strategy: tail_risk_optionality")
    print("  Agent: universa_tail_risk")


if __name__ == "__main__":
    try:
        register_universa_tail_risk()
    except Exception as e:
        logger.exception("universa_tail_risk_registration_failed", error=str(e))
        sys.exit(1)
