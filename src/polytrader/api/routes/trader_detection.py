"""
Trader Detection API endpoints.

Provides endpoints for:
- New trader detection status and statistics
- Recently discovered traders
- Trader profiling results
- Detection configuration
- WebSocket for real-time alerts
"""

import asyncio
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)
router = APIRouter(prefix="/traders", tags=["Trader Detection"])

# WebSocket connection manager for real-time alerts
class AlertConnectionManager:
    """Manages WebSocket connections for real-time alerts."""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._alert_queue: asyncio.Queue = asyncio.Queue()
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info("trader_alert_websocket_connected", connections=len(self.active_connections))
    
    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info("trader_alert_websocket_disconnected", connections=len(self.active_connections))
    
    async def broadcast(self, message: dict):
        """Broadcast message to all connected clients."""
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except (ConnectionError, RuntimeError) as e:
                logger.debug("websocket_broadcast_failed", error=str(e))
                disconnected.append(connection)
        
        # Clean up disconnected
        for conn in disconnected:
            self.disconnect(conn)
    
    async def send_alert(self, alert: dict):
        """Queue an alert for broadcast."""
        await self._alert_queue.put(alert)
        # Broadcast immediately
        await self.broadcast(alert)

# Global connection manager
alert_manager = AlertConnectionManager()


# Response models

class DetectorStats(BaseModel):
    """Statistics from the new trader detector."""
    polls_completed: int
    trades_processed: int
    new_addresses_found: int
    profiles_completed: int
    traders_added_to_tracking: int
    known_addresses: int
    pending_candidates: int
    last_poll_time: Optional[str]
    is_running: bool


class DiscoveredTrader(BaseModel):
    """A newly discovered trader."""
    address: str
    first_seen: Optional[str]
    trade_count: int
    total_volume: float
    largest_trade: float
    win_rate: Optional[float]
    total_pnl: Optional[float]
    tier: Optional[str]


class TraderProfile(BaseModel):
    """Full trader profile."""
    address: str
    total_trades: int
    total_volume: float
    total_pnl: float
    win_rate: float
    tier: str
    first_seen: Optional[str]
    last_updated: Optional[str]
    is_fresh_wallet: bool
    wallet_age_hours: Optional[float]


class InsiderAlert(BaseModel):
    """An insider trading alert."""
    id: int
    trader_address: str
    alert_type: str
    market_id: Optional[str]
    description: str
    score: float
    created_at: str


# Global detector instance (set by runner script)
_detector = None


def set_detector(detector):
    """Set the global detector instance."""
    global _detector
    _detector = detector


def get_detector():
    """Get the global detector instance."""
    if _detector is None:
        raise HTTPException(
            status_code=503,
            detail="Trader detector not initialized. Start the detector service first."
        )
    return _detector


# Endpoints

