"""Repository for factor weight history persistence."""

from datetime import datetime, timezone
from typing import Optional
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import desc

from ..models import FactorWeightHistoryModel


class WeightHistoryRepository:
    """Repository for persisting factor weight changes."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with database session.

        Args:
            session: SQLAlchemy database session.
        """
        self.session = session

    def create(
        self,
        factor_name: str,
        weight: Decimal,
        version: int,
        category: Optional[str] = None,
        optimization_run_id: Optional[UUID] = None,
        reason: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> FactorWeightHistoryModel:
        """Create factor weight history record.

        Args:
            factor_name: Name of the factor/strategy.
            weight: Weight value.
            version: Version number (monotonically increasing).
            category: Optional market category (NULL for global weights).
            optimization_run_id: Optional UUID grouping weights from same run.
            reason: Why weight was changed.
            metadata: Optional additional context (IC values, metrics, etc.).

        Returns:
            Created weight history model.
        """
        model = FactorWeightHistoryModel(
            factor_name=factor_name,
            weight=weight,
            version=version,
            category=category,
            optimization_run_id=optimization_run_id,
            reason=reason,
            extra_metadata=metadata,
            created_at=datetime.now(timezone.utc),
        )

        self.session.add(model)
        self.session.flush()  # Ensure ID is generated

        return model

    def bulk_create(
        self,
        weight_records: list[dict],
    ) -> list[FactorWeightHistoryModel]:
        """Bulk create weight history records (more efficient for batch updates).

        Args:
            weight_records: List of weight record dicts with keys:
                factor_name, weight, version, category (opt), optimization_run_id (opt),
                reason (opt), metadata (opt).

        Returns:
            List of created weight history models.
        """
        models = [
            FactorWeightHistoryModel(
                factor_name=record["factor_name"],
                weight=record["weight"],
                version=record["version"],
                category=record.get("category"),
                optimization_run_id=record.get("optimization_run_id"),
                reason=record.get("reason"),
                extra_metadata=record.get("metadata"),
                created_at=datetime.now(timezone.utc),
            )
            for record in weight_records
        ]

        self.session.bulk_save_objects(models)
        self.session.flush()

        return models

    def get_weight_history(
        self,
        factor_name: str,
        category: Optional[str] = None,
        limit: int = 100,
    ) -> list[FactorWeightHistoryModel]:
        """Get weight history for a specific factor.

        Args:
            factor_name: Factor name to query.
            category: Optional category filter.
            limit: Maximum number of records to return.

        Returns:
            List of weight history records, most recent first.
        """
        query = self.session.query(FactorWeightHistoryModel).filter(
            FactorWeightHistoryModel.factor_name == factor_name
        )

        if category:
            query = query.filter(FactorWeightHistoryModel.category == category)

        return (
            query.order_by(desc(FactorWeightHistoryModel.created_at))
            .limit(limit)
            .all()
        )

    def get_latest_weights(
        self,
        category: Optional[str] = None,
    ) -> dict[str, Decimal]:
        """Get latest weight for each factor.

        Args:
            category: Optional category filter (NULL for global weights).

        Returns:
            Dictionary mapping factor_name -> latest weight.
        """
        # Get latest version per factor
        subquery = (
            self.session.query(
                FactorWeightHistoryModel.factor_name,
                desc(FactorWeightHistoryModel.version).label("max_version"),
            )
            .group_by(FactorWeightHistoryModel.factor_name)
            .subquery()
        )

        query = self.session.query(FactorWeightHistoryModel).join(
            subquery,
            (FactorWeightHistoryModel.factor_name == subquery.c.factor_name)
            & (FactorWeightHistoryModel.version == subquery.c.max_version),
        )

        if category:
            query = query.filter(FactorWeightHistoryModel.category == category)
        else:
            query = query.filter(FactorWeightHistoryModel.category.is_(None))

        results = query.all()
        return {record.factor_name: record.weight for record in results}

    def get_recent(
        self,
        since: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[FactorWeightHistoryModel]:
        """Get recent weight history across all factors.

        Args:
            since: Optional datetime to filter records after.
            limit: Maximum number of records to return.

        Returns:
            List of weight history records, most recent first.
        """
        query = self.session.query(FactorWeightHistoryModel)

        if since:
            query = query.filter(FactorWeightHistoryModel.created_at >= since)

        return (
            query.order_by(desc(FactorWeightHistoryModel.created_at))
            .limit(limit)
            .all()
        )

    def get_by_optimization_run(
        self,
        optimization_run_id: UUID,
    ) -> list[FactorWeightHistoryModel]:
        """Get all weight changes from a specific optimization run.

        Args:
            optimization_run_id: UUID of the optimization run.

        Returns:
            List of weight history records from that run.
        """
        return (
            self.session.query(FactorWeightHistoryModel)
            .filter(FactorWeightHistoryModel.optimization_run_id == optimization_run_id)
            .order_by(FactorWeightHistoryModel.factor_name)
            .all()
        )
