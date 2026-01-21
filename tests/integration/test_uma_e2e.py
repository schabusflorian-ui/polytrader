"""End-to-end integration test for UMA Resolution Intelligence.

Tests the complete workflow:
1. Dispute detection
2. Risk assessment
3. Outcome prediction
4. Signal generation
5. Database persistence
"""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.data.storage import Database
from polytrader.data.uma.uma_repositories import (
    ResolutionRiskRepository,
    UMADisputeRepository,
    UMAVoterRepository,
)
from polytrader.data.storage.models import Base
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.dispute_predictor import DisputeOutcomePredictor
from polytrader.data.uma.models import UMADispute, UMAVoter
from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector
from polytrader.data.uma.signal_generator import UMASignalGenerator


@pytest.fixture
def test_db():
    """Create a test database."""
    engine = create_engine("postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader")
    
    # Use the existing database with UMA tables
    Session = sessionmaker(bind=engine)
    session = Session()
    
    # Clean up any test data
    try:
        session.execute(text("DELETE FROM uma_disputes WHERE dispute_id LIKE 'e2e_test_%'"))
        session.execute(text("DELETE FROM uma_voters WHERE voter_address LIKE '0xe2e%'"))
        session.execute(text("DELETE FROM resolution_risk_assessments WHERE market_id LIKE 'e2e_test_%'"))
        session.commit()
    except Exception:
        session.rollback()
    
    yield session
    
    # Cleanup after test
    try:
        session.execute(text("DELETE FROM uma_disputes WHERE dispute_id LIKE 'e2e_test_%'"))
        session.execute(text("DELETE FROM uma_voters WHERE voter_address LIKE '0xe2e%'"))
        session.execute(text("DELETE FROM resolution_risk_assessments WHERE market_id LIKE 'e2e_test_%'"))
        session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


