"""
Strategy insight generator.

Generates strategic recommendations based on structural analysis:
- Strategy opportunities (liquidity arbitrage, correlation arbitrage)
- Risk insights (diversification, correlation risk, liquidity risk)
- Market regime insights
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from polytrader.core.logging import get_logger
from polytrader.data.exploration.market_structure import MarketStructureAnalyzer
from polytrader.data.exploration.pattern_detector import PatternDetector
from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class StrategyInsightGenerator:
    """Generates strategic insights from market analysis."""

    def __init__(self, database: Database | None = None) -> None:
        """Initialize generator.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.structure_analyzer = MarketStructureAnalyzer(database)
        self.statistical_analyzer = StatisticalAnalyzer(database)
        self.pattern_detector = PatternDetector(database)

    def generate_insights(self) -> dict[str, Any]:
        """Generate comprehensive strategic insights.

        Returns:
            Dictionary with strategy insights.
        """
        logger.info("generating_strategy_insights")

        # Run analyses
        structure = self.structure_analyzer.analyze()
        correlation = self.statistical_analyzer.analyze_correlation()
        patterns = self.pattern_detector.detect_patterns()

        # Generate insights
        opportunities = self._identify_opportunities(structure, correlation, patterns)
        risks = self._assess_risks(structure, correlation)
        regime = self._assess_market_regime(structure, correlation, patterns)

        return {
            "strategy_opportunities": opportunities,
            "risk_insights": risks,
            "market_regime": regime,
            "recommendations": self._generate_recommendations(
                opportunities, risks, regime
            ),
        }

    def _identify_opportunities(
        self,
        structure: dict[str, Any],
        correlation: dict[str, Any],
        patterns: dict[str, Any],
    ) -> dict[str, Any]:
        """Identify strategy opportunities.

        Args:
            structure: Market structure analysis results.
            correlation: Correlation analysis results.
            patterns: Pattern detection results.

        Returns:
            Dictionary with identified opportunities.
        """
        opportunities: dict[str, Any] = {}

        # Liquidity arbitrage opportunities
        liquidity_analysis = structure.get("liquidity_analysis", {})
        illiquid_markets = liquidity_analysis.get("illiquid_markets", 0)
        illiquid_percentage = liquidity_analysis.get("illiquid_percentage", 0)

        if illiquid_markets > 0:
            opportunities["liquidity_arbitrage"] = {
                "markets": illiquid_markets,
                "percentage": round(illiquid_percentage, 2),
                "recommendation": (
                    "Consider market-making strategies for illiquid markets. "
                    "Higher spreads may provide arbitrage opportunities."
                ),
            }

        # Correlation arbitrage opportunities
        highly_correlated = correlation.get("highly_correlated_pairs", [])
        if highly_correlated:
            opportunities["correlation_arbitrage"] = {
                "opportunities": len(highly_correlated),
                "avg_correlation": round(
                    sum(p["correlation"] for p in highly_correlated) / len(highly_correlated),
                    4,
                ) if highly_correlated else 0,
                "recommendation": (
                    "Monitor highly correlated markets for divergence opportunities. "
                    "When correlations break down, arbitrage may be possible."
                ),
            }

        # Mean reversion opportunities
        mean_reversion_count = patterns.get("mean_reversion_markets", 0)
        if mean_reversion_count > 0:
            opportunities["mean_reversion"] = {
                "markets": mean_reversion_count,
                "recommendation": (
                    f"{mean_reversion_count} markets show mean reversion patterns. "
                    "Consider mean reversion strategies for these markets."
                ),
            }

        # Volatility trading opportunities
        volatility_clusters = patterns.get("volatility_clusters", [])
        if volatility_clusters:
            opportunities["volatility_trading"] = {
                "clusters": len(volatility_clusters),
                "recommendation": (
                    "Volatility clusters detected. Consider volatility-based strategies "
                    "for markets with similar volatility patterns."
                ),
            }

        return opportunities

    def _assess_risks(
        self, structure: dict[str, Any], correlation: dict[str, Any]
    ) -> dict[str, Any]:
        """Assess portfolio risks.

        Args:
            structure: Market structure analysis results.
            correlation: Correlation analysis results.

        Returns:
            Dictionary with risk assessment.
        """
        risks: dict[str, Any] = {}

        # Diversification potential
        avg_correlation = correlation.get("average_correlation", 0.0)
        diversification_score = max(0.0, 1.0 - abs(avg_correlation))

        risks["diversification_score"] = round(diversification_score, 2)
        risks["diversification_assessment"] = (
            "high" if diversification_score > 0.7
            else "medium" if diversification_score > 0.4
            else "low"
        )

        # Correlation risk
        highly_correlated = correlation.get("highly_correlated_pairs", [])
        correlation_risk_level = (
            "high" if len(highly_correlated) > 20
            else "medium" if len(highly_correlated) > 5
            else "low"
        )
        risks["correlation_risk"] = correlation_risk_level
        risks["correlation_risk_details"] = {
            "highly_correlated_pairs": len(highly_correlated),
            "average_correlation": round(avg_correlation, 4),
        }

        # Liquidity risk
        liquidity_analysis = structure.get("liquidity_analysis", {})
        illiquid_percentage = liquidity_analysis.get("illiquid_percentage", 0)
        liquidity_risk_level = (
            "high" if illiquid_percentage > 70
            else "medium" if illiquid_percentage > 40
            else "low"
        )
        risks["liquidity_risk"] = liquidity_risk_level
        risks["liquidity_risk_details"] = {
            "illiquid_percentage": round(illiquid_percentage, 2),
            "illiquid_markets": liquidity_analysis.get("illiquid_markets", 0),
        }

        return risks

    def _assess_market_regime(
        self,
        structure: dict[str, Any],
        correlation: dict[str, Any],
        patterns: dict[str, Any],
    ) -> dict[str, Any]:
        """Assess current market regime.

        Args:
            structure: Market structure analysis results.
            correlation: Correlation analysis results.
            patterns: Pattern detection results.

        Returns:
            Dictionary with regime assessment.
        """
        # Simple regime classification based on multiple factors
        liquidity_analysis = structure.get("liquidity_analysis", {})
        avg_correlation = correlation.get("average_correlation", 0.0)
        mean_reversion_count = patterns.get("mean_reversion_markets", 0)
        trending_count = patterns.get("trending_markets", 0)

        # Determine regime
        if avg_correlation > 0.3 and mean_reversion_count > trending_count:
            regime = "mean_reverting"
            description = "Markets showing mean reversion with moderate correlation"
        elif trending_count > mean_reversion_count:
            regime = "trending"
            description = "Markets showing persistent trends"
        elif avg_correlation > 0.5:
            regime = "highly_correlated"
            description = "Markets are highly correlated, limited diversification"
        else:
            regime = "normal"
            description = "Normal market conditions with moderate correlation"

        return {
            "regime": regime,
            "description": description,
            "indicators": {
                "average_correlation": round(avg_correlation, 4),
                "mean_reversion_markets": mean_reversion_count,
                "trending_markets": trending_count,
                "liquidity_concentration": liquidity_analysis.get("liquidity_concentration", 0),
            },
        }

    def _generate_recommendations(
        self,
        opportunities: dict[str, Any],
        risks: dict[str, Any],
        regime: dict[str, Any],
    ) -> list[str]:
        """Generate strategic recommendations.

        Args:
            opportunities: Strategy opportunities.
            risks: Risk assessment.
            regime: Market regime assessment.

        Returns:
            List of recommendations.
        """
        recommendations = []

        # Opportunity-based recommendations
        if "liquidity_arbitrage" in opportunities:
            rec = opportunities["liquidity_arbitrage"]["recommendation"]
            recommendations.append(rec)

        if "correlation_arbitrage" in opportunities:
            rec = opportunities["correlation_arbitrage"]["recommendation"]
            recommendations.append(rec)

        if "mean_reversion" in opportunities:
            rec = opportunities["mean_reversion"]["recommendation"]
            recommendations.append(rec)

        # Risk-based recommendations
        diversification_score = risks.get("diversification_score", 0.5)
        if diversification_score > 0.7:
            recommendations.append(
                f"High diversification potential (score: {diversification_score:.2f}). "
                "Consider building diversified portfolios."
            )
        elif diversification_score < 0.4:
            recommendations.append(
                "Low diversification potential. Be cautious of correlation risk in portfolios."
            )

        liquidity_risk = risks.get("liquidity_risk", "medium")
        if liquidity_risk == "high":
            recommendations.append(
                "High liquidity risk detected. Focus on liquid markets or adjust position sizing."
            )

        # Regime-based recommendations
        current_regime = regime.get("regime", "normal")
        if current_regime == "mean_reverting":
            recommendations.append(
                "Mean reversion regime detected. Consider mean reversion strategies."
            )
        elif current_regime == "trending":
            recommendations.append(
                "Trending regime detected. Consider trend-following strategies."
            )
        elif current_regime == "highly_correlated":
            recommendations.append(
                "High correlation regime. Monitor for correlation breakdowns and arbitrage opportunities."
            )

        return recommendations
