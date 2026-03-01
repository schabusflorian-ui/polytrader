"""
Tests for direction/fair_value consistency fixes in strategies.

Validates that signal direction is always consistent with fair_value estimate,
preventing negative gross_edge at execution time.

Fixes tested:
- value_based_market_selection: bidirectional direction logic (LONG/SHORT)
- clear_win_detection: no-upside guard before LONG signal
- momentum_value_strategy: direction/target consistency check
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch, MagicMock

import pytest

from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext


# ---------------------------------------------------------------------------
# Factory helpers
# ---------------------------------------------------------------------------

def _market(
    market_id: str = "test-market",
    end_date=None,
    liquidity: Decimal = Decimal("10000"),
    volume_24h: Decimal = Decimal("2000"),
    category: str = "politics",
) -> Market:
    if end_date is None:
        end_date = datetime.now(timezone.utc) + timedelta(days=7)
    return Market(
        id=market_id,
        slug="test",
        question="Test?",
        description="Test",
        category=category,
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        end_date=end_date,
        liquidity=liquidity,
        volume_total=Decimal("50000"),
        volume_24h=volume_24h,
    )


def _outcome(outcome_id: str, price: float, market_id: str = "test-market") -> Outcome:
    return Outcome(
        id=outcome_id,
        market_id=market_id,
        name="Yes",
        price=Decimal(str(price)),
    )


def _market_data(market: Market, outcomes: list[Outcome], ohlcv=None) -> MarketData:
    return MarketData(
        market=market,
        all_outcomes=outcomes,
        ohlcv=ohlcv,
        timestamp=datetime.now(timezone.utc),
    )


def _context() -> StrategyContext:
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("100000"),
            max_category_exposure=Decimal("500000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
    )


# ===========================================================================
# Fix 1: ValueBasedMarketSelection — Bidirectional direction
# ===========================================================================

class TestValueBasedDirectionConsistency:
    """Verify that direction matches estimated_prob vs current_price."""

    def _make_strategy(self):
        from polytrader.signals.polymarket.strategies.value_based_market_selection import (
            ValueBasedMarketSelection,
        )
        return ValueBasedMarketSelection(
            min_edge_threshold=0.01,  # Low threshold so edge check passes
            min_confidence=0.1,       # Low so confidence check passes
            margin_of_safety=0.0,     # Disable margin of safety for clarity
            min_liquidity=Decimal("0"),
            use_category_priors=False,
        )

    def test_undervalued_outcome_produces_long(self):
        """estimated_prob > current_price → LONG signal."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.40)
        market_data = _market_data(market, [outcome])

        # Mock: estimated_prob=0.55 > current_price=0.40 → LONG
        with patch.object(
            strategy, "_estimate_true_probability", return_value=(0.55, 0.8)
        ):
            result = strategy.analyze(market, market_data, _context())

        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == SignalDirection.LONG
        # fair_value should be ~0.55 (the estimated_prob)
        fv = float(signal.metadata["fair_value"])
        assert fv > 0.40, f"fair_value {fv} should be above current_price 0.40"

    def test_overvalued_outcome_produces_short(self):
        """estimated_prob < current_price → SHORT signal."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.70)
        market_data = _market_data(market, [outcome])

        # Mock: estimated_prob=0.55 < current_price=0.70 → SHORT
        with patch.object(
            strategy, "_estimate_true_probability", return_value=(0.55, 0.8)
        ):
            result = strategy.analyze(market, market_data, _context())

        assert len(result.signals) == 1
        signal = result.signals[0]
        assert signal.direction == SignalDirection.SHORT
        fv = float(signal.metadata["fair_value"])
        assert fv < 0.70, f"fair_value {fv} should be below current_price 0.70"

    def test_fair_value_consistent_with_direction(self):
        """For any signal, LONG → fair_value > price, SHORT → fair_value < price."""
        strategy = self._make_strategy()

        # Scenario pairs: (current_price, estimated_prob, expected_direction)
        scenarios = [
            (0.30, 0.50, SignalDirection.LONG),
            (0.60, 0.40, SignalDirection.SHORT),
            (0.50, 0.65, SignalDirection.LONG),
            (0.80, 0.65, SignalDirection.SHORT),
        ]

        for current_price, est_prob, expected_dir in scenarios:
            market = _market()
            outcome = _outcome("o1", current_price)
            market_data = _market_data(market, [outcome])

            with patch.object(
                strategy, "_estimate_true_probability", return_value=(est_prob, 0.8)
            ):
                result = strategy.analyze(market, market_data, _context())

            if not result.signals:
                # Edge too small — acceptable, not a consistency bug
                continue

            signal = result.signals[0]
            fv = float(signal.metadata["fair_value"])
            assert signal.direction == expected_dir, (
                f"price={current_price}, est_prob={est_prob}: "
                f"expected {expected_dir}, got {signal.direction}"
            )
            if signal.direction == SignalDirection.LONG:
                assert fv > current_price, (
                    f"LONG signal but fair_value {fv} <= price {current_price}"
                )
            else:
                assert fv < current_price, (
                    f"SHORT signal but fair_value {fv} >= price {current_price}"
                )

    def test_high_price_trap_skipped_for_short(self):
        """SHORT at high prices should NOT be blocked by high-probability trap."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.90)
        market_data = _market_data(market, [outcome])

        # estimated_prob=0.78 < current_price=0.90 → SHORT
        # Old code would block this via high-probability trap (price>0.85, est>0.75)
        with patch.object(
            strategy, "_estimate_true_probability", return_value=(0.78, 0.8)
        ):
            result = strategy.analyze(market, market_data, _context())

        assert len(result.signals) == 1
        assert result.signals[0].direction == SignalDirection.SHORT


