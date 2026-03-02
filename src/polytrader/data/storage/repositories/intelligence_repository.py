"""
Market Intelligence repositories.

Provides repository classes for market intelligence:
- IntelligenceRepository: Market intelligence CRUD with PostgreSQL upsert
- TradingOpportunityRepository: Trading opportunity tracking
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, TYPE_CHECKING

from sqlalchemy import desc, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.data.intelligence.models import MarketIntelligence, TradingOpportunity
    from polytrader.data.storage.models import MarketIntelligenceModel, TradingOpportunityModel

logger = get_logger(__name__)


class IntelligenceRepository:
    """Repository for market intelligence CRUD operations.

    Uses PostgreSQL ON CONFLICT for efficient upserts, suitable for
    high-frequency updates from the Intelligence Service.
    """

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def upsert_intelligence(self, intel: "MarketIntelligence") -> None:
        """Insert or update market intelligence using PostgreSQL ON CONFLICT.

        This is the primary write method, using PostgreSQL's native upsert
        for atomicity and performance.

        Args:
            intel: MarketIntelligence domain object to persist.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel
        from sqlalchemy import literal_column

        # Extract price_trend value (handle both enum and string)
        price_trend_value = (
            intel.price_trend.value
            if hasattr(intel.price_trend, "value")
            else str(intel.price_trend)
        )

        # Build structural_features with whale/insider data for cross-service persistence.
        # The intelligence service and API service run in separate containers —
        # DB is the only data path between them, so we pack whale_activity and
        # insider_risk into the existing JSONB column (no migration needed).
        sf = dict(intel.structural_features or {})
        if intel.whale_activity:
            wa = intel.whale_activity
            sf["whale_activity"] = {
                "active_whale_count": wa.active_whale_count,
                "total_whale_volume": str(wa.total_whale_volume),
                "net_whale_flow_24h": str(wa.net_whale_flow_24h),
                "whale_direction": wa.whale_direction,
                "top_whale_conviction": wa.top_whale_conviction,
                "timestamp": wa.timestamp.isoformat(),
            }
        if intel.insider_risk:
            ir = intel.insider_risk
            sf["insider_risk"] = {
                "risk_level": ir.risk_level,
                "suspicious_trader_count": ir.suspicious_trader_count,
                "recent_prenews_positioning": ir.recent_prenews_positioning,
                "confidence": ir.confidence,
                "details": ir.details,
                "timestamp": ir.timestamp.isoformat(),
            }

        # Build values - excluding 'metadata' to avoid SQLAlchemy reserved name conflict
        values = {
            "market_id": intel.market_id,
            "quality_score": intel.quality_score,
            "liquidity_score": intel.liquidity_score,
            "efficiency_score": intel.efficiency_score,
            "volatility": intel.volatility,
            "spread": intel.spread,
            "volume_24h": intel.volume_24h,
            "liquidity": intel.liquidity,
            "price_trend": price_trend_value,
            "structural_features": sf,
            "last_updated": datetime.now(timezone.utc),
        }

        stmt = insert(MarketIntelligenceModel).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["market_id"],
            set_={
                "quality_score": stmt.excluded.quality_score,
                "liquidity_score": stmt.excluded.liquidity_score,
                "efficiency_score": stmt.excluded.efficiency_score,
                "volatility": stmt.excluded.volatility,
                "spread": stmt.excluded.spread,
                "volume_24h": stmt.excluded.volume_24h,
                "liquidity": stmt.excluded.liquidity,
                "price_trend": stmt.excluded.price_trend,
                "structural_features": stmt.excluded.structural_features,
                "last_updated": stmt.excluded.last_updated,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        self.session.execute(stmt)

    def get_latest(
        self, market_id: str, max_age_hours: float = 2.0
    ) -> Optional["MarketIntelligenceModel"]:
        """Get latest intelligence for a market if fresh enough.

        Args:
            market_id: Market ID.
            max_age_hours: Maximum age in hours to consider data fresh.

        Returns:
            MarketIntelligenceModel or None if not found or stale.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        return (
            self.session.query(MarketIntelligenceModel)
            .filter(
                MarketIntelligenceModel.market_id == market_id,
                MarketIntelligenceModel.last_updated >= cutoff,
            )
            .first()
        )

    def get_batch(
        self, market_ids: list[str], max_age_hours: float = 2.0
    ) -> dict[str, "MarketIntelligenceModel"]:
        """Batch fetch intelligence for multiple markets.

        Args:
            market_ids: List of market IDs.
            max_age_hours: Maximum age in hours to consider data fresh.

        Returns:
            Dict mapping market_id to MarketIntelligenceModel.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel

        if not market_ids:
            return {}

        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        results = (
            self.session.query(MarketIntelligenceModel)
            .filter(
                MarketIntelligenceModel.market_id.in_(market_ids),
                MarketIntelligenceModel.last_updated >= cutoff,
            )
            .all()
        )
        return {r.market_id: r for r in results}

    def get_high_quality_markets(
        self, min_score: float = 0.7, limit: int = 100
    ) -> list[str]:
        """Get market IDs with high quality scores.

        Args:
            min_score: Minimum quality score threshold.
            limit: Maximum number of markets to return.

        Returns:
            List of market IDs sorted by quality score descending.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel

        results = (
            self.session.query(MarketIntelligenceModel.market_id)
            .filter(MarketIntelligenceModel.quality_score >= min_score)
            .order_by(desc(MarketIntelligenceModel.quality_score))
            .limit(limit)
            .all()
        )
        return [r[0] for r in results]

    def get_by_quality_range(
        self,
        min_score: float = 0.0,
        max_score: float = 1.0,
        limit: int = 100,
    ) -> list["MarketIntelligenceModel"]:
        """Get intelligence records within a quality score range.

        Args:
            min_score: Minimum quality score.
            max_score: Maximum quality score.
            limit: Maximum number to return.

        Returns:
            List of MarketIntelligenceModel sorted by quality descending.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel

        return (
            self.session.query(MarketIntelligenceModel)
            .filter(
                MarketIntelligenceModel.quality_score >= min_score,
                MarketIntelligenceModel.quality_score <= max_score,
            )
            .order_by(desc(MarketIntelligenceModel.quality_score))
            .limit(limit)
            .all()
        )

    def count(self) -> int:
        """Get total count of intelligence records.

        Returns:
            Total count.
        """
        from polytrader.data.storage.models import MarketIntelligenceModel

        return self.session.query(MarketIntelligenceModel).count()


class TradingOpportunityRepository:
    """Repository for trading opportunity operations.

    Stores detected opportunities with expiration tracking for
    time-sensitive signals.
    """

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, opp: "TradingOpportunity") -> "TradingOpportunityModel":
        """Create a new opportunity record.

        Args:
            opp: TradingOpportunity domain object.

        Returns:
            Created TradingOpportunityModel.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        # Extract type value (handle both enum and string)
        type_value = opp.type.value if hasattr(opp.type, "value") else str(opp.type)

        db_opp = TradingOpportunityModel(
            opportunity_id=opp.opportunity_id or str(uuid.uuid4()),
            type=type_value,
            market_id=opp.market_id,
            outcome_id=opp.outcome_id,
            confidence=opp.confidence,
            expected_edge=opp.expected_edge,
            recommended_side=opp.recommended_side,
            current_price=opp.current_price,
            fair_value=opp.fair_value,
            reasons=opp.reasons if opp.reasons else [],
            opp_metadata=opp.metadata if hasattr(opp, "metadata") else {},
            detected_at=opp.detected_at or datetime.now(timezone.utc),
            expires_at=opp.expires_at,
        )
        self.session.add(db_opp)
        self.session.flush()
        return db_opp

    def upsert(self, opp: "TradingOpportunity") -> None:
        """Insert or update an opportunity using PostgreSQL ON CONFLICT.

        Args:
            opp: TradingOpportunity domain object.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        type_value = opp.type.value if hasattr(opp.type, "value") else str(opp.type)

        # Build values - excluding 'metadata' to avoid SQLAlchemy reserved name conflict
        values = {
            "opportunity_id": opp.opportunity_id or str(uuid.uuid4()),
            "type": type_value,
            "market_id": opp.market_id,
            "outcome_id": opp.outcome_id,
            "confidence": opp.confidence,
            "expected_edge": opp.expected_edge,
            "recommended_side": opp.recommended_side,
            "current_price": opp.current_price,
            "fair_value": opp.fair_value,
            "reasons": opp.reasons if opp.reasons else [],
            "detected_at": opp.detected_at or datetime.now(timezone.utc),
            "expires_at": opp.expires_at,
        }

        stmt = insert(TradingOpportunityModel).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["opportunity_id"],
            set_={
                "confidence": stmt.excluded.confidence,
                "expected_edge": stmt.excluded.expected_edge,
                "current_price": stmt.excluded.current_price,
                "fair_value": stmt.excluded.fair_value,
                "reasons": stmt.excluded.reasons,
                "expires_at": stmt.excluded.expires_at,
            },
        )
        self.session.execute(stmt)

    def get_active_opportunities(
        self,
        min_confidence: float = 0.5,
        opportunity_types: Optional[list[str]] = None,
        limit: int = 100,
    ) -> list["TradingOpportunityModel"]:
        """Get active (non-expired) opportunities.

        Args:
            min_confidence: Minimum confidence threshold.
            opportunity_types: Filter by specific types (optional).
            limit: Maximum number to return.

        Returns:
            List of active TradingOpportunityModel sorted by confidence.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        now = datetime.now(timezone.utc)
        query = self.session.query(TradingOpportunityModel).filter(
            TradingOpportunityModel.confidence >= min_confidence,
            or_(
                TradingOpportunityModel.expires_at.is_(None),
                TradingOpportunityModel.expires_at > now,
            ),
        )

        if opportunity_types:
            query = query.filter(TradingOpportunityModel.type.in_(opportunity_types))

        return (
            query.order_by(desc(TradingOpportunityModel.confidence)).limit(limit).all()
        )

    def get_by_market(
        self, market_id: str, include_expired: bool = False
    ) -> list["TradingOpportunityModel"]:
        """Get opportunities for a specific market.

        Args:
            market_id: Market ID.
            include_expired: Whether to include expired opportunities.

        Returns:
            List of opportunities for the market.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        query = self.session.query(TradingOpportunityModel).filter(
            TradingOpportunityModel.market_id == market_id
        )

        if not include_expired:
            now = datetime.now(timezone.utc)
            query = query.filter(
                or_(
                    TradingOpportunityModel.expires_at.is_(None),
                    TradingOpportunityModel.expires_at > now,
                )
            )

        return query.order_by(desc(TradingOpportunityModel.detected_at)).all()

    def cleanup_expired(self, older_than_hours: int = 24) -> int:
        """Delete expired opportunities older than threshold.

        Args:
            older_than_hours: Hours after expiration to delete.

        Returns:
            Number of records deleted.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        cutoff = datetime.now(timezone.utc) - timedelta(hours=older_than_hours)
        deleted = (
            self.session.query(TradingOpportunityModel)
            .filter(
                TradingOpportunityModel.expires_at.isnot(None),
                TradingOpportunityModel.expires_at < cutoff,
            )
            .delete(synchronize_session=False)
        )
        return deleted

    def count(self, active_only: bool = True) -> int:
        """Get count of opportunities.

        Args:
            active_only: Only count non-expired opportunities.

        Returns:
            Count.
        """
        from polytrader.data.storage.models import TradingOpportunityModel

        query = self.session.query(TradingOpportunityModel)

        if active_only:
            now = datetime.now(timezone.utc)
            query = query.filter(
                or_(
                    TradingOpportunityModel.expires_at.is_(None),
                    TradingOpportunityModel.expires_at > now,
                )
            )

        return query.count()
