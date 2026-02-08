"""
Strategy-to-Agent mapping for attribution.

Maps each strategy name to its parent agent bundle for performance tracking.
Built from AGENT_BUNDLES defined in Week 2-3 tournament system.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# Agent bundle definitions (from scripts/backtest/agent_tournament.py)
# Maps bundle_name -> (specialization, strategy_names)
AGENT_BUNDLES: dict[str, tuple[str, list[str]]] = {
    "agent_01": (
        "value-based",
        [
            "value_based_market_selection",
            "clear_win_detection",
            "mean_reversion_value",
            "momentum_value",
            "time_decay_value",
        ],
    ),
    "agent_02": (
        "sentiment",
        [
            "sentiment_divergence",
            "sentiment_momentum",
            "sentiment_reversal",
        ],
    ),
    "agent_06": (
        "market-making",
        [
            "orderflow_strategy",
            "spread_capture_strategy",
            "liquidity_farming",
        ],
    ),
    "agent_08": (
        "tail-risk",
        [
            "tail_risk_optionality",
            "taleb_style_tail_risk",
        ],
    ),
    "agent_15": (
        "microstructure",
        [
            "imbalance_reversion",
            "informed_flow_following",
        ],
    ),
}


def _build_strategy_to_agent_map() -> dict[str, str]:
    """Build inverted map: strategy_name -> agent_name.

    Returns:
        Dictionary mapping strategy names to agent bundle names.
    """
    strategy_map = {}

    for agent_name, (specialization, strategies) in AGENT_BUNDLES.items():
        for strategy_name in strategies:
            if strategy_name in strategy_map:
                logger.warning(
                    "duplicate_strategy_in_bundles",
                    strategy=strategy_name,
                    agent1=strategy_map[strategy_name],
                    agent2=agent_name,
                )
            strategy_map[strategy_name] = agent_name

    logger.debug(
        "strategy_agent_map_built",
        total_strategies=len(strategy_map),
        total_agents=len(AGENT_BUNDLES),
    )

    return strategy_map


# Global strategy-to-agent mapping
STRATEGY_TO_AGENT_MAP = _build_strategy_to_agent_map()


def get_agent_for_strategy(strategy_name: str) -> str:
    """Get agent name for a given strategy.

    Args:
        strategy_name: Strategy name (e.g., "orderflow_strategy").

    Returns:
        Agent name (e.g., "agent_06") or "unknown" if not mapped.
    """
    agent = STRATEGY_TO_AGENT_MAP.get(strategy_name, "unknown")

    if agent == "unknown":
        logger.debug(
            "strategy_not_mapped_to_agent",
            strategy=strategy_name,
            hint="Add to AGENT_BUNDLES if this is a new strategy",
        )

    return agent


def get_strategies_for_agent(agent_name: str) -> list[str]:
    """Get list of strategies for a given agent.

    Args:
        agent_name: Agent name (e.g., "agent_01").

    Returns:
        List of strategy names in this agent bundle.
    """
    if agent_name not in AGENT_BUNDLES:
        logger.warning("agent_not_found", agent=agent_name)
        return []

    _, strategies = AGENT_BUNDLES[agent_name]
    return strategies


def get_agent_specialization(agent_name: str) -> Optional[str]:
    """Get specialization for a given agent.

    Args:
        agent_name: Agent name (e.g., "agent_01").

    Returns:
        Specialization string (e.g., "value-based") or None if not found.
    """
    if agent_name not in AGENT_BUNDLES:
        return None

    specialization, _ = AGENT_BUNDLES[agent_name]
    return specialization


def get_all_agents() -> list[str]:
    """Get list of all agent names.

    Returns:
        List of agent names (e.g., ["agent_01", "agent_02", ...]).
    """
    return list(AGENT_BUNDLES.keys())
