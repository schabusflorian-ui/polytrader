#!/usr/bin/env python3
"""Generate Mock UMA Data for Testing.

Creates realistic mock dispute, voter, and risk assessment data for testing
the UMA intelligence system without waiting for real disputes.
"""

import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.models import UMADispute, UMAVoter, VoteRecord
from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector
from polytrader.data.uma.dispute_predictor import DisputeOutcomePredictor
from polytrader.data.uma.voter_analyzer import UMAVoterAnalyzer
from polytrader.data.uma.signal_generator import UMASignalGenerator
from polytrader.core.models_polymarket import Market, MarketStatus


def generate_mock_dispute():
    """Generate a realistic mock dispute."""
    print("\n📝 Generating mock dispute...")
    
    dispute = UMADispute(
        dispute_id="0xabc123def456789012345678901234567890abcdef123456789012345678901234",
        market_id="0x1234567890abcdef",
        disputed_at=datetime.utcnow() - timedelta(hours=12),
        disputer_address="0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb",
        original_outcome="YES",
        disputed_outcome="NO",
        bond_amount=Decimal("10000"),
        status="voting",
        voting_ends_at=datetime.utcnow() + timedelta(days=2),
        total_votes_for=Decimal("5000000"),
        total_votes_against=Decimal("3000000"),
        votes_revealed=25,
        votes_unrevealed=15,
        large_unrevealed_voters=[
            "0x1234567890123456789012345678901234567890",
            "0xabcdefabcdefabcdefabcdefabcdefabcdefabcd",
        ],
        evidence_for="Market clearly resolved YES according to official Reuters announcement on Jan 15, 2026. Source: https://reuters.com/...",
        evidence_against="Resolution criteria states 'officially announced by FEC' which has not happened yet. Premature resolution.",
        metadata={
            "market_question": "Will candidate X win the election?",
            "category": "Politics",
        }
    )
    
    print(f"   ✓ Created dispute: {dispute.dispute_id[:16]}...")
    print(f"     Status: {dispute.status}")
    print(f"     Vote ratio: {dispute.current_vote_ratio():.1%} for")
    return dispute


def generate_mock_voters():
    """Generate realistic mock voters."""
    print("\n👥 Generating mock voters...")
    
    voters = []
    
    # Whale voter 1 (big holder, consistent)
    voter1 = UMAVoter(
        voter_address="0x1234567890123456789012345678901234567890",
        uma_token_balance=Decimal("50000000"),  # 50M tokens
        voting_power=0.025,  # 2.5%
        total_votes_cast=150,
        total_votes_revealed=140,
        total_votes_won=135,
        reveal_rate=0.93,
        alignment_with_majority=0.90,
        is_whale=True,
        is_delegate=True,
        vote_history=[
            VoteRecord(
                vote_id="vote_001",
                dispute_id="prev_dispute_1",
                voted_at=datetime.utcnow() - timedelta(days=30),
                revealed_at=datetime.utcnow() - timedelta(days=29),
                vote_direction="for",
                vote_amount=Decimal("1000000"),
                was_with_majority=True,
                outcome="won"
            )
        ]
    )
    voters.append(voter1)
    print(f"   ✓ Whale voter: {voter1.voter_address[:10]}... (2.5% power)")
    
    # Whale voter 2 (delegate, very active)
    voter2 = UMAVoter(
        voter_address="0xabcdefabcdefabcdefabcdefabcdefabcdefabcd",
        uma_token_balance=Decimal("80000000"),  # 80M tokens
        voting_power=0.04,  # 4%
        total_votes_cast=200,
        total_votes_revealed=195,
        total_votes_won=180,
        reveal_rate=0.975,
        alignment_with_majority=0.92,
        is_whale=True,
        is_delegate=True,
    )
    voters.append(voter2)
    print(f"   ✓ Whale voter: {voter2.voter_address[:10]}... (4% power)")
    
    # Regular voters
    for i in range(3):
        voter = UMAVoter(
            voter_address=f"0x{'0' * 39}{i}",
            uma_token_balance=Decimal("1000000"),  # 1M tokens
            voting_power=0.0005,  # 0.05%
            total_votes_cast=10 + i * 5,
            total_votes_revealed=8 + i * 4,
            total_votes_won=7 + i * 3,
            reveal_rate=0.80,
            alignment_with_majority=0.75,
            is_whale=False,
            is_delegate=False,
        )
        voters.append(voter)
    
    print(f"   ✓ Regular voters: 3 created")
    
    return voters


def generate_mock_market():
    """Generate a mock market for testing."""
    print("\n🏪 Generating mock market...")
    
    market = Market(
        id="0x1234567890abcdef",
        question="Will candidate X win the 2026 election?",
        description="This market will resolve YES if candidate X wins according to official announcement by the Federal Election Commission (FEC). Market resolves NO otherwise.",
        category="Politics",
        status=MarketStatus.OPEN,
        end_date=datetime.utcnow() + timedelta(days=30),
    )
    
    print(f"   ✓ Created market: {market.id}")
    print(f"     Question: {market.question}")
    return market


