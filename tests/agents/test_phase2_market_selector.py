"""
Tests for Phase 2: Agent Market Selector with Dynamic Learning.

Validates that agents can filter markets and learn optimal criteria.
"""

from unittest.mock import Mock, MagicMock, patch
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from polytrader.agents.market_selector import (
    AgentMarketSelector,
    MarketCriteria,
    MarketFeatures,
)
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.execution.trade_lifecycle import TradeOutcome
from polytrader.core.models import Signal, SignalDirection


class TestMarketCriteria:
    """Test MarketCriteria dataclass."""

    def test_market_criteria_creation(self):
        """Test creating MarketCriteria with various fields."""
        criteria = MarketCriteria(
            min_liquidity=Decimal("100000"),
            max_spread_bps=50.0,
            min_volume_24h=Decimal("10000"),
            categories=["politics", "crypto"],
            confidence=0.7,
        )

        assert criteria.min_liquidity == Decimal("100000")
        assert criteria.max_spread_bps == 50.0
        assert criteria.min_volume_24h == Decimal("10000")
        assert criteria.categories == ["politics", "crypto"]
        assert criteria.confidence == 0.7

    def test_market_criteria_defaults(self):
        """Test default values for MarketCriteria."""
        criteria = MarketCriteria()

        assert criteria.min_liquidity is None
        assert criteria.max_liquidity is None
        assert criteria.confidence == 0.5
        assert criteria.sample_size == 0


class TestBaselineCriteria:
    """Test preset baseline criteria."""

    def test_agent_01_baseline(self):
        """Test agent_01 (Value Hunter) baseline criteria."""
        selector = AgentMarketSelector()
        criteria = selector.get_criteria("agent_01")

        assert criteria.min_mispricing_score == 0.15
        assert criteria.max_liquidity == Decimal("50000")
        assert "politics" in criteria.categories
        assert criteria.min_time_to_resolution_hours == 24.0
        assert criteria.confidence == 0.3  # Low confidence initially

    def test_agent_06_baseline(self):
        """Test agent_06 (Market Maker) baseline criteria."""
        selector = AgentMarketSelector()
        criteria = selector.get_criteria("agent_06")

        assert criteria.min_liquidity == Decimal("100000")
        assert criteria.max_spread_bps == 50.0
        assert criteria.min_volume_24h == Decimal("10000")

    def test_agent_15_baseline(self):
        """Test agent_15 (Microstructure) baseline criteria."""
        selector = AgentMarketSelector()
        criteria = selector.get_criteria("agent_15")

        assert criteria.min_orderbook_depth == 5
        assert criteria.min_liquidity == Decimal("50000")
        assert criteria.max_spread_bps == 100.0

    def test_unknown_agent_baseline(self):
        """Test unknown agent gets default criteria."""
        selector = AgentMarketSelector()
        criteria = selector.get_criteria("agent_99")

        # Should return permissive default
        assert criteria.min_liquidity is None
        assert criteria.max_liquidity is None
        assert criteria.confidence == 0.0


