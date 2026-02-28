"""
Main data exploration agent.

Orchestrates all analysis components to provide comprehensive insights.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.exploration.market_structure import MarketStructureAnalyzer
from polytrader.data.exploration.pattern_detector import PatternDetector
from polytrader.data.exploration.report_generator import ReportGenerator
from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer
from polytrader.data.exploration.strategy_insights import StrategyInsightGenerator
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class DataExplorationAgent:
    """Main agent for data exploration and strategic insights."""

    def __init__(self, database: Database | None = None) -> None:
        """Initialize exploration agent.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.structure_analyzer = MarketStructureAnalyzer(database)
        self.statistical_analyzer = StatisticalAnalyzer(database)
        self.pattern_detector = PatternDetector(database)
        self.insight_generator = StrategyInsightGenerator(database)
        self.report_generator = ReportGenerator()

    def analyze_market_structure(self) -> dict[str, Any]:
        """Run market structure analysis.

        Returns:
            Market structure analysis results.
        """
        logger.info("running_market_structure_analysis")
        return self.structure_analyzer.analyze()

    def analyze_statistics(
        self,
        correlation: bool = True,
        covariance: bool = False,
        distributions: bool = False,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
    ) -> dict[str, Any]:
        """Run statistical analysis.

        Args:
            correlation: Include correlation analysis.
            covariance: Include covariance analysis.
            distributions: Include distribution analysis.
            timeframe: Timeframe for analysis.
            days_back: Number of days to look back.

        Returns:
            Statistical analysis results.
        """
        logger.info("running_statistical_analysis")
        results: dict[str, Any] = {}

        if correlation:
            results["correlation"] = self.statistical_analyzer.analyze_correlation(
                timeframe=timeframe, days_back=days_back
            )

        if covariance:
            results["covariance"] = self.statistical_analyzer.analyze_covariance(
                timeframe=timeframe, days_back=days_back
            )

        if distributions:
            results["distributions"] = self.statistical_analyzer.analyze_distributions(
                timeframe=timeframe, days_back=days_back
            )

        return results

    def detect_patterns(
        self,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
    ) -> dict[str, Any]:
        """Detect patterns in market data.

        Args:
            timeframe: Timeframe for analysis.
            days_back: Number of days to look back.

        Returns:
            Pattern detection results.
        """
        logger.info("detecting_patterns")
        return self.pattern_detector.detect_patterns(
            timeframe=timeframe, days_back=days_back
        )

    def generate_insights(self) -> dict[str, Any]:
        """Generate strategic insights.

        Returns:
            Strategy insights.
        """
        logger.info("generating_strategy_insights")
        return self.insight_generator.generate_insights()

    def generate_full_report(
        self,
        include_correlation: bool = True,
        include_covariance: bool = False,
        include_distributions: bool = False,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
    ) -> dict[str, Any]:
        """Generate comprehensive exploration report.

        Args:
            include_correlation: Include correlation analysis.
            include_covariance: Include covariance analysis.
            include_distributions: Include distribution analysis.
            timeframe: Timeframe for analysis.
            days_back: Number of days to look back.

        Returns:
            Complete report dictionary.
        """
        logger.info("generating_full_report")

        # Run all analyses
        structure = self.analyze_market_structure()
        statistics = self.analyze_statistics(
            correlation=include_correlation,
            covariance=include_covariance,
            distributions=include_distributions,
            timeframe=timeframe,
            days_back=days_back,
        )
        patterns = self.detect_patterns(timeframe=timeframe, days_back=days_back)
        insights = self.generate_insights()

        # Extract structural observations
        structural_observations = self._extract_structural_observations(
            structure, statistics, patterns
        )

        # Extract strategy recommendations
        strategy_recommendations = insights.get("recommendations", [])

        # Build report
        report = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total_markets": structure.get("total_markets", 0),
                "analysis_timestamp": datetime.now(timezone.utc).isoformat(),
            },
            "structural_observations": structural_observations,
            "strategy_recommendations": strategy_recommendations,
            "market_structure": structure,
            "statistics": statistics,
            "patterns": patterns,
            "strategy_insights": insights,
        }

        return report

    def generate_report(
        self,
        output_path: str,
        format: str = "json",
        include_correlation: bool = True,
        include_covariance: bool = False,
        include_distributions: bool = False,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
    ) -> None:
        """Generate and save report to file.

        Args:
            output_path: Output file path.
            format: Report format (json, csv, html, markdown).
            include_correlation: Include correlation analysis.
            include_covariance: Include covariance analysis.
            include_distributions: Include distribution analysis.
            timeframe: Timeframe for analysis.
            days_back: Number of days to look back.
        """
        logger.info("generating_report", format=format, output_path=output_path)

        # Generate full report
        report = self.generate_full_report(
            include_correlation=include_correlation,
            include_covariance=include_covariance,
            include_distributions=include_distributions,
            timeframe=timeframe,
            days_back=days_back,
        )

        # Generate in requested format
        if format.lower() == "json":
            self.report_generator.generate_json(report, output_path)
        elif format.lower() == "csv":
            self.report_generator.generate_csv(report, output_path)
        elif format.lower() == "html":
            self.report_generator.generate_html(report, output_path)
        elif format.lower() == "markdown" or format.lower() == "md":
            self.report_generator.generate_markdown(report, output_path)
        else:
            raise ValueError(f"Unsupported format: {format}")

    def _extract_structural_observations(
        self,
        structure: dict[str, Any],
        statistics: dict[str, Any],
        patterns: dict[str, Any],
    ) -> list[str]:
        """Extract key structural observations.

        Args:
            structure: Market structure analysis.
            statistics: Statistical analysis.
            patterns: Pattern detection results.

        Returns:
            List of observation strings.
        """
        observations = []

        # Liquidity observations
        liquidity = structure.get("liquidity_analysis", {})
        if liquidity:
            illiquid_pct = liquidity.get("illiquid_percentage", 0)
            observations.append(
                f"{illiquid_pct:.1f}% of markets are illiquid (< $10k liquidity)"
            )

            concentration = liquidity.get("liquidity_concentration", 0)
            observations.append(
                f"{concentration:.1f}% of liquidity is concentrated in top 10% of markets"
            )

        # Correlation observations
        correlation = statistics.get("correlation", {})
        if correlation:
            avg_corr = correlation.get("average_correlation", 0)
            observations.append(
                f"Average correlation between markets is {avg_corr:.2f}"
            )

            clusters = correlation.get("correlation_clusters", [])
            if clusters:
                observations.append(f"{len(clusters)} distinct correlation clusters identified")

        # Pattern observations
        mean_reversion = patterns.get("mean_reversion_markets", 0)
        if mean_reversion > 0:
            observations.append(
                f"Mean reversion patterns detected in {mean_reversion} markets"
            )

        volatility_clusters = patterns.get("volatility_clusters", [])
        if volatility_clusters:
            observations.append(
                f"Volatility clustering detected in {len(volatility_clusters)} market groups"
            )

        return observations
