"""
API endpoints for UMA Resolution Intelligence.

Provides dispute monitoring, voter analysis, and resolution risk assessment.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.intelligence import UMAIntelligenceService

logger = get_logger(__name__)

router = APIRouter()

# Singleton service instance
_uma_service: Optional[UMAIntelligenceService] = None


def get_uma_service() -> UMAIntelligenceService:
    """Get or create UMA intelligence service singleton."""
    global _uma_service
    if _uma_service is None:
        _uma_service = UMAIntelligenceService()
    return _uma_service


# ============================================================================
# Dispute Endpoints
# ============================================================================


@router.get("/disputes")
async def get_active_disputes():
    """Get all active UMA disputes.
    
    Returns:
        List of active disputes with vote tallies and status.
    """
    try:
        service = get_uma_service()
        disputes = service.get_active_disputes()
        
        return {
            "disputes": [dispute.model_dump() for dispute in disputes],
            "count": len(disputes),
        }
    except Exception as e:
        logger.error("get_active_disputes_failed", error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get active disputes: {str(e)}"
        )


@router.get("/disputes/{dispute_id}")
async def get_dispute(dispute_id: str):
    """Get specific dispute details.
    
    Args:
        dispute_id: Dispute ID.
    
    Returns:
        Dispute details including votes and evidence.
    """
    try:
        service = get_uma_service()
        dispute = service.get_dispute(dispute_id)
        
        if not dispute:
            raise HTTPException(
                status_code=404, detail=f"Dispute {dispute_id} not found"
            )
        
        return dispute.model_dump()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_dispute_failed", dispute_id=dispute_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get dispute: {str(e)}"
        )


@router.get("/disputes/{dispute_id}/prediction")
async def predict_dispute_outcome(dispute_id: str):
    """Predict outcome of an active dispute.
    
    Args:
        dispute_id: Dispute ID.
    
    Returns:
        Outcome prediction with probabilities and confidence.
    """
    try:
        service = get_uma_service()
        prediction = service.predict_dispute_outcome(dispute_id)
        
        return prediction
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error("predict_dispute_outcome_failed", dispute_id=dispute_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to predict outcome: {str(e)}"
        )


@router.get("/disputes/market/{market_id}")
async def get_market_disputes(market_id: str):
    """Get all disputes for a specific market.
    
    Args:
        market_id: Market ID.
    
    Returns:
        List of disputes for the market.
    """
    try:
        service = get_uma_service()
        disputes = service.get_market_disputes(market_id)
        
        return {
            "market_id": market_id,
            "disputes": [dispute.model_dump() for dispute in disputes],
            "count": len(disputes),
        }
    except Exception as e:
        logger.error("get_market_disputes_failed", market_id=market_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get market disputes: {str(e)}"
        )


# ============================================================================
# Voter Endpoints
# ============================================================================


@router.get("/voters/{voter_address}")
async def get_voter_profile(voter_address: str):
    """Get voter profile and statistics.
    
    Args:
        voter_address: Voter address.
    
    Returns:
        Voter profile with performance metrics.
    """
    try:
        service = get_uma_service()
        voter = service.get_voter(voter_address)
        
        if not voter:
            raise HTTPException(
                status_code=404, detail=f"Voter {voter_address} not found"
            )
        
        return voter.model_dump()
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_voter_profile_failed", voter_address=voter_address, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get voter profile: {str(e)}"
        )


@router.get("/voters/whales")
async def get_whale_voters(min_voting_power: float = Query(default=0.05, ge=0, le=1)):
    """Get whale voters with significant voting power.
    
    Args:
        min_voting_power: Minimum voting power threshold (0-1).
    
    Returns:
        List of whale voters sorted by voting power.
    """
    try:
        service = get_uma_service()
        whales = service.get_whale_voters(min_voting_power)
        
        return {
            "whales": [whale.model_dump() for whale in whales],
            "count": len(whales),
            "min_voting_power": min_voting_power,
        }
    except Exception as e:
        logger.error("get_whale_voters_failed", error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get whale voters: {str(e)}"
        )


@router.get("/voters/influential/{dispute_id}")
async def get_influential_voters(dispute_id: str):
    """Get influential voters for a specific dispute.
    
    Args:
        dispute_id: Dispute ID.
    
    Returns:
        List of influential voters with impact scores.
    """
    try:
        service = get_uma_service()
        influential = service.identify_influential_voters(dispute_id)
        
        return {
            "dispute_id": dispute_id,
            "influential_voters": influential,
            "count": len(influential),
        }
    except Exception as e:
        logger.error("get_influential_voters_failed", dispute_id=dispute_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get influential voters: {str(e)}"
        )


# ============================================================================
# Resolution Risk Endpoints
# ============================================================================


@router.get("/risk/{market_id}")
async def get_resolution_risk(market_id: str):
    """Get resolution risk assessment for a market.
    
    Args:
        market_id: Market ID.
    
    Returns:
        Risk assessment with scores and recommendations.
    """
    try:
        service = get_uma_service()
        
        # Try to get latest assessment
        assessment = service.get_latest_risk_assessment(market_id)
        
        # If no recent assessment or too old, create new one
        if not assessment:
            assessment = service.assess_resolution_risk(market_id)
        
        return assessment.model_dump()
    except Exception as e:
        logger.error("get_resolution_risk_failed", market_id=market_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get resolution risk: {str(e)}"
        )


@router.post("/risk/{market_id}/assess")
async def assess_resolution_risk(market_id: str):
    """Create new resolution risk assessment for a market.
    
    Args:
        market_id: Market ID.
    
    Returns:
        Newly created risk assessment.
    """
    try:
        service = get_uma_service()
        assessment = service.assess_resolution_risk(market_id)
        
        return assessment.model_dump()
    except Exception as e:
        logger.error("assess_resolution_risk_failed", market_id=market_id, error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to assess resolution risk: {str(e)}"
        )


@router.get("/risk/high-risk-markets")
async def get_high_risk_markets(
    min_dispute_prob: float = Query(default=0.7, ge=0, le=1),
    min_ambiguity: float = Query(default=0.7, ge=0, le=1),
):
    """Get markets with high resolution risk.
    
    Args:
        min_dispute_prob: Minimum dispute probability threshold.
        min_ambiguity: Minimum ambiguity score threshold.
    
    Returns:
        List of high-risk markets with assessments.
    """
    try:
        service = get_uma_service()
        assessments = service.get_high_risk_markets(min_dispute_prob, min_ambiguity)
        
        return {
            "high_risk_markets": [assessment.model_dump() for assessment in assessments],
            "count": len(assessments),
            "thresholds": {
                "min_dispute_prob": min_dispute_prob,
                "min_ambiguity": min_ambiguity,
            },
        }
    except Exception as e:
        logger.error("get_high_risk_markets_failed", error=str(e))
        raise HTTPException(
            status_code=500, detail=f"Failed to get high risk markets: {str(e)}"
        )
