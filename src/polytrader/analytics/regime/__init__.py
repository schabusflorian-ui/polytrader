"""
Regime Analysis Module - Market Regime Detection and Forecasting.

This module provides tools for detecting and forecasting market regimes
using Markov models and state machines.

Key Components:

1. MarkovRegimeModel - HMM-style regime detection (use cautiously)
   - Detects CALM, TRENDING, VOLATILE, CRISIS regimes
   - Transition probability modeling
   - Use only where structure is inherent to the problem

2. ResolutionPathModel - Markov chain for market resolution dynamics
   - Models market path from uncertainty to resolution
   - Category-specific (elections, sports, etc.)
   - Time-to-resolution estimation
   - RECOMMENDED: Natural Markov process with many observations

3. PortfolioStateMachine - Decision framework for position management
   - NOT a statistical model, but a decision tree
   - Enforces discipline through explicit state transitions
   - RECOMMENDED: Framework for structured decision making

Per expert panel consensus:
- Use Markov chains where structure is INHERENT (resolution paths)
- Use state machines for DECISIONS, not predictions
- Avoid generic HMM regime detection (overfitting risk)
"""

from polytrader.analytics.regime.markov_regime_model import (
    MarkovRegimeModel,
    MarketRegime,
    RegimeState,
)

from polytrader.analytics.regime.resolution_path_model import (
    ResolutionPathModel,
    ResolutionState,
    ResolutionPathState,
    create_category_model,
)

from polytrader.analytics.regime.portfolio_state_machine import (
    PortfolioStateMachine,
    PositionState,
    PositionContext,
    TransitionTrigger,
    StateTransition,
    create_standard_state_machine,
)

from polytrader.analytics.regime.integration import (
    ResolutionPathService,
    PositionLifecycleManager,
    TradingRegimeIntegration,
    ResolutionAnalysis,
    LifecycleEvent,
    create_resolution_service,
    create_lifecycle_manager,
    create_trading_integration,
)

__all__ = [
    # Markov Regime Model (use cautiously)
    "MarkovRegimeModel",
    "MarketRegime",
    "RegimeState",
    
    # Resolution Path Model (recommended)
    "ResolutionPathModel",
    "ResolutionState",
    "ResolutionPathState",
    "create_category_model",
    
    # Portfolio State Machine (recommended)
    "PortfolioStateMachine",
    "PositionState",
    "PositionContext",
    "TransitionTrigger",
    "StateTransition",
    "create_standard_state_machine",
    
    # Integration Services (recommended entry points)
    "ResolutionPathService",
    "PositionLifecycleManager",
    "TradingRegimeIntegration",
    "ResolutionAnalysis",
    "LifecycleEvent",
    "create_resolution_service",
    "create_lifecycle_manager",
    "create_trading_integration",
]
