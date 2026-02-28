"""
UMA Resolution Intelligence repositories.

Provides repository classes for UMA dispute resolution:
- UMADisputeRepository: Dispute tracking and voting
- UMAVoterRepository: Voter profiling and whale identification
- ResolutionRiskRepository: Resolution risk assessment
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session


class UMADisputeRepository:
    """Repository for UMA dispute operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, dispute: "UMADispute") -> "UMADisputeModel":
        """Create a new dispute.

        Args:
            dispute: UMADispute domain model.

        Returns:
            Created dispute model.
        """
        from polytrader.data.storage.models import UMADisputeModel

        db_dispute = UMADisputeModel(
            dispute_id=dispute.dispute_id,
            market_id=dispute.market_id,
            disputed_at=dispute.disputed_at,
            resolved_at=dispute.resolved_at,
            disputer_address=dispute.disputer_address,
            original_outcome=dispute.original_outcome,
            disputed_outcome=dispute.disputed_outcome,
            final_outcome=dispute.final_outcome,
            bond_amount=dispute.bond_amount,
            status=dispute.status,
            voting_ends_at=dispute.voting_ends_at,
            total_votes_for=dispute.total_votes_for,
            total_votes_against=dispute.total_votes_against,
            votes_revealed=dispute.votes_revealed,
            votes_unrevealed=dispute.votes_unrevealed,
            evidence_for=dispute.evidence_for,
            evidence_against=dispute.evidence_against,
            metadata=dispute.metadata,
        )
        self.session.add(db_dispute)
        self.session.flush()
        return db_dispute

    def get(self, dispute_id: str) -> Optional["UMADisputeModel"]:
        """Get a dispute by ID.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Dispute model or None.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.dispute_id == dispute_id
        ).first()

    def get_active_disputes(self) -> list["UMADisputeModel"]:
        """Get all active disputes.

        Returns:
            List of active disputes.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.status.in_(["active", "voting"])
        ).order_by(desc(UMADisputeModel.disputed_at)).all()

    def get_by_market(self, market_id: str) -> list["UMADisputeModel"]:
        """Get all disputes for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of disputes.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.market_id == market_id
        ).order_by(desc(UMADisputeModel.disputed_at)).all()

    def update(self, dispute: "UMADispute") -> Optional["UMADisputeModel"]:
        """Update an existing dispute.

        Args:
            dispute: Updated UMADispute.

        Returns:
            Updated model or None if not found.
        """
        db_dispute = self.get(dispute.dispute_id)
        if not db_dispute:
            return None

        db_dispute.total_votes_for = dispute.total_votes_for
        db_dispute.total_votes_against = dispute.total_votes_against
        db_dispute.votes_revealed = dispute.votes_revealed
        db_dispute.votes_unrevealed = dispute.votes_unrevealed
        db_dispute.status = dispute.status
        db_dispute.final_outcome = dispute.final_outcome
        db_dispute.resolved_at = dispute.resolved_at
        db_dispute.evidence_for = dispute.evidence_for
        db_dispute.evidence_against = dispute.evidence_against
        db_dispute.metadata = dispute.metadata
        db_dispute.updated_at = datetime.now(timezone.utc)

        self.session.flush()
        return db_dispute


class UMAVoterRepository:
    """Repository for UMA voter operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create_or_update(self, voter: "UMAVoter") -> "UMAVoterModel":
        """Create or update a voter.

        Args:
            voter: UMAVoter domain model.

        Returns:
            Voter model.
        """
        from polytrader.data.storage.models import UMAVoterModel

        db_voter = self.get(voter.voter_address)

        if db_voter:
            # Update existing
            db_voter.uma_token_balance = voter.uma_token_balance
            db_voter.voting_power = voter.voting_power
            db_voter.total_votes_cast = voter.total_votes_cast
            db_voter.total_votes_revealed = voter.total_votes_revealed
            db_voter.total_votes_won = voter.total_votes_won
            db_voter.reveal_rate = voter.reveal_rate
            db_voter.alignment_with_majority = voter.alignment_with_majority
            db_voter.is_whale = voter.is_whale
            db_voter.is_delegate = voter.is_delegate
            db_voter.likely_polymarket_affiliated = voter.likely_polymarket_affiliated
            db_voter.avg_time_to_vote_seconds = (
                int(voter.avg_time_to_vote.total_seconds()) if voter.avg_time_to_vote else None
            )
            db_voter.last_updated = datetime.now(timezone.utc)
        else:
            # Create new
            db_voter = UMAVoterModel(
                voter_address=voter.voter_address,
                uma_token_balance=voter.uma_token_balance,
                voting_power=voter.voting_power,
                total_votes_cast=voter.total_votes_cast,
                total_votes_revealed=voter.total_votes_revealed,
                total_votes_won=voter.total_votes_won,
                reveal_rate=voter.reveal_rate,
                alignment_with_majority=voter.alignment_with_majority,
                is_whale=voter.is_whale,
                is_delegate=voter.is_delegate,
                likely_polymarket_affiliated=voter.likely_polymarket_affiliated,
                avg_time_to_vote_seconds=(
                    int(voter.avg_time_to_vote.total_seconds()) if voter.avg_time_to_vote else None
                ),
            )
            self.session.add(db_voter)

        self.session.flush()
        return db_voter

    def get(self, voter_address: str) -> Optional["UMAVoterModel"]:
        """Get a voter by address.

        Args:
            voter_address: Voter address.

        Returns:
            Voter model or None.
        """
        from polytrader.data.storage.models import UMAVoterModel

        return self.session.query(UMAVoterModel).filter(
            UMAVoterModel.voter_address == voter_address
        ).first()

    def get_whale_voters(self, min_voting_power: float = 0.05) -> list["UMAVoterModel"]:
        """Get whale voters.

        Args:
            min_voting_power: Minimum voting power threshold.

        Returns:
            List of whale voters.
        """
        from polytrader.data.storage.models import UMAVoterModel

        return self.session.query(UMAVoterModel).filter(
            UMAVoterModel.voting_power >= min_voting_power
        ).order_by(desc(UMAVoterModel.voting_power)).all()


