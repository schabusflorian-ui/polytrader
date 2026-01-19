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
    FactorOutcomeValidator,
    FactorValidation,
)
from polytrader.analytics.factors.leaderboard_verifier import (
    LeaderboardIntegrity,
    LeaderboardVerifier,
    TraderVerification,
)
from polytrader.analytics.factors.resolution_handler import (
    ResolutionHandler,
    handle_market_resolution,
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
    "FactorOutcomeValidator",
    "FactorValidation",
    "LeaderboardVerifier",
    "TraderVerification",
    "LeaderboardIntegrity",
    "ResolutionHandler",
    "handle_market_resolution",
]