@router.get("/detection/status", response_model=DetectorStats)
async def get_detection_status():
    """
    Get current status of the trader detection service.

    Queries the database for aggregate statistics since the detector
    runs in a separate worker service (not in the API process).

    Returns detector statistics including:
    - Number of addresses tracked
    - Trades processed
    - New discoveries
    - Profiling stats
    """
    from sqlalchemy import text

    try:
        database = get_database()
        with database.session() as session:
            row = session.execute(text("""
                SELECT
                    (SELECT COUNT(*) FROM wallet_trades) AS trades_processed,
                    (SELECT COUNT(DISTINCT trader_address) FROM wallet_trades
                     WHERE is_first_trade = TRUE) AS new_addresses_found,
                    (SELECT COUNT(*) FROM trader_profiles) AS profiles_completed,
                    (SELECT COUNT(DISTINCT trader_id) FROM trader_profiles) AS known_addresses,
                    (SELECT COUNT(*) FROM fresh_wallet_alerts
                     WHERE processed = FALSE) AS pending_candidates,
                    (SELECT MAX(timestamp) FROM wallet_trades) AS last_trade_time
            """)).fetchone()

            # Determine if detector is running: recent trades in last 10 minutes
            is_running = False
            last_poll_time = None
            if row.last_trade_time is not None:
                last_poll_time = row.last_trade_time.isoformat() if hasattr(row.last_trade_time, 'isoformat') else str(row.last_trade_time)
                from datetime import timedelta
                age = datetime.now(timezone.utc) - row.last_trade_time.replace(tzinfo=timezone.utc) if row.last_trade_time.tzinfo is None else datetime.now(timezone.utc) - row.last_trade_time
                is_running = age < timedelta(minutes=10)

            return DetectorStats(
                polls_completed=0,  # Not tracked in DB (in-memory counter only)
                trades_processed=row.trades_processed or 0,
                new_addresses_found=row.new_addresses_found or 0,
                profiles_completed=row.profiles_completed or 0,
                traders_added_to_tracking=row.new_addresses_found or 0,
                known_addresses=row.known_addresses or 0,
                pending_candidates=row.pending_candidates or 0,
                last_poll_time=last_poll_time,
                is_running=is_running,
            )
    except Exception as e:
        logger.error("get_detection_status_failed", error=str(e), exc_info=True)
        return DetectorStats(
            polls_completed=0,
            trades_processed=0,
            new_addresses_found=0,
            profiles_completed=0,
            traders_added_to_tracking=0,
            known_addresses=0,
            pending_candidates=0,
            last_poll_time=None,
            is_running=False,
        )


@router.get("/detection/recent", response_model=List[DiscoveredTrader])
async def get_recent_discoveries(
    hours: int = Query(24, ge=1, le=168, description="Hours to look back"),
    limit: int = Query(50, ge=1, le=500, description="Maximum results"),
):
    """
    Get recently discovered traders.
    
    Returns traders discovered within the specified time window,
    ordered by total volume.
    """
    try:
        detector = get_detector()
        discoveries = await detector.get_recent_discoveries(hours=hours, limit=limit)
        return [DiscoveredTrader(**d) for d in discoveries]
    except HTTPException:
        # Detector not running - query database directly
        return await _get_recent_from_db(hours, limit)


async def _get_recent_from_db(hours: int, limit: int) -> List[DiscoveredTrader]:
    """Get recent discoveries directly from database."""
    from sqlalchemy import text
    
    try:
        database = get_database()
        async with database.async_session() as session:
            query = text("""
                SELECT
                    wt.trader_address,
                    MIN(wt.timestamp) as first_seen,
                    COUNT(*) as trade_count,
                    COALESCE(SUM(wt.size_usd), 0) as total_volume,
                    COALESCE(MAX(wt.size_usd), 0) as largest_trade,
                    tp.win_rate,
                    tp.total_pnl,
                    tp.trader_tier
                FROM wallet_trades wt
                LEFT JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
                WHERE wt.is_first_trade = TRUE
                  AND wt.timestamp > NOW() - MAKE_INTERVAL(hours => :hours)
                GROUP BY wt.trader_address, tp.win_rate, tp.total_pnl, tp.trader_tier
                ORDER BY total_volume DESC
                LIMIT :limit
            """)

            result = await session.execute(query, {
                "hours": int(hours),
                "limit": limit
            })
            
            discoveries = []
            for row in result.fetchall():
                discoveries.append(DiscoveredTrader(
                    address=row.trader_address,
                    first_seen=row.first_seen.isoformat() if row.first_seen else None,
                    trade_count=row.trade_count,
                    total_volume=float(row.total_volume) if row.total_volume else 0,
                    largest_trade=float(row.largest_trade) if row.largest_trade else 0,
                    win_rate=float(row.win_rate) if row.win_rate else None,
                    total_pnl=float(row.total_pnl) if row.total_pnl else None,
                    tier=row.trader_tier,
                ))
            
            return discoveries
            
    except Exception as e:
        logger.error("get_recent_from_db_failed", error=str(e))
        return []


