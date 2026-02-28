"""
Repository for trader analysis operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import desc, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger
from polytrader.data.storage.trader_models import (
    CrossMarketCorrelationModel,
    MarketFlowMetricsModel,
    MarketSuccessMetricsModel,
    TraderMarketActivityModel,
    TraderProfileModel,
    WhaleAlertModel,
)

logger = get_logger(__name__)


class TraderRepository:
    """Repository for trader profile and activity operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def upsert_trader_profile(
        self,
        trader_id: str,
        total_trades: int = 0,
        total_volume: Optional[Decimal] = None,
        win_rate: Optional[float] = None,
        total_pnl: Optional[Decimal] = None,
        trader_tier: Optional[str] = None,
        last_trade_date: Optional[datetime] = None,
        **kwargs
    ) -> TraderProfileModel:
        """Insert or update a trader profile.

        Args:
            trader_id: Trader wallet address or ID
            total_trades: Number of trades
            total_volume: Total trading volume
            win_rate: Win rate (0-1)
            total_pnl: Total P&L
            trader_tier: Trader classification
            last_trade_date: Last trade timestamp
            **kwargs: Additional trader profile fields

        Returns:
            TraderProfileModel: Upserted trader profile
        """
        # Prepare values for insert/update
        values = {
            "trader_id": trader_id,
            "total_trades": total_trades,
            "total_volume_traded": total_volume,  # Map to correct database column name
            "win_rate": win_rate,
            "total_pnl": total_pnl,
            "trader_tier": trader_tier,
            "last_trade_date": last_trade_date or datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        
        # Add any additional fields from kwargs (like quality_score)
        for key, value in kwargs.items():
            if value is not None and hasattr(TraderProfileModel, key):
                values[key] = value
        
        # Use PostgreSQL INSERT ... ON CONFLICT for upsert
        stmt = insert(TraderProfileModel).values(**values)
        
        # On conflict, update the fields
        stmt = stmt.on_conflict_do_update(
            index_elements=["trader_id"],
            set_={
                "total_trades": stmt.excluded.total_trades + TraderProfileModel.total_trades,
                "total_volume_traded": func.coalesce(stmt.excluded.total_volume_traded, Decimal(0)) + func.coalesce(TraderProfileModel.total_volume_traded, Decimal(0)),
                "win_rate": stmt.excluded.win_rate,
                "total_pnl": stmt.excluded.total_pnl,
                "trader_tier": stmt.excluded.trader_tier,
                "last_trade_date": stmt.excluded.last_trade_date,
                "updated_at": stmt.excluded.updated_at,
                "quality_score": stmt.excluded.quality_score,
            }
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        # Fetch and return the updated profile
        return self.get_trader_profile(trader_id)

    def get_trader_profile(self, trader_id: str) -> Optional[TraderProfileModel]:
        """Get trader profile by ID.

        Args:
            trader_id: Trader ID

        Returns:
            TraderProfileModel or None if not found
        """
        return (
            self.session.query(TraderProfileModel)
            .filter(TraderProfileModel.trader_id == trader_id)
            .first()
        )

    def get_top_traders(
        self,
        tier: Optional[str] = None,
        min_trades: int = 0,
        min_quality_score: Optional[float] = None,
        limit: int = 100
    ) -> List[TraderProfileModel]:
        """Get top traders by total volume.

        Args:
            tier: Filter by trader tier ('whale', 'profitable', etc.)
            min_trades: Minimum number of trades
            min_quality_score: Minimum quality score (0.0 to 1.0)
            limit: Maximum number of results

        Returns:
            List of TraderProfileModel
        """
        query = self.session.query(TraderProfileModel).filter(
            TraderProfileModel.total_trades >= min_trades
        )
        
        if tier:
            query = query.filter(TraderProfileModel.trader_tier == tier)
        
        if min_quality_score is not None:
            query = query.filter(TraderProfileModel.quality_score >= min_quality_score)
        
        return (
            query.order_by(desc(TraderProfileModel.total_volume_traded))
            .limit(limit)
            .all()
        )

    def get_profitable_traders(
        self,
        min_win_rate: float = 0.5,
        min_trades: int = 10,
        limit: int = 100
    ) -> List[TraderProfileModel]:
        """Get profitable traders.

        Args:
            min_win_rate: Minimum win rate
            min_trades: Minimum number of trades
            limit: Maximum number of results

        Returns:
            List of TraderProfileModel
        """
        return (
            self.session.query(TraderProfileModel)
            .filter(
                TraderProfileModel.win_rate >= min_win_rate,
                TraderProfileModel.total_trades >= min_trades
            )
            .order_by(desc(TraderProfileModel.total_pnl))
            .limit(limit)
            .all()
        )

    def upsert_trader_market_activity(
        self,
        trader_id: str,
        market_id: str,
        total_trades: int = 0,
        total_volume: Optional[Decimal] = None,
        net_position: Optional[Decimal] = None,
        realized_pnl: Optional[Decimal] = None,
        unrealized_pnl: Optional[Decimal] = None,
        **kwargs
    ) -> TraderMarketActivityModel:
        """Insert or update trader activity for a specific market.

        Args:
            trader_id: Trader ID
            market_id: Market ID
            total_trades: Number of trades in this market
            total_volume: Total trading volume
            net_position: Current net position
            realized_pnl: Realized P&L
            unrealized_pnl: Unrealized P&L
            **kwargs: Additional activity fields

        Returns:
            TraderMarketActivityModel: Upserted activity record
        """
        values = {
            "trader_id": trader_id,
            "market_id": market_id,
            "total_trades": total_trades,
            "total_volume": total_volume,
            "net_position": net_position,
            "realized_pnl": realized_pnl,
            "unrealized_pnl": unrealized_pnl,
            "updated_at": datetime.now(timezone.utc),
        }
        
        # Add any additional fields from kwargs
        for key, value in kwargs.items():
            if hasattr(TraderMarketActivityModel, key):
                values[key] = value
        
        stmt = insert(TraderMarketActivityModel).values(**values)
        
        stmt = stmt.on_conflict_do_update(
            constraint="uq_trader_market",
            set_={
                "total_trades": stmt.excluded.total_trades + TraderMarketActivityModel.total_trades,
                "total_volume": func.coalesce(stmt.excluded.total_volume, Decimal(0)) + func.coalesce(TraderMarketActivityModel.total_volume, Decimal(0)),
                "net_position": stmt.excluded.net_position,
                "realized_pnl": stmt.excluded.realized_pnl,
                "unrealized_pnl": stmt.excluded.unrealized_pnl,
                "updated_at": stmt.excluded.updated_at,
            }
        )
        
        self.session.execute(stmt)
        self.session.flush()
        
        return (
            self.session.query(TraderMarketActivityModel)
            .filter(
                TraderMarketActivityModel.trader_id == trader_id,
                TraderMarketActivityModel.market_id == market_id
            )
            .first()
        )

    def get_trader_markets(self, trader_id: str) -> List[TraderMarketActivityModel]:
        """Get all markets a trader is active in.

        Args:
            trader_id: Trader ID

        Returns:
            List of TraderMarketActivityModel
        """
        return (
            self.session.query(TraderMarketActivityModel)
            .filter(
                TraderMarketActivityModel.trader_id == trader_id,
                TraderMarketActivityModel.is_active == True
            )
            .order_by(desc(TraderMarketActivityModel.total_volume))
            .all()
        )

    def get_market_traders(
        self,
        market_id: str,
        min_volume: Optional[Decimal] = None,
        limit: int = 100
    ) -> List[TraderMarketActivityModel]:
        """Get traders active in a specific market.

        Args:
            market_id: Market ID
            min_volume: Minimum trading volume filter
            limit: Maximum number of results

        Returns:
            List of TraderMarketActivityModel
        """
        query = self.session.query(TraderMarketActivityModel).filter(
            TraderMarketActivityModel.market_id == market_id,
            TraderMarketActivityModel.is_active == True
        )
        
        if min_volume:
            query = query.filter(TraderMarketActivityModel.total_volume >= min_volume)
        
        return (
            query.order_by(desc(TraderMarketActivityModel.total_volume))
            .limit(limit)
            .all()
        )

    def create_whale_alert(
        self,
        trader_id: str,
        market_id: str,
        outcome_id: str,
        alert_type: str,
        trade_size: Decimal,
        trade_price: Decimal,
        **kwargs
    ) -> WhaleAlertModel:
        """Create a whale alert.

        Args:
            trader_id: Trader ID
            market_id: Market ID
            outcome_id: Outcome ID
            alert_type: Type of alert
            trade_size: Size of trade
            trade_price: Price of trade
            **kwargs: Additional alert fields

        Returns:
            WhaleAlertModel: Created alert
        """
        alert = WhaleAlertModel(
            trader_id=trader_id,
            market_id=market_id,
            outcome_id=outcome_id,
            alert_type=alert_type,
            trade_size=trade_size,
            trade_price=trade_price,
            timestamp=datetime.now(timezone.utc),
            **kwargs
        )
        
        self.session.add(alert)
        self.session.flush()
        
        return alert

    def get_recent_whale_alerts(
        self,
        hours: int = 24,
        limit: int = 50,
        unnotified_only: bool = False
    ) -> List[WhaleAlertModel]:
        """Get recent whale alerts.

        Args:
            hours: Only return alerts from last N hours (default: 24)
            limit: Maximum number of results
            unnotified_only: Only return unnotified alerts

        Returns:
            List of WhaleAlertModel
        """
        from datetime import datetime, timedelta
        
        query = self.session.query(WhaleAlertModel)
        
        # Filter by time
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hours)
        query = query.filter(WhaleAlertModel.timestamp >= cutoff_time)
        
        if unnotified_only:
            query = query.filter(WhaleAlertModel.notified == False)
        
        return (
            query.order_by(desc(WhaleAlertModel.timestamp))
            .limit(limit)
            .all()
        )
