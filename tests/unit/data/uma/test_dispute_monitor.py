"""Unit tests for DisputeMonitor."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import UMADispute, UMAVoter, VoteRecord


@pytest.fixture
def dispute_monitor():
    """Create a fresh DisputeMonitor instance."""
    return DisputeMonitor()


@pytest.fixture
def sample_dispute():
    """Create a sample dispute."""
    return UMADispute(
        dispute_id="test_dispute_001",
        market_id="test_market_001",
        disputed_at=datetime.now(timezone.utc),
        disputer_address="0x1234",
        original_outcome="YES",
        disputed_outcome="NO",
        bond_amount=Decimal("10000"),
        status="voting",
        voting_ends_at=datetime.now(timezone.utc) + timedelta(days=2),
        total_votes_for=Decimal("5000"),
        total_votes_against=Decimal("3000"),
        votes_revealed=10,
        votes_unrevealed=5,
    )


@pytest.fixture
def sample_voter():
    """Create a sample voter."""
    return UMAVoter(
        voter_address="0xabcd",
        uma_token_balance=Decimal("1000000"),
        voting_power=0.05,
        total_votes_cast=10,
        total_votes_revealed=8,
        total_votes_won=7,
        reveal_rate=0.8,
        alignment_with_majority=0.7,
        is_whale=True,
    )


def test_add_dispute(dispute_monitor, sample_dispute):
    """Test adding a dispute."""
    dispute_monitor.add_dispute(sample_dispute)
    
    assert len(dispute_monitor.active_disputes) == 1
    assert sample_dispute.dispute_id in dispute_monitor.active_disputes


def test_get_active_disputes(dispute_monitor, sample_dispute):
    """Test getting active disputes."""
    dispute_monitor.add_dispute(sample_dispute)
    
    active = dispute_monitor.get_active_disputes()
    assert len(active) == 1
    assert active[0].dispute_id == sample_dispute.dispute_id


def test_update_dispute(dispute_monitor, sample_dispute):
    """Test updating a dispute."""
    dispute_monitor.add_dispute(sample_dispute)
    
    updated = dispute_monitor.update_dispute(
        sample_dispute.dispute_id,
        votes_for=Decimal("6000"),
        votes_against=Decimal("4000"),
    )
    
    assert updated is not None
    assert updated.total_votes_for == Decimal("6000")
    assert updated.total_votes_against == Decimal("4000")


def test_resolve_dispute(dispute_monitor, sample_dispute):
    """Test resolving a dispute."""
    dispute_monitor.add_dispute(sample_dispute)
    
    updated = dispute_monitor.update_dispute(
        sample_dispute.dispute_id,
        status="resolved",
        final_outcome="NO",
    )
    
    assert len(dispute_monitor.active_disputes) == 0
    assert len(dispute_monitor.resolved_disputes) == 1
    assert sample_dispute.dispute_id in dispute_monitor.resolved_disputes


def test_get_disputes_for_market(dispute_monitor, sample_dispute):
    """Test getting disputes for a specific market."""
    dispute_monitor.add_dispute(sample_dispute)
    
    disputes = dispute_monitor.get_disputes_for_market("test_market_001")
    assert len(disputes) == 1
    assert disputes[0].market_id == "test_market_001"


def test_register_voter(dispute_monitor, sample_voter):
    """Test registering a voter."""
    dispute_monitor.register_voter(sample_voter)
    
    assert len(dispute_monitor.voter_registry) == 1
    assert sample_voter.voter_address in dispute_monitor.voter_registry


def test_get_whale_voters(dispute_monitor, sample_voter):
    """Test getting whale voters."""
    dispute_monitor.register_voter(sample_voter)
    
    whales = dispute_monitor.get_whale_voters(min_voting_power=0.03)
    assert len(whales) == 1
    assert whales[0].is_whale


def test_add_vote_record(dispute_monitor, sample_voter):
    """Test adding a vote record."""
    dispute_monitor.register_voter(sample_voter)
    
    vote_record = VoteRecord(
        vote_id="vote_001",
        dispute_id="dispute_001",
        voted_at=datetime.now(timezone.utc),
        revealed_at=datetime.now(timezone.utc),
        vote_direction="for",
        vote_amount=Decimal("100000"),
        was_with_majority=True,
        outcome="won",
    )
    
    dispute_monitor.add_vote_record(sample_voter.voter_address, vote_record)
    
    voter = dispute_monitor.get_voter(sample_voter.voter_address)
    assert len(voter.vote_history) == 1
    assert voter.total_votes_cast == 11  # Original 10 + 1


def test_dispute_current_vote_ratio(sample_dispute):
    """Test dispute vote ratio calculation."""
    ratio = sample_dispute.current_vote_ratio()
    
    expected = float(Decimal("5000") / (Decimal("5000") + Decimal("3000")))
    assert abs(ratio - expected) < 0.001


def test_get_statistics(dispute_monitor, sample_dispute, sample_voter):
    """Test getting monitor statistics."""
    dispute_monitor.add_dispute(sample_dispute)
    dispute_monitor.register_voter(sample_voter)
    
    stats = dispute_monitor.get_statistics()
    
    assert stats["active_disputes"] == 1
    assert stats["registered_voters"] == 1
    assert stats["whale_voters"] == 1
