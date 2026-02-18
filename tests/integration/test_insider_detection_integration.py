"""
Integration tests for Insider Detection system.

Tests end-to-end insider detection with realistic trader scenarios,
database persistence, and validation of detection thresholds.
"""

import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from typing import List, Dict

from polytrader.analytics.factors.insider_detector import (
    InsiderDetector,
    InsiderScore,
    InsiderSignal,
)


# =============================================================================
# Test Fixtures
# =============================================================================

@pytest.fixture
def mock_session():
    """Create mock async database session with proper result handling."""
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.fixture
def mock_data_client():
    """Create mock Polymarket Data API client."""
    client = MagicMock()
    return client


@pytest.fixture
def detector(mock_session, mock_data_client):
    """Create InsiderDetector instance with mocked dependencies."""
    return InsiderDetector(
        session=mock_session,
        data_client=mock_data_client
    )


# =============================================================================
# Sample Data - Realistic Position Structures
# =============================================================================

def create_position(
    condition_id: str,
    cash_pnl: float,
    total_bought: float,
    current_value: float,
    category: str = "Politics",
    outcome_token_quantity: float = 100.0,
    avg_price: float = 0.50,
) -> Dict:
    """Create a realistic position dictionary matching Polymarket API structure."""
    return {
        'conditionId': condition_id,
        'cashPnl': cash_pnl,
        'totalBought': total_bought,
        'currentValue': current_value,
        'outcomeTokenQuantity': outcome_token_quantity,
        'avgPrice': avg_price,
        'category': category,
        'market': {
            'category': category,
            'question': 'Test Market Question'
        }
    }


def create_legitimate_trader_positions() -> List[Dict]:
    """
    Create positions for a legitimate high-performing trader.

    Characteristics:
    - 70% win rate (good but not exceptional)
    - Mixed categories
    - Reasonable position sizes
    - Normal timing
    """
    positions = []

    # 7 winners
    for i in range(7):
        positions.append(create_position(
            condition_id=f"condition_{i}_win",
            cash_pnl=500.0 + (i * 100),  # Varying wins
            total_bought=1000.0,
            current_value=1500.0,
            category="Politics" if i % 3 == 0 else "Crypto" if i % 3 == 1 else "Sports"
        ))

    # 3 losers
    for i in range(3):
        positions.append(create_position(
            condition_id=f"condition_{i}_loss",
            cash_pnl=-300.0,  # Losses
            total_bought=1000.0,
            current_value=700.0,
            category="Politics" if i % 2 == 0 else "Crypto"
        ))

    return positions


def create_suspicious_win_rate_positions() -> List[Dict]:
    """
    Create positions for suspicious trader with exceptional win rate.

    Characteristics:
    - 90% win rate (exceptional)
    - 10 positions total
    - Mixed categories
    """
    positions = []

    # 9 winners
    for i in range(9):
        positions.append(create_position(
            condition_id=f"sus_condition_{i}_win",
            cash_pnl=1000.0,
            total_bought=2000.0,
            current_value=3000.0,
            category="Politics"
        ))

    # 1 loser
    positions.append(create_position(
        condition_id="sus_condition_loss",
        cash_pnl=-500.0,
        total_bought=2000.0,
        current_value=1500.0,
        category="Politics"
    ))

    return positions


def create_category_specialist_positions() -> List[Dict]:
    """
    Create positions for trader specialized in one category with high accuracy.

    Characteristics:
    - 95% in Politics category
    - 90% win rate in Politics
    - 15 positions total
    """
    positions = []

    # 13 Politics winners (out of 14 total Politics positions)
    for i in range(13):
        positions.append(create_position(
            condition_id=f"politics_{i}_win",
            cash_pnl=800.0,
            total_bought=1500.0,
            current_value=2300.0,
            category="Politics"
        ))

    # 1 Politics loser
    positions.append(create_position(
        condition_id="politics_loss",
        cash_pnl=-200.0,
        total_bought=1500.0,
        current_value=1300.0,
        category="Politics"
    ))

    # 1 Crypto position (to make it 15 total, with 14/15 = 93% concentration)
    positions.append(create_position(
        condition_id="crypto_win",
        cash_pnl=500.0,
        total_bought=1000.0,
        current_value=1500.0,
        category="Crypto"
    ))

    return positions


