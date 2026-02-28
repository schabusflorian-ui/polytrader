"""
Unit tests for Fresh Wallet Detector.

Tests the core detection logic for suspicious fresh wallet activity including:
- Suspicion score calculations with multiple factors
- Alert type determination
- Confidence scoring
- Threshold validations
- Edge cases and boundary conditions
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict
from unittest.mock import AsyncMock, MagicMock

import pytest

from polytrader.analytics.factors.fresh_wallet_detector import (
    FreshWalletDetector,
    FreshWalletAlert,
    WalletProfile,
    AlertType,
)


@pytest.fixture
def mock_session():
    """Create mock async database session."""
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.fixture
def mock_data_client():
    """Create mock Polymarket Data API client."""
    client = MagicMock()
    client.get_user_positions = MagicMock(return_value=[])
    return client


@pytest.fixture
def detector(mock_session, mock_data_client):
    """Create fresh wallet detector instance."""
    return FreshWalletDetector(
        session=mock_session,
        data_client=mock_data_client
    )


class TestSuspicionScoreCalculation:
    """Test overall suspicion score calculation with various scenarios."""

    @pytest.mark.asyncio
    async def test_brand_new_wallet_large_trade_niche_market(self, detector):
        """Test brand new wallet making large trade in niche market = high score.

        Updated for migration 067 threshold changes:
        - Large trade: $5k → $2.5k
        - Very large: $25k → $15k
        - Niche market: $100k → $75k
        - Liquidity dominance: 20% → 15%
        """
        wallet = WalletProfile(
            address="0xBrandNew",
            first_seen_timestamp=datetime.now(timezone.utc),
            wallet_age_hours=Decimal("0"),
            is_fresh=True,
            total_trades=0,
            total_volume_usd=Decimal("0")
        )

        market_context = {
            "volume_24h": Decimal("30000"),  # Niche market (<$75k)
            "liquidity": Decimal("50000"),
        }

        trade_size = Decimal("15000")  # 30% of liquidity, at very_large threshold

        score, factors = await detector._calculate_suspicion_score(
            wallet=wallet,
            trade_size_usd=trade_size,
            market_context=market_context,
            trade_timestamp=datetime.now(timezone.utc),
            is_first_trade=True
        )

        # Should have high scores across multiple factors
        assert factors["fresh_wallet"] == Decimal("1.0")  # Brand new (<24h)
        assert factors["large_bet"] == Decimal("1.0")  # $15k = very_large threshold ($15k)
        assert factors["niche_market"] == Decimal("1.0")  # <$50k volume (very niche)
        # Liquidity dominance: 30% is >= 20% (mid tier) but not >= 50%, so 0.7
        assert factors["liquidity_dominance"] == Decimal("0.7")  # 30% in 20-50% range
        assert factors["first_trade_timing"] == Decimal("1.0")  # First trade
        assert factors["high_conviction"] == Decimal("1.0")  # First trade = high conviction

        # Overall score should be high (weighted average)
        assert score >= Decimal("0.8")

    @pytest.mark.asyncio
    async def test_moderate_suspicion_scenario(self, detector):
        """Test moderate suspicion: 2.5-day old wallet, $4k trade, normal market.

        Updated for migration 067: thresholds lowered.
        - Large: $2.5k, Very large: $15k
        - $4k is in $2.5k-$5k range (large)
        """
        wallet = WalletProfile(
            address="0xModerate",
            first_seen_timestamp=datetime.now(timezone.utc) - timedelta(hours=60),
            wallet_age_hours=Decimal("60"),  # Clearly < 72h
            is_fresh=True,
            total_trades=2,
            total_volume_usd=Decimal("5000")
        )

        market_context = {
            "volume_24h": Decimal("200000"),  # Normal volume (>$75k)
            "liquidity": Decimal("150000"),
        }

        trade_size = Decimal("4000")  # $4k in $2.5k-$5k range (large)

        score, factors = await detector._calculate_suspicion_score(
            wallet=wallet,
            trade_size_usd=trade_size,
            market_context=market_context,
            trade_timestamp=datetime.now(timezone.utc),
            is_first_trade=False
        )

        # Should have moderate scores
        assert factors["fresh_wallet"] == Decimal("0.8")  # 60h (< 72h)
        assert factors["large_bet"] == Decimal("0.5")  # $4k is in $2.5k-$5k range
        assert factors["first_trade_timing"] == Decimal("0.7")  # 2 trades (<=3)

        # Moderate overall score
        assert Decimal("0.4") <= score <= Decimal("0.7")

    @pytest.mark.asyncio
    async def test_low_suspicion_scenario(self, detector):
        """Test low suspicion: Older wallet, small trade."""
        wallet = WalletProfile(
            address="0xLegit",
            first_seen_timestamp=datetime.now(timezone.utc) - timedelta(days=180),
            wallet_age_hours=Decimal("4320"),  # 180 days
            is_fresh=False,
            total_trades=50,
            total_volume_usd=Decimal("100000")
        )

        market_context = {
            "volume_24h": Decimal("500000"),
            "liquidity": Decimal("300000"),
        }

        trade_size = Decimal("6000")  # 2% of liquidity

        score, factors = await detector._calculate_suspicion_score(
            wallet=wallet,
            trade_size_usd=trade_size,
            market_context=market_context,
            trade_timestamp=datetime.now(timezone.utc),
            is_first_trade=False
        )

        # Should have low scores
        assert factors["fresh_wallet"] == Decimal("0.0")  # Old wallet (>=168h)
        assert factors["first_trade_timing"] == Decimal("0.2")  # Many trades (>3)
        assert factors["high_conviction"] == Decimal("0.3")  # Small % of total

        # Low overall score
        assert score < Decimal("0.4")

    @pytest.mark.asyncio
    async def test_wallet_age_scoring_boundaries(self, detector):
        """Test wallet age factor scoring at boundary thresholds."""
        market_context = {"volume_24h": Decimal("100000"), "liquidity": Decimal("50000")}

        # < 24 hours = 1.0
        wallet_24h = WalletProfile(
            address="0x1", wallet_age_hours=Decimal("23"), is_fresh=True
        )
        score_24h, factors_24h = await detector._calculate_suspicion_score(
            wallet_24h, Decimal("10000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_24h["fresh_wallet"] == Decimal("1.0")

        # < 72 hours = 0.8
        wallet_72h = WalletProfile(
            address="0x2", wallet_age_hours=Decimal("50"), is_fresh=True
        )
        score_72h, factors_72h = await detector._calculate_suspicion_score(
            wallet_72h, Decimal("10000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_72h["fresh_wallet"] == Decimal("0.8")

        # < 168 hours (7 days) = 0.6
        wallet_168h = WalletProfile(
            address="0x3", wallet_age_hours=Decimal("100"), is_fresh=True
        )
        score_168h, factors_168h = await detector._calculate_suspicion_score(
            wallet_168h, Decimal("10000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_168h["fresh_wallet"] == Decimal("0.6")

        # >= 168 hours = 0.0
        wallet_old = WalletProfile(
            address="0x4", wallet_age_hours=Decimal("200"), is_fresh=False
        )
        score_old, factors_old = await detector._calculate_suspicion_score(
            wallet_old, Decimal("10000"), market_context, datetime.now(timezone.utc), False
        )
        assert factors_old["fresh_wallet"] == Decimal("0.0")

    @pytest.mark.asyncio
    async def test_trade_size_factor_boundaries(self, detector):
        """Test trade size factor scoring at threshold boundaries.

        Updated for migration 067:
        - Large: $2.5k (was $5k)
        - 2x large: $5k (was $10k)
        - Very large: $15k (was $25k)
        """
        wallet = WalletProfile(address="0xTest", wallet_age_hours=Decimal("0"), is_fresh=True)
        market_context = {"volume_24h": Decimal("100000"), "liquidity": Decimal("100000")}

        # >= $15k = 1.0 (very large threshold)
        score_15k_plus, factors_15k_plus = await detector._calculate_suspicion_score(
            wallet, Decimal("20000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_15k_plus["large_bet"] == Decimal("1.0")

        # >= $15k = 1.0 (at very large threshold)
        score_15k, factors_15k = await detector._calculate_suspicion_score(
            wallet, Decimal("15000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_15k["large_bet"] == Decimal("1.0")

        # >= $5k = 0.8 (large * 2)
        score_5k, factors_5k = await detector._calculate_suspicion_score(
            wallet, Decimal("7500"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_5k["large_bet"] == Decimal("0.8")

        # >= $2.5k = 0.5 (large)
        score_2_5k, factors_2_5k = await detector._calculate_suspicion_score(
            wallet, Decimal("4000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_2_5k["large_bet"] == Decimal("0.5")

        # < $2.5k = 0.0
        score_small, factors_small = await detector._calculate_suspicion_score(
            wallet, Decimal("2000"), market_context, datetime.now(timezone.utc), True
        )
        assert factors_small["large_bet"] == Decimal("0.0")

    @pytest.mark.asyncio
    async def test_liquidity_dominance_boundaries(self, detector):
        """Test liquidity dominance factor at threshold boundaries."""
        wallet = WalletProfile(address="0xTest", wallet_age_hours=Decimal("0"), is_fresh=True)
        liquidity = Decimal("100000")

        # >= 50% = 1.0
        market_50pct = {"volume_24h": Decimal("100000"), "liquidity": liquidity}
        score_50, factors_50 = await detector._calculate_suspicion_score(
            wallet, Decimal("55000"), market_50pct, datetime.now(timezone.utc), True
        )
        assert factors_50["liquidity_dominance"] == Decimal("1.0")

        # >= 20% = 0.7
        score_20, factors_20 = await detector._calculate_suspicion_score(
            wallet, Decimal("25000"), market_50pct, datetime.now(timezone.utc), True
        )
        assert factors_20["liquidity_dominance"] == Decimal("0.7")

        # >= 10% = 0.4
        score_10, factors_10 = await detector._calculate_suspicion_score(
            wallet, Decimal("12000"), market_50pct, datetime.now(timezone.utc), True
        )
        assert factors_10["liquidity_dominance"] == Decimal("0.4")

        # < 10% = 0.1
        score_5, factors_5 = await detector._calculate_suspicion_score(
            wallet, Decimal("5000"), market_50pct, datetime.now(timezone.utc), True
        )
        assert factors_5["liquidity_dominance"] == Decimal("0.1")

    @pytest.mark.asyncio
    async def test_niche_market_boundaries(self, detector):
        """Test niche market factor at volume thresholds.

        Updated for migration 067:
        - Niche market threshold: $100k → $75k
        """
        wallet = WalletProfile(address="0xTest", wallet_age_hours=Decimal("0"), is_fresh=True)

        # < $50k = 1.0 (very niche)
        market_niche = {"volume_24h": Decimal("30000"), "liquidity": Decimal("50000")}
        score_niche, factors_niche = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), market_niche, datetime.now(timezone.utc), True
        )
        assert factors_niche["niche_market"] == Decimal("1.0")

        # < $75k = 0.7 (niche threshold lowered from $100k)
        market_small = {"volume_24h": Decimal("60000"), "liquidity": Decimal("100000")}
        score_small, factors_small = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), market_small, datetime.now(timezone.utc), True
        )
        assert factors_small["niche_market"] == Decimal("0.7")

        # >= $75k = 0.3 (normal market, threshold lowered from $100k)
        market_normal = {"volume_24h": Decimal("100000"), "liquidity": Decimal("200000")}
        score_normal, factors_normal = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), market_normal, datetime.now(timezone.utc), True
        )
        assert factors_normal["niche_market"] == Decimal("0.3")


class TestAlertTypeDetermination:
    """Test alert type determination logic."""

    def test_fresh_large_bet_alert_type(self, detector):
        """Test fresh_large_bet alert when both factors are high."""
        factors = {
            "fresh_wallet": Decimal("0.8"),
            "large_bet": Decimal("0.7"),
            "niche_market": Decimal("0.3"),
            "liquidity_dominance": Decimal("0.4"),
            "high_conviction": Decimal("0.5"),
        }

        alert_type = detector._determine_alert_type(factors)
        assert alert_type == AlertType.FRESH_LARGE_BET

    def test_niche_market_entry_alert_type(self, detector):
        """Test niche_market_entry when niche factor is highest."""
        factors = {
            "fresh_wallet": Decimal("0.4"),
            "large_bet": Decimal("0.3"),
            "niche_market": Decimal("1.0"),  # Highest
            "liquidity_dominance": Decimal("0.5"),
            "high_conviction": Decimal("0.4"),
        }

        alert_type = detector._determine_alert_type(factors)
        assert alert_type == AlertType.NICHE_MARKET_ENTRY

    def test_high_conviction_alert_type(self, detector):
        """Test high_conviction when conviction factor is highest."""
        factors = {
            "fresh_wallet": Decimal("0.4"),
            "large_bet": Decimal("0.4"),
            "niche_market": Decimal("0.3"),
            "liquidity_dominance": Decimal("0.4"),
            "high_conviction": Decimal("0.9"),  # Highest
        }

        alert_type = detector._determine_alert_type(factors)
        assert alert_type == AlertType.HIGH_CONVICTION

    def test_liquidity_dominant_alert_type(self, detector):
        """Test liquidity_dominant when liquidity factor is highest."""
        factors = {
            "fresh_wallet": Decimal("0.3"),
            "large_bet": Decimal("0.4"),
            "niche_market": Decimal("0.3"),
            "liquidity_dominance": Decimal("1.0"),  # Highest
            "high_conviction": Decimal("0.4"),
        }

        alert_type = detector._determine_alert_type(factors)
        assert alert_type == AlertType.LIQUIDITY_DOMINANT


class TestConfidenceCalculation:
    """Test confidence scoring logic."""

    def test_base_confidence(self, detector):
        """Test base confidence with no modifiers."""
        wallet = WalletProfile(address="0xBase", is_fresh=True)
        factors = {
            "fresh_wallet": Decimal("0.5"),
            "large_bet": Decimal("0.5"),
        }

        confidence = detector._calculate_confidence(wallet, factors)
        # Base = 0.5, no high factors, not very fresh
        assert confidence == Decimal("0.5")

    def test_high_factors_boost_confidence(self, detector):
        """Test confidence boost from multiple high factors."""
        wallet = WalletProfile(address="0xMulti", is_fresh=True)
        factors = {
            "fresh_wallet": Decimal("0.8"),  # High
            "large_bet": Decimal("0.9"),     # High
            "niche_market": Decimal("0.85"),  # High
            "liquidity_dominance": Decimal("0.75"),  # High
        }

        confidence = detector._calculate_confidence(wallet, factors)
        # Base 0.5 + (4 high factors * 0.1) = 0.9
        assert confidence >= Decimal("0.8")

    def test_very_fresh_wallet_boost(self, detector):
        """Test confidence boost for <24h wallet."""
        wallet = WalletProfile(
            address="0xFresh",
            wallet_age_hours=Decimal("12"),
            is_fresh=True
        )
        factors = {}

        confidence = detector._calculate_confidence(wallet, factors)
        # Base 0.5 + fresh boost 0.1 = 0.6
        assert confidence == Decimal("0.6")

    def test_bot_penalty(self, detector):
        """Test confidence penalty for suspected bots."""
        wallet = WalletProfile(
            address="0xBot",
            is_fresh=True,
            is_suspected_bot=True
        )
        factors = {}

        confidence = detector._calculate_confidence(wallet, factors)
        # Base 0.5 - bot penalty 0.3 = 0.2
        assert confidence == Decimal("0.2")

    def test_arbitrageur_penalty(self, detector):
        """Test confidence penalty for suspected arbitrageurs."""
        wallet = WalletProfile(
            address="0xArb",
            is_fresh=True,
            is_suspected_arbitrageur=True
        )
        factors = {}

        confidence = detector._calculate_confidence(wallet, factors)
        # Base 0.5 - arb penalty 0.2 = 0.3
        assert confidence == Decimal("0.3")

    def test_market_maker_penalty(self, detector):
        """Test confidence penalty for market makers."""
        wallet = WalletProfile(
            address="0xMM",
            is_fresh=True,
            is_market_maker=True
        )
        factors = {}

        confidence = detector._calculate_confidence(wallet, factors)
        # Base 0.5 - MM penalty 0.2 = 0.3
        assert confidence == Decimal("0.3")

    def test_confidence_bounds(self, detector):
        """Test confidence stays within 0-1 bounds."""
        # Test upper bound
        wallet_high = WalletProfile(
            address="0xHigh",
            wallet_age_hours=Decimal("5"),
            is_fresh=True
        )
        factors_high = {
            "factor1": Decimal("1.0"),
            "factor2": Decimal("1.0"),
            "factor3": Decimal("1.0"),
            "factor4": Decimal("1.0"),
            "factor5": Decimal("1.0"),
            "factor6": Decimal("1.0"),
        }
        confidence_high = detector._calculate_confidence(wallet_high, factors_high)
        assert confidence_high <= Decimal("1.0")

        # Test lower bound
        wallet_low = WalletProfile(
            address="0xLow",
            is_fresh=True,
            is_suspected_bot=True,
            is_suspected_arbitrageur=True,
            is_market_maker=True
        )
        factors_low = {}
        confidence_low = detector._calculate_confidence(wallet_low, factors_low)
        assert confidence_low >= Decimal("0.0")


class TestThresholdValidation:
    """Test detection thresholds are properly configured.

    Updated for migration 067 threshold changes:
    - Large trade: $5k → $2.5k
    - Very large: $25k → $15k
    - Niche market: $100k → $75k
    - Liquidity dominance: 20% → 15%
    - High conviction: 80% → 75%
    """

    def test_fresh_wallet_age_threshold(self, detector):
        """Test fresh wallet age threshold is 7 days (168 hours)."""
        assert detector.FRESH_WALLET_AGE_HOURS == 168

    def test_large_trade_threshold(self, detector):
        """Test large trade threshold is $2,500 (lowered from $5k)."""
        assert detector.LARGE_TRADE_THRESHOLD_USD == Decimal("2500")

    def test_very_large_trade_threshold(self, detector):
        """Test very large trade threshold is $15,000 (lowered from $25k)."""
        assert detector.VERY_LARGE_TRADE_THRESHOLD_USD == Decimal("15000")

    def test_niche_market_threshold(self, detector):
        """Test niche market volume threshold is $75k (lowered from $100k)."""
        assert detector.NICHE_MARKET_VOLUME_THRESHOLD == Decimal("75000")

    def test_liquidity_dominance_threshold(self, detector):
        """Test liquidity dominance threshold is 15% (lowered from 20%)."""
        assert detector.LIQUIDITY_DOMINANCE_THRESHOLD == Decimal("0.15")

    def test_high_conviction_threshold(self, detector):
        """Test high conviction threshold is 75% (lowered from 80%)."""
        assert detector.HIGH_CONVICTION_THRESHOLD == Decimal("0.75")

    def test_scoring_weights_sum_to_one(self, detector):
        """Test scoring weights sum to 1.0."""
        total_weight = sum(detector.WEIGHTS.values())
        assert abs(total_weight - 1.0) < 0.001  # Allow small floating point error


class TestEdgeCases:
    """Test edge cases and error handling."""

    @pytest.mark.asyncio
    async def test_null_wallet_age(self, detector):
        """Test handling of null wallet age."""
        wallet = WalletProfile(
            address="0xNull",
            wallet_age_hours=None,  # No age data
            is_fresh=True
        )

        market_context = {}

        score, factors = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), market_context, datetime.now(timezone.utc), True
        )

        # Should treat as 0 age (most suspicious)
        assert factors["fresh_wallet"] == Decimal("1.0")

    @pytest.mark.asyncio
    async def test_missing_market_context(self, detector):
        """Test handling of missing market context."""
        wallet = WalletProfile(address="0xTest", wallet_age_hours=Decimal("0"), is_fresh=True)

        # Empty market context
        score, factors = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), {}, datetime.now(timezone.utc), True
        )

        # Should use defaults
        assert "niche_market" in factors
        assert "liquidity_dominance" in factors
        assert Decimal("0") <= score <= Decimal("1")

    @pytest.mark.asyncio
    async def test_zero_liquidity(self, detector):
        """Test handling of zero liquidity."""
        wallet = WalletProfile(address="0xTest", wallet_age_hours=Decimal("0"), is_fresh=True)
        market_context = {"volume_24h": Decimal("100000"), "liquidity": Decimal("0")}

        score, factors = await detector._calculate_suspicion_score(
            wallet, Decimal("10000"), market_context, datetime.now(timezone.utc), True
        )

        # Should use default liquidity score
        assert factors["liquidity_dominance"] == Decimal("0.5")

    @pytest.mark.asyncio
    async def test_extremely_large_trade(self, detector):
        """Test handling of extremely large trade ($1M+)."""
        wallet = WalletProfile(address="0xWhale", wallet_age_hours=Decimal("0"), is_fresh=True)
        market_context = {"liquidity": Decimal("2000000"), "volume_24h": Decimal("1000000")}

        score, factors = await detector._calculate_suspicion_score(
            wallet, Decimal("1000000"), market_context, datetime.now(timezone.utc), True
        )

        # Max trade score
        assert factors["large_bet"] == Decimal("1.0")
        # Should still calculate valid suspicion
        assert Decimal("0") <= score <= Decimal("1")
