"""Resolution Risk Detection.

Detects markets at risk of dispute or problematic resolution.
"""

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import ResolutionRiskAssessment, UMADispute

logger = get_logger(__name__)


class ResolutionRiskDetector:
    """Detect markets at risk of dispute or surprise resolution.

    Analyzes resolution criteria, historical patterns, and market dynamics
    to assess resolution risk.
    """

    def __init__(self, dispute_monitor: Optional[DisputeMonitor] = None) -> None:
        """Initialize risk detector.

        Args:
            dispute_monitor: Dispute monitor for historical data.
        """
        self.dispute_monitor = dispute_monitor or DisputeMonitor()

        # Keywords that indicate objective criteria
        self.objective_keywords = [
            "officially announced",
            "officially declared",
            "according to",
            "as reported by",
            "certified by",
            "confirmed by",
            "published by",
            "recorded by",
        ]

        # Keywords that indicate subjective criteria
        self.subjective_keywords = [
            "generally considered",
            "widely believed",
            "consensus",
            "reasonable interpretation",
            "in the opinion",
            "deemed",
            "perceived",
        ]

        # Reliable data sources
        self.reliable_sources = [
            "FEC",
            "Associated Press",
            "Reuters",
            "Bloomberg",
            "Wall Street Journal",
            "Financial Times",
            "CNN",
            "BBC",
            "New York Times",
            "Washington Post",
            "official website",
            "government",
            "SEC",
            "USGS",
        ]

    def assess_resolution_risk(
        self,
        market: Market,
        current_dispute: Optional[UMADispute] = None,
    ) -> ResolutionRiskAssessment:
        """Assess risk of problematic resolution.

        Risk factors:
        - Ambiguous resolution criteria
        - Subjective outcome measurement
        - Lack of objective data source
        - History of disputes in similar markets
        - Large opposing positions (incentive to dispute)
        - Recent controversial resolutions

        Args:
            market: Market to assess.
            current_dispute: Current dispute if any.

        Returns:
            Resolution risk assessment.
        """
        logger.info("assessing_resolution_risk", market_id=market.id)

        # Analyze resolution criteria
        criteria_scores = self.analyze_resolution_criteria(market.description or "")

        # Check for disputes in similar markets
        similar_disputes = self._get_similar_market_disputes(market)

        # Calculate dispute incentives
        dispute_incentive = self.detect_dispute_incentives(market)

        # Overall scores
        ambiguity_score = 1.0 - (
            criteria_scores["objectivity_score"] * 0.4
            + criteria_scores["measurability_score"] * 0.3
            + criteria_scores["data_availability_score"] * 0.3
        )

        # Dispute probability factors
        dispute_prob_factors = [
            ambiguity_score * 0.4,  # 40% weight
            dispute_incentive * 0.3,  # 30% weight
            min(len(similar_disputes) / 5.0, 1.0) * 0.3,  # 30% weight (cap at 5 disputes)
        ]
        dispute_probability = sum(dispute_prob_factors)

        # Determine controversy level
        if ambiguity_score > 0.7 or dispute_probability > 0.7:
            controversy = "high"
        elif ambiguity_score > 0.4 or dispute_probability > 0.4:
            controversy = "medium"
        else:
            controversy = "low"

        # Risk factors
        risk_factors = []
        protective_actions = []

        if criteria_scores["objectivity_score"] < 0.4:
            risk_factors.append("subjective_resolution_criteria")
            protective_actions.append("reduce_position_size")

        if criteria_scores["data_availability_score"] < 0.3:
            risk_factors.append("unclear_data_source")
            protective_actions.append("wait_for_resolution_clarity")

        if len(similar_disputes) > 2:
            risk_factors.append("history_of_similar_disputes")
            protective_actions.append("avoid_until_resolution")

        if dispute_incentive > 0.6:
            risk_factors.append("high_dispute_incentive")
            protective_actions.append("monitor_closely")

        if current_dispute:
            risk_factors.append("currently_disputed")
            protective_actions.append("wait_for_resolution")

        # Build assessment
        assessment = ResolutionRiskAssessment(
            market_id=market.id,
            assessed_at=datetime.now(timezone.utc),
            dispute_probability=dispute_probability,
            ambiguity_score=ambiguity_score,
            controversy_level=controversy,
            current_dispute=current_dispute,
            risk_factors=risk_factors,
            protective_actions=protective_actions,
            objectivity_score=criteria_scores["objectivity_score"],
            measurability_score=criteria_scores["measurability_score"],
            data_availability_score=criteria_scores["data_availability_score"],
            precedent_score=criteria_scores["precedent_score"],
        )

        logger.info(
            "resolution_risk_assessed",
            market_id=market.id,
            dispute_probability=dispute_probability,
            ambiguity_score=ambiguity_score,
            controversy=controversy,
            risk_factors=risk_factors,
        )

        return assessment

    def analyze_resolution_criteria(self, market_description: str) -> Dict[str, float]:
        """Analyze resolution criteria for ambiguity.

        Args:
            market_description: Market description/question text.

        Returns:
            Dictionary with scores:
            - objectivity_score: How objective is the criteria? (0-1)
            - measurability_score: Can outcome be clearly measured? (0-1)
            - data_availability_score: Is data source specified? (0-1)
            - precedent_score: Have similar markets resolved cleanly? (0-1)
        """
        description_lower = market_description.lower()

        # Objectivity score
        objective_matches = sum(
            1 for keyword in self.objective_keywords if keyword in description_lower
        )
        subjective_matches = sum(
            1 for keyword in self.subjective_keywords if keyword in description_lower
        )

        if objective_matches + subjective_matches == 0:
            objectivity_score = 0.5  # Unknown
        else:
            objectivity_score = objective_matches / (objective_matches + subjective_matches)

        # Data availability score (mentions of reliable sources)
        source_mentions = sum(
            1 for source in self.reliable_sources if source.lower() in description_lower
        )
        data_availability_score = min(source_mentions / 2.0, 1.0)  # Cap at 1.0

        # Measurability score (presence of specific numbers, dates, thresholds)
        has_specific_date = bool(re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}", description_lower))
        has_specific_number = bool(re.search(r"\d+%|\d+\.\d+|\$\d+", description_lower))
        has_threshold = any(
            word in description_lower
            for word in ["above", "below", "exceed", "reach", "more than", "less than"]
        )

        measurability_factors = [has_specific_date, has_specific_number, has_threshold]
        measurability_score = sum(measurability_factors) / len(measurability_factors)

        # Precedent score (would need historical data - placeholder)
        # In a real implementation, this would query similar resolved markets
        precedent_score = 0.5  # Neutral default

        return {
            "objectivity_score": objectivity_score,
            "measurability_score": measurability_score,
            "data_availability_score": data_availability_score,
            "precedent_score": precedent_score,
        }

    def detect_dispute_incentives(self, market: Market) -> float:
        """Calculate incentive for large holders to dispute.

        Factors:
        - Size of losing positions (would need market depth data)
        - Cost of dispute bond vs potential gain
        - Ambiguity of criteria (higher = more disputable)

        Args:
            market: Market to analyze.

        Returns:
            Dispute incentive score (0-1).

        Note:
            This is a simplified version. Full implementation would need:
            - Position data for large holders
            - Current prices to estimate losses
            - UMA bond costs
        """
        # Placeholder implementation
        # In reality, would calculate:
        # - Total value at risk for losing side
        # - Probability of successful dispute
        # - Expected value of disputing

        # For now, use criteria ambiguity as proxy
        criteria_scores = self.analyze_resolution_criteria(market.description or "")
        ambiguity = 1.0 - criteria_scores["objectivity_score"]

        # If very ambiguous, high incentive to dispute
        return ambiguity

    def _get_similar_market_disputes(self, market: Market) -> List[UMADispute]:
        """Get disputes from similar markets.

        Args:
            market: Market to find similar disputes for.

        Returns:
            List of similar disputes.
        """
        if not self.dispute_monitor:
            return []

        # Simple similarity: same category
        # More sophisticated version would use NLP similarity
        all_disputes = (
            list(self.dispute_monitor.active_disputes.values())
            + list(self.dispute_monitor.resolved_disputes.values())
        )

        # For now, just return recent disputes (placeholder)
        return all_disputes[:5]  # Limit to 5 most recent


