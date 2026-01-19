"""UMA Resolution Intelligence API Routes.

Endpoints for UMA dispute tracking, resolution risk, and voter analysis.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from polytrader.core.logging import get_logger
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.dispute_predictor import (
    DisputeOutcomePredictor,
    DisputePredictionService,
)
from polytrader.data.uma.models import (
    CoordinationSignal,
    DisputeOutcomePrediction,
    ResolutionRiskAssessment,
    UMADispute,
    UMAVoter,
)
from polytrader.data.uma.resolution_risk_detector import (
    ResolutionRiskDetector,
    ResolutionRiskMonitor,
)
from polytrader.data.uma.signal_generator import UMASignalGenerator, UMASignalService
from polytrader.data.uma.voter_analyzer import UMAVoterAnalyzer, VoterInfluenceTracker

logger = get_logger(__name__)

router = APIRouter(prefix="/api/uma", tags=["UMA Intelligence"])

# Initialize services (in production, these would be dependency-injected)
dispute_monitor = DisputeMonitor()
risk_detector = ResolutionRiskDetector(dispute_monitor)
risk_monitor = ResolutionRiskMonitor(risk_detector)
predictor = DisputeOutcomePredictor(dispute_monitor)
prediction_service = DisputePredictionService(predictor, dispute_monitor)
voter_analyzer = UMAVoterAnalyzer(dispute_monitor)
influence_tracker = VoterInfluenceTracker(voter_analyzer)
signal_generator = UMASignalGenerator()
signal_service = UMASignalService(signal_generator)


# ============================================================================
# Response Models
# ============================================================================


class DisputeResponse(BaseModel):
    """Dispute information response."""

    dispute_id: str
    market_id: str
    status: str
    disputed_at: datetime
    disputer_address: str
    original_outcome: str
    disputed_outcome: str
    bond_amount: float
    voting_ends_at: Optional[datetime] = None
    total_votes_for: float
    total_votes_against: float
    votes_revealed: int
    votes_unrevealed: int
    current_vote_ratio: float

    class Config:
        """Pydantic config."""

        json_encoders = {datetime: lambda v: v.isoformat()}


class DisputePredictionResponse(BaseModel):
    """Dispute prediction response."""

    dispute_id: str
    predicted_at: datetime
    outcome_probabilities: dict
    confidence: float
    revealed_vote_ratio: float
    unrevealed_voting_power: float
    key_factors: List[str]
    risks: List[str]
    evidence_quality_for: float
    evidence_quality_against: float


class RiskAssessmentResponse(BaseModel):
    """Resolution risk assessment response."""

    market_id: str
    assessed_at: datetime
    dispute_probability: float
    ambiguity_score: float
    controversy_level: str
    risk_factors: List[str]
    protective_actions: List[str]
    objectivity_score: float
    measurability_score: float
    data_availability_score: float
    has_active_dispute: bool


class VoterResponse(BaseModel):
    """Voter profile response."""

    voter_address: str
    uma_token_balance: float
    voting_power: float
    total_votes_cast: int
    total_votes_revealed: int
    total_votes_won: int
    reveal_rate: float
    alignment_with_majority: float
    is_whale: bool
    is_delegate: bool


class DisputeStatsResponse(BaseModel):
    """Dispute statistics response."""

    active_disputes: int
    resolved_disputes: int
    total_disputes: int
    registered_voters: int
    whale_voters: int


# ============================================================================
# Dispute Endpoints
# ============================================================================


@router.get("/disputes/active", response_model=List[DisputeResponse])
async def get_active_disputes() -> List[DisputeResponse]:
    """Get all active UMA disputes.

    Returns:
        List of active disputes.
    """
    try:
        disputes = dispute_monitor.get_active_disputes()
        return [
            DisputeResponse(
                dispute_id=d.dispute_id,
                market_id=d.market_id,
                status=d.status,
                disputed_at=d.disputed_at,
                disputer_address=d.disputer_address,
                original_outcome=d.original_outcome,
                disputed_outcome=d.disputed_outcome,
                bond_amount=float(d.bond_amount),
                voting_ends_at=d.voting_ends_at,
                total_votes_for=float(d.total_votes_for),
                total_votes_against=float(d.total_votes_against),
                votes_revealed=d.votes_revealed,
                votes_unrevealed=d.votes_unrevealed,
                current_vote_ratio=d.current_vote_ratio(),
            )
            for d in disputes
        ]
    except Exception as e:
        logger.error("get_active_disputes_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/disputes/{dispute_id}", response_model=DisputeResponse)
async def get_dispute(dispute_id: str) -> DisputeResponse:
    """Get dispute details.

    Args:
        dispute_id: Dispute ID.

    Returns:
        Dispute details.
    """
    try:
        dispute = dispute_monitor.get_dispute(dispute_id)
        if not dispute:
            raise HTTPException(status_code=404, detail="Dispute not found")

        return DisputeResponse(
            dispute_id=dispute.dispute_id,
            market_id=dispute.market_id,
            status=dispute.status,
            disputed_at=dispute.disputed_at,
            disputer_address=dispute.disputer_address,
            original_outcome=dispute.original_outcome,
            disputed_outcome=dispute.disputed_outcome,
            bond_amount=float(dispute.bond_amount),
            voting_ends_at=dispute.voting_ends_at,
            total_votes_for=float(dispute.total_votes_for),
            total_votes_against=float(dispute.total_votes_against),
            votes_revealed=dispute.votes_revealed,
            votes_unrevealed=dispute.votes_unrevealed,
            current_vote_ratio=dispute.current_vote_ratio(),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_dispute_failed", dispute_id=dispute_id, error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/disputes/{dispute_id}/prediction", response_model=DisputePredictionResponse)
async def get_dispute_prediction(dispute_id: str) -> DisputePredictionResponse:
    """Get dispute outcome prediction.

    Args:
        dispute_id: Dispute ID.

    Returns:
        Outcome prediction.
    """
    try:
        dispute = dispute_monitor.get_dispute(dispute_id)
        if not dispute:
            raise HTTPException(status_code=404, detail="Dispute not found")

        prediction = await predictor.predict_dispute_outcome(dispute)

        return DisputePredictionResponse(
            dispute_id=prediction.dispute_id,
            predicted_at=prediction.predicted_at,
            outcome_probabilities=prediction.outcome_probabilities,
            confidence=prediction.confidence,
            revealed_vote_ratio=prediction.revealed_vote_ratio,
            unrevealed_voting_power=prediction.unrevealed_voting_power,
            key_factors=prediction.key_factors,
            risks=prediction.risks,
            evidence_quality_for=prediction.evidence_quality_for,
            evidence_quality_against=prediction.evidence_quality_against,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "get_dispute_prediction_failed", dispute_id=dispute_id, error=str(e), exc_info=True
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/disputes/stats", response_model=DisputeStatsResponse)
async def get_dispute_stats() -> DisputeStatsResponse:
    """Get dispute statistics.

    Returns:
        Dispute statistics.
    """
    try:
        stats = dispute_monitor.get_statistics()
        return DisputeStatsResponse(
            active_disputes=stats["active_disputes"],
            resolved_disputes=stats["resolved_disputes"],
            total_disputes=stats["total_disputes"],
            registered_voters=stats["registered_voters"],
            whale_voters=stats["whale_voters"],
        )
    except Exception as e:
        logger.error("get_dispute_stats_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Market Risk Endpoints
# ============================================================================


@router.get("/markets/{market_id}/resolution-risk", response_model=RiskAssessmentResponse)
async def get_market_resolution_risk(market_id: str) -> RiskAssessmentResponse:
    """Get resolution risk assessment for a market.

    Args:
        market_id: Market ID.

    Returns:
        Risk assessment.
    """
    try:
        # Check cache first
        assessment = risk_monitor.get_assessment(market_id)

        if not assessment:
            raise HTTPException(
                status_code=404, detail="Risk assessment not found. Run assessment first."
            )

        # Check if there's an active dispute
        disputes = dispute_monitor.get_disputes_for_market(market_id)
        active_dispute = any(d.is_active() for d in disputes)

        return RiskAssessmentResponse(
            market_id=assessment.market_id,
            assessed_at=assessment.assessed_at,
            dispute_probability=assessment.dispute_probability,
            ambiguity_score=assessment.ambiguity_score,
            controversy_level=assessment.controversy_level,
            risk_factors=assessment.risk_factors,
            protective_actions=assessment.protective_actions,
            objectivity_score=assessment.objectivity_score,
            measurability_score=assessment.measurability_score,
            data_availability_score=assessment.data_availability_score,
            has_active_dispute=active_dispute,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "get_resolution_risk_failed", market_id=market_id, error=str(e), exc_info=True
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/markets/high-risk", response_model=List[RiskAssessmentResponse])
async def get_high_risk_markets() -> List[RiskAssessmentResponse]:
    """Get all high-risk markets.

    Returns:
        List of high-risk market assessments.
    """
    try:
        assessments = risk_monitor.get_high_risk_markets()

        results = []
        for assessment in assessments:
            disputes = dispute_monitor.get_disputes_for_market(assessment.market_id)
            active_dispute = any(d.is_active() for d in disputes)

            results.append(
                RiskAssessmentResponse(
                    market_id=assessment.market_id,
                    assessed_at=assessment.assessed_at,
                    dispute_probability=assessment.dispute_probability,
                    ambiguity_score=assessment.ambiguity_score,
                    controversy_level=assessment.controversy_level,
                    risk_factors=assessment.risk_factors,
                    protective_actions=assessment.protective_actions,
                    objectivity_score=assessment.objectivity_score,
                    measurability_score=assessment.measurability_score,
                    data_availability_score=assessment.data_availability_score,
                    has_active_dispute=active_dispute,
                )
            )

        return results
    except Exception as e:
        logger.error("get_high_risk_markets_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Voter Endpoints
# ============================================================================


@router.get("/voters/whales", response_model=List[VoterResponse])
async def get_whale_voters(
    min_voting_power: float = Query(0.05, ge=0.0, le=1.0, description="Minimum voting power")
) -> List[VoterResponse]:
    """Get influential UMA voters (whales).

    Args:
        min_voting_power: Minimum voting power threshold (default 5%).

    Returns:
        List of whale voters.
    """
    try:
        whales = await voter_analyzer.identify_whale_voters(min_voting_power)

        return [
            VoterResponse(
                voter_address=v.voter_address,
                uma_token_balance=float(v.uma_token_balance),
                voting_power=v.voting_power,
                total_votes_cast=v.total_votes_cast,
                total_votes_revealed=v.total_votes_revealed,
                total_votes_won=v.total_votes_won,
                reveal_rate=v.reveal_rate,
                alignment_with_majority=v.alignment_with_majority,
                is_whale=v.is_whale,
                is_delegate=v.is_delegate,
            )
            for v in whales
        ]
    except Exception as e:
        logger.error("get_whale_voters_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/voters/{voter_address}", response_model=VoterResponse)
async def get_voter_profile(voter_address: str) -> VoterResponse:
    """Get voter profile.

    Args:
        voter_address: Voter wallet address.

    Returns:
        Voter profile.
    """
    try:
        voter = await voter_analyzer.profile_voter(voter_address)

        if not voter:
            raise HTTPException(status_code=404, detail="Voter not found")

        return VoterResponse(
            voter_address=voter.voter_address,
            uma_token_balance=float(voter.uma_token_balance),
            voting_power=voter.voting_power,
            total_votes_cast=voter.total_votes_cast,
            total_votes_revealed=voter.total_votes_revealed,
            total_votes_won=voter.total_votes_won,
            reveal_rate=voter.reveal_rate,
            alignment_with_majority=voter.alignment_with_majority,
            is_whale=voter.is_whale,
            is_delegate=voter.is_delegate,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            "get_voter_profile_failed", voter_address=voter_address, error=str(e), exc_info=True
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/voters/top-influencers")
async def get_top_influencers(n: int = Query(10, ge=1, le=100)):
    """Get top influential voters.

    Args:
        n: Number of top voters to return.

    Returns:
        List of top influencers.
    """
    try:
        top_voters = influence_tracker.get_top_influencers(n)

        return [
            {"voter_address": address, "influence_score": score} for address, score in top_voters
        ]
    except Exception as e:
        logger.error("get_top_influencers_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# Health & Status
# ============================================================================


@router.get("/health")
async def health_check():
    """Health check endpoint.

    Returns:
        Health status.
    """
    return {
        "status": "healthy",
        "service": "UMA Resolution Intelligence",
        "timestamp": datetime.utcnow().isoformat(),
    }