class TestMarketFiltering:
    """Test market filtering logic."""

    def test_filter_by_liquidity_min(self):
        """Test filtering by minimum liquidity."""
        selector = AgentMarketSelector()

        # Create test markets
        market_high_liq = Market(
            id="market_1",
            question="Will X happen?",
            status=MarketStatus.OPEN,
        )

        market_low_liq = Market(
            id="market_2",
            question="Will Y happen?",
            status=MarketStatus.OPEN,
        )

        markets = [market_high_liq, market_low_liq]

        market_data = {
            "market_1": {"liquidity": Decimal("200000")},
            "market_2": {"liquidity": Decimal("50000")},
        }

        # Override agent_06 to have min liquidity 100k
        selector._criteria_cache["agent_06"] = MarketCriteria(
            min_liquidity=Decimal("100000")
        )

        filtered = selector.filter_markets("agent_06", markets, market_data)

        # Only market_1 should pass (liquidity >= 100k)
        assert len(filtered) == 1
        assert filtered[0].id == "market_1"

    def test_filter_by_liquidity_max(self):
        """Test filtering by maximum liquidity."""
        selector = AgentMarketSelector()

        market_high_liq = Market(
            id="market_1",
            question="Will X happen?",
            status=MarketStatus.OPEN,
        )

        market_low_liq = Market(
            id="market_2",
            question="Will Y happen?",
            status=MarketStatus.OPEN,
        )

        markets = [market_high_liq, market_low_liq]

        market_data = {
            "market_1": {"liquidity": Decimal("200000")},
            "market_2": {"liquidity": Decimal("30000")},
        }

        # agent_01 wants max liquidity 50k (illiquid markets)
        selector._criteria_cache["agent_01"] = MarketCriteria(
            max_liquidity=Decimal("50000")
        )

        filtered = selector.filter_markets("agent_01", markets, market_data)

        # Only market_2 should pass (liquidity <= 50k)
        assert len(filtered) == 1
        assert filtered[0].id == "market_2"

    def test_filter_by_spread(self):
        """Test filtering by spread."""
        selector = AgentMarketSelector()

        market_tight = Market(id="market_1", question="X?", status=MarketStatus.OPEN)
        market_wide = Market(id="market_2", question="Y?", status=MarketStatus.OPEN)

        markets = [market_tight, market_wide]

        market_data = {
            "market_1": {"spread_bps": 30.0},
            "market_2": {"spread_bps": 80.0},
        }

        # agent_06 wants max spread 50bps
        selector._criteria_cache["agent_06"] = MarketCriteria(
            max_spread_bps=50.0
        )

        filtered = selector.filter_markets("agent_06", markets, market_data)

        # Only market_1 should pass (spread <= 50bps)
        assert len(filtered) == 1
        assert filtered[0].id == "market_1"

    def test_filter_by_volume(self):
        """Test filtering by 24h volume."""
        selector = AgentMarketSelector()

        market_high_vol = Market(id="market_1", question="X?", status=MarketStatus.OPEN)
        market_low_vol = Market(id="market_2", question="Y?", status=MarketStatus.OPEN)

        markets = [market_high_vol, market_low_vol]

        market_data = {
            "market_1": {"volume_24h": Decimal("15000")},
            "market_2": {"volume_24h": Decimal("3000")},
        }

        # agent_06 wants min volume 10k
        selector._criteria_cache["agent_06"] = MarketCriteria(
            min_volume_24h=Decimal("10000")
        )

        filtered = selector.filter_markets("agent_06", markets, market_data)

        # Only market_1 should pass (volume >= 10k)
        assert len(filtered) == 1
        assert filtered[0].id == "market_1"

    def test_filter_too_restrictive_fallback(self):
        """Test that overly restrictive filters fall back to top markets."""
        selector = AgentMarketSelector()

        # Create 20 markets
        markets = [
            Market(id=f"market_{i}", question=f"Q{i}?", status=MarketStatus.OPEN)
            for i in range(20)
        ]

        # All have low liquidity
        market_data = {
            f"market_{i}": {
                "liquidity": Decimal("1000"),
                "volume_24h": Decimal(str(1000 + i * 100)),
            }
            for i in range(20)
        }

        # Set very high liquidity requirement (nobody matches)
        selector._criteria_cache["agent_06"] = MarketCriteria(
            min_liquidity=Decimal("1000000")
        )

        filtered = selector.filter_markets("agent_06", markets, market_data)

        # Should fall back to top 20 by volume
        assert len(filtered) == 20