def create_large_position_trader() -> List[Dict]:
    """
    Create positions for trader taking large positions.

    Characteristics (updated for migration 067 thresholds):
    - 12 positions total
    - Large threshold: $3,000 (lowered from $10k)
    - Very large threshold: $15,000 (lowered from $25k)
    - 2 positions >$15k (very large)
    - 5 positions >$3k (large)
    - 75% win rate (9/12)
    """
    positions = []

    # 2 very large winners (>$15k)
    for i in range(2):
        positions.append(create_position(
            condition_id=f"very_large_{i}",
            cash_pnl=10000.0,
            total_bought=20000.0,  # >$15k threshold
            current_value=30000.0,
            category="Politics"
        ))

    # 3 large winners ($3k-$15k)
    for i in range(3):
        positions.append(create_position(
            condition_id=f"large_{i}",
            cash_pnl=3000.0,
            total_bought=8000.0,  # >$3k but <$15k
            current_value=11000.0,
            category="Politics"
        ))

    # 4 medium winners (<$3k, small positions)
    for i in range(4):
        positions.append(create_position(
            condition_id=f"medium_{i}",
            cash_pnl=500.0,
            total_bought=2000.0,  # <$3k threshold
            current_value=2500.0,
            category="Crypto"
        ))

    # 3 losers (small positions)
    for i in range(3):
        positions.append(create_position(
            condition_id=f"loss_{i}",
            cash_pnl=-200.0,
            total_bought=2000.0,  # <$3k threshold
            current_value=1800.0,
            category="Sports"
        ))

    return positions


def create_selective_betting_trader() -> List[Dict]:
    """
    Create positions for highly selective trader.

    Characteristics:
    - Only 15 positions (< 20 threshold)
    - 80% win rate
    - Suggests careful selection with information
    """
    positions = []

    # 12 winners
    for i in range(12):
        positions.append(create_position(
            condition_id=f"selective_{i}_win",
            cash_pnl=2000.0,
            total_bought=5000.0,
            current_value=7000.0,
            category="Politics" if i % 2 == 0 else "Crypto"
        ))

    # 3 losers
    for i in range(3):
        positions.append(create_position(
            condition_id=f"selective_{i}_loss",
            cash_pnl=-1000.0,
            total_bought=5000.0,
            current_value=4000.0,
            category="Sports"
        ))

    return positions


# =============================================================================
# Integration Tests - End-to-End Scenarios
# =============================================================================

