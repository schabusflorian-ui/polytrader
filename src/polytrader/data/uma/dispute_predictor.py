"""Dispute Outcome Prediction.

Predicts how UMA disputes will resolve based on voting patterns,
evidence quality, and voter behavior.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from polytrader.core.logging import get_logger
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import (
    DisputeOutcomePrediction,
    UMADispute,
    UMAVoter,
    VotePrediction,
)

logger = get_logger(__name__)


class DisputeOutcomePredictor:
    """Predict how UMA disputes will resolve.

    Uses revealed votes, unrevealed voter patterns, and evidence quality
    to predict dispute outcomes.
    """

    def __init__(self, dispute_monitor: DisputeMonitor) -> None:
        """Initialize outcome predictor.

        Args:
            dispute_monitor: Dispute monitor with voter data.
        """
        self.dispute_monitor = dispute_monitor

    async def predict_dispute_outcome(
        self,
        dispute: UMADispute,
    ) -> DisputeOutcomePrediction:
        """Predict dispute outcome probabilities.

        Factors considered:
        - Current vote tally (revealed votes)
        - Unrevealed voter patterns (how they typically vote)
        - Evidence quality for each side
        - Similar historical disputes
        - Voter coordination signals

        Args:
            dispute: Dispute to predict.

        Returns:
            Outcome prediction with probabilities and confidence.
        """
        logger.info("predicting_dispute_outcome", dispute_id=dispute.dispute_id)

        # Get revealed vote ratio
        revealed_ratio = dispute.current_vote_ratio()
        total_votes = dispute.total_votes_for + dispute.total_votes_against
        total_voting_power = self._get_total_voting_power()

        # Calculate revealed voting power percentage
        revealed_voting_power = float(total_votes) / float(total_voting_power) if total_voting_power > 0 else 0.0

        # Model unrevealed votes
        unrevealed_predictions = await self.model_unrevealed_votes(dispute)
        unrevealed_for = sum(p.predicted_amount or Decimal("0") for p in unrevealed_predictions.values() if p.predicted_direction == "for")
        unrevealed_against = sum(p.predicted_amount or Decimal("0") for p in unrevealed_predictions.values() if p.predicted_direction == "against")

        # Project final vote tally
        projected_for = dispute.total_votes_for + unrevealed_for
        projected_against = dispute.total_votes_against + unrevealed_against
        projected_total = projected_for + projected_against

        if projected_total > 0:
            projected_ratio = float(projected_for / projected_total)
        else:
            projected_ratio = 0.5  # No information

        # Evidence quality analysis
        evidence_scores = await self.track_evidence_quality(dispute)

        # Combine factors for final prediction
        # Weight: 50% projected votes, 30% evidence, 20% current votes
        final_ratio = (
            projected_ratio * 0.5
            + evidence_scores["relative_quality"] * 0.3
            + revealed_ratio * 0.2
        )

        # Convert to outcome probabilities
        outcome_probabilities = {
            dispute.disputed_outcome: final_ratio,
            dispute.original_outcome: 1.0 - final_ratio,
        }

        # Confidence based on how much is revealed
        base_confidence = revealed_voting_power
        # Adjust for evidence clarity
        evidence_clarity = abs(evidence_scores["evidence_quality_for"] - evidence_scores["evidence_quality_against"])
        confidence = min(base_confidence + evidence_clarity * 0.2, 1.0)

        # Key factors
        key_factors = []
        if revealed_voting_power > 0.7:
            key_factors.append(f"High vote revelation: {revealed_voting_power:.1%}")
        if evidence_clarity > 0.3:
            key_factors.append(f"Clear evidence advantage: {evidence_clarity:.2f}")
        if abs(projected_ratio - revealed_ratio) > 0.1:
            key_factors.append(f"Unrevealed votes may shift outcome")

        # Risks
        risks = []
        if revealed_voting_power < 0.5:
            risks.append("Low vote revelation - high uncertainty")
        if len(dispute.large_unrevealed_voters) > 5:
            risks.append("Many large unrevealed voters")
        if evidence_clarity < 0.1:
            risks.append("Evidence quality unclear")

        prediction = DisputeOutcomePrediction(
            dispute_id=dispute.dispute_id,
            predicted_at=datetime.now(timezone.utc),
            outcome_probabilities=outcome_probabilities,
            confidence=confidence,
            revealed_vote_ratio=revealed_ratio,
            unrevealed_voting_power=1.0 - revealed_voting_power,
            key_factors=key_factors,
            risks=risks,
            evidence_quality_for=evidence_scores["evidence_quality_for"],
            evidence_quality_against=evidence_scores["evidence_quality_against"],
        )

        logger.info(
            "dispute_outcome_predicted",
            dispute_id=dispute.dispute_id,
            predicted_outcome=max(outcome_probabilities, key=outcome_probabilities.get),
            confidence=confidence,
            projected_ratio=projected_ratio,
        )

        return prediction

    async def model_unrevealed_votes(
        self,
        dispute: UMADispute,
    ) -> Dict[str, VotePrediction]:
        """Estimate unrevealed votes based on voter history.

        For each large unrevealed voter:
        - Check their historical voting patterns
        - Analyze their other positions (conflicts?)
        - Estimate likely vote direction and amount

        Args:
            dispute: Dispute to model.

        Returns:
            Map of voter_address to vote prediction.
        """
        predictions: Dict[str, VotePrediction] = {}

        for voter_address in dispute.large_unrevealed_voters:
            voter = self.dispute_monitor.get_voter(voter_address)
            if not voter:
                logger.debug("voter_not_found", voter_address=voter_address)
                continue

            prediction = await self._predict_voter_behavior(voter, dispute)
            predictions[voter_address] = prediction

        return predictions

    async def _predict_voter_behavior(
        self,
        voter: UMAVoter,
        dispute: UMADispute,
    ) -> VotePrediction:
        """Predict how a voter will vote based on history.

        Args:
            voter: Voter to predict.
            dispute: Dispute context.

        Returns:
            Vote prediction.
        """
        reasoning = []

        # Default: follow majority (if alignment is high)
        if voter.alignment_with_majority > 0.7:
            # Follow current majority
            current_ratio = dispute.current_vote_ratio()
            if current_ratio > 0.5:
                predicted_direction = "for"
                reasoning.append(f"Historically aligns with majority {voter.alignment_with_majority:.1%}")
            else:
                predicted_direction = "against"
                reasoning.append(f"Historically aligns with majority {voter.alignment_with_majority:.1%}")
            confidence = voter.alignment_with_majority
        else:
            # Less predictable
            predicted_direction = "abstain"
            confidence = 0.3
            reasoning.append("Inconsistent voting history")

        # Estimate vote amount based on typical participation
        if voter.vote_history:
            avg_amount = sum(v.vote_amount for v in voter.vote_history) / len(voter.vote_history)
            predicted_amount = avg_amount
        else:
            # Use a fraction of their balance
            predicted_amount = voter.uma_token_balance * Decimal("0.5")

        # Adjust confidence based on reveal rate
        confidence *= voter.reveal_rate

        return VotePrediction(
            voter_address=voter.voter_address,
            predicted_direction=predicted_direction,
            predicted_amount=predicted_amount if predicted_direction != "abstain" else None,
            confidence=confidence,
            reasoning=reasoning,
        )

    async def track_evidence_quality(
        self,
        dispute: UMADispute,
    ) -> Dict[str, float]:
        """Score evidence quality for each side.

        Analyzes:
        - Objectivity of data sources
        - Credibility of sources
        - Clarity of argument
        - Precedent alignment

        Args:
            dispute: Dispute to analyze.

        Returns:
            Evidence quality scores.

        Note:
            This is a simplified version. Full implementation would:
            - Parse evidence from Discord/forums
            - Analyze source credibility
            - Check for precedent alignment
        """
        # Placeholder scores
        # In reality, would analyze actual evidence posted

        evidence_for = 0.5  # Neutral
        evidence_against = 0.5  # Neutral

        # If evidence text is available, could do simple analysis
        if dispute.evidence_for:
            # Check for source mentions, links, etc.
            evidence_for = self._score_evidence_text(dispute.evidence_for)

        if dispute.evidence_against:
            evidence_against = self._score_evidence_text(dispute.evidence_against)

        return {
            "evidence_quality_for": evidence_for,
            "evidence_quality_against": evidence_against,
            "relative_quality": (evidence_for - evidence_against + 1.0) / 2.0,  # Normalize to 0-1
        }

    def _score_evidence_text(self, evidence_text: str) -> float:
        """Score evidence text quality.

        Args:
            evidence_text: Evidence text to score.

        Returns:
            Quality score (0-1).
        """
        score = 0.5  # Base score

        evidence_lower = evidence_text.lower()

        # Boost for citations
        if "http" in evidence_lower or "source:" in evidence_lower:
            score += 0.2

        # Boost for reliable sources
        reliable_sources = ["reuters", "ap ", "bloomberg", "official", "government"]
        for source in reliable_sources:
            if source in evidence_lower:
                score += 0.1
                break

        # Penalize for vague language
        vague_terms = ["maybe", "possibly", "unclear", "ambiguous"]
        for term in vague_terms:
            if term in evidence_lower:
                score -= 0.1
                break

        return min(max(score, 0.0), 1.0)  # Clamp to [0, 1]

    def _get_total_voting_power(self) -> Decimal:
        """Get total UMA voting power.

        Returns:
            Total voting power (sum of all token balances).
        """
        total = Decimal("0")
        for voter in self.dispute_monitor.voter_registry.values():
            total += voter.uma_token_balance
        return total if total > 0 else Decimal("1000000")  # Default if no data


class DisputePredictionService:
    """Service for managing dispute predictions."""

    def __init__(
        self,
        predictor: DisputeOutcomePredictor,
        dispute_monitor: DisputeMonitor,
    ) -> None:
        """Initialize prediction service.

        Args:
            predictor: Outcome predictor.
            dispute_monitor: Dispute monitor.
        """
        self.predictor = predictor
        self.dispute_monitor = dispute_monitor
        self.predictions: Dict[str, DisputeOutcomePrediction] = {}

    async def predict_all_active_disputes(self) -> Dict[str, DisputeOutcomePrediction]:
        """Generate predictions for all active disputes.

        Returns:
            Map of dispute_id to prediction.
        """
        active_disputes = self.dispute_monitor.get_active_disputes()

        for dispute in active_disputes:
            try:
                prediction = await self.predictor.predict_dispute_outcome(dispute)
                self.predictions[dispute.dispute_id] = prediction
            except Exception as e:
                logger.error(
                    "prediction_failed",
                    dispute_id=dispute.dispute_id,
                    error=str(e),
                    exc_info=True,
                )

        logger.info("active_disputes_predicted", count=len(self.predictions))
        return self.predictions

    def get_prediction(self, dispute_id: str) -> Optional[DisputeOutcomePrediction]:
        """Get cached prediction for a dispute.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Prediction if available.
        """
        return self.predictions.get(dispute_id)

    async def refresh_prediction(self, dispute_id: str) -> Optional[DisputeOutcomePrediction]:
        """Refresh prediction for a specific dispute.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Updated prediction if dispute found.
        """
        dispute = self.dispute_monitor.get_dispute(dispute_id)
        if not dispute:
            logger.warning("dispute_not_found", dispute_id=dispute_id)
            return None

        prediction = await self.predictor.predict_dispute_outcome(dispute)
        self.predictions[dispute_id] = prediction
        return prediction
