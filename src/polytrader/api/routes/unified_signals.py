"""
API routes for unified signals.

Provides REST endpoints to access unified signals, performance metrics, and signal sources.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.signal_monitor import SignalMonitor
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from sqlalchemy import text

logger = get_logger(__name__)

router = APIRouter(prefix="/unified-signals", tags=["unified_signals"])


# Response models
class UnifiedSignalResponse(BaseModel):
    """Response model for unified signal."""
    signal_id: str
    market_id: str
    outcome_id: str
    timestamp: datetime
    direction: str
    strength: float
    confidence: float
    signal_quality: str
    expected_edge: float
    risk_score: float
    primary_reason: str
    supporting_reasons: List[str]
    is_stale: bool
    expires_at: Optional[datetime]


class SignalSourceResponse(BaseModel):
    """Response model for signal source metadata."""
    source_id: str
    name: str
    category: str
    weight: float
    enabled: bool
    reliability: float


class PerformanceResponse(BaseModel):
    """Response model for signal performance."""
    total_signals: int
    win_rate: float
    avg_pnl: float
    avg_edge: float


@router.get("/", response_model=List[UnifiedSignalResponse])
async def get_unified_signals(
    limit: int = Query(10, ge=1, le=100),
    quality: Optional[str] = Query(None, pattern="^(high|medium|low)$"),
    direction: Optional[str] = Query(None, pattern="^(BUY|SELL|NEUTRAL)$"),
    db: Database = Depends(get_database),
) -> List[UnifiedSignalResponse]:
    """Get top-ranked unified signals.
    
    Args:
        limit: Maximum number of signals to return (1-100).
        quality: Filter by quality ('high', 'medium', 'low').
        direction: Filter by direction ('BUY', 'SELL', 'NEUTRAL').
        db: Database dependency.
        
    Returns:
        List of unified signals.
    """
    try:
        async with db.async_session() as session:
            # Build query
            query = """
                SELECT 
                    signal_id, market_id, outcome_id, created_at,
                    direction, strength, confidence, signal_quality,
                    expected_edge, risk_score, primary_reason,
                    supporting_reasons, is_stale, expires_at
                FROM unified_signals
                WHERE 1=1
            """
            params = {}
            
            if quality:
                query += " AND signal_quality = :quality"
                params["quality"] = quality
            
            if direction:
                query += " AND direction = :direction"
                params["direction"] = direction
            
            query += " ORDER BY created_at DESC LIMIT :limit"
            params["limit"] = limit
            
            result = await session.execute(text(query), params)
            rows = result.fetchall()
            
            signals = []
            for row in rows:
                signals.append(UnifiedSignalResponse(
                    signal_id=row[0],
                    market_id=row[1],
                    outcome_id=row[2],
                    timestamp=row[3],
                    direction=row[4],
                    strength=float(row[5]),
                    confidence=float(row[6]),
                    signal_quality=row[7],
                    expected_edge=float(row[8] or 0.0),
                    risk_score=float(row[9] or 0.5),
                    primary_reason=row[10],
                    supporting_reasons=row[11] or [],
                    is_stale=row[12] or False,
                    expires_at=row[13],
                ))
            
            logger.info(
                "unified_signals_retrieved",
                count=len(signals),
                quality=quality,
                direction=direction,
            )
            
            return signals
    
    except Exception as e:
        logger.error("get_unified_signals_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{signal_id}", response_model=UnifiedSignalResponse)
async def get_signal_detail(
    signal_id: str,
    db: Database = Depends(get_database),
) -> UnifiedSignalResponse:
    """Get signal details with full explanation.
    
    Args:
        signal_id: Signal ID.
        db: Database dependency.
        
    Returns:
        Unified signal details.
        
    Raises:
        HTTPException: If signal not found.
    """
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT 
                        signal_id, market_id, outcome_id, created_at,
                        direction, strength, confidence, signal_quality,
                        expected_edge, risk_score, primary_reason,
                        supporting_reasons, is_stale, expires_at
                    FROM unified_signals
                    WHERE signal_id = :signal_id
                """),
                {"signal_id": signal_id}
            )
            
            row = result.fetchone()
            
            if not row:
                raise HTTPException(status_code=404, detail="Signal not found")
            
            return UnifiedSignalResponse(
                signal_id=row[0],
                market_id=row[1],
                outcome_id=row[2],
                timestamp=row[3],
                direction=row[4],
                strength=float(row[5]),
                confidence=float(row[6]),
                signal_quality=row[7],
                expected_edge=float(row[8] or 0.0),
                risk_score=float(row[9] or 0.5),
                primary_reason=row[10],
                supporting_reasons=row[11] or [],
                is_stale=row[12] or False,
                expires_at=row[13],
            )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_signal_detail_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/market/{market_id}", response_model=List[UnifiedSignalResponse])
