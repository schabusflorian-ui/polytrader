"""UMA Trading Signal Generation.

Generates trading signals based on UMA dispute intelligence and resolution risk.
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, SignalDirection
from polytrader.data.uma.dispute_predictor import DisputeOutcomePrediction
from polytrader.data.uma.models import ResolutionRiskAssessment, UMADispute

logger = get_logger(__name__)


class UMASignalGenerator:
    """Generate trading signals from UMA intelligence.

    Creates signals based on:
    - Pre-dispute risk assessment
    - Active dispute predictions
    - Post-resolution learnings
    """

    def __init__(
        self,
        min_confidence: float = 0.6,
        high_risk_threshold: float = 0.7,
    ) -> None:
        """Initialize signal generator.

        Args:
            min_confidence: Minimum confidence to generate signals.
            high_risk_threshold: Risk threshold for defensive signals.
        """
        self.min_confidence = min_confidence
        self.high_risk_threshold = high_risk_threshold

    def generate_pre_dispute_signals(
        self,
        market_id: str,
        outcome_id: str,
        risk_assessment: ResolutionRiskAssessment,
        current_position: Optional[Decimal] = None,
    ) -> List[Signal]:
        """Generate signals before dispute occurs.

        Strategy:
        - If high dispute risk and holding losing side: reduce position
        - If ambiguous criteria: avoid position or reduce size
        - If controversial: wait for resolution

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            risk_assessment: Resolution risk assessment.
            current_position: Current position size if any.

        Returns:
            List of trading signals.
        """
        signals = []

        # High risk - reduce or avoid
        if risk_assessment.dispute_probability >= self.high_risk_threshold:
            if current_position and current_position > 0:
                # Reduce position
                signal = Signal(
                    signal_id=f"uma_pre_dispute_{market_id}_{outcome_id}_{datetime.utcnow().timestamp()}",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    direction=SignalDirection.SELL,
                    confidence=risk_assessment.dispute_probability,
                    strength=risk_assessment.dispute_probability,
                    strategy_name="uma_pre_dispute_risk",
                    timestamp=datetime.utcnow(),
                    reasoning=[
                        f"High dispute probability: {risk_assessment.dispute_probability:.1%}",
                        f"Risk factors: {', '.join(risk_assessment.risk_factors)}",
                        "Reducing position to limit resolution risk",
                    ],
                    metadata={
                        "dispute_probability": risk_assessment.dispute_probability,
                        "ambiguity_score": risk_assessment.ambiguity_score,
                        "controversy_level": risk_assessment.controversy_level,
                        "risk_factors": risk_assessment.risk_factors,
                    },
                )
                signals.append(signal)
                logger.info(
                    "uma_pre_dispute_reduce_signal",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    dispute_probability=risk_assessment.dispute_probability,
                )
            else:
                # Avoid taking position
                logger.info(
                    "uma_pre_dispute_avoid",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    dispute_probability=risk_assessment.dispute_probability,
                )

        # Medium risk - size down
        elif risk_assessment.dispute_probability >= 0.4:
            logger.info(
                "uma_pre_dispute_caution",
                market_id=market_id,
                outcome_id=outcome_id,
                dispute_probability=risk_assessment.dispute_probability,
            )

        return signals

    def generate_active_dispute_signals(
        self,
        dispute: UMADispute,
        prediction: DisputeOutcomePrediction,
        current_price: Decimal,
        outcome_id: str,
    ) -> List[Signal]:
        """Generate signals during active dispute.

        Strategy:
        - If predicted outcome differs from current price: arbitrage
        - If large unrevealed voters likely to swing: wait
        - If evidence strongly favors one side: take position

        Args:
            dispute: Active dispute.
            prediction: Dispute outcome prediction.
            current_price: Current market price for the outcome.
            outcome_id: Outcome ID.

        Returns:
            List of trading signals.
        """
        signals = []

        # Check if prediction is confident enough
        if prediction.confidence < self.min_confidence:
            logger.debug(
                "uma_dispute_low_confidence",
                dispute_id=dispute.dispute_id,
                confidence=prediction.confidence,
            )
            return signals

        # Check if there's significant unrevealed voting power
        if prediction.unrevealed_voting_power > 0.5:
            logger.warning(
                "uma_dispute_high_unrevealed",
                dispute_id=dispute.dispute_id,
                unrevealed_power=prediction.unrevealed_voting_power,
            )
            # Too risky - wait for more reveals
            return signals

        # Get predicted probability for the outcome we're trading
        # Assume outcome_id corresponds to one of the dispute outcomes
        predicted_prob = None
        for outcome, prob in prediction.outcome_probabilities.items():
            # Simple matching - in production would need proper mapping
            if outcome in outcome_id or outcome_id in outcome:
                predicted_prob = prob
                break

        if predicted_prob is None:
            logger.warning(
                "uma_dispute_outcome_not_found",
                dispute_id=dispute.dispute_id,
                outcome_id=outcome_id,
            )
            return signals

        # Calculate edge: predicted_prob - current_price
        edge = predicted_prob - float(current_price)

        # Significant arbitrage opportunity
        if abs(edge) >= 0.10:  # 10% edge
            direction = SignalDirection.LONG if edge > 0 else SignalDirection.SHORT

            signal = Signal(
                signal_id=f"uma_dispute_{dispute.dispute_id}_{outcome_id}_{datetime.utcnow().timestamp()}",
                market_id=dispute.market_id,
                outcome_id=outcome_id,
                direction=direction,
                confidence=prediction.confidence,
                strength=min(abs(edge), 1.0),
                strategy_name="uma_dispute_arbitrage",
                timestamp=datetime.utcnow(),
                reasoning=[
                    f"Dispute outcome prediction: {predicted_prob:.1%}",
                    f"Current price: {current_price:.2%}",
                    f"Edge: {edge:+.1%}",
                    f"Revealed votes: {prediction.revealed_vote_ratio:.1%}",
                    *prediction.key_factors,
                ],
                metadata={
                    "dispute_id": dispute.dispute_id,
                    "predicted_probability": predicted_prob,
                    "current_price": float(current_price),
                    "edge": edge,
                    "confidence": prediction.confidence,
                    "revealed_vote_ratio": prediction.revealed_vote_ratio,
                },
            )
            signals.append(signal)

            logger.info(
                "uma_dispute_arbitrage_signal",
                dispute_id=dispute.dispute_id,
                market_id=dispute.market_id,
                outcome_id=outcome_id,
                direction=direction.value,
                edge=edge,
                confidence=prediction.confidence,
            )

        return signals

    def generate_post_resolution_signals(
        self,
        market_id: str,
        resolution_outcome: str,
        risk_assessment: Optional[ResolutionRiskAssessment] = None,
    ) -> List[Signal]:
        """Generate signals after resolution (learn for future).

        This doesn't generate trading signals, but logs learnings
        for model improvement.

        Args:
            market_id: Market ID.
            resolution_outcome: Final resolution outcome.
            risk_assessment: Original risk assessment if available.

        Returns:
            Empty list (learning only).
        """
        if risk_assessment:
            # Log accuracy of risk assessment
            was_disputed = risk_assessment.current_dispute is not None
            predicted_dispute = risk_assessment.dispute_probability > 0.5

            correct_prediction = was_disputed == predicted_dispute

            logger.info(
                "uma_resolution_learning",
                market_id=market_id,
                resolution_outcome=resolution_outcome,
                was_disputed=was_disputed,
                predicted_dispute_prob=risk_assessment.dispute_probability,
                prediction_correct=correct_prediction,
                ambiguity_score=risk_assessment.ambiguity_score,
            )

        return []  # No trading signals, just learning


class UMASignalService:
    """Service for managing UMA-based trading signals."""

    def __init__(
        self,
        signal_generator: UMASignalGenerator,
    ) -> None:
        """Initialize signal service.

        Args:
            signal_generator: Signal generator.
        """
        self.signal_generator = signal_generator
        self.generated_signals: List[Signal] = []

    def generate_signals_for_risk_assessment(
        self,
        market_id: str,
        outcome_id: str,
        risk_assessment: ResolutionRiskAssessment,
        current_position: Optional[Decimal] = None,
    ) -> List[Signal]:
        """Generate signals based on risk assessment.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            risk_assessment: Risk assessment.
            current_position: Current position if any.

        Returns:
            List of signals.
        """
        signals = self.signal_generator.generate_pre_dispute_signals(
            market_id=market_id,
            outcome_id=outcome_id,
            risk_assessment=risk_assessment,
            current_position=current_position,
        )

        self.generated_signals.extend(signals)
        return signals

    def generate_signals_for_dispute(
        self,
        dispute: UMADispute,
        prediction: DisputeOutcomePrediction,
        current_price: Decimal,
        outcome_id: str,
    ) -> List[Signal]:
        """Generate signals for active dispute.

        Args:
            dispute: Dispute.
            prediction: Outcome prediction.
            current_price: Current price.
            outcome_id: Outcome ID.

        Returns:
            List of signals.
        """
        signals = self.signal_generator.generate_active_dispute_signals(
            dispute=dispute,
            prediction=prediction,
            current_price=current_price,
            outcome_id=outcome_id,
        )

        self.generated_signals.extend(signals)
        return signals

    def get_recent_signals(self, limit: int = 100) -> List[Signal]:
        """Get recent UMA signals.

        Args:
            limit: Maximum number of signals to return.

        Returns:
            List of recent signals.
        """
        return self.generated_signals[-limit:]

    def clear_old_signals(self, older_than_hours: int = 24) -> int:
        """Clear signals older than specified hours.

        Args:
            older_than_hours: Age threshold in hours.

        Returns:
            Number of signals cleared.
        """
        cutoff = datetime.utcnow().timestamp() - (older_than_hours * 3600)
        original_count = len(self.generated_signals)

        self.generated_signals = [
            s
            for s in self.generated_signals
            if s.timestamp.timestamp() > cutoff
        ]

        cleared = original_count - len(self.generated_signals)
        logger.info("uma_signals_cleared", count=cleared)
        return cleared
