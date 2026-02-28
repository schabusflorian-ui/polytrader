"""
Cross-platform arbitrage API routes.

Endpoints for managing market matches, verification workflow, and arbitrage opportunities.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)
router = APIRouter(prefix="/cross-platform", tags=["cross-platform"])


# ============================================
# REQUEST/RESPONSE MODELS
# ============================================

class MatchVerificationRequest(BaseModel):
    """Request to verify or reject a match."""
    verified: bool = Field(..., description="True to verify, False to reject")
    notes: Optional[str] = Field(None, description="Optional notes about the verification")
    verified_by: Optional[str] = Field(None, description="Who verified the match")


class PlatformMatchResponse(BaseModel):
    """Response model for a platform match."""
    id: str
    polymarket_market_id: str
    polymarket_question: Optional[str] = None
    platform: str
    platform_market_id: str
    platform_ticker: Optional[str] = None
    platform_question: Optional[str] = None
    
    # Scores
    keyword_score: Optional[float] = None
    fuzzy_score: Optional[float] = None
    semantic_score: Optional[float] = None
    entity_score: Optional[float] = None
    ensemble_score: Optional[float] = None
    
    # Verification
    verification_status: str
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    match_confidence: str
    
    # Metadata
    matched_entities: Optional[list[str]] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    notes: Optional[str] = None


class ArbitrageOpportunityResponse(BaseModel):
    """Response model for an arbitrage opportunity."""
    cross_platform_market_id: str
    polymarket_market_id: str
    platform: str
    platform_ticker: Optional[str] = None
    timestamp: datetime
    platform_price: float
    price_differential: float
    arbitrage_size: float
    volume_24h: Optional[float] = None
    liquidity: Optional[float] = None


# ============================================
# DEPENDENCY INJECTION
# ============================================

async def get_session() -> AsyncSession:
    """Get database session."""
    db = get_database()
    async with db.async_session() as session:
        yield session


# ============================================
# ENDPOINTS
# ============================================

@router.get("/matches/pending", response_model=list[PlatformMatchResponse])
async def get_pending_matches(
    min_confidence: float = Query(0.7, ge=0.0, le=1.0, description="Minimum ensemble score"),
    limit: int = Query(50, ge=1, le=100, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get market matches requiring verification.
    
    Returns matches with 'pending' verification status sorted by ensemble score.
    """
    query = text("""
        SELECT 
            cpm.id,
            cpm.polymarket_market_id,
            m.question as polymarket_question,
            cpm.platform,
            cpm.platform_market_id,
            cpm.platform_ticker,
            cpm.keyword_score,
            cpm.fuzzy_score,
            cpm.semantic_score,
            cpm.entity_score,
            cpm.ensemble_score,
            cpm.verification_status,
            cpm.verified_by,
            cpm.verified_at,
            cpm.match_confidence,
            cpm.matched_entities,
            cpm.is_active,
            cpm.created_at,
            cpm.updated_at,
            cpm.notes
        FROM cross_platform_markets cpm
        LEFT JOIN markets m ON cpm.polymarket_market_id = m.id
        WHERE cpm.verification_status = 'pending'
          AND cpm.is_active = true
          AND (cpm.ensemble_score >= :min_confidence OR cpm.ensemble_score IS NULL)
        ORDER BY cpm.ensemble_score DESC NULLS LAST, cpm.created_at DESC
        LIMIT :limit
    """)
    
    try:
        result = await session.execute(
            query,
            {"min_confidence": min_confidence, "limit": limit}
        )
        rows = result.fetchall()
        
        matches = [
            PlatformMatchResponse(
                id=str(row.id),
                polymarket_market_id=row.polymarket_market_id,
                polymarket_question=row.polymarket_question,
                platform=row.platform,
                platform_market_id=row.platform_market_id,
                platform_ticker=row.platform_ticker,
                keyword_score=row.keyword_score,
                fuzzy_score=row.fuzzy_score,
                semantic_score=row.semantic_score,
                entity_score=row.entity_score,
                ensemble_score=row.ensemble_score,
                verification_status=row.verification_status,
                verified_by=row.verified_by,
                verified_at=row.verified_at,
                match_confidence=row.match_confidence,
                matched_entities=row.matched_entities,
                is_active=row.is_active,
                created_at=row.created_at,
                updated_at=row.updated_at,
                notes=row.notes,
            )
            for row in rows
        ]
        
        logger.info("pending_matches_fetched", count=len(matches))
        return matches
        
    except Exception as e:
        logger.error("get_pending_matches_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to fetch pending matches: {str(e)}")


