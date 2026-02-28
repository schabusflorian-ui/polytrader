"""System State Repository for persistent system flags and configuration."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Column, String, Text, TIMESTAMP, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from polytrader.data.storage.models import Base
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SystemStateModel(Base):
    """System state model for persistent flags."""

    __tablename__ = "system_state"

    key = Column(String(255), primary_key=True)
    value = Column(Text, nullable=False)
    value_type = Column(String(50), default="string")
    description = Column(Text)
    updated_at = Column(TIMESTAMP, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    updated_by = Column(String(255))
    extra_metadata = Column("metadata", JSONB, default=dict)  # Use "metadata" as DB column name


class SystemStateRepository:
    """Repository for managing system state."""

    def __init__(self, session: Session):
        """Initialize repository.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, key: str) -> Optional[str]:
        """Get system state value by key.

        Args:
            key: State key.

        Returns:
            State value as string, or None if not found.
        """
        stmt = select(SystemStateModel).where(SystemStateModel.key == key)
        result = self.session.execute(stmt)
        model = result.scalar_one_or_none()
        return model.value if model else None

    def get_bool(self, key: str, default: bool = False) -> bool:
        """Get boolean system state.

        Args:
            key: State key.
            default: Default value if key not found.

        Returns:
            Boolean value.
        """
        value = self.get(key)
        if value is None:
            return default
        return value.lower() in ("true", "1", "yes", "on")

    def set(
        self,
        key: str,
        value: str,
        value_type: str = "string",
        description: Optional[str] = None,
        updated_by: str = "system",
        metadata: Optional[dict] = None,
    ) -> None:
        """Set system state value.

        Args:
            key: State key.
            value: State value.
            value_type: Value type (string, boolean, integer, etc.).
            description: Optional description.
            updated_by: Who/what updated this value.
            metadata: Optional metadata.
        """
        stmt = (
            update(SystemStateModel)
            .where(SystemStateModel.key == key)
            .values(
                value=value,
                value_type=value_type,
                description=description,
                updated_at=datetime.now(timezone.utc),
                updated_by=updated_by,
                extra_metadata=metadata or {},
            )
        )
        result = self.session.execute(stmt)

        # If no row was updated, insert new row
        if result.rowcount == 0:
            model = SystemStateModel(
                key=key,
                value=value,
                value_type=value_type,
                description=description,
                updated_at=datetime.now(timezone.utc),
                updated_by=updated_by,
                extra_metadata=metadata or {},
            )
            self.session.add(model)

        self.session.commit()

    def set_bool(self, key: str, value: bool, updated_by: str = "system", metadata: Optional[dict] = None) -> None:
        """Set boolean system state.

        Args:
            key: State key.
            value: Boolean value.
            updated_by: Who/what updated this value.
            metadata: Optional metadata.
        """
        self.set(
            key=key,
            value="true" if value else "false",
            value_type="boolean",
            updated_by=updated_by,
            metadata=metadata,
        )

    def delete(self, key: str) -> None:
        """Delete system state.

        Args:
            key: State key.
        """
        stmt = select(SystemStateModel).where(SystemStateModel.key == key)
        result = self.session.execute(stmt)
        model = result.scalar_one_or_none()
        if model:
            self.session.delete(model)
            self.session.commit()