class ResolutionRiskRepository:
    """Repository for resolution risk assessment operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, assessment: "ResolutionRiskAssessment") -> "ResolutionRiskAssessmentModel":
        """Create a new risk assessment.

        Args:
            assessment: ResolutionRiskAssessment domain model.

        Returns:
            Created assessment model.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel
        import uuid

        db_assessment = ResolutionRiskAssessmentModel(
            id=str(uuid.uuid4()),
            market_id=assessment.market_id,
            assessed_at=assessment.assessed_at,
            dispute_probability=assessment.dispute_probability,
            ambiguity_score=assessment.ambiguity_score,
            controversy_level=assessment.controversy_level,
            predicted_outcome=assessment.predicted_outcome,
            outcome_confidence=assessment.outcome_confidence,
            risk_factors=assessment.risk_factors,
            protective_actions=assessment.protective_actions,
            objectivity_score=assessment.objectivity_score,
            measurability_score=assessment.measurability_score,
            data_availability_score=assessment.data_availability_score,
            precedent_score=assessment.precedent_score,
            metadata=assessment.metadata,
        )
        self.session.add(db_assessment)
        self.session.flush()
        return db_assessment

    def get_latest_for_market(self, market_id: str) -> Optional["ResolutionRiskAssessmentModel"]:
        """Get latest risk assessment for a market.

        Args:
            market_id: Market ID.

        Returns:
            Latest assessment or None.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel

        return self.session.query(ResolutionRiskAssessmentModel).filter(
            ResolutionRiskAssessmentModel.market_id == market_id
        ).order_by(desc(ResolutionRiskAssessmentModel.assessed_at)).first()

    def get_high_risk_markets(
        self,
        min_dispute_prob: float = 0.7,
        min_ambiguity: float = 0.7,
    ) -> list["ResolutionRiskAssessmentModel"]:
        """Get high-risk markets.

        Args:
            min_dispute_prob: Minimum dispute probability.
            min_ambiguity: Minimum ambiguity score.

        Returns:
            List of high-risk assessments.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel
        from sqlalchemy import or_

        return self.session.query(ResolutionRiskAssessmentModel).filter(
            or_(
                ResolutionRiskAssessmentModel.dispute_probability >= min_dispute_prob,
                ResolutionRiskAssessmentModel.ambiguity_score >= min_ambiguity,
            )
        ).order_by(desc(ResolutionRiskAssessmentModel.assessed_at)).all()