class ResolutionRiskMonitor:
    """Monitor resolution risk for active markets."""

    def __init__(
        self,
        risk_detector: ResolutionRiskDetector,
        high_risk_threshold: float = 0.7,
        medium_risk_threshold: float = 0.4,
    ) -> None:
        """Initialize risk monitor.

        Args:
            risk_detector: Risk detector to use.
            high_risk_threshold: Threshold for high risk classification.
            medium_risk_threshold: Threshold for medium risk classification.
        """
        self.risk_detector = risk_detector
        self.high_risk_threshold = high_risk_threshold
        self.medium_risk_threshold = medium_risk_threshold
        self.risk_assessments: Dict[str, ResolutionRiskAssessment] = {}

    def assess_market(self, market: Market) -> ResolutionRiskAssessment:
        """Assess a market and cache the result.

        Args:
            market: Market to assess.

        Returns:
            Risk assessment.
        """
        assessment = self.risk_detector.assess_resolution_risk(market)
        self.risk_assessments[market.id] = assessment
        return assessment

    def get_high_risk_markets(self) -> List[ResolutionRiskAssessment]:
        """Get all markets classified as high risk.

        Returns:
            List of high-risk assessments.
        """
        return [
            a
            for a in self.risk_assessments.values()
            if a.dispute_probability >= self.high_risk_threshold
            or a.ambiguity_score >= self.high_risk_threshold
        ]

    def get_assessment(self, market_id: str) -> Optional[ResolutionRiskAssessment]:
        """Get cached risk assessment for a market.

        Args:
            market_id: Market ID.

        Returns:
            Risk assessment if available.
        """
        return self.risk_assessments.get(market_id)

    def update_all_assessments(self, markets: List[Market]) -> int:
        """Update risk assessments for all provided markets.

        Args:
            markets: Markets to assess.

        Returns:
            Number of markets assessed.
        """
        count = 0
        for market in markets:
            self.assess_market(market)
            count += 1

        logger.info("risk_assessments_updated", count=count)
        return count
