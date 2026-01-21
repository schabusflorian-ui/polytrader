"""
UMA Resolution Intelligence domain models.

These models represent UMA oracle dispute resolution entities used for
predicting and managing resolution risk in Polymarket markets.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class UMADispute(BaseModel):
    """UMA dispute resolution event.
    
    Tracks a dispute raised against a market resolution outcome.
    """
    
    dispute_id: str = Field(..., description="Unique dispute identifier")
    market_id: str = Field(..., description="Polymarket market ID")
    disputed_at: datetime = Field(..., description="When dispute was raised (UTC)")
    resolved_at: Optional[datetime] = Field(None, description="When dispute was resolved (UTC)")
    
    # Parties and outcomes
    disputer_address: Optional[str] = Field(None, description="Address that raised dispute")
    original_outcome: Optional[str] = Field(None, description="Original proposed outcome")
    disputed_outcome: Optional[str] = Field(None, description="Disputer's proposed outcome")
    final_outcome: Optional[str] = Field(None, description="Final resolved outcome")
    bond_amount: Optional[Decimal] = Field(None, description="Bond amount posted")
    
    # Status
    status: str = Field(..., description="Dispute status (active, voting, resolved)")
    voting_ends_at: Optional[datetime] = Field(None, description="When voting period ends")
    
    # Vote tallies
    total_votes_for: Decimal = Field(default=Decimal("0"), description="Total votes for disputed outcome")
    total_votes_against: Decimal = Field(default=Decimal("0"), description="Total votes against")
    votes_revealed: int = Field(default=0, description="Number of votes revealed")
    votes_unrevealed: int = Field(default=0, description="Number of votes unrevealed")
    
    # Evidence
    evidence_for: Optional[str] = Field(None, description="Evidence supporting disputed outcome")
    evidence_against: Optional[str] = Field(None, description="Evidence against disputed outcome")
    
    # Metadata
    metadata: Optional[dict] = Field(None, description="Additional metadata")
    
    def vote_ratio_for(self) -> float:
        """Calculate ratio of votes for disputed outcome.
        
        Returns:
            Ratio between 0 and 1.
        """
        total = self.total_votes_for + self.total_votes_against
        if total == 0:
            return 0.5
        return float(self.total_votes_for / total)
    
    def is_active(self) -> bool:
        """Check if dispute is still active.
        
        Returns:
            True if dispute is in active or voting status.
        """
        return self.status in ["active", "voting"]


class UMAVote(BaseModel):
    """Individual vote in a UMA dispute.
    
    Tracks a single vote cast by a UMA token holder.
    """
    
    vote_id: str = Field(..., description="Unique vote identifier")
    dispute_id: str = Field(..., description="Associated dispute ID")
    voter_address: str = Field(..., description="Address of voter")
    
    # Timing
    voted_at: datetime = Field(..., description="When vote was cast (UTC)")
    revealed_at: Optional[datetime] = Field(None, description="When vote was revealed (UTC)")
    
    # Vote details
    vote_direction: Optional[str] = Field(None, description="Vote direction (for, against)")
    vote_amount: Optional[Decimal] = Field(None, description="Amount of voting power")
    is_revealed: bool = Field(default=False, description="Whether vote has been revealed")
    was_with_majority: Optional[bool] = Field(None, description="Whether vote was with majority")
    outcome: Optional[str] = Field(None, description="Vote outcome (won, lost)")


class UMAVoter(BaseModel):
    """UMA voter profile and behavioral metrics.
    
    Tracks historical behavior and classification of UMA token holders.
    """
    
    voter_address: str = Field(..., description="Voter address (primary key)")
    
    # Token holdings
    uma_token_balance: Decimal = Field(default=Decimal("0"), description="Current UMA token balance")
    voting_power: float = Field(default=0.0, description="Voting power (0-1)")
    
    # Voting statistics
    total_votes_cast: int = Field(default=0, description="Total number of votes cast")
    total_votes_revealed: int = Field(default=0, description="Total votes revealed")
    total_votes_won: int = Field(default=0, description="Total votes that won")
    reveal_rate: float = Field(default=0.0, description="Rate of vote reveals (0-1)")
    alignment_with_majority: float = Field(default=0.0, description="Alignment with majority (0-1)")
    
    # Classification
    is_whale: bool = Field(default=False, description="Is this a whale voter")
    is_delegate: bool = Field(default=False, description="Is this a delegate")
    likely_polymarket_affiliated: bool = Field(default=False, description="Likely affiliated with Polymarket")
    
    # Behavioral metrics
    avg_time_to_vote: Optional[timedelta] = Field(None, description="Average time to cast vote")
    
    def win_rate(self) -> float:
        """Calculate win rate.
        
        Returns:
            Win rate between 0 and 1.
        """
        if self.total_votes_cast == 0:
            return 0.0
        return self.total_votes_won / self.total_votes_cast
    
    def is_reliable(self, min_votes: int = 5, min_win_rate: float = 0.6) -> bool:
        """Check if voter is reliable.
        
        Args:
            min_votes: Minimum number of votes to be considered.
            min_win_rate: Minimum win rate to be reliable.
        
        Returns:
            True if voter meets reliability criteria.
        """
        return self.total_votes_cast >= min_votes and self.win_rate() >= min_win_rate


class ResolutionRiskAssessment(BaseModel):
    """Resolution risk assessment for a market.
    
    Predicts the likelihood and nature of resolution disputes.
    """
    
    market_id: str = Field(..., description="Polymarket market ID")
    assessed_at: datetime = Field(..., description="When assessment was made (UTC)")
    
    # Risk scores
    dispute_probability: float = Field(..., ge=0, le=1, description="Probability of dispute (0-1)")
    ambiguity_score: float = Field(..., ge=0, le=1, description="Question ambiguity score (0-1)")
    controversy_level: str = Field(..., description="Controversy level (low, medium, high)")
    
    # Prediction
    predicted_outcome: Optional[str] = Field(None, description="Predicted outcome if disputed")
    outcome_confidence: float = Field(default=0.0, ge=0, le=1, description="Confidence in prediction")
    
    # Risk factors and actions
    risk_factors: list[str] = Field(default_factory=list, description="Identified risk factors")
    protective_actions: list[str] = Field(default_factory=list, description="Recommended protective actions")
    
    # Detailed scores
    objectivity_score: float = Field(default=0.5, ge=0, le=1, description="Question objectivity (0-1)")
    measurability_score: float = Field(default=0.5, ge=0, le=1, description="Outcome measurability (0-1)")
    data_availability_score: float = Field(default=0.5, ge=0, le=1, description="Data availability (0-1)")
    precedent_score: float = Field(default=0.5, ge=0, le=1, description="Historical precedent (0-1)")
    
    # Metadata
    metadata: Optional[dict] = Field(None, description="Additional metadata")
    
    def overall_risk_score(self) -> float:
        """Calculate overall risk score.
        
        Combines dispute probability and ambiguity.
        
        Returns:
            Risk score between 0 and 1.
        """
        return (self.dispute_probability + self.ambiguity_score) / 2
    
    def is_high_risk(self, threshold: float = 0.7) -> bool:
        """Check if market is high risk.
        
        Args:
            threshold: Risk threshold (0-1).
        
        Returns:
            True if risk score exceeds threshold.
        """
        return self.overall_risk_score() >= threshold
    
    def get_risk_level(self) -> str:
        """Get risk level category.
        
        Returns:
            Risk level (low, medium, high, critical).
        """
        score = self.overall_risk_score()
        if score < 0.3:
            return "low"
        elif score < 0.6:
            return "medium"
        elif score < 0.8:
            return "high"
        else:
            return "critical"


# Export all models
__all__ = [
    "UMADispute",
    "UMAVote",
    "UMAVoter",
    "ResolutionRiskAssessment",
]