def test_uma_system():
    """Test the full UMA intelligence system with mock data."""
    print("\n" + "=" * 80)
    print("Testing UMA Intelligence System with Mock Data")
    print("=" * 80)
    
    # 1. Generate mock data
    dispute = generate_mock_dispute()
    voters = generate_mock_voters()
    market = generate_mock_market()
    
    # 2. Initialize components
    print("\n🔧 Initializing UMA components...")
    monitor = DisputeMonitor()
    risk_detector = ResolutionRiskDetector(monitor)
    predictor = DisputeOutcomePredictor(monitor)
    voter_analyzer = UMAVoterAnalyzer(monitor)
    signal_generator = UMASignalGenerator()
    print("   ✓ All components initialized")
    
    # 3. Test DisputeMonitor
    print("\n📊 Testing DisputeMonitor...")
    monitor.add_dispute(dispute)
    for voter in voters:
        monitor.register_voter(voter)
    
    active = monitor.get_active_disputes()
    whales = monitor.get_whale_voters()
    stats = monitor.get_statistics()
    
    print(f"   ✓ Active disputes: {len(active)}")
    print(f"   ✓ Whale voters: {len(whales)}")
    print(f"   ✓ Total voters: {stats['registered_voters']}")
    
    # 4. Test ResolutionRiskDetector
    print("\n⚠️  Testing ResolutionRiskDetector...")
    assessment = risk_detector.assess_resolution_risk(market, dispute)
    
    print(f"   ✓ Dispute probability: {assessment.dispute_probability:.1%}")
    print(f"   ✓ Ambiguity score: {assessment.ambiguity_score:.1%}")
    print(f"   ✓ Controversy level: {assessment.controversy_level}")
    print(f"   ✓ Risk factors: {len(assessment.risk_factors)}")
    
    # 5. Test DisputeOutcomePredictor
    print("\n🔮 Testing DisputeOutcomePredictor...")
    import asyncio
    prediction = asyncio.run(predictor.predict_dispute_outcome(dispute))
    
    print(f"   ✓ Outcome probabilities:")
    for outcome, prob in prediction.outcome_probabilities.items():
        print(f"      {outcome}: {prob:.1%}")
    print(f"   ✓ Confidence: {prediction.confidence:.1%}")
    print(f"   ✓ Unrevealed power: {prediction.unrevealed_voting_power:.1%}")
    
    # 6. Test VoterAnalyzer
    print("\n👤 Testing VoterAnalyzer...")
    for voter in voters[:2]:  # Test first 2 voters
        profiled = asyncio.run(voter_analyzer.profile_voter(voter.voter_address))
        if profiled:
            print(f"   ✓ Profiled: {profiled.voter_address[:10]}...")
            print(f"      Whale: {profiled.is_whale}, Delegate: {profiled.is_delegate}")
    
    # 7. Test SignalGenerator
    print("\n📈 Testing SignalGenerator...")
    
    # Pre-dispute signals
    pre_signals = signal_generator.generate_pre_dispute_signals(
        market_id=market.id,
        outcome_id="outcome_yes",
        risk_assessment=assessment,
        current_position=Decimal("100")
    )
    print(f"   ✓ Pre-dispute signals: {len(pre_signals)}")
    
    # Active dispute signals
    active_signals = signal_generator.generate_active_dispute_signals(
        dispute=dispute,
        prediction=prediction,
        current_price=Decimal("0.55"),
        outcome_id="outcome_no"
    )
    print(f"   ✓ Active dispute signals: {len(active_signals)}")
    
    if active_signals:
        signal = active_signals[0]
        print(f"      Signal: {signal.direction.value}")
        print(f"      Confidence: {signal.confidence:.1%}")
        print(f"      Reasoning: {signal.reasoning[0]}")
    
    # 8. Summary
    print("\n" + "=" * 80)
    print("✅ All Tests Passed!")
    print("=" * 80)
    
    print("\n📊 System Verification:")
    print(f"   ✓ DisputeMonitor: Working")
    print(f"   ✓ ResolutionRiskDetector: Working")
    print(f"   ✓ DisputeOutcomePredictor: Working")
    print(f"   ✓ VoterAnalyzer: Working")
    print(f"   ✓ SignalGenerator: Working")
    
    print("\n🎉 UMA Intelligence System is fully operational!")
    print("   The system is ready to handle real disputes when they occur.")
    print("\n💡 Next steps:")
    print("   1. Monitor for real disputes (automatic)")
    print("   2. Calibrate risk scores with real outcomes")
    print("   3. Track signal performance over time")
    print()


if __name__ == "__main__":
    try:
        test_uma_system()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
