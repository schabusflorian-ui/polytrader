"""UMA Data Models.

Data structures for UMA oracle dispute resolution intelligence.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


@dataclass
class VoteRecord:
    """Historical vote record for a voter."""

    vote_id: str
    dispute_id: str
    voted_at: datetime
    revealed_at: Optional[datetime]
    vote_direction: str  # "for", "against"
    vote_amount: Decimal
    was_with_majority: bool
    outcome: str  # "won", "lost"


@dataclass
class UMAVoter:
    """UMA voter profile with behavioral patterns."""

    voter_address: str
    uma_token_balance: Decimal
    voting_power: float  # As percentage of total (0-1)
    vote_history: List[VoteRecord] = field(default_factory=list)

    # Behavioral patterns
    avg_time_to_vote: Optional[timedelta] = None
    reveal_rate: float = 0.0  # % of votes they reveal (0-1)
    alignment_with_majority: float = 0.0  # How often they vote with majority (0-1)

    # Categories
    is_whale: bool = False
    is_delegate: bool = False
    likely_polymarket_affiliated: bool = False

    # Statistics
    total_votes_cast: int = 0
    total_votes_revealed: int = 0
    total_votes_won: int = 0

    last_updated: datetime = field(default_factory=datetime.utcnow)


@dataclass
class UMADispute:
    """Active or historical UMA dispute."""

    dispute_id: str
    market_id: str
    disputed_at: datetime
    disputer_address: str
    original_outcome: str
    disputed_outcome: str
    bond_amount: Decimal

    status: str  # "active", "voting", "resolved"
    voting_ends_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    final_outcome: Optional[str] = None

    total_votes_for: Decimal = Decimal("0")
    total_votes_against: Decimal = Decimal("0")
    votes_revealed: int = 0
    votes_unrevealed: int = 0

    # Addresses with significant voting power that haven't voted/revealed
    large_unrevealed_voters: List[str] = field(default_factory=list)

    # Evidence and context
    evidence_for: Optional[str] = None
    evidence_against: Optional[str] = None

    metadata: Dict[str, Any] = field(default_factory=dict)

    def current_vote_ratio(self) -> float:
        """Get ratio of votes for vs against.

        Returns:
            Ratio of votes_for / (votes_for + votes_against). Returns 0.5 if no votes.
        """
        total = self.total_votes_for + self.total_votes_against
        if total == 0:
            return 0.5
        return float(self.total_votes_for / total)

    def is_active(self) -> bool:
        """Check if dispute is still active."""
        return self.status in ("active", "voting")


@dataclass
class VotePrediction:
    """Prediction for how a voter will vote."""

    voter_address: str
    predicted_direction: str  # "for", "against", "abstain"
    predicted_amount: Optional[Decimal]
    confidence: float  # 0-1
    reasoning: List[str] = field(default_factory=list)


@dataclass
class CoordinationSignal:
    """Detected coordination between voters."""

    dispute_id: str
    detected_at: datetime
    coordinated_voters: List[str]
    coordination_type: str  # "simultaneous_votes", "wallet_funding", "social_signal"
    confidence: float  # 0-1
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ResolutionRiskAssessment:
    """Risk assessment for market resolution."""

    market_id: str
    assessed_at: datetime

    # Risk scores (0-1)
    dispute_probability: float  # Likelihood of dispute
    ambiguity_score: float  # How ambiguous the criteria are
    controversy_level: str  # "low", "medium", "high"

    # If disputed
    current_dispute: Optional[UMADispute] = None
    predicted_outcome: Optional[str] = None
    outcome_confidence: float = 0.0  # 0-1

    # Risk factors and recommendations
    risk_factors: List[str] = field(default_factory=list)
    protective_actions: List[str] = field(default_factory=list)

    # Scoring breakdown
    objectivity_score: float = 0.5  # How objective is the criteria?
    measurability_score: float = 0.5  # Can outcome be clearly measured?
    data_availability_score: float = 0.5  # Is data source specified?
    precedent_score: float = 0.5  # Have similar markets resolved cleanly?

    metadata: Dict[str, Any] = field(default_factory=dict)

    def overall_risk_level(self) -> str:
        """Get overall risk level classification.

        Returns:
            "low", "medium", or "high"
        """
        if self.dispute_probability > 0.7 or self.ambiguity_score > 0.7:
            return "high"
        elif self.dispute_probability > 0.4 or self.ambiguity_score > 0.4:
            return "medium"
        else:
            return "low"


class DisputeOutcomePrediction(BaseModel):
    """Prediction for dispute resolution outcome."""

    dispute_id: str = Field(..., description="Dispute ID")
    predicted_at: datetime = Field(default_factory=datetime.utcnow)

    # Outcome probabilities
    outcome_probabilities: Dict[str, float] = Field(
        default_factory=dict, description="Probability for each possible outcome"
    )

    # Confidence and factors
    confidence: float = Field(..., ge=0.0, le=1.0, description="Prediction confidence (0-1)")
    revealed_vote_ratio: float = Field(..., description="Ratio of revealed votes")
    unrevealed_voting_power: float = Field(..., description="% of voting power still unrevealed")

    # Key factors
    key_factors: List[str] = Field(default_factory=list, description="Key prediction factors")
    risks: List[str] = Field(default_factory=list, description="Prediction risks")

    # Evidence analysis
    evidence_quality_for: float = Field(default=0.5, ge=0.0, le=1.0)
    evidence_quality_against: float = Field(default=0.5, ge=0.0, le=1.0)

    class Config:
        """Pydantic config."""

        json_encoders = {
            datetime: lambda v: v.isoformat(),
            Decimal: lambda v: str(v),
        }
