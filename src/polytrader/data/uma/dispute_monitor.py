"""UMA Dispute Monitor.

Monitors and tracks UMA oracle disputes for Polymarket markets.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from polytrader.core.logging import get_logger
from polytrader.data.uma.models import UMADispute, UMAVoter, VoteRecord

logger = get_logger(__name__)


class DisputeMonitor:
    """Monitor UMA disputes and voting activity.

    Tracks active disputes, vote progression, and voter behavior.
    """

    def __init__(self) -> None:
        """Initialize dispute monitor."""
        self.active_disputes: Dict[str, UMADispute] = {}
        self.resolved_disputes: Dict[str, UMADispute] = {}
        self.voter_registry: Dict[str, UMAVoter] = {}

    def add_dispute(self, dispute: UMADispute) -> None:
        """Add a new dispute to monitor.

        Args:
            dispute: Dispute to add.
        """
        self.active_disputes[dispute.dispute_id] = dispute
        logger.info(
            "dispute_added",
            dispute_id=dispute.dispute_id,
            market_id=dispute.market_id,
            disputed_at=dispute.disputed_at.isoformat(),
        )

    def update_dispute(
        self,
        dispute_id: str,
        votes_for: Optional[Decimal] = None,
        votes_against: Optional[Decimal] = None,
        status: Optional[str] = None,
        final_outcome: Optional[str] = None,
    ) -> Optional[UMADispute]:
        """Update dispute state.

        Args:
            dispute_id: Dispute ID to update.
            votes_for: New votes for count.
            votes_against: New votes against count.
            status: New status.
            final_outcome: Final outcome if resolved.

        Returns:
            Updated dispute, or None if not found.
        """
        dispute = self.active_disputes.get(dispute_id)
        if not dispute:
            logger.warning("dispute_not_found", dispute_id=dispute_id)
            return None

        if votes_for is not None:
            dispute.total_votes_for = votes_for
        if votes_against is not None:
            dispute.total_votes_against = votes_against
        if status is not None:
            dispute.status = status
        if final_outcome is not None:
            dispute.final_outcome = final_outcome
            dispute.resolved_at = datetime.now(timezone.utc)
            # Move to resolved disputes
            self.resolved_disputes[dispute_id] = dispute
            del self.active_disputes[dispute_id]

        logger.debug(
            "dispute_updated",
            dispute_id=dispute_id,
            status=dispute.status,
            votes_for=float(dispute.total_votes_for),
            votes_against=float(dispute.total_votes_against),
        )

        return dispute

    def get_active_disputes(self) -> List[UMADispute]:
        """Get all active disputes.

        Returns:
            List of active disputes.
        """
        return list(self.active_disputes.values())

    def get_disputes_for_market(self, market_id: str) -> List[UMADispute]:
        """Get all disputes for a specific market.

        Args:
            market_id: Market ID.

        Returns:
            List of disputes for the market.
        """
        return [
            d
            for d in list(self.active_disputes.values()) + list(self.resolved_disputes.values())
            if d.market_id == market_id
        ]

    def get_dispute(self, dispute_id: str) -> Optional[UMADispute]:
        """Get a specific dispute.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Dispute if found, None otherwise.
        """
        return self.active_disputes.get(dispute_id) or self.resolved_disputes.get(dispute_id)

    def check_for_timeouts(self) -> List[str]:
        """Check for disputes that have timed out.

        Returns:
            List of timed-out dispute IDs.
        """
        now = datetime.now(timezone.utc)
        timed_out = []

        for dispute_id, dispute in self.active_disputes.items():
            if dispute.voting_ends_at and dispute.voting_ends_at < now:
                if dispute.status != "resolved":
                    logger.warning(
                        "dispute_voting_timeout",
                        dispute_id=dispute_id,
                        market_id=dispute.market_id,
                        voting_ends_at=dispute.voting_ends_at.isoformat(),
                    )
                    timed_out.append(dispute_id)

        return timed_out

    def register_voter(self, voter: UMAVoter) -> None:
        """Register or update voter information.

        Args:
            voter: Voter to register.
        """
        self.voter_registry[voter.voter_address] = voter
        logger.debug(
            "voter_registered",
            voter_address=voter.voter_address,
            voting_power=voter.voting_power,
            is_whale=voter.is_whale,
        )

    def get_voter(self, voter_address: str) -> Optional[UMAVoter]:
        """Get voter information.

        Args:
            voter_address: Voter address.

        Returns:
            Voter if found, None otherwise.
        """
        return self.voter_registry.get(voter_address)

    def get_whale_voters(self, min_voting_power: float = 0.05) -> List[UMAVoter]:
        """Get voters with significant voting power.

        Args:
            min_voting_power: Minimum voting power threshold (default 5%).

        Returns:
            List of whale voters.
        """
        return [v for v in self.voter_registry.values() if v.voting_power >= min_voting_power]

    def add_vote_record(self, voter_address: str, vote_record: VoteRecord) -> None:
        """Add a vote record to a voter's history.

        Args:
            voter_address: Voter address.
            vote_record: Vote record to add.
        """
        voter = self.voter_registry.get(voter_address)
        if not voter:
            logger.warning("voter_not_found_for_vote", voter_address=voter_address)
            return

        voter.vote_history.append(vote_record)
        voter.total_votes_cast += 1
        if vote_record.revealed_at:
            voter.total_votes_revealed += 1
        if vote_record.outcome == "won":
            voter.total_votes_won += 1

        # Update stats
        if voter.total_votes_cast > 0:
            voter.reveal_rate = voter.total_votes_revealed / voter.total_votes_cast
            voter.alignment_with_majority = voter.total_votes_won / voter.total_votes_cast

        logger.debug(
            "vote_record_added",
            voter_address=voter_address,
            dispute_id=vote_record.dispute_id,
            direction=vote_record.vote_direction,
        )

    def get_statistics(self) -> Dict[str, any]:
        """Get monitor statistics.

        Returns:
            Statistics dictionary.
        """
        return {
            "active_disputes": len(self.active_disputes),
            "resolved_disputes": len(self.resolved_disputes),
            "total_disputes": len(self.active_disputes) + len(self.resolved_disputes),
            "registered_voters": len(self.voter_registry),
            "whale_voters": len(self.get_whale_voters()),
            "disputes_by_status": self._count_by_status(),
        }

    def _count_by_status(self) -> Dict[str, int]:
        """Count disputes by status."""
        counts: Dict[str, int] = {}
        for dispute in self.active_disputes.values():
            counts[dispute.status] = counts.get(dispute.status, 0) + 1
        return counts


# DisputeDataProvider moved to data_provider.py
# Import it here for backward compatibility
try:
    from polytrader.data.uma.data_provider import DisputeDataProvider
except ImportError:
    # Fallback if data_provider module not available
    class DisputeDataProvider:
        """Fallback placeholder data provider."""

        def __init__(self) -> None:
            logger.warning("using_fallback_dispute_data_provider")

        async def fetch_active_disputes(self) -> List[UMADispute]:
            return []

        async def fetch_dispute_votes(self, dispute_id: str) -> Dict[str, any]:
            return {"votes_for": Decimal("0"), "votes_against": Decimal("0"), "votes": []}

        async def fetch_voter_info(self, voter_address: str) -> Optional[UMAVoter]:
            return None

        async def get_voting_power_distribution(self) -> Dict[str, float]:
            return {}