class TestDynamicLearning:
    """Test dynamic learning from trade outcomes."""

    @patch("polytrader.agents.market_selector.get_engine")
    def test_learn_from_winning_trade(self, mock_get_engine):
        """Test learning updates criteria after winning trade."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        selector = AgentMarketSelector()

        # Create winning trade outcome
        outcome = TradeOutcome(
            trade_id="trade_1",
            agent_name="agent_06",
            strategy_name="orderflow_strategy",
            entry_timestamp=datetime.now(timezone.utc),
            entry_price=Decimal("0.55"),
            position_size=Decimal("100"),
            original_signal=Signal(
                market_id="market_1",
                outcome_id="outcome_yes",
                direction=SignalDirection.LONG,
                strength=0.8,
                source="orderflow_strategy",
            ),
            exit_timestamp=datetime.now(timezone.utc),
            exit_price=Decimal("0.65"),
            realized_pnl=Decimal("10.0"),
            return_pct=Decimal("18.18"),
            was_profitable=True,
            hold_duration_hours=2.0,
            market_id="market_1",
            outcome_id="outcome_yes",
        )

        # Market features for this trade
        features = MarketFeatures(
            market_id="market_1",
            liquidity=Decimal("150000"),
            spread_bps=35.0,
            volume_24h=Decimal("12000"),
        )

        # Learn from outcome
        selector.learn_from_outcome("agent_06", outcome, features)

        # Verify database insert was called
        assert mock_conn.execute.called
        assert mock_conn.commit.called

    def test_compute_optimal_criteria_insufficient_data(self):
        """Test that insufficient data returns current criteria."""
        selector = AgentMarketSelector()

        # Only 10 outcomes (need 30 minimum)
        outcomes = []
        for i in range(10):
            outcome = TradeOutcome(
                trade_id=f"trade_{i}",
                agent_name="agent_06",
                strategy_name="orderflow",
                entry_timestamp=datetime.now(timezone.utc),
                entry_price=Decimal("0.5"),
                position_size=Decimal("100"),
                original_signal=None,
                exit_timestamp=datetime.now(timezone.utc),
                exit_price=Decimal("0.6"),
                realized_pnl=Decimal("10"),
                return_pct=Decimal("20"),
                was_profitable=True,
                hold_duration_hours=1.0,
                market_id=f"market_{i}",
                outcome_id="yes",
            )

            features = MarketFeatures(
                market_id=f"market_{i}",
                liquidity=Decimal("100000"),
                spread_bps=50.0,
                volume_24h=Decimal("10000"),
            )

            outcomes.append((outcome, features))

        # Should return current criteria (not enough data)
        criteria = selector._compute_optimal_criteria("agent_06", outcomes)
        assert criteria.min_liquidity == Decimal("100000")  # Baseline


    def test_median_calculation(self):
        """Test median calculation helper."""
        selector = AgentMarketSelector()

        # Odd number of values
        assert selector._median([1, 2, 3, 4, 5]) == 3

        # Even number of values
        assert selector._median([1, 2, 3, 4]) == 2.5

        # Empty list
        assert selector._median([]) == 0

        # Decimals
        median = selector._median([Decimal("10"), Decimal("20"), Decimal("30")])
        assert median == Decimal("20")


class TestPersistence:
    """Test criteria persistence to database."""

    @patch("polytrader.agents.market_selector.get_engine")
    def test_persist_criteria(self, mock_get_engine):
        """Test persisting criteria to database."""
        # Mock database
        mock_conn = MagicMock()
        mock_engine = MagicMock()
        mock_engine.connect.return_value.__enter__.return_value = mock_conn
        mock_get_engine.return_value = mock_engine

        selector = AgentMarketSelector()

        criteria = MarketCriteria(
            min_liquidity=Decimal("100000"),
            max_spread_bps=50.0,
            confidence=0.75,
            sample_size=100,
            last_updated=datetime.now(timezone.utc),
        )

        selector._persist_criteria("agent_06", criteria)

        # Verify SQL was executed
        assert mock_conn.execute.called
        assert mock_conn.commit.called


# Run with: pytest tests/agents/test_phase2_market_selector.py -v -s