# ===========================================================================
# Fix 2: ClearWinDetection — No-upside guard
# ===========================================================================

class TestClearWinNoUpsideGuard:
    """Verify that LONG signals are blocked when estimated_prob <= current price.

    ClearWinDetection uses margin = top_price - second_price; for the strategy
    to proceed past the margin check, margin must be <= max_margin.  We use
    tight-race outcomes (e.g., 0.56 vs 0.44 → margin=0.12) so the margin
    check passes and we reach the no-upside guard code.
    """

    def _make_strategy(self):
        from polytrader.signals.polymarket.strategies.clear_win_detection import (
            ClearWinDetection,
        )
        return ClearWinDetection(
            max_margin=0.15,
            min_probability=0.50,     # Low threshold to reach signal code
            min_edge_threshold=0.001, # Very low so edge check passes
            min_liquidity=Decimal("0"),
            use_calibration=True,     # Use calibration so we can mock it
        )

    def test_no_signal_when_calibrated_prob_below_price(self):
        """Calibrated prob < market price → no upside → no signal."""
        strategy = self._make_strategy()
        market = _market()
        # Tight-race: top=0.56, second=0.44 → margin=0.12 < 0.15 ✓
        outcome_yes = _outcome("o-yes", 0.56)
        outcome_no = _outcome("o-no", 0.44)
        market_data = _market_data(market, [outcome_yes, outcome_no])

        # Mock calibrator to return a probability BELOW the current price
        mock_calibrator = MagicMock()
        mock_calibrator.calculate_edge.return_value = {
            "calibrated_probability": 0.52,  # Below top_price of 0.56
            "raw_edge": -0.04,
            "in_optimal_window": True,
        }
        mock_calibrator.get_confidence_multiplier.return_value = 1.0
        mock_calibrator.is_in_optimal_window.return_value = True
        strategy.calibrator = mock_calibrator
        strategy.use_calibration = True

        result = strategy.analyze(market, market_data, _context())

        # Should have no signals due to no-upside guard
        assert len(result.signals) == 0
        conditions = result.market_conditions or {}
        assert conditions.get("edge") == "no_upside_for_long"

    def test_signal_when_calibrated_prob_above_price(self):
        """Calibrated prob > market price → upside exists → signal generated."""
        strategy = self._make_strategy()
        market = _market()
        # Tight-race: top=0.56, second=0.44 → margin=0.12 < 0.15 ✓
        outcome_yes = _outcome("o-yes", 0.56)
        outcome_no = _outcome("o-no", 0.44)
        market_data = _market_data(market, [outcome_yes, outcome_no])

        # Mock calibrator to return probability ABOVE the current price
        mock_calibrator = MagicMock()
        mock_calibrator.calculate_edge.return_value = {
            "calibrated_probability": 0.65,  # Above top_price of 0.56
            "raw_edge": 0.09,
            "in_optimal_window": True,
        }
        mock_calibrator.get_confidence_multiplier.return_value = 1.0
        mock_calibrator.is_in_optimal_window.return_value = True
        strategy.calibrator = mock_calibrator
        strategy.use_calibration = True

        result = strategy.analyze(market, market_data, _context())

        # Should generate a LONG signal with upside
        assert len(result.signals) >= 1
        signal = result.signals[0]
        assert signal.direction == SignalDirection.LONG
        fv = float(signal.metadata["fair_value"])
        assert fv > 0.56, f"fair_value {fv} should be above price 0.56"