class TestInsiderDetectionEndToEnd:
    """Test complete insider detection flow with realistic scenarios."""

    @pytest.mark.asyncio
    async def test_legitimate_trader_not_flagged(self, detector, mock_data_client, mock_session):
        """Test that legitimate high-performing trader is NOT flagged."""
        # Setup
        positions = create_legitimate_trader_positions()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries to return empty results (no timing data)
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0  # No snapshots
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xLegitimate123")

        # Verify
        assert result is not None
        assert result.win_rate == 0.7  # 7/10 = 70%
        assert result.insider_score < 0.7  # Should NOT be flagged
        assert result.flagged_for_review is False

        # Note: With updated thresholds (migration 067):
        # - 70% win rate triggers moderate_win_rate (threshold is 0.68)
        # - 10 positions with 70% WR triggers selective_betting (threshold is ≤20 positions, ≥0.68 WR)
        # These signals exist but have low enough score to not flag the trader
        assert len(result.signals) <= 2  # moderate_win_rate and/or selective_betting
        signal_types = {s.signal_type for s in result.signals}
        assert signal_types <= {'moderate_win_rate', 'selective_betting'}

        # Verify API call
        mock_data_client.get_user_positions.assert_called_once_with(
            user="0xLegitimate123",
            limit=500,
            sort_by="CASHPNL",
            sort_direction="DESC"
        )

    @pytest.mark.asyncio
    async def test_exceptional_win_rate_detected(self, detector, mock_data_client, mock_session):
        """Test detection of exceptional win rate (>80%)."""
        # Setup
        positions = create_suspicious_win_rate_positions()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xSuspicious123")

        # Verify
        assert result is not None
        assert result.win_rate == 0.9  # 9/10 = 90%
        assert result.insider_score > 0.5  # Should show some suspicion

        # Should have exceptional_win_rate signal
        win_rate_signals = [s for s in result.signals if s.signal_type == 'exceptional_win_rate']
        assert len(win_rate_signals) == 1
        assert win_rate_signals[0].value == 0.9
        assert win_rate_signals[0].confidence == 0.7

        # Should also have category_concentration signal (all Politics)
        concentration_signals = [s for s in result.signals if s.signal_type == 'category_concentration']
        assert len(concentration_signals) == 1
        assert concentration_signals[0].value >= 0.90  # 9/10 or 10/10 in Politics

    @pytest.mark.asyncio
    async def test_category_specialist_flagged(self, detector, mock_data_client, mock_session):
        """Test detection of suspicious category specialization."""
        # Setup
        positions = create_category_specialist_positions()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xPoliticsExpert")

        # Verify
        assert result is not None
        # Win rate is 14/15 = 93.3% (13 Politics wins + 1 Crypto win, 1 Politics loss)
        assert 0.92 <= result.win_rate <= 0.94

        # Should have category_concentration signal
        concentration_signals = [s for s in result.signals if s.signal_type == 'category_concentration']
        assert len(concentration_signals) == 1
        # 14/15 positions in Politics = 93.3% concentration
        assert concentration_signals[0].value >= 0.90
        assert concentration_signals[0].evidence['primary_category'] == 'Politics'

        # Should also have exceptional_win_rate signal (>80%)
        win_rate_signals = [s for s in result.signals if s.signal_type == 'exceptional_win_rate']
        assert len(win_rate_signals) == 1

    @pytest.mark.asyncio
    async def test_large_position_detection(self, detector, mock_data_client, mock_session):
        """Test detection of large position sizing pattern.

        Updated for migration 067 thresholds:
        - Large: $3,000 (lowered from $10k)
        - Very large: $15,000 (lowered from $25k)
        """
        # Setup
        positions = create_large_position_trader()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xWhale123")

        # Verify
        assert result is not None

        # Should have large_positions signal
        large_pos_signals = [s for s in result.signals if s.signal_type == 'large_positions']
        assert len(large_pos_signals) == 1

        # Verify large position ratio (5/12 = 41.7%)
        large_ratio = large_pos_signals[0].value
        assert large_ratio >= 0.41  # 5 out of 12 = 41.7%

        # Verify evidence contains expected metrics
        evidence = large_pos_signals[0].evidence
        assert 'large_position_ratio' in evidence
        assert 'very_large_count' in evidence
        assert evidence['very_large_count'] == 2  # 2 positions >$15k (new threshold)

    @pytest.mark.asyncio
    async def test_selective_betting_detection(self, detector, mock_data_client, mock_session):
        """Test detection of selective betting pattern (few positions, high win rate)."""
        # Setup
        positions = create_selective_betting_trader()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xSelective123")

        # Verify
        assert result is not None
        assert result.win_rate == 0.8  # 12/15 = 80%

        # Should have selective_betting signal
        selective_signals = [s for s in result.signals if s.signal_type == 'selective_betting']
        assert len(selective_signals) == 1

        # Verify evidence
        evidence = selective_signals[0].evidence
        assert evidence['total_positions'] == 15
        assert evidence['win_rate'] == 0.8
        assert 'selectivity_score' in evidence

    @pytest.mark.asyncio
    async def test_multiple_signals_high_score(self, detector, mock_data_client, mock_session):
        """Test that multiple signals increase insider score."""
        # Setup - combine multiple suspicious patterns
        positions = []

        # 18 positions, 85% win rate, all in Politics
        for i in range(17):
            positions.append(create_position(
                condition_id=f"multi_{i}_win",
                cash_pnl=2000.0,
                total_bought=15000.0,  # Large positions
                current_value=17000.0,
                category="Politics"
            ))

        # 3 losers
        for i in range(3):
            positions.append(create_position(
                condition_id=f"multi_{i}_loss",
                cash_pnl=-500.0,
                total_bought=5000.0,
                current_value=4500.0,
                category="Politics"
            ))

        mock_data_client.get_user_positions.return_value = positions

        # Mock database queries
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xMultiSignal")

        # Verify
        assert result is not None
        assert result.win_rate == 17/20  # 85%

        # Should have multiple signals
        assert len(result.signals) >= 3  # Win rate, concentration, large positions

        # Insider score should be boosted by multiple signals
        assert result.insider_score >= 0.6  # Should be elevated

        # Check if flagged (score >0.7 or high confidence with multiple signals)
        if result.insider_score > 0.7:
            assert result.flagged_for_review is True


