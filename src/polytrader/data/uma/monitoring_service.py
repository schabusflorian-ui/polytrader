"""UMA Monitoring Service.

Background service that periodically fetches UMA disputes and updates the database.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.uma.uma_repositories import (
    ResolutionRiskRepository,
    UMADisputeRepository,
    UMAVoterRepository,
)
from polytrader.data.uma.data_provider import DisputeDataProvider
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import UMADispute, UMAVoter

logger = get_logger(__name__)


class UMAMonitoringService:
    """Background service for monitoring UMA disputes.

    Periodically fetches:
    - Active disputes from Optimistic Oracle
    - Vote data from Snapshot
    - Voter profiles and balances
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        data_provider: Optional[DisputeDataProvider] = None,
        update_interval_seconds: int = 60,
    ):
        """Initialize UMA monitoring service.

        Args:
            database: Database instance.
            data_provider: Dispute data provider.
            update_interval_seconds: Update interval in seconds.
        """
        self.database = database or get_database()
        self.data_provider = data_provider or DisputeDataProvider()
        self.update_interval = update_interval_seconds

        self.running = False
        self._task: Optional[asyncio.Task] = None

        # Shared dispute monitor instance (singleton pattern)
        self.dispute_monitor = DisputeMonitor()

        logger.info("uma_monitoring_service_initialized", update_interval=update_interval_seconds)

    async def start(self) -> None:
        """Start the monitoring service."""
        if self.running:
            logger.warning("uma_monitoring_service_already_running")
            return

        self.running = True
        logger.info("uma_monitoring_service_starting")

        # Load existing data from database
        await self._load_from_database()

        # Start monitoring loop
        self._task = asyncio.create_task(self._monitoring_loop())

        logger.info("uma_monitoring_service_started")

    async def stop(self) -> None:
        """Stop the monitoring service."""
        if not self.running:
            return

        self.running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("uma_monitoring_service_stopped")

    async def _monitoring_loop(self) -> None:
        """Main monitoring loop."""
        while self.running:
            try:
                await self._update_disputes()
                await self._update_voters()
            except Exception as e:
                logger.error("uma_monitoring_update_failed", error=str(e), exc_info=True)

            # Sleep for update interval
            await asyncio.sleep(self.update_interval)

    async def _load_from_database(self) -> None:
        """Load existing disputes and voters from database."""
        try:
            with self.database.session() as session:
                dispute_repo = UMADisputeRepository(session)
                voter_repo = UMAVoterRepository(session)

                # Load active disputes
                db_disputes = dispute_repo.get_active_disputes()
                for db_dispute in db_disputes:
                    dispute = self._db_to_domain_dispute(db_dispute)
                    self.dispute_monitor.add_dispute(dispute)

                # Load voters
                db_voters = voter_repo.get_whale_voters(min_voting_power=0.01)
                for db_voter in db_voters:
                    voter = self._db_to_domain_voter(db_voter)
                    self.dispute_monitor.register_voter(voter)

                logger.info(
                    "uma_data_loaded_from_db",
                    disputes=len(db_disputes),
                    voters=len(db_voters),
                )

        except Exception as e:
            logger.error("uma_load_from_db_failed", error=str(e), exc_info=True)

    async def _update_disputes(self) -> None:
        """Fetch and update disputes."""
        try:
            # Fetch active disputes from UMA
            disputes = await self.data_provider.fetch_active_disputes()

            with self.database.session() as session:
                dispute_repo = UMADisputeRepository(session)

                for dispute in disputes:
                    # Check if dispute exists in database
                    existing = dispute_repo.get(dispute.dispute_id)

                    if existing:
                        # Update existing dispute
                        dispute_repo.update(dispute)
                        self.dispute_monitor.update_dispute(
                            dispute.dispute_id,
                            votes_for=dispute.total_votes_for,
                            votes_against=dispute.total_votes_against,
                            status=dispute.status,
                            final_outcome=dispute.final_outcome,
                        )
                        logger.debug("uma_dispute_updated", dispute_id=dispute.dispute_id)
                    else:
                        # Create new dispute
                        dispute_repo.create(dispute)
                        self.dispute_monitor.add_dispute(dispute)
                        logger.info("uma_new_dispute_detected", dispute_id=dispute.dispute_id, market_id=dispute.market_id)

                session.commit()

            # Fetch vote data for active disputes
            active_disputes = self.dispute_monitor.get_active_disputes()
            for dispute in active_disputes:
                try:
                    vote_data = await self.data_provider.fetch_dispute_votes(dispute.dispute_id)

                    # Update dispute with vote counts
                    with self.database.session() as session:
                        dispute_repo = UMADisputeRepository(session)
                        
                        # Update votes in domain model
                        updated_dispute = UMADispute(
                            dispute_id=dispute.dispute_id,
                            market_id=dispute.market_id,
                            disputed_at=dispute.disputed_at,
                            disputer_address=dispute.disputer_address,
                            original_outcome=dispute.original_outcome,
                            disputed_outcome=dispute.disputed_outcome,
                            bond_amount=dispute.bond_amount,
                            status=dispute.status,
                            voting_ends_at=dispute.voting_ends_at,
                            total_votes_for=vote_data["votes_for"],
                            total_votes_against=vote_data["votes_against"],
                            votes_revealed=len(vote_data["votes"]),
                            votes_unrevealed=0,
                            metadata=dispute.metadata,
                        )
                        
                        dispute_repo.update(updated_dispute)
                        self.dispute_monitor.update_dispute(
                            dispute.dispute_id,
                            votes_for=vote_data["votes_for"],
                            votes_against=vote_data["votes_against"],
                        )
                        
                        session.commit()

                except Exception as e:
                    logger.warning(
                        "uma_vote_update_failed",
                        dispute_id=dispute.dispute_id,
                        error=str(e),
                    )

            logger.debug("uma_disputes_updated", count=len(disputes))

        except Exception as e:
            logger.error("uma_update_disputes_failed", error=str(e), exc_info=True)

    async def _update_voters(self) -> None:
        """Update voter information."""
        try:
            # Get list of unique voter addresses from recent disputes
            voter_addresses = set()
            for dispute in self.dispute_monitor.get_active_disputes():
                if dispute.disputer_address:
                    voter_addresses.add(dispute.disputer_address)
                voter_addresses.update(dispute.large_unrevealed_voters)

            # Fetch and update voter info
            with self.database.session() as session:
                voter_repo = UMAVoterRepository(session)

                for address in voter_addresses:
                    try:
                        voter = await self.data_provider.fetch_voter_info(address)
                        if voter:
                            voter_repo.create_or_update(voter)
                            self.dispute_monitor.register_voter(voter)
                            logger.debug("uma_voter_updated", voter_address=address)
                    except Exception as e:
                        logger.warning(
                            "uma_voter_update_failed",
                            voter_address=address,
                            error=str(e),
                        )

                session.commit()

            logger.debug("uma_voters_updated", count=len(voter_addresses))

        except Exception as e:
            logger.error("uma_update_voters_failed", error=str(e), exc_info=True)

    def get_dispute_monitor(self) -> DisputeMonitor:
        """Get the shared dispute monitor instance.

        Returns:
            Shared DisputeMonitor instance.
        """
        return self.dispute_monitor

    def _db_to_domain_dispute(self, db_dispute) -> UMADispute:
        """Convert database model to domain model.

        Args:
            db_dispute: Database dispute model.

        Returns:
            UMADispute domain model.
        """
        return UMADispute(
            dispute_id=db_dispute.dispute_id,
            market_id=db_dispute.market_id,
            disputed_at=db_dispute.disputed_at,
            disputer_address=db_dispute.disputer_address or "",
            original_outcome=db_dispute.original_outcome or "",
            disputed_outcome=db_dispute.disputed_outcome or "",
            bond_amount=db_dispute.bond_amount or 0,
            status=db_dispute.status,
            voting_ends_at=db_dispute.voting_ends_at,
            resolved_at=db_dispute.resolved_at,
            final_outcome=db_dispute.final_outcome,
            total_votes_for=db_dispute.total_votes_for or 0,
            total_votes_against=db_dispute.total_votes_against or 0,
            votes_revealed=db_dispute.votes_revealed or 0,
            votes_unrevealed=db_dispute.votes_unrevealed or 0,
            evidence_for=db_dispute.evidence_for,
            evidence_against=db_dispute.evidence_against,
            metadata=db_dispute.metadata or {},
        )

    def _db_to_domain_voter(self, db_voter) -> UMAVoter:
        """Convert database model to domain model.

        Args:
            db_voter: Database voter model.

        Returns:
            UMAVoter domain model.
        """
        avg_time_to_vote = None
        if db_voter.avg_time_to_vote_seconds:
            avg_time_to_vote = timedelta(seconds=db_voter.avg_time_to_vote_seconds)

        return UMAVoter(
            voter_address=db_voter.voter_address,
            uma_token_balance=db_voter.uma_token_balance or 0,
            voting_power=db_voter.voting_power or 0,
            total_votes_cast=db_voter.total_votes_cast or 0,
            total_votes_revealed=db_voter.total_votes_revealed or 0,
            total_votes_won=db_voter.total_votes_won or 0,
            reveal_rate=db_voter.reveal_rate or 0,
            alignment_with_majority=db_voter.alignment_with_majority or 0,
            is_whale=db_voter.is_whale or False,
            is_delegate=db_voter.is_delegate or False,
            likely_polymarket_affiliated=db_voter.likely_polymarket_affiliated or False,
            avg_time_to_vote=avg_time_to_vote,
            last_updated=db_voter.last_updated,
        )