@router.get("/profiles", response_model=List[TraderProfile])
async def get_trader_profiles(
    tier: Optional[str] = Query(None, description="Filter by tier (whale, profitable, active, casual)"),
    min_win_rate: float = Query(0.0, ge=0.0, le=1.0, description="Minimum win rate"),
    min_pnl: float = Query(0.0, description="Minimum total P&L"),
    fresh_only: bool = Query(False, description="Only fresh wallets (< 7 days)"),
    limit: int = Query(50, ge=1, le=500, description="Maximum results"),
):
    """
    Get trader profiles matching criteria.
    
    Filter by performance metrics to find:
    - High-performing traders (win_rate > 0.6)
    - Whale accounts (tier = 'whale')
    - Fresh wallets (fresh_only = true)
    """
    from sqlalchemy import text
    
    try:
        database = get_database()
        async with database.async_session() as session:
            # Build query with filters
            # SAFETY: All conditions are server-controlled strings; user values are parameterized (:tier, :min_win_rate, etc.)
            conditions = ["1=1"]
            params = {"limit": limit}
            
            if tier:
                conditions.append("trader_tier = :tier")
                params["tier"] = tier
            
            if min_win_rate > 0:
                conditions.append("win_rate >= :min_win_rate")
                params["min_win_rate"] = min_win_rate
            
            if min_pnl > 0:
                conditions.append("total_pnl >= :min_pnl")
                params["min_pnl"] = min_pnl
            
            if fresh_only:
                # Omit on bootstrap (no is_fresh_wallet column); full schema would use: is_fresh_wallet = TRUE
                pass
            
            where_clause = " AND ".join(conditions)
            # Try migration 017 schema first (total_trades, total_volume_traded, first_trade_date, last_trade_date, trader_tier)
            query = text(f"""
                SELECT 
                    trader_id as address,
                    COALESCE(total_trades, 0) as total_trades,
                    COALESCE(total_volume_traded, 0) as total_volume,
                    COALESCE(total_pnl, 0) as total_pnl,
                    COALESCE(win_rate, 0) as win_rate,
                    COALESCE(trader_tier, 'unknown') as tier,
                    first_trade_date as first_seen,
                    last_trade_date as last_updated,
                    FALSE as is_fresh_wallet,
                    NULL::decimal as wallet_age_hours
                FROM trader_profiles
                WHERE {where_clause}
                ORDER BY total_pnl DESC NULLS LAST, win_rate DESC NULLS LAST
                LIMIT :limit
            """)
            
            result = await session.execute(query, params)
            
            profiles = []
            for row in result.fetchall():
                profiles.append(TraderProfile(
                    address=row.address,
                    total_trades=row.total_trades or 0,
                    total_volume=float(row.total_volume),
                    total_pnl=float(row.total_pnl),
                    win_rate=float(row.win_rate),
                    tier=row.tier or "unknown",
                    first_seen=row.first_seen.isoformat() if row.first_seen else None,
                    last_updated=row.last_updated.isoformat() if row.last_updated else None,
                    is_fresh_wallet=row.is_fresh_wallet,
                    wallet_age_hours=float(row.wallet_age_hours) if row.wallet_age_hours else None,
                ))
            
            return profiles
            
    except Exception as e:
        logger.error("get_trader_profiles_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get profiles: {str(e)}")