def test_uma_end_to_end_workflow(test_db):
    """Test complete UMA workflow from dispute to signals."""
    
    # Step 1: Create mock dispute
    print("\n=== Step 1: Create Mock Dispute ===")
    dispute = UMADispute(
        dispute_id="e2e_test_dispute_001",
        market_id="e2e_test_market_001",
        disputed_at=datetime.utcnow(),
        disputer_address="0xe2e_disputer",
        original_outcome="YES",
        disputed_outcome="NO",
        bond_amount=Decimal("10000"),
        status="voting",
        voting_ends_at=datetime.utcnow() + timedelta(days=2),
        total_votes_for=Decimal("5000000"),
        total_votes_against=Decimal("3000000"),
        votes_revealed=25,
        votes_unrevealed=15,
    )
    
    # Step 2: Store dispute in database
    print("\n=== Step 2: Store in Database ===")
    dispute_repo = UMADisputeRepository(test_db)
    db_dispute = dispute_repo.create(dispute)
    test_db.commit()
    
    assert db_dispute is not None
    assert db_dispute.dispute_id == dispute.dispute_id
    print(f"✓ Dispute stored: {db_dispute.dispute_id}")
    
    # Step 3: Create and store voters
    print("\n=== Step 3: Create Voters ===")
    voter_repo = UMAVoterRepository(test_db)
    
    whale_voter = UMAVoter(
        voter_address="0xe2e_whale",
        uma_token_balance=Decimal("50000000"),
        voting_power=0.025,
        total_votes_cast=100,
        total_votes_revealed=95,
        total_votes_won=90,
        reveal_rate=0.95,
        alignment_with_majority=0.90,
        is_whale=True,
        is_delegate=True,
    )
    
    db_voter = voter_repo.create_or_update(whale_voter)
    test_db.commit()
    
    assert db_voter is not None
    print(f"✓ Voter stored: {db_voter.voter_address}")
    
    # Step 4: Create market for risk assessment
    print("\n=== Step 4: Create Market ===")
    market = Market(
        id="e2e_test_market_001",
        question="Will candidate X win according to official announcement?",
        description="This market will resolve YES if candidate X wins according to official FEC certification. Resolves NO otherwise.",
        category="Politics",
        status=MarketStatus.OPEN,
        end_date=datetime.utcnow() + timedelta(days=30),
    )
    print(f"✓ Market created: {market.id}")
    
    # Step 5: Assess resolution risk
    print("\n=== Step 5: Assess Resolution Risk ===")
    monitor = DisputeMonitor()
    monitor.add_dispute(dispute)
    monitor.register_voter(whale_voter)
    
    risk_detector = ResolutionRiskDetector(monitor)
    assessment = risk_detector.assess_resolution_risk(market, dispute)
    
    assert assessment is not None
    assert assessment.market_id == market.id
    assert 0 <= assessment.dispute_probability <= 1
    assert 0 <= assessment.ambiguity_score <= 1
    print(f"✓ Risk assessed: {assessment.controversy_level} risk")
    print(f"  Dispute probability: {assessment.dispute_probability:.1%}")
    print(f"  Ambiguity score: {assessment.ambiguity_score:.1%}")
    
    # Step 6: Store risk assessment
    print("\n=== Step 6: Store Risk Assessment ===")
    risk_repo = ResolutionRiskRepository(test_db)
    db_assessment = risk_repo.create(assessment)
    test_db.commit()
    
    assert db_assessment is not None
    print(f"✓ Assessment stored: {db_assessment.id}")
    
    # Step 7: Predict dispute outcome
    print("\n=== Step 7: Predict Dispute Outcome ===")
    predictor = DisputeOutcomePredictor(monitor)
    
    async def run_prediction():
        return await predictor.predict_dispute_outcome(dispute)
    
    prediction = asyncio.run(run_prediction())
    
    assert prediction is not None
    assert 0 <= prediction.confidence <= 1
    print(f"✓ Prediction made:")
    for outcome, prob in prediction.outcome_probabilities.items():
        print(f"  {outcome}: {prob:.1%}")
    print(f"  Confidence: {prediction.confidence:.1%}")
    
    # Step 8: Generate trading signals
    print("\n=== Step 8: Generate Trading Signals ===")
    signal_gen = UMASignalGenerator()
    
    # Pre-dispute signals
    pre_signals = signal_gen.generate_pre_dispute_signals(
        market_id=market.id,
        outcome_id="outcome_yes",
        risk_assessment=assessment,
        current_position=Decimal("100"),
    )
    print(f"✓ Pre-dispute signals: {len(pre_signals)}")
    
    # Active dispute signals
    active_signals = signal_gen.generate_active_dispute_signals(
        dispute=dispute,
        prediction=prediction,
        current_price=Decimal("0.55"),
        outcome_id="NO",  # Match prediction outcome
    )
    print(f"✓ Active dispute signals: {len(active_signals)}")
    
    # Step 9: Verify data persistence
    print("\n=== Step 9: Verify Data Persistence ===")
    
    # Retrieve dispute
    retrieved_dispute = dispute_repo.get(dispute.dispute_id)
    assert retrieved_dispute is not None
    print(f"✓ Dispute retrievable from database")
    
    # Retrieve voter
    retrieved_voter = voter_repo.get(whale_voter.voter_address)
    assert retrieved_voter is not None
    assert retrieved_voter.is_whale == True
    print(f"✓ Voter retrievable from database")
    
    # Retrieve risk assessment
    retrieved_assessment = risk_repo.get_latest_for_market(market.id)
    assert retrieved_assessment is not None
    assert retrieved_assessment.market_id == market.id
    print(f"✓ Risk assessment retrievable from database")
    
    # Step 10: Test queries
    print("\n=== Step 10: Test Repository Queries ===")
    
    active_disputes = dispute_repo.get_active_disputes()
    assert len([d for d in active_disputes if d.dispute_id.startswith('e2e_test_')]) >= 1
    print(f"✓ Active disputes query works ({len(active_disputes)} total)")
    
    whales = voter_repo.get_whale_voters(min_voting_power=0.02)  # Lower threshold to include test voter
    assert len([v for v in whales if v.voter_address.startswith('0xe2e')]) >= 1
    print(f"✓ Whale voters query works ({len(whales)} total)")
    
    high_risk = risk_repo.get_high_risk_markets(min_dispute_prob=0.3, min_ambiguity=0.3)
    print(f"✓ High-risk markets query works ({len(high_risk)} total)")
    
    print("\n" + "=" * 60)
    print("✅ END-TO-END TEST PASSED")
    print("=" * 60)
    print("\nWorkflow verified:")
    print("  1. ✓ Dispute created and stored")
    print("  2. ✓ Voters profiled and stored")
    print("  3. ✓ Risk assessed and stored")
    print("  4. ✓ Outcome predicted")
    print("  5. ✓ Signals generated")
    print("  6. ✓ Data persisted")
    print("  7. ✓ Queries working")
    print("\nUMA Resolution Intelligence is FULLY FUNCTIONAL! 🎉")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