@router.post("/matches/{match_id}/verify")
async def verify_match(
    match_id: str,
    request: MatchVerificationRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Verify or reject a market match.
    
    Sets verification_status to 'verified' or 'rejected' and records who verified it.
    """
    try:
        # Validate UUID
        try:
            uuid_obj = UUID(match_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid match_id format")
        
        # Update verification status
        new_status = "verified" if request.verified else "rejected"
        
        query = text("""
            UPDATE cross_platform_markets
            SET 
                verification_status = :status,
                verified_by = :verified_by,
                verified_at = NOW(),
                notes = COALESCE(:notes, notes)
            WHERE id = :match_id
            RETURNING id, verification_status
        """)
        
        result = await session.execute(
            query,
            {
                "match_id": str(uuid_obj),
                "status": new_status,
                "verified_by": request.verified_by or "api_user",
                "notes": request.notes,
            }
        )
        await session.commit()
        
        row = result.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Match {match_id} not found")
        
        logger.info("match_verified",
                   match_id=match_id,
                   status=new_status,
                   verified_by=request.verified_by)
        
        return {
            "success": True,
            "match_id": match_id,
            "verification_status": new_status,
            "verified_at": datetime.now(timezone.utc).isoformat(),
        }
        
    except HTTPException:
        raise
    except Exception as e:
        await session.rollback()
        logger.error("verify_match_failed", match_id=match_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to verify match: {str(e)}")


@router.get("/matches/verified", response_model=list[PlatformMatchResponse])
async def get_verified_matches(
    active_only: bool = Query(True, description="Only return active matches"),
    platform: Optional[str] = Query(None, description="Filter by platform"),
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get verified market matches.
    
    Returns matches with 'verified' status, optionally filtered by active status and platform.
    """
    filters = ["cpm.verification_status = 'verified'"]
    params = {"limit": limit}
    
    if active_only:
        filters.append("cpm.is_active = true")
    
    if platform:
        filters.append("cpm.platform = :platform")
        params["platform"] = platform
    
    where_clause = " AND ".join(filters)
    
    query = text(f"""
        SELECT 
            cpm.id,
            cpm.polymarket_market_id,
            m.question as polymarket_question,
            cpm.platform,
            cpm.platform_market_id,
            cpm.platform_ticker,
            cpm.keyword_score,
            cpm.fuzzy_score,
            cpm.semantic_score,
            cpm.entity_score,
            cpm.ensemble_score,
            cpm.verification_status,
            cpm.verified_by,
            cpm.verified_at,
            cpm.match_confidence,
            cpm.matched_entities,
            cpm.is_active,
            cpm.created_at,
            cpm.updated_at,
            cpm.notes
        FROM cross_platform_markets cpm
        LEFT JOIN markets m ON cpm.polymarket_market_id = m.id
        WHERE {where_clause}
        ORDER BY cpm.ensemble_score DESC, cpm.verified_at DESC
        LIMIT :limit
    """)
    
    try:
        result = await session.execute(query, params)
        rows = result.fetchall()
        
        matches = [
            PlatformMatchResponse(
                id=str(row.id),
                polymarket_market_id=row.polymarket_market_id,
                polymarket_question=row.polymarket_question,
                platform=row.platform,
                platform_market_id=row.platform_market_id,
                platform_ticker=row.platform_ticker,
                keyword_score=row.keyword_score,
                fuzzy_score=row.fuzzy_score,
                semantic_score=row.semantic_score,
                entity_score=row.entity_score,
                ensemble_score=row.ensemble_score,
                verification_status=row.verification_status,
                verified_by=row.verified_by,
                verified_at=row.verified_at,
                match_confidence=row.match_confidence,
                matched_entities=row.matched_entities,
                is_active=row.is_active,
                created_at=row.created_at,
                updated_at=row.updated_at,
                notes=row.notes,
            )
            for row in rows
        ]
        
        logger.info("verified_matches_fetched", count=len(matches), platform=platform)
        return matches
        
    except Exception as e:
        logger.error("get_verified_matches_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to fetch verified matches: {str(e)}")


@router.get("/matches/{match_id}", response_model=PlatformMatchResponse)
async def get_match_by_id(
    match_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Get a specific market match by ID."""
    try:
        # Validate UUID
        try:
            uuid_obj = UUID(match_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid match_id format")
        
        query = text("""
            SELECT 
                cpm.id,
                cpm.polymarket_market_id,
                m.question as polymarket_question,
                cpm.platform,
                cpm.platform_market_id,
                cpm.platform_ticker,
                cpm.keyword_score,
                cpm.fuzzy_score,
                cpm.semantic_score,
                cpm.entity_score,
                cpm.ensemble_score,
                cpm.verification_status,
                cpm.verified_by,
                cpm.verified_at,
                cpm.match_confidence,
                cpm.matched_entities,
                cpm.is_active,
                cpm.created_at,
                cpm.updated_at,
                cpm.notes
            FROM cross_platform_markets cpm
            LEFT JOIN markets m ON cpm.polymarket_market_id = m.id
            WHERE cpm.id = :match_id
        """)
        
        result = await session.execute(query, {"match_id": str(uuid_obj)})
        row = result.fetchone()
        
        if not row:
            raise HTTPException(status_code=404, detail=f"Match {match_id} not found")
        
        return PlatformMatchResponse(
            id=str(row.id),
            polymarket_market_id=row.polymarket_market_id,
            polymarket_question=row.polymarket_question,
            platform=row.platform,
            platform_market_id=row.platform_market_id,
            platform_ticker=row.platform_ticker,
            keyword_score=row.keyword_score,
            fuzzy_score=row.fuzzy_score,
            semantic_score=row.semantic_score,
            entity_score=row.entity_score,
            ensemble_score=row.ensemble_score,
            verification_status=row.verification_status,
            verified_by=row.verified_by,
            verified_at=row.verified_at,
            match_confidence=row.match_confidence,
            matched_entities=row.matched_entities,
            is_active=row.is_active,
            created_at=row.created_at,
            updated_at=row.updated_at,
            notes=row.notes,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_match_by_id_failed", match_id=match_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to fetch match: {str(e)}")


@router.get("/arbitrage/opportunities", response_model=list[ArbitrageOpportunityResponse])
async def get_arbitrage_opportunities(
    min_differential: float = Query(0.03, ge=0.0, le=1.0, description="Minimum price differential"),
    platform: Optional[str] = Query(None, description="Filter by platform"),
    limit: int = Query(50, ge=1, le=100, description="Maximum results"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get current arbitrage opportunities.
    
    Returns opportunities with price differentials above the threshold.
    """
    filters = ["ABS(cpp.price_differential) >= :min_differential"]
    params = {"min_differential": min_differential, "limit": limit}
    
    if platform:
        filters.append("cpm.platform = :platform")
        params["platform"] = platform
    
    where_clause = " AND ".join(filters)
    
    query = text(f"""
        SELECT
            cpm.id AS cross_platform_market_id,
            cpm.polymarket_market_id,
            cpm.platform,
            cpm.platform_ticker,
            cpp.timestamp,
            cpp.price AS platform_price,
            cpp.price_differential,
            ABS(cpp.price_differential) AS arbitrage_size,
            cpp.volume_24h,
            cpp.liquidity
        FROM cross_platform_markets cpm
        JOIN LATERAL (
            SELECT *
            FROM cross_platform_prices
            WHERE cross_platform_market_id = cpm.id
            ORDER BY timestamp DESC
            LIMIT 1
        ) cpp ON true
        WHERE cpm.verification_status = 'verified'
          AND cpm.is_active = true
          AND cpp.timestamp > NOW() - INTERVAL '1 hour'
          AND {where_clause}
        ORDER BY ABS(cpp.price_differential) DESC
        LIMIT :limit
    """)
    
    try:
        result = await session.execute(query, params)
        rows = result.fetchall()
        
        opportunities = [
            ArbitrageOpportunityResponse(
                cross_platform_market_id=str(row.cross_platform_market_id),
                polymarket_market_id=row.polymarket_market_id,
                platform=row.platform,
                platform_ticker=row.platform_ticker,
                timestamp=row.timestamp,
                platform_price=float(row.platform_price),
                price_differential=float(row.price_differential),
                arbitrage_size=float(row.arbitrage_size),
                volume_24h=float(row.volume_24h) if row.volume_24h else None,
                liquidity=float(row.liquidity) if row.liquidity else None,
            )
            for row in rows
        ]
        
        logger.info("arbitrage_opportunities_fetched", count=len(opportunities))
        return opportunities
        
    except Exception as e:
        logger.error("get_arbitrage_opportunities_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to fetch opportunities: {str(e)}")


@router.post("/matches/{match_id}/deactivate")
async def deactivate_match(
    match_id: str,
    reason: Optional[str] = Query(None, description="Reason for deactivation"),
    session: AsyncSession = Depends(get_session),
):
    """
    Deactivate a market match.
    
    Useful when markets have closed or are no longer relevant for arbitrage.
    """
    try:
        # Validate UUID
        try:
            uuid_obj = UUID(match_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid match_id format")
        
        query = text("""
            UPDATE cross_platform_markets
            SET 
                is_active = false,
                deactivated_at = NOW(),
                deactivation_reason = :reason
            WHERE id = :match_id
            RETURNING id, is_active
        """)
        
        result = await session.execute(
            query,
            {"match_id": str(uuid_obj), "reason": reason}
        )
        await session.commit()
        
        row = result.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Match {match_id} not found")
        
        logger.info("match_deactivated", match_id=match_id, reason=reason)
        
        return {
            "success": True,
            "match_id": match_id,
            "is_active": False,
            "deactivated_at": datetime.now(timezone.utc).isoformat(),
        }
        
    except HTTPException:
        raise
    except Exception as e:
        await session.rollback()
        logger.error("deactivate_match_failed", match_id=match_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to deactivate match: {str(e)}")