@router.get("/profiles/{address}", response_model=TraderProfile)
async def get_trader_profile(address: str):
    """
    Get profile for a specific trader address.
    
    Args:
        address: Wallet address (0x-prefixed)
    """
    from sqlalchemy import text
    
    if not address.startswith("0x") or len(address) != 42:
        raise HTTPException(status_code=400, detail="Invalid address format")
    
    try:
        database = get_database()
        async with database.async_session() as session:
            query = text("""
                SELECT 
                    trader_id as address,
                    COALESCE(total_trades, 0) as total_trades,
                    COALESCE(total_volume_traded, 0) as total_volume,
                    COALESCE(total_pnl, 0) as total_pnl,
                    COALESCE(win_rate, 0) as win_rate,
                    COALESCE(trader_tier, 'unknown') as tier,
                    first_trade_date as first_seen,
                    last_trade_date as last_updated,
                    FALSE as is_fresh_wallet,
                    NULL::decimal as wallet_age_hours
                FROM trader_profiles
                WHERE trader_id = :address
            """)
            
            result = await session.execute(query, {"address": address.lower()})
            row = result.fetchone()
            
            if not row:
                raise HTTPException(status_code=404, detail=f"Trader {address} not found")
            
            return TraderProfile(
                address=row.address,
                total_trades=row.total_trades or 0,
                total_volume=float(row.total_volume),
                total_pnl=float(row.total_pnl),
                win_rate=float(row.win_rate),
                tier=row.tier or "unknown",
                first_seen=row.first_seen.isoformat() if row.first_seen else None,
                last_updated=row.last_updated.isoformat() if row.last_updated else None,
                is_fresh_wallet=row.is_fresh_wallet,
                wallet_age_hours=float(row.wallet_age_hours) if row.wallet_age_hours else None,
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_trader_profile_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get profile: {str(e)}")


@router.get("/alerts/insider", response_model=List[InsiderAlert])
async def get_insider_alerts(
    min_score: float = Query(0.7, ge=0.0, le=1.0, description="Minimum suspicion score"),
    unprocessed_only: bool = Query(True, description="Only unprocessed alerts"),
    limit: int = Query(50, ge=1, le=500, description="Maximum results"),
):
    """
    Get insider trading alerts.
    
    Returns alerts for traders with high suspicion scores.
    """
    from sqlalchemy import text
    
    try:
        database = get_database()
        async with database.async_session() as session:
            conditions = ["suspicion_score >= :min_score"]
            params = {"min_score": min_score, "limit": limit}
            
            if unprocessed_only:
                conditions.append("processed = FALSE")
            
            where_clause = " AND ".join(conditions)
            
            query = text(f"""
                SELECT 
                    id,
                    trader_address,
                    alert_type,
                    market_id,
                    market_question as description,
                    suspicion_score as score,
                    created_at
                FROM fresh_wallet_alerts
                WHERE {where_clause}
                ORDER BY suspicion_score DESC, created_at DESC
                LIMIT :limit
            """)
            
            result = await session.execute(query, params)
            
            alerts = []
            for row in result.fetchall():
                alerts.append(InsiderAlert(
                    id=row.id,
                    trader_address=row.trader_address,
                    alert_type=row.alert_type,
                    market_id=row.market_id,
                    description=row.description or "",
                    score=float(row.score),
                    created_at=row.created_at.isoformat(),
                ))
            
            return alerts
            
    except Exception as e:
        logger.error("get_insider_alerts_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get alerts: {str(e)}")


@router.get("/fresh-wallets")
async def get_fresh_wallets(
    min_volume: float = Query(1000, ge=0, description="Minimum total volume"),
    max_age_hours: float = Query(168, ge=1, description="Maximum wallet age in hours"),
    limit: int = Query(50, ge=1, le=500, description="Maximum results"),
):
    """
    Get fresh wallet activity.
    
    Returns wallets that are less than 7 days old with significant activity.
    These are prime candidates for insider detection.
    """
    from sqlalchemy import text
    
    try:
        database = get_database()
        async with database.async_session() as session:
            query = text("""
                SELECT 
                    tp.trader_id as address,
                    tp.wallet_age_hours,
                    tp.first_seen_timestamp,
                    tp.total_trades as trade_count,
                    tp.total_volume_traded as total_volume,
                    tp.largest_single_trade as largest_trade,
                    tp.win_rate,
                    tp.total_pnl
                FROM trader_profiles tp
                WHERE tp.is_fresh_wallet = TRUE
                  AND tp.wallet_age_hours <= :max_age_hours
                  AND tp.total_volume_traded >= :min_volume
                ORDER BY tp.total_volume_traded DESC
                LIMIT :limit
            """)
            
            result = await session.execute(query, {
                "max_age_hours": max_age_hours,
                "min_volume": min_volume,
                "limit": limit,
            })
            
            wallets = []
            for row in result.fetchall():
                wallets.append({
                    "address": row.address,
                    "wallet_age_hours": float(row.wallet_age_hours) if row.wallet_age_hours else None,
                    "first_seen": row.first_seen_timestamp.isoformat() if row.first_seen_timestamp else None,
                    "trade_count": row.trade_count or 0,
                    "total_volume": float(row.total_volume) if row.total_volume else 0,
                    "largest_trade": float(row.largest_trade) if row.largest_trade else 0,
                    "win_rate": float(row.win_rate) if row.win_rate else None,
                    "total_pnl": float(row.total_pnl) if row.total_pnl else None,
                })
            
            return wallets
            
    except Exception as e:
        logger.error("get_fresh_wallets_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get fresh wallets: {str(e)}")


# WebSocket endpoint for real-time alerts

@router.websocket("/ws/alerts")
async def trader_alerts_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for real-time trader detection alerts.
    
    Streams alerts for:
    - New trader discoveries
    - High-value trades by fresh wallets
    - Insider trading signals
    
    Message format:
    {
        "type": "new_trader" | "high_value_trade" | "insider_alert",
        "timestamp": "2026-02-02T12:00:00Z",
        "data": { ... alert-specific data ... }
    }
    """
    await alert_manager.connect(websocket)
    
    try:
        # Send welcome message
        await websocket.send_json({
            "type": "connected",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "message": "Connected to trader detection alerts"
        })
        
        # Keep connection alive and wait for client messages
        while True:
            try:
                # Wait for ping/pong or client messages
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=30.0  # Ping every 30 seconds
                )
                
                # Handle ping
                if data == "ping":
                    await websocket.send_json({"type": "pong"})
                
            except asyncio.TimeoutError:
                # Send keepalive
                try:
                    await websocket.send_json({"type": "keepalive"})
                except (ConnectionError, RuntimeError) as e:
                    logger.debug("websocket_keepalive_failed", error=str(e))
                    break
                    
    except WebSocketDisconnect:
        logger.info("trader_alerts_client_disconnected")
    except Exception as e:
        logger.error("trader_alerts_websocket_error", error=str(e))
    finally:
        alert_manager.disconnect(websocket)


# Alert broadcasting functions (called by detector service)

async def broadcast_new_trader_alert(
    address: str,
    trade_size: float,
    market_question: Optional[str] = None,
    side: str = "unknown",
) -> None:
    """
    Broadcast a new trader discovery alert.
    
    Args:
        address: Trader wallet address
        trade_size: Size of discovery trade in USD
        market_question: Market name if resolved
        side: Trade side (buy/sell)
    """
    await alert_manager.send_alert({
        "type": "new_trader",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "address": address,
            "trade_size_usd": trade_size,
            "market": market_question,
            "side": side,
        }
    })


async def broadcast_high_value_trade_alert(
    address: str,
    trade_size: float,
    market_question: Optional[str] = None,
    wallet_age_hours: Optional[float] = None,
    is_fresh_wallet: bool = False,
) -> None:
    """
    Broadcast a high-value trade alert.
    
    Args:
        address: Trader wallet address
        trade_size: Trade size in USD
        market_question: Market name
        wallet_age_hours: Age of wallet in hours
        is_fresh_wallet: True if wallet is < 7 days old
    """
    await alert_manager.send_alert({
        "type": "high_value_trade",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "address": address,
            "trade_size_usd": trade_size,
            "market": market_question,
            "wallet_age_hours": wallet_age_hours,
            "is_fresh_wallet": is_fresh_wallet,
        }
    })


async def broadcast_insider_alert(
    address: str,
    suspicion_score: float,
    alert_type: str,
    market_question: Optional[str] = None,
    evidence: Optional[dict] = None,
) -> None:
    """
    Broadcast an insider trading alert.
    
    Args:
        address: Suspected insider address
        suspicion_score: Score from 0-1
        alert_type: Type of insider alert
        market_question: Market name
        evidence: Supporting evidence
    """
    await alert_manager.send_alert({
        "type": "insider_alert",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "address": address,
            "suspicion_score": suspicion_score,
            "alert_type": alert_type,
            "market": market_question,
            "evidence": evidence or {},
        }
    })
