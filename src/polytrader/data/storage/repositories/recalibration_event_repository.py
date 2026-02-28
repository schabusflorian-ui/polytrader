"""Repository for recalibration event persistence."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import desc

from ..models import RecalibrationEventModel


class RecalibrationEventRepository:
    """Repository for persisting recalibration system events."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with database session.

        Args:
            session: SQLAlchemy database session.
        """
        self.session = session

    def create(
        self,
        event_type: str,
        details: Optional[dict] = None,
        changes_made: Optional[dict] = None,
        success: bool = True,
        error_message: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> RecalibrationEventModel:
        """Create recalibration event record.

        Args:
            event_type: Type of event (ic_check, weight_update, retirement, etc.).
            details: Optional event-specific details.
            changes_made: Optional record of what changed.
            success: Whether event completed successfully.
            error_message: Optional error message if success=False.
            metadata: Optional additional context.

        Returns:
            Created recalibration event model.
        """
        model = RecalibrationEventModel(
            event_type=event_type,
            details=details,
            changes_made=changes_made,
            timestamp=datetime.now(timezone.utc),
            success=success,
            error_message=error_message,
            extra_metadata=metadata,
        )

        self.session.add(model)
        self.session.flush()  # Ensure ID is generated

        return model

    def get_recent(
        self,
        event_type: Optional[str] = None,
        success: Optional[bool] = None,
        limit: int = 100,
    ) -> list[RecalibrationEventModel]:
        """Get recent recalibration events.

        Args:
            event_type: Optional event type filter.
            success: Optional success status filter.
            limit: Maximum number of records to return.

        Returns:
            List of recalibration event records, most recent first.
        """
        query = self.session.query(RecalibrationEventModel)

        if event_type:
            query = query.filter(RecalibrationEventModel.event_type == event_type)

        if success is not None:
            query = query.filter(RecalibrationEventModel.success == success)

        return (
            query.order_by(desc(RecalibrationEventModel.timestamp))
            .limit(limit)
            .all()
        )

    def get_by_date_range(
        self,
        start_date: datetime,
        end_date: datetime,
        event_type: Optional[str] = None,
    ) -> list[RecalibrationEventModel]:
        """Get events within date range.

        Args:
            start_date: Start of date range.
            end_date: End of date range.
            event_type: Optional event type filter.

        Returns:
            List of recalibration event records in date range.
        """
        query = self.session.query(RecalibrationEventModel).filter(
            RecalibrationEventModel.timestamp >= start_date,
            RecalibrationEventModel.timestamp <= end_date,
        )

        if event_type:
            query = query.filter(RecalibrationEventModel.event_type == event_type)

        return query.order_by(desc(RecalibrationEventModel.timestamp)).all()

    def get_event_stats(
        self,
        since: Optional[datetime] = None,
    ) -> dict:
        """Get statistics about recalibration events.

        Args:
            since: Optional datetime to filter events after.

        Returns:
            Dictionary with event statistics (counts by type, success rate, etc.).
        """
        query = self.session.query(RecalibrationEventModel)

        if since:
            query = query.filter(RecalibrationEventModel.timestamp >= since)

        events = query.all()

        # Calculate stats
        total = len(events)
        successful = sum(1 for e in events if e.success)
        failed = total - successful

        # Count by type
        type_counts = {}
        for event in events:
            type_counts[event.event_type] = type_counts.get(event.event_type, 0) + 1

        return {
            "total_events": total,
            "successful": successful,
            "failed": failed,
            "success_rate": successful / total if total > 0 else 0.0,
            "events_by_type": type_counts,
        }

    def get_recent_failures(
        self,
        limit: int = 50,
    ) -> list[RecalibrationEventModel]:
        """Get recent failed events for debugging.

        Args:
            limit: Maximum number of failures to return.

        Returns:
            List of failed recalibration event records, most recent first.
        """
        return (
            self.session.query(RecalibrationEventModel)
            .filter(RecalibrationEventModel.success == False)
            .order_by(desc(RecalibrationEventModel.timestamp))
            .limit(limit)
            .all()
        )