class TestInsiderDetectionEdgeCases:
    """Test edge cases and error handling."""

    @pytest.mark.asyncio
    async def test_insufficient_positions(self, detector, mock_data_client, mock_session):
        """Test that traders with <5 positions (MIN_POSITIONS_GRADUATED) are skipped.

        Updated for migration 067: traders with 5-9 positions now get
        graduated analysis at reduced confidence. Only <5 returns None.
        """
        # Setup - only 4 positions (below graduated threshold)
        positions = [
            create_position(f"pos_{i}", 100.0, 500.0, 600.0)
            for i in range(4)
        ]
        mock_data_client.get_user_positions.return_value = positions

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xFewPositions")

        # Verify
        assert result is None  # Should return None for insufficient data

    @pytest.mark.asyncio
    async def test_no_positions(self, detector, mock_data_client, mock_session):
        """Test handling of trader with no positions."""
        # Setup
        mock_data_client.get_user_positions.return_value = []

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xNoPositions")

        # Verify
        assert result is None

    @pytest.mark.asyncio
    async def test_api_error_handling(self, detector, mock_data_client, mock_session):
        """Test graceful handling of API errors."""
        # Setup - API raises exception
        mock_data_client.get_user_positions.side_effect = Exception("API Error")

        # Execute
        result = await detector.analyze_trader_for_insider_signals("0xAPIError")

        # Verify - should return None, not raise
        assert result is None

    @pytest.mark.asyncio
    async def test_database_error_handling(self, detector, mock_data_client, mock_session):
        """Test handling of database errors during save."""
        # Setup
        positions = create_suspicious_win_rate_positions()
        mock_data_client.get_user_positions.return_value = positions

        # Mock database to fail on save
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []

        # First few calls succeed (queries), last call fails (save)
        call_count = 0
        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count > 3:  # After queries, fail on save
                raise Exception("Database error")
            return mock_result

        mock_session.execute.side_effect = side_effect

        # Execute - should still return result even if save fails
        result = await detector.analyze_trader_for_insider_signals("0xDBError")

        # Verify
        assert result is not None  # Analysis succeeds
        assert result.win_rate == 0.9
        # Save fails but analysis completes


class TestThresholdValidation:
    """Test that detection thresholds are reasonable and consistent."""

    @pytest.mark.asyncio
    async def test_win_rate_threshold_boundary(self, detector, mock_data_client, mock_session):
        """Test win rate exactly at threshold (72%) vs just above.

        Updated for migration 067: exceptional win rate threshold
        lowered from 80% to 72% to catch smart insiders.
        """
        # Setup positions with exactly 72% win rate (18/25)
        positions_at_threshold = []
        for i in range(18):
            positions_at_threshold.append(create_position(f"win_{i}", 500.0, 1000.0, 1500.0))
        for i in range(7):
            positions_at_threshold.append(create_position(f"loss_{i}", -300.0, 1000.0, 700.0))

        mock_data_client.get_user_positions.return_value = positions_at_threshold

        # Mock database
        mock_result = AsyncMock()
        mock_result.scalar.return_value = 0
        mock_result.fetchone.return_value = None
        mock_result.fetchall.return_value = []
        mock_session.execute.return_value = mock_result

        # Execute
        result_at = await detector.analyze_trader_for_insider_signals("0xAt72")

        # At 72% exactly, should NOT trigger exceptional (threshold is >72%)
        assert result_at is not None
        win_rate_signals = [s for s in result_at.signals if s.signal_type == 'exceptional_win_rate']
        assert len(win_rate_signals) == 0  # Should not trigger at exactly 72%

        # Note: 72% will trigger moderate_win_rate (threshold 68%) but not exceptional
        moderate_signals = [s for s in result_at.signals if s.signal_type == 'moderate_win_rate']
        assert len(moderate_signals) == 1  # Should trigger moderate at 72%

        # Now test just above (75% = 15/20)
        positions_above = []
        for i in range(15):
            positions_above.append(create_position(f"win_{i}", 500.0, 1000.0, 1500.0))
        for i in range(5):
            positions_above.append(create_position(f"loss_{i}", -300.0, 1000.0, 700.0))

        mock_data_client.get_user_positions.return_value = positions_above
        result_above = await detector.analyze_trader_for_insider_signals("0xAbove72")

        # Above 72%, should trigger exceptional
        assert result_above is not None
        win_rate_signals_above = [s for s in result_above.signals if s.signal_type == 'exceptional_win_rate']
        assert len(win_rate_signals_above) == 1  # Should trigger above 72%

    def test_threshold_consistency(self, detector):
        """Verify all thresholds are within reasonable ranges.

        Updated for migration 067 threshold changes:
        - Win rate: 80% → 72% (catch smart insiders at 70-78%)
        - Position thresholds: $10k → $3k (catch distributed trades)
        - Pre-news window: 48h → 168h (catch patient accumulators)
        - Category concentration: 80% → 75%
        """
        # Win rate thresholds (lowered to catch more sophisticated insiders)
        assert 0.70 <= detector.EXCEPTIONAL_WIN_RATE_THRESHOLD <= 0.85
        assert 0.78 <= detector.HIGH_ACCURACY_THRESHOLD <= 0.95
        assert detector.HIGH_ACCURACY_THRESHOLD > detector.EXCEPTIONAL_WIN_RATE_THRESHOLD

        # Timing windows (extended for patient accumulators)
        assert detector.EARLY_ENTRY_MIN_HOURS >= 1
        assert detector.EARLY_ENTRY_MAX_HOURS <= 168  # 7 days max
        assert detector.EARLY_ENTRY_MAX_HOURS > detector.EARLY_ENTRY_MIN_HOURS
        assert 24 <= detector.PRENEWS_WINDOW_HOURS <= 336  # Extended up to 14 days

        # Position requirements (lowered for graduated analysis)
        assert detector.MIN_POSITIONS_FOR_ANALYSIS >= 5
        assert detector.MIN_POSITIONS_GRADUATED >= 3
        assert detector.LARGE_POSITION_THRESHOLD >= 1000  # Lowered from $5k
        assert detector.VERY_LARGE_POSITION_THRESHOLD > detector.LARGE_POSITION_THRESHOLD

        # Selective betting
        assert detector.SELECTIVE_BETTING_MAX_POSITIONS <= detector.MIN_POSITIONS_FOR_ANALYSIS * 2
        assert 0.60 <= detector.SELECTIVE_BETTING_MIN_WIN_RATE <= 0.80

        # Category concentration
        assert 0.70 <= detector.HIGH_CATEGORY_CONCENTRATION <= 0.95


