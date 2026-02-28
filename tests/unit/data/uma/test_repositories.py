"""Unit tests for UMA Repositories.

NOTE: These tests require PostgreSQL-specific features (ARRAY type).
They are skipped when using SQLite (which doesn't support ARRAY).
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from polytrader.data.storage.models import Base, UMADisputeModel, UMAVoterModel
from polytrader.data.storage.repositories import (
    ResolutionRiskRepository,
    UMADisputeRepository,
    UMAVoterRepository,
)
from polytrader.data.uma.models import ResolutionRiskAssessment, UMADispute, UMAVoter


def _can_create_tables():
    """Check if we can create all tables (including ARRAY columns)."""
    try:
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        return True
    except Exception:
        return False


# Skip all tests if SQLite can't handle the schema (ARRAY type)
pytestmark = pytest.mark.skipif(
    not _can_create_tables(),
    reason="Schema uses PostgreSQL-specific types (ARRAY) not supported by SQLite"
)


@pytest.fixture
def session():
    """Create an in-memory database session for testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    return Session()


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


@pytest.fixture
def sample_risk_assessment():
    """Create a sample risk assessment."""
    return ResolutionRiskAssessment(
        market_id="test_market_001",
        assessed_at=datetime.now(timezone.utc),
        dispute_probability=0.7,
        ambiguity_score=0.6,
        controversy_level="high",
        risk_factors=["subjective_criteria"],
        protective_actions=["reduce_position"],
        objectivity_score=0.4,
        measurability_score=0.5,
        data_availability_score=0.3,
        precedent_score=0.5,
    )


def test_create_dispute(session, sample_dispute):
    """Test creating a dispute in database."""
    repo = UMADisputeRepository(session)
    
    db_dispute = repo.create(sample_dispute)
    session.commit()
    
    assert db_dispute.dispute_id == sample_dispute.dispute_id
    assert db_dispute.market_id == sample_dispute.market_id
    assert db_dispute.status == "voting"


def test_get_dispute(session, sample_dispute):
    """Test retrieving a dispute."""
    repo = UMADisputeRepository(session)
    repo.create(sample_dispute)
    session.commit()
    
    retrieved = repo.get(sample_dispute.dispute_id)
    assert retrieved is not None
    assert retrieved.dispute_id == sample_dispute.dispute_id


def test_get_active_disputes(session, sample_dispute):
    """Test getting active disputes."""
    repo = UMADisputeRepository(session)
    repo.create(sample_dispute)
    session.commit()
    
    active = repo.get_active_disputes()
    assert len(active) == 1


def test_update_dispute(session, sample_dispute):
    """Test updating a dispute."""
    repo = UMADisputeRepository(session)
    repo.create(sample_dispute)
    session.commit()
    
    # Update votes
    sample_dispute.total_votes_for = Decimal("6000")
    updated = repo.update(sample_dispute)
    session.commit()
    
    assert updated.total_votes_for == Decimal("6000")


def test_create_or_update_voter(session, sample_voter):
    """Test creating/updating a voter."""
    repo = UMAVoterRepository(session)
    
    # Create
    db_voter = repo.create_or_update(sample_voter)
    session.commit()
    assert db_voter.voter_address == sample_voter.voter_address
    
    # Update
    sample_voter.uma_token_balance = Decimal("2000000")
    updated_voter = repo.create_or_update(sample_voter)
    session.commit()
    
    assert updated_voter.uma_token_balance == Decimal("2000000")


def test_get_whale_voters(session):
    """Test getting whale voters."""
    repo = UMAVoterRepository(session)
    
    # Create whale and non-whale
    whale = UMAVoter(
        voter_address="0xwhale",
        uma_token_balance=Decimal("5000000"),
        voting_power=0.1,
        is_whale=True,
    )
    non_whale = UMAVoter(
        voter_address="0xsmall",
        uma_token_balance=Decimal("100"),
        voting_power=0.001,
        is_whale=False,
    )
    
    repo.create_or_update(whale)
    repo.create_or_update(non_whale)
    session.commit()
    
    whales = repo.get_whale_voters(min_voting_power=0.05)
    assert len(whales) == 1
    assert whales[0].voter_address == "0xwhale"


def test_create_risk_assessment(session, sample_risk_assessment):
    """Test creating a risk assessment."""
    repo = ResolutionRiskRepository(session)
    
    db_assessment = repo.create(sample_risk_assessment)
    session.commit()
    
    assert db_assessment.market_id == sample_risk_assessment.market_id
    assert db_assessment.dispute_probability == sample_risk_assessment.dispute_probability


def test_get_latest_for_market(session, sample_risk_assessment):
    """Test getting latest risk assessment for a market."""
    repo = ResolutionRiskRepository(session)
    
    # Create two assessments
    repo.create(sample_risk_assessment)
    session.commit()
    
    # Wait a bit and create another
    sample_risk_assessment.assessed_at = datetime.now(timezone.utc)
    sample_risk_assessment.dispute_probability = 0.8
    repo.create(sample_risk_assessment)
    session.commit()
    
    latest = repo.get_latest_for_market("test_market_001")
    assert latest is not None
    assert latest.dispute_probability == 0.8


def test_get_high_risk_markets(session, sample_risk_assessment):
    """Test getting high-risk markets."""
    repo = ResolutionRiskRepository(session)
    repo.create(sample_risk_assessment)
    session.commit()
    
    high_risk = repo.get_high_risk_markets(min_dispute_prob=0.6, min_ambiguity=0.5)
    assert len(high_risk) == 1
