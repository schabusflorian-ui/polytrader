#!/usr/bin/env python3
"""
Register agents with their strategies.

Helper script to register all 10 agents with their strategies in the agent registry.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.agents.registry import AgentStrategyRegistry
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.register_technical_execution_strategies import (
    register_technical_execution_strategies,
)

setup_logging()
logger = get_logger(__name__)


# Agent definitions
AGENT_DEFINITIONS = {
    "value_hunter": {
        "description": "Value-based trading strategies focusing on fundamental mispricing",
        "specialization": "value-based",
        "strategy_names": [],  # Will be populated when strategies are implemented
        "substrategies": [
            "Value-Based Market Selection",
            "Clear Win Detection",
            "Value Research",
            "Sharp Betting",
            "Small Bankroll Optimization",
        ],
    },
    "sentiment_trader": {
        "description": "Sentiment-based trading and mean reversion strategies",
        "specialization": "sentiment-based",
        "strategy_names": [
            "sentiment_divergence",
            "contrarian_reversal",
            "sentiment_mean_reversion",
            "volatility_sentiment",
        ],
        "substrategies": [
            "Sentiment-Based Trading",
            "Contrarian Reversal",
            "Mean Reversion/Reversal",
            "Volatility Mispricing",
        ],
    },
    "arbitrage_specialist": {
        "description": "All forms of arbitrage across markets, time, and semantics",
        "specialization": "arbitrage",
        "strategy_names": [
            "statistical_arbitrage",
            "correlation_arbitrage",
            "cross_platform_arbitrage",
        ],
        "substrategies": [
            "Statistical Arbitrage",
            "Correlation Arbitrage",
            "Cross-Platform Arbitrage",
            "Temporal Arbitrage",
            "Oracle Arbitrage",
        ],
    },
    "information_edge": {
        "description": "Information asymmetry detection and early signal identification",
        "specialization": "information-asymmetry",
        "strategy_names": [
            "information_asymmetry",
            "whale_following",
            "information_flow",
            "predictive_orderflow",
        ],
        "substrategies": [
            "Information Asymmetry Detection",
            "Whale Following",
            "Information Flow Analysis",
            "Predictive Order Flow",
        ],
    },
    "timing_master": {
        "description": "Event-driven and timing-based strategies",
        "specialization": "timing-based",
        "strategy_names": [
            "time_decay_strategy",
            "temporal_pattern_strategy",
            "optimal_timing_strategy",
        ],
        "substrategies": [
            "Event-Driven/Time-Decay",
            "Temporal Pattern Recognition",
            "Time-Based Entry/Exit",
        ],
    },
    "market_maker": {
        "description": "Liquidity provision and market making strategies",
        "specialization": "market-making",
        "strategy_names": [],
        "substrategies": [
            "High-Frequency Market Making",
            "Liquidity Farming",
            "Bonding Strategy",
            "Order Flow Alpha",
        ],
    },
    "ml_strategist": {
        "description": "Machine learning and AI-based trading strategies",
        "specialization": "ml-ai",
        "strategy_names": [],
        "substrategies": [
            "Distribution-Based Forecasting",
            "Ensemble Learning",
            "Semantic Market Clustering",
            "Temporal Pattern Recognition (ML)",
        ],
    },
    "universa_tail_risk": {
        "description": "Tail risk and optionality strategies (Spitznagel/Taleb approach)",
        "specialization": "tail-risk",
        "strategy_names": [],
        "substrategies": [
            "Tail Risk Optionality",
            "Black Swan Capture",
            "Anti-Fragility Trading",
            "Tail Hedging",
            "Barbell Strategy",
            "Volatility Exploitation",
        ],
    },
    "systematic_portfolio": {
        "description": "Portfolio-level systematic strategies",
        "specialization": "systematic",
        "strategy_names": [],  # Register via scripts/agents/register_agent_09.py
        "substrategies": [
            "Systematic Risk Parity",
            "Online Portfolio Selection",
            "Regime-Adaptive Strategy",
            "Thorp Quantitative",
        ],
    },
    "technical_execution": {
        "description": "Technical edge and execution optimization strategies",
        "specialization": "technical",
        "strategy_names": ["technical_pattern_recognition"],
        "substrategies": [
            "High-Frequency Technical",
            "Low Latency Execution",
            "Technical Pattern Recognition",
            "Infrastructure Advantage",
        ],
    },
}


def register_all_agents() -> int:
    """Register all agents.
    
    Returns:
        Number of agents registered.
    """
    strategy_registry = StrategyRegistry()
    # Register technical execution strategies before agents that use them
    register_technical_execution_strategies(strategy_registry)

    agent_registry = AgentStrategyRegistry(strategy_registry=strategy_registry)
    registered = 0

    for agent_name, definition in AGENT_DEFINITIONS.items():
        try:
            # For now, agents don't have strategies yet
            # They will be registered when strategies are implemented
            # This is a placeholder registration
            
            agent_registry.register_agent(
                agent_name=agent_name,
                strategy_names=definition["strategy_names"],  # Empty for now
                description=definition["description"],
                specialization=definition["specialization"],
                substrategies=definition["substrategies"],
            )
            
            registered += 1
            logger.info(
                "agent_registered",
                agent=agent_name,
                specialization=definition["specialization"],
            )
        except Exception as e:
            logger.warning(
                "agent_registration_failed",
                agent=agent_name,
                error=str(e),
            )
            continue
    
    return registered


def main() -> None:
    """Main entry point."""
    try:
        registered = register_all_agents()
        print(f"\n✓ Registered {registered} agents")
        print("\nNote: Agents will need strategies to be implemented before backtesting.")
        print("      Strategies should be registered in StrategyRegistry first.")
    except Exception as e:
        logger.error("registration_failed", error=str(e))
        print(f"\n✗ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
