"""UMA Voter Analysis.

Analyzes UMA voter behavior, identifies whales, and detects coordination.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set

from polytrader.core.logging import get_logger
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import (
    CoordinationSignal,
    UMADispute,
    UMAVoter,
    VotePrediction,
    VoteRecord,
)

logger = get_logger(__name__)


class UMAVoterAnalyzer:
    """Analyze UMA voter behavior and influence.

    Profiles voters, identifies whales, detects coordination patterns,
    and predicts voting behavior.
    """

    def __init__(self, dispute_monitor: DisputeMonitor) -> None:
        """Initialize voter analyzer.

        Args:
            dispute_monitor: Dispute monitor with voter data.
        """
        self.dispute_monitor = dispute_monitor

    async def profile_voter(self, voter_address: str) -> Optional[UMAVoter]:
        """Build comprehensive voter profile.

        Args:
            voter_address: Voter address to profile.

        Returns:
            Voter profile if data available.
        """
        voter = self.dispute_monitor.get_voter(voter_address)
        if not voter:
            logger.debug("voter_not_found", voter_address=voter_address)
            return None

        # Update behavioral metrics
        if voter.vote_history:
            voter = self._calculate_behavioral_metrics(voter)

        # Classify voter
        voter.is_whale = voter.voting_power >= 0.05  # 5% threshold
        voter.is_delegate = self._is_likely_delegate(voter)
        voter.likely_polymarket_affiliated = self._check_polymarket_affiliation(voter)

        voter.last_updated = datetime.now(timezone.utc)

        # Update in registry
        self.dispute_monitor.register_voter(voter)

        logger.debug(
            "voter_profiled",
            voter_address=voter_address,
            voting_power=voter.voting_power,
            is_whale=voter.is_whale,
            alignment_with_majority=voter.alignment_with_majority,
        )

        return voter

    def _calculate_behavioral_metrics(self, voter: UMAVoter) -> UMAVoter:
        """Calculate behavioral metrics from vote history.

        Args:
            voter: Voter to analyze.

        Returns:
            Updated voter with calculated metrics.
        """
        if not voter.vote_history:
            return voter

        # Average time to vote
        vote_times = []
        for i in range(1, len(voter.vote_history)):
            prev_vote = voter.vote_history[i - 1]
            curr_vote = voter.vote_history[i]
            time_diff = curr_vote.voted_at - prev_vote.voted_at
            vote_times.append(time_diff)

        if vote_times:
            avg_time = sum(vote_times, timedelta()) / len(vote_times)
            voter.avg_time_to_vote = avg_time

        # Reveal rate
        revealed = sum(1 for v in voter.vote_history if v.revealed_at is not None)
        voter.reveal_rate = revealed / len(voter.vote_history)
        voter.total_votes_revealed = revealed

        # Alignment with majority
        with_majority = sum(1 for v in voter.vote_history if v.was_with_majority)
        voter.alignment_with_majority = with_majority / len(voter.vote_history)

        # Win rate
        wins = sum(1 for v in voter.vote_history if v.outcome == "won")
        voter.total_votes_won = wins

        return voter

    def _is_likely_delegate(self, voter: UMAVoter) -> bool:
        """Check if voter is likely a delegate.

        Indicators:
        - High voting participation
        - Consistent voting patterns
        - Large voting power

        Args:
            voter: Voter to check.

        Returns:
            True if likely a delegate.
        """
        # Simple heuristic: high participation + high alignment
        if voter.total_votes_cast > 10 and voter.alignment_with_majority > 0.8:
            return True
        return False

    def _check_polymarket_affiliation(self, voter: UMAVoter) -> bool:
        """Check if voter is likely affiliated with Polymarket.

        Args:
            voter: Voter to check.

        Returns:
            True if likely affiliated.

        Note:
            This is a placeholder. Real implementation would:
            - Check known Polymarket addresses
            - Analyze transaction patterns
            - Check for Polymarket team/investor addresses
        """
        # Placeholder - would need actual address registry
        return False

    async def identify_whale_voters(
        self,
        min_voting_power: float = 0.05,
    ) -> List[UMAVoter]:
        """Identify voters with significant influence.

        Args:
            min_voting_power: Minimum voting power threshold (default 5%).

        Returns:
            List of whale voters.
        """
        whales = self.dispute_monitor.get_whale_voters(min_voting_power)

        logger.info(
            "whale_voters_identified",
            count=len(whales),
            min_voting_power=min_voting_power,
        )

        return whales

    async def detect_voter_coordination(
        self,
        dispute_id: str,
    ) -> Optional[CoordinationSignal]:
        """Detect if voters are coordinating.

        Signals:
        - Simultaneous votes from related addresses
        - Discussion in public channels (would need social media monitoring)
        - Wallet funding patterns

        Args:
            dispute_id: Dispute ID to check.

        Returns:
            Coordination signal if detected.
        """
        dispute = self.dispute_monitor.get_dispute(dispute_id)
        if not dispute:
            logger.warning("dispute_not_found", dispute_id=dispute_id)
            return None

        # Collect all votes for this dispute
        votes_by_time: Dict[datetime, List[str]] = {}
        for voter in self.dispute_monitor.voter_registry.values():
            for vote in voter.vote_history:
                if vote.dispute_id == dispute_id:
                    vote_time = vote.voted_at
                    if vote_time not in votes_by_time:
                        votes_by_time[vote_time] = []
                    votes_by_time[vote_time].append(voter.voter_address)

        # Check for simultaneous votes (within 1 minute)
        coordinated_groups: List[List[str]] = []
        time_window = timedelta(minutes=1)

        sorted_times = sorted(votes_by_time.keys())
        i = 0
        while i < len(sorted_times):
            current_time = sorted_times[i]
            group = votes_by_time[current_time].copy()

            # Check subsequent times within window
            j = i + 1
            while j < len(sorted_times) and (sorted_times[j] - current_time) <= time_window:
                group.extend(votes_by_time[sorted_times[j]])
                j += 1

            if len(group) >= 3:  # At least 3 voters
                coordinated_groups.append(group)

            i += 1

        # If coordination detected
        if coordinated_groups:
            # Find largest group
            largest_group = max(coordinated_groups, key=len)

            confidence = min(len(largest_group) / 10.0, 1.0)  # Higher confidence with more voters

            signal = CoordinationSignal(
                dispute_id=dispute_id,
                detected_at=datetime.now(timezone.utc),
                coordinated_voters=largest_group,
                coordination_type="simultaneous_votes",
                confidence=confidence,
                evidence={
                    "group_size": len(largest_group),
                    "time_window_seconds": time_window.total_seconds(),
                },
            )

            logger.warning(
                "voter_coordination_detected",
                dispute_id=dispute_id,
                voters=len(largest_group),
                confidence=confidence,
            )

            return signal

        return None

    async def predict_voter_behavior(
        self,
        voter: UMAVoter,
        dispute: UMADispute,
    ) -> VotePrediction:
        """Predict how voter will vote based on history.

        Args:
            voter: Voter to predict.
            dispute: Dispute context.

        Returns:
            Vote prediction.
        """
        reasoning = []

        # Check if voter has voted on similar disputes
        similar_votes = self._find_similar_votes(voter, dispute)

        if similar_votes:
            # Use historical pattern
            for_votes = sum(1 for v in similar_votes if v.vote_direction == "for")
            against_votes = sum(1 for v in similar_votes if v.vote_direction == "against")

            if for_votes > against_votes:
                predicted_direction = "for"
                confidence = for_votes / len(similar_votes)
                reasoning.append(f"Voted 'for' on {for_votes}/{len(similar_votes)} similar disputes")
            else:
                predicted_direction = "against"
                confidence = against_votes / len(similar_votes)
                reasoning.append(f"Voted 'against' on {against_votes}/{len(similar_votes)} similar disputes")
        else:
            # Use general alignment pattern
            if voter.alignment_with_majority > 0.7:
                # Follow current majority
                current_ratio = dispute.current_vote_ratio()
                if current_ratio > 0.5:
                    predicted_direction = "for"
                else:
                    predicted_direction = "against"
                confidence = voter.alignment_with_majority
                reasoning.append(f"Historically aligns with majority ({voter.alignment_with_majority:.1%})")
            else:
                predicted_direction = "abstain"
                confidence = 0.3
                reasoning.append("No clear voting pattern")

        # Estimate vote amount
        if voter.vote_history and predicted_direction != "abstain":
            amounts = [v.vote_amount for v in voter.vote_history]
            avg_amount = sum(amounts) / len(amounts)
            predicted_amount = avg_amount
        else:
            predicted_amount = None

        return VotePrediction(
            voter_address=voter.voter_address,
            predicted_direction=predicted_direction,
            predicted_amount=predicted_amount,
            confidence=confidence,
            reasoning=reasoning,
        )

    def _find_similar_votes(
        self,
        voter: UMAVoter,
        dispute: UMADispute,
    ) -> List[VoteRecord]:
        """Find similar votes in voter's history.

        Args:
            voter: Voter to search.
            dispute: Current dispute.

        Returns:
            List of similar vote records.

        Note:
            Similarity could be based on:
            - Same market category
            - Similar dispute type
            - Similar evidence patterns
            For now, returns recent votes as a simple heuristic.
        """
        # Simple version: return recent votes
        recent_cutoff = datetime.now(timezone.utc) - timedelta(days=90)
        return [v for v in voter.vote_history if v.voted_at >= recent_cutoff]


class VoterInfluenceTracker:
    """Track voter influence over time."""

    def __init__(self, voter_analyzer: UMAVoterAnalyzer) -> None:
        """Initialize influence tracker.

        Args:
            voter_analyzer: Voter analyzer.
        """
        self.voter_analyzer = voter_analyzer
        self.influence_history: Dict[str, List[Dict[str, any]]] = {}

    async def update_influence_scores(self) -> Dict[str, float]:
        """Update influence scores for all voters.

        Returns:
            Map of voter_address to influence_score.
        """
        whales = await self.voter_analyzer.identify_whale_voters()

        influence_scores = {}
        for whale in whales:
            # Calculate influence score
            # Factors: voting power, alignment, reveal rate
            score = (
                whale.voting_power * 0.5
                + whale.alignment_with_majority * 0.3
                + whale.reveal_rate * 0.2
            )

            influence_scores[whale.voter_address] = score

            # Track history
            if whale.voter_address not in self.influence_history:
                self.influence_history[whale.voter_address] = []

            self.influence_history[whale.voter_address].append(
                {
                    "timestamp": datetime.now(timezone.utc),
                    "influence_score": score,
                    "voting_power": whale.voting_power,
                }
            )

        logger.info("influence_scores_updated", count=len(influence_scores))
        return influence_scores

    def get_top_influencers(self, n: int = 10) -> List[tuple[str, float]]:
        """Get top N most influential voters.

        Args:
            n: Number of top voters to return.

        Returns:
            List of (voter_address, influence_score) tuples.
        """
        # Get latest scores
        latest_scores = {}
        for voter_address, history in self.influence_history.items():
            if history:
                latest_scores[voter_address] = history[-1]["influence_score"]

        # Sort by score
        sorted_voters = sorted(
            latest_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        return sorted_voters[:n]
