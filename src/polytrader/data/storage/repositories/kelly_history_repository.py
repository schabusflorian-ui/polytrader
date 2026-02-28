"""Repository for Kelly bet sizing history persistence."""

from datetime import datetime, timezone
from typing import Optional
from decimal import Decimal

from sqlalchemy.orm import Session
from sqlalchemy import desc

from ..models import KellyBetSizingHistoryModel


class KellyBetSizingHistoryRepository:
    """Repository for persisting Kelly bet sizing calculations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with database session.

        Args:
            session: SQLAlchemy database session.
        """
        self.session = session

    def create(
        self,
        bet_id: str,
        market_id: str,
        outcome_id: str,
        raw_probability: Decimal,
        calibrated_probability: Decimal,
        uncertainty: Decimal,
        strategy_confidence: Decimal,
        entry_price: Decimal,
        account_equity: Decimal,
        kelly_fraction_full: Decimal,
        kelly_fraction_scaled: Decimal,
        kelly_fraction_final: Decimal,
        recommended_size: Decimal,
        calculation_method: str,
        risk_metrics: Optional[dict] = None,
        warnings: Optional[dict] = None,
        calibration_method: Optional[str] = None,
    ) -> KellyBetSizingHistoryModel:
        """Create Kelly sizing history record.

        Args:
            bet_id: Unique identifier for this bet (market_id + outcome_id).
            market_id: Market identifier.
            outcome_id: Outcome identifier.
            raw_probability: Uncalibrated probability from signal.
            calibrated_probability: Calibrated probability after adjustment.
            uncertainty: Probability uncertainty estimate.
            strategy_confidence: Strategy confidence score.
            entry_price: Current market price.
            account_equity: Account equity at time of calculation.
            kelly_fraction_full: Full Kelly fraction (before scaling).
            kelly_fraction_scaled: Scaled Kelly fraction (after fractional Kelly).
            kelly_fraction_final: Final Kelly fraction (after all adjustments).
            recommended_size: Recommended position size in dollars.
            calculation_method: Method used for Kelly calculation.
            risk_metrics: Optional risk metrics (JSONB).
            warnings: Optional warnings generated during calculation (JSONB).
            calibration_method: Optional calibration method used.

        Returns:
            Created Kelly history model.
        """
        model = KellyBetSizingHistoryModel(
            bet_id=bet_id,
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            raw_probability=raw_probability,
            calibrated_probability=calibrated_probability,
            uncertainty=uncertainty,
            strategy_confidence=strategy_confidence,
            entry_price=entry_price,
            account_equity=account_equity,
            kelly_fraction_full=kelly_fraction_full,
            kelly_fraction_scaled=kelly_fraction_scaled,
            kelly_fraction_final=kelly_fraction_final,
            recommended_size=recommended_size,
            calculation_method=calculation_method,
            risk_metrics=risk_metrics,
            warnings=warnings,
            calibration_method=calibration_method,
        )

        self.session.add(model)
        self.session.flush()  # Ensure ID is generated

        return model

    def get_recent_for_bet(
        self,
        bet_id: str,
        limit: int = 50,
    ) -> list[KellyBetSizingHistoryModel]:
        """Get recent Kelly calculations for a specific bet.

        Args:
            bet_id: Bet identifier (market_id + outcome_id).
            limit: Maximum number of records to return.

        Returns:
            List of Kelly history records, most recent first.
        """
        return (
            self.session.query(KellyBetSizingHistoryModel)
            .filter(KellyBetSizingHistoryModel.bet_id == bet_id)
            .order_by(desc(KellyBetSizingHistoryModel.timestamp))
            .limit(limit)
            .all()
        )

    def get_recent_for_market(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[KellyBetSizingHistoryModel]:
        """Get recent Kelly calculations for market/outcome.

        Args:
            market_id: Market identifier.
            outcome_id: Optional outcome identifier (if None, all outcomes).
            limit: Maximum number of records to return.

        Returns:
            List of Kelly history records, most recent first.
        """
        query = self.session.query(KellyBetSizingHistoryModel).filter(
            KellyBetSizingHistoryModel.market_id == market_id
        )

        if outcome_id:
            query = query.filter(KellyBetSizingHistoryModel.outcome_id == outcome_id)

        return (
            query.order_by(desc(KellyBetSizingHistoryModel.timestamp))
            .limit(limit)
            .all()
        )

    def get_recent(
        self,
        since: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[KellyBetSizingHistoryModel]:
        """Get recent Kelly calculations across all bets.

        Args:
            since: Optional datetime to filter records after.
            limit: Maximum number of records to return.

        Returns:
            List of Kelly history records, most recent first.
        """
        query = self.session.query(KellyBetSizingHistoryModel)

        if since:
            query = query.filter(KellyBetSizingHistoryModel.timestamp >= since)

        return (
            query.order_by(desc(KellyBetSizingHistoryModel.timestamp))
            .limit(limit)
            .all()
        )