async def get_market_signals(
    market_id: str,
    limit: int = Query(10, ge=1, le=50),
    db: Database = Depends(get_database),
) -> List[UnifiedSignalResponse]:
    """Get signals for specific market.
    
    Args:
        market_id: Market ID.
        limit: Maximum number of signals (1-50).
        db: Database dependency.
        
    Returns:
        List of signals for the market.
    """
    try:
        async with db.async_session() as session:
            result = await session.execute(
                text("""
                    SELECT 
                        signal_id, market_id, outcome_id, created_at,
                        direction, strength, confidence, signal_quality,
                        expected_edge, risk_score, primary_reason,
                        supporting_reasons, is_stale, expires_at
                    FROM unified_signals
                    WHERE market_id = :market_id
                    ORDER BY created_at DESC
                    LIMIT :limit
                """),
                {"market_id": market_id, "limit": limit}
            )
            
            rows = result.fetchall()
            
            signals = []
            for row in rows:
                signals.append(UnifiedSignalResponse(
                    signal_id=row[0],
                    market_id=row[1],
                    outcome_id=row[2],
                    timestamp=row[3],
                    direction=row[4],
                    strength=float(row[5]),
                    confidence=float(row[6]),
                    signal_quality=row[7],
                    expected_edge=float(row[8] or 0.0),
                    risk_score=float(row[9] or 0.5),
                    primary_reason=row[10],
                    supporting_reasons=row[11] or [],
                    is_stale=row[12] or False,
                    expires_at=row[13],
                ))
            
            return signals
    
    except Exception as e:
        logger.error("get_market_signals_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/performance/summary", response_model=PerformanceResponse)
async def get_signal_performance(
    lookback_days: int = Query(30, ge=1, le=365),
    db: Database = Depends(get_database),
) -> PerformanceResponse:
    """Get signal source performance metrics.
    
    Args:
        lookback_days: Lookback period in days (1-365).
        db: Database dependency.
        
    Returns:
        Performance summary.
    """
    try:
        monitor = SignalMonitor(database=db)
        summary = await monitor.get_performance_summary(lookback_days=lookback_days)
        
        return PerformanceResponse(
            total_signals=summary["total_signals"],
            win_rate=summary["win_rate"],
            avg_pnl=summary["avg_pnl"],
            avg_edge=summary["avg_edge"],
        )
    
    except Exception as e:
        logger.error("get_signal_performance_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/sources", response_model=List[SignalSourceResponse])
async def get_signal_sources() -> List[SignalSourceResponse]:
    """Get all signal sources and their metadata.
    
    Returns:
        List of signal sources.
    """
    try:
        sources = SignalRegistry.get_enabled_sources()
        
        return [
            SignalSourceResponse(
                source_id=source.source_id,
                name=source.name,
                category=source.category,
                weight=source.weight,
                enabled=source.enabled,
                reliability=source.reliability,
            )
            for source in sources.values()
        ]
    
    except Exception as e:
        logger.error("get_signal_sources_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))