class TestScoreCalculations:
    """Test score calculation logic."""

    def test_insider_score_no_signals(self, detector):
        """Test score calculation with no signals."""
        signals = []
        score = detector._calculate_insider_score(signals)
        assert score == 0.0

    def test_insider_score_single_signal(self, detector):
        """Test score calculation with single signal."""
        signals = [
            InsiderSignal(
                signal_type='exceptional_win_rate',
                value=0.90,
                confidence=0.80,
                description='Test',
                evidence={}
            )
        ]
        score = detector._calculate_insider_score(signals)

        # Score should equal value when only one signal
        assert 0.85 <= score <= 0.95

    def test_insider_score_multiple_signals_boost(self, detector):
        """Test that 3+ signals get a boost in score."""
        # Create 3 signals
        signals = [
            InsiderSignal('sig1', 0.70, 0.80, 'Test1', {}),
            InsiderSignal('sig2', 0.75, 0.85, 'Test2', {}),
            InsiderSignal('sig3', 0.80, 0.90, 'Test3', {}),
        ]

        score = detector._calculate_insider_score(signals)

        # With 3+ signals, score should be boosted (×1.2, max 1.0)
        # Base: (0.70*0.80 + 0.75*0.85 + 0.80*0.90) / (0.80+0.85+0.90) = ~0.75
        # Boosted: 0.75 * 1.2 = 0.90
        assert 0.85 <= score <= 1.0  # Should be elevated

    def test_confidence_calculation(self, detector):
        """Test confidence calculation logic."""
        # Single signal - lower confidence
        single_signal = [InsiderSignal('sig1', 0.90, 0.80, 'Test', {})]
        confidence_single = detector._calculate_confidence(single_signal)

        # Multiple diverse signals - higher confidence
        multiple_signals = [
            InsiderSignal('win_rate', 0.90, 0.80, 'Test1', {}),
            InsiderSignal('category', 0.85, 0.75, 'Test2', {}),
            InsiderSignal('large_pos', 0.80, 0.70, 'Test3', {}),
        ]
        confidence_multiple = detector._calculate_confidence(multiple_signals)

        # More signals with diversity should have higher confidence
        assert confidence_multiple > confidence_single


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