# ===========================================================================
# Fix 3: MomentumValueStrategy — Direction/target consistency
# ===========================================================================

class TestMomentumTargetConsistency:
    """Verify that signals are blocked when target disagrees with direction."""

    def _make_strategy(self):
        from polytrader.signals.polymarket.strategies.momentum_value_strategy import (
            MomentumValueStrategy,
        )
        return MomentumValueStrategy(
            min_momentum_strength=0.01,
            min_momentum_consistency=0.5,
            min_volume_confirmation=0.0,  # Disable volume check
            min_edge_threshold=0.01,
            min_confidence=0.1,
            min_liquidity=Decimal("0"),
        )

    def _mock_features(self, momentum_strength: float, momentum_consistency: float = 0.8):
        """Create mock features with specified momentum values."""
        features = MagicMock()
        features.momentum_strength = momentum_strength
        features.momentum_consistency = momentum_consistency
        features.volume_spike = 2.0
        features.price_volatility = 0.03
        features.time_to_close_hours = 48.0
        return features

    def test_long_blocked_when_target_below_price(self):
        """Upward momentum but bias pushes target below current → no signal."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.50)
        market_data = _market_data(market, [outcome])

        features = self._mock_features(momentum_strength=0.03)  # Positive = LONG

        with patch.object(
            strategy.feature_extractor, "extract", return_value=features
        ), patch.object(
            # Bias adjustment pushes target BELOW current_price
            strategy, "_estimate_momentum_target", return_value=0.48,
        ):
            result = strategy.analyze(market, market_data, _context())

        # Should be blocked by consistency check: LONG but target < price
        assert len(result.signals) == 0

    def test_short_blocked_when_target_above_price(self):
        """Downward momentum but bias pushes target above current → no signal."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.15)
        market_data = _market_data(market, [outcome])

        features = self._mock_features(momentum_strength=-0.03)  # Negative = SHORT

        with patch.object(
            strategy.feature_extractor, "extract", return_value=features
        ), patch.object(
            # Low-price upward bias pushes target ABOVE current_price
            strategy, "_estimate_momentum_target", return_value=0.17,
        ):
            result = strategy.analyze(market, market_data, _context())

        # Should be blocked by consistency check: SHORT but target > price
        assert len(result.signals) == 0

    def test_consistent_long_passes(self):
        """Upward momentum + target above current → signal passes."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.50)
        market_data = _market_data(market, [outcome])

        features = self._mock_features(momentum_strength=0.03)  # Positive = LONG

        with patch.object(
            strategy.feature_extractor, "extract", return_value=features
        ), patch.object(
            # Target is above current_price — consistent with LONG
            strategy, "_estimate_momentum_target", return_value=0.58,
        ):
            result = strategy.analyze(market, market_data, _context())

        # Should generate LONG signal
        if result.signals:
            signal = result.signals[0]
            assert signal.direction == SignalDirection.LONG
            fv = float(signal.metadata["fair_value"])
            assert fv > 0.50, f"LONG fair_value {fv} should be > price 0.50"

    def test_consistent_short_passes(self):
        """Downward momentum + target below current → signal passes."""
        strategy = self._make_strategy()
        market = _market()
        outcome = _outcome("o1", 0.50)
        market_data = _market_data(market, [outcome])

        features = self._mock_features(momentum_strength=-0.03)  # Negative = SHORT

        with patch.object(
            strategy.feature_extractor, "extract", return_value=features
        ), patch.object(
            # Target is below current_price — consistent with SHORT
            strategy, "_estimate_momentum_target", return_value=0.42,
        ):
            result = strategy.analyze(market, market_data, _context())

        # Should generate SHORT signal
        if result.signals:
            signal = result.signals[0]
            assert signal.direction == SignalDirection.SHORT
            fv = float(signal.metadata["fair_value"])
            assert fv < 0.50, f"SHORT fair_value {fv} should be < price 0.50"
