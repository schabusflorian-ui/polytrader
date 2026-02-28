"""
UMA Resolution Intelligence Service.

Provides dispute monitoring, voter analysis, and resolution risk prediction
for Polymarket markets using UMA oracle data.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_uma import (
    ResolutionRiskAssessment,
    UMADispute,
    UMAVoter,
    UMAVote,
)
from polytrader.data.storage import (
    Database,
    ResolutionRiskRepository,
    UMADisputeRepository,
    UMAVoterRepository,
    get_database,
)

logger = get_logger(__name__)


class UMAIntelligenceService:
    """Service for UMA resolution intelligence.
    
    Monitors disputes, analyzes voter behavior, and predicts resolution risks.
    """
    
    def __init__(self, database: Optional[Database] = None):
        """Initialize UMA intelligence service.
        
        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
    
    # ========================================================================
    # Dispute Monitoring
    # ========================================================================
    
    def get_active_disputes(self) -> list[UMADispute]:
        """Get all active disputes.
        
        Returns:
            List of active disputes.
        """
        with self.database.session() as session:
            dispute_repo = UMADisputeRepository(session)
            db_disputes = dispute_repo.get_active_disputes()
            
            disputes = [
                self._convert_dispute_model(db_dispute)
                for db_dispute in db_disputes
            ]
            
            logger.info("active_disputes_retrieved", count=len(disputes))
            return disputes
    
    def get_dispute(self, dispute_id: str) -> Optional[UMADispute]:
        """Get a specific dispute.
        
        Args:
            dispute_id: Dispute ID.
        
        Returns:
            Dispute or None if not found.
        """
        with self.database.session() as session:
            dispute_repo = UMADisputeRepository(session)
            db_dispute = dispute_repo.get(dispute_id)
            
            if not db_dispute:
                return None
            
            return self._convert_dispute_model(db_dispute)
    
    def get_market_disputes(self, market_id: str) -> list[UMADispute]:
        """Get all disputes for a market.
        
        Args:
            market_id: Market ID.
        
        Returns:
            List of disputes for the market.
        """
        with self.database.session() as session:
            dispute_repo = UMADisputeRepository(session)
            db_disputes = dispute_repo.get_by_market(market_id)
            
            return [
                self._convert_dispute_model(db_dispute)
                for db_dispute in db_disputes
            ]
    
    def predict_dispute_outcome(self, dispute_id: str) -> dict:
        """Predict outcome of an active dispute.
        
        Args:
            dispute_id: Dispute ID.
        
        Returns:
            Prediction with probabilities and confidence.
        """
        dispute = self.get_dispute(dispute_id)
        if not dispute:
            raise ValueError(f"Dispute {dispute_id} not found")
        
        if not dispute.is_active():
            raise ValueError(f"Dispute {dispute_id} is not active")
        
        # Calculate outcome probabilities based on current vote tally
        vote_ratio = dispute.vote_ratio_for()
        
        # Adjust for unrevealed votes (uncertainty)
        total_votes = dispute.votes_revealed + dispute.votes_unrevealed
        reveal_rate = dispute.votes_revealed / total_votes if total_votes > 0 else 0
        
        # Confidence decreases with more unrevealed votes
        confidence = reveal_rate * 0.8 + 0.2  # Min 20% confidence
        
        prediction = {
            "dispute_id": dispute_id,
            "predicted_outcome": "disputed_outcome" if vote_ratio > 0.5 else "original_outcome",
            "probability_for": vote_ratio,
            "probability_against": 1 - vote_ratio,
            "confidence": confidence,
            "votes_revealed": dispute.votes_revealed,
            "votes_unrevealed": dispute.votes_unrevealed,
            "reveal_rate": reveal_rate,
        }
        
        logger.info(
            "dispute_outcome_predicted",
            dispute_id=dispute_id,
            predicted_outcome=prediction["predicted_outcome"],
            confidence=confidence,
        )
        
        return prediction
    
    # ========================================================================
    # Voter Analysis
    # ========================================================================
    
    def get_voter(self, voter_address: str) -> Optional[UMAVoter]:
        """Get voter profile.
        
        Args:
            voter_address: Voter address.
        
        Returns:
            Voter profile or None.
        """
        with self.database.session() as session:
            voter_repo = UMAVoterRepository(session)
            db_voter = voter_repo.get(voter_address)
            
            if not db_voter:
                return None
            
            return self._convert_voter_model(db_voter)
    
    def get_whale_voters(self, min_voting_power: float = 0.05) -> list[UMAVoter]:
        """Get whale voters.
        
        Args:
            min_voting_power: Minimum voting power threshold.
        
        Returns:
            List of whale voters.
        """
        with self.database.session() as session:
            voter_repo = UMAVoterRepository(session)
            db_voters = voter_repo.get_whale_voters(min_voting_power)
            
            voters = [
                self._convert_voter_model(db_voter)
                for db_voter in db_voters
            ]
            
            logger.info("whale_voters_retrieved", count=len(voters))
            return voters
    
    def identify_influential_voters(self, dispute_id: str) -> list[dict]:
        """Identify influential voters in a dispute.
        
        Args:
            dispute_id: Dispute ID.
        
        Returns:
            List of influential voters with their impact.
        """
        # This would require vote data - placeholder for now
        whale_voters = self.get_whale_voters()
        
        influential = [
            {
                "voter_address": voter.voter_address,
                "voting_power": voter.voting_power,
                "win_rate": voter.win_rate(),
                "is_reliable": voter.is_reliable(),
                "influence_score": voter.voting_power * voter.alignment_with_majority,
            }
            for voter in whale_voters
        ]
        
        # Sort by influence score
        influential.sort(key=lambda x: x["influence_score"], reverse=True)
        
        return influential[:10]  # Top 10
    
    # ========================================================================
    # Resolution Risk Assessment
    # ========================================================================
    
    def assess_resolution_risk(self, market_id: str) -> ResolutionRiskAssessment:
        """Assess resolution risk for a market.
        
        Args:
            market_id: Market ID.
        
        Returns:
            Risk assessment.
        """
        # Check if there are existing disputes
        disputes = self.get_market_disputes(market_id)
        active_disputes = [d for d in disputes if d.is_active()]
        
        # Calculate dispute probability based on history
        has_active_dispute = len(active_disputes) > 0
        dispute_probability = 0.9 if has_active_dispute else 0.1
        
        # Calculate ambiguity score (simplified - would use NLP in production)
        ambiguity_score = 0.5  # Default medium ambiguity
        
        # Determine controversy level
        if dispute_probability > 0.7:
            controversy_level = "high"
        elif dispute_probability > 0.4:
            controversy_level = "medium"
        else:
            controversy_level = "low"
        
        # Generate risk factors
        risk_factors = []
        if has_active_dispute:
            risk_factors.append("Active dispute in progress")
        if len(disputes) > 0:
            risk_factors.append("Historical disputes on this market")
        
        # Generate protective actions
        protective_actions = []
        if dispute_probability > 0.7:
            protective_actions.extend([
                "Reduce position size",
                "Set tight stop losses",
                "Monitor dispute progress",
            ])
        
        assessment = ResolutionRiskAssessment(
            market_id=market_id,
            assessed_at=datetime.now(timezone.utc),
            dispute_probability=dispute_probability,
            ambiguity_score=ambiguity_score,
            controversy_level=controversy_level,
            risk_factors=risk_factors,
            protective_actions=protective_actions,
        )
        
        # Store assessment
        with self.database.session() as session:
            risk_repo = ResolutionRiskRepository(session)
            risk_repo.create(assessment)
            session.commit()
        
        logger.info(
            "resolution_risk_assessed",
            market_id=market_id,
            dispute_probability=dispute_probability,
            risk_level=assessment.get_risk_level(),
        )
        
        return assessment
    
    def get_latest_risk_assessment(self, market_id: str) -> Optional[ResolutionRiskAssessment]:
        """Get latest risk assessment for a market.
        
        Args:
            market_id: Market ID.
        
        Returns:
            Latest assessment or None.
        """
        with self.database.session() as session:
            risk_repo = ResolutionRiskRepository(session)
            db_assessment = risk_repo.get_latest_for_market(market_id)
            
            if not db_assessment:
                return None
            
            return self._convert_risk_assessment_model(db_assessment)
    
    def get_high_risk_markets(
        self,
        min_dispute_prob: float = 0.7,
        min_ambiguity: float = 0.7,
    ) -> list[ResolutionRiskAssessment]:
        """Get high-risk markets.
        
        Args:
            min_dispute_prob: Minimum dispute probability.
            min_ambiguity: Minimum ambiguity score.
        
        Returns:
            List of high-risk assessments.
        """
        with self.database.session() as session:
            risk_repo = ResolutionRiskRepository(session)
            db_assessments = risk_repo.get_high_risk_markets(
                min_dispute_prob, min_ambiguity
            )
            
            assessments = [
                self._convert_risk_assessment_model(db_assessment)
                for db_assessment in db_assessments
            ]
            
            logger.info("high_risk_markets_retrieved", count=len(assessments))
            return assessments
    
    # ========================================================================
    # Helper Methods
    # ========================================================================
    
    def _convert_dispute_model(self, db_model) -> UMADispute:
        """Convert database model to domain model."""
        return UMADispute(
            dispute_id=db_model.dispute_id,
            market_id=db_model.market_id,
            disputed_at=db_model.disputed_at,
            resolved_at=db_model.resolved_at,
            disputer_address=db_model.disputer_address,
            original_outcome=db_model.original_outcome,
            disputed_outcome=db_model.disputed_outcome,
            final_outcome=db_model.final_outcome,
            bond_amount=db_model.bond_amount,
            status=db_model.status,
            voting_ends_at=db_model.voting_ends_at,
            total_votes_for=db_model.total_votes_for,
            total_votes_against=db_model.total_votes_against,
            votes_revealed=db_model.votes_revealed,
            votes_unrevealed=db_model.votes_unrevealed,
            evidence_for=db_model.evidence_for,
            evidence_against=db_model.evidence_against,
            metadata=db_model.dispute_metadata,
        )
    
    def _convert_voter_model(self, db_model) -> UMAVoter:
        """Convert database model to domain model."""
        return UMAVoter(
            voter_address=db_model.voter_address,
            uma_token_balance=db_model.uma_token_balance,
            voting_power=db_model.voting_power,
            total_votes_cast=db_model.total_votes_cast,
            total_votes_revealed=db_model.total_votes_revealed,
            total_votes_won=db_model.total_votes_won,
            reveal_rate=db_model.reveal_rate,
            alignment_with_majority=db_model.alignment_with_majority,
            is_whale=db_model.is_whale,
            is_delegate=db_model.is_delegate,
            likely_polymarket_affiliated=db_model.likely_polymarket_affiliated,
            avg_time_to_vote=(
                timedelta(seconds=db_model.avg_time_to_vote_seconds)
                if db_model.avg_time_to_vote_seconds
                else None
            ),
        )
    
    def _convert_risk_assessment_model(self, db_model) -> ResolutionRiskAssessment:
        """Convert database model to domain model."""
        return ResolutionRiskAssessment(
            market_id=db_model.market_id,
            assessed_at=db_model.assessed_at,
            dispute_probability=db_model.dispute_probability,
            ambiguity_score=db_model.ambiguity_score,
            controversy_level=db_model.controversy_level,
            predicted_outcome=db_model.predicted_outcome,
            outcome_confidence=db_model.outcome_confidence,
            risk_factors=db_model.risk_factors or [],
            protective_actions=db_model.protective_actions or [],
            objectivity_score=db_model.objectivity_score,
            measurability_score=db_model.measurability_score,
            data_availability_score=db_model.data_availability_score,
            precedent_score=db_model.precedent_score,
            metadata=db_model.risk_metadata,
        )
