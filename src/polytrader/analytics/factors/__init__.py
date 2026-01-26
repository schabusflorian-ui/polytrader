"""
Factor Analysis Framework for Polymarket Markets.

This module implements a comprehensive factor analysis system to:
- Discover common risk factors across Polymarket markets
- Measure portfolio factor exposures and tilts
- Identify strategies with factor-adjusted alpha
- Enable better risk attribution and diversification

Key Components:
- FactorCalculator: Calculate factor scores for individual markets
- PCAFactorDiscovery: Discover latent factors using PCA
- FactorRegressionEngine: Multi-factor regression for exposure analysis
- FactorBasedStrategySelector: Select strategies by factor-adjusted alpha
- FactorMonitorService: Background service for weekly updates

Phase 3: Professional Whale Factors
- SentimentDivergenceCalculator: Whale vs retail disagreement detection
- CrowdingDetector: Position concentration risk measurement
- SmartMoneyMomentumCalculator: Recent whale activity tracking
- TierPerformanceAnalyzer: Tier-based performance analysis

Factor Validation System:
- FactorOutcomeValidator: IC calculation and factor validation
- LeaderboardVerifier: Trader classification verification
- ResolutionHandler: Market resolution processing
"""

from polytrader.analytics.factors.factor_calculator import (
    FactorCalculator,
    MarketFactors,
)

# Phase 3: Professional Whale Factors
from polytrader.analytics.factors.sentiment_divergence import (
    SentimentDivergence,
    SentimentDivergenceCalculator,
)
from polytrader.analytics.factors.crowding_detector import (
    CrowdingDetector,
    CrowdingScore,
)
from polytrader.analytics.factors.smart_money_momentum import (
    SmartMoneyMomentum,
    SmartMoneyMomentumCalculator,
)
from polytrader.analytics.factors.tier_performance import (
    TierPerformanceAnalyzer,
    TierPerformanceAnalysis,
)

# Factor Validation System
from polytrader.analytics.factors.factor_validator import (
    FactorValidator,
)
from polytrader.analytics.factors.leaderboard_verifier import (
    LeaderboardIntegrity,
    LeaderboardVerifier,
    TraderVerification,
)
# TODO: resolution_handler depends on FactorOutcomeValidator which needs to be implemented
# from polytrader.analytics.factors.resolution_handler import (
#     ResolutionHandler,
#     handle_market_resolution,
# )

# Dynamic Weight Adjustment System
from polytrader.analytics.factors.ic_monitor import ICMonitor, FactorRetirementStatus
from polytrader.analytics.factors.weight_optimizer import FactorWeightOptimizer
from polytrader.analytics.factors.regime_detector import MarketRegimeDetector

# Factor Interactions
from polytrader.analytics.factors.factor_interactions import (
    FactorInteractionGenerator,
    InteractionFactors,
    generate_all_interactions_for_market,
)

# Factor Dashboard
from polytrader.analytics.factors.factor_dashboard import (
    FactorDashboard,
    DashboardData,
    FactorStatus,
    FactorAlert,
    generate_dashboard_json,
)

__all__ = [
    # Core
    "FactorCalculator",
    "MarketFactors",
    # Professional Whale Factors
    "SentimentDivergenceCalculator",
    "SentimentDivergence",
    "CrowdingDetector",
    "CrowdingScore",
    "SmartMoneyMomentumCalculator",
    "SmartMoneyMomentum",
    "TierPerformanceAnalyzer",
    "TierPerformanceAnalysis",
    # Validation System
    "FactorValidator",
    "LeaderboardVerifier",
    "TraderVerification",
    "LeaderboardIntegrity",
    # "ResolutionHandler",  # TODO: Needs FactorOutcomeValidator implementation
    # "handle_market_resolution",
    # Dynamic Weight Adjustment
    "ICMonitor",
    "FactorRetirementStatus",
    "FactorWeightOptimizer",
    "MarketRegimeDetector",
    # Factor Interactions
    "FactorInteractionGenerator",
    "InteractionFactors",
    "generate_all_interactions_for_market",
    # Factor Dashboard
    "FactorDashboard",
    "DashboardData",
    "FactorStatus",
    "FactorAlert",
    "generate_dashboard_json",
]
