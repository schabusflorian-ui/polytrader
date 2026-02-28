"""
Integration tests for unified signals with real strategies.

Tests the complete integration of unified signals with the existing strategy system.
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.signals.polymarket.trade_planner import TradePlanner
from polytrader.signals.polymarket.signal_fusion_engine import SignalFusionEngine
from polytrader.signals.polymarket.signal_collector import SignalCollector
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from polytrader.signals.polymarket.signal_adapter import SignalAdapter
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.signals.polymarket.unified_signals import UnifiedSignal
from polytrader.core.types import SignalDirection
from polytrader.core.models_polymarket import Market, Outcome


@pytest.fixture
def test_outcomes():
    """Create test outcomes (stored separately from market)."""
    return [
        Outcome(id="yes", market_id="test_market_123", name="Yes", price=Decimal("0.6")),
        Outcome(id="no", market_id="test_market_123", name="No", price=Decimal("0.4")),
    ]


@pytest.fixture
def test_market():
    """Create a test market."""
    return Market(
        id="test_market_123",
        question="Will it rain tomorrow?",
        description="Test market",
        category="weather",
        market_type="binary",
        volume_24h=Decimal("10000"),
        liquidity=Decimal("50000"),
        start_date=datetime.now(timezone.utc) - timedelta(days=1),
        end_date=datetime.now(timezone.utc) + timedelta(days=1),
    )


@pytest.fixture
def test_database():
    """Create a test database (mock for now)."""
    from unittest.mock import MagicMock
    db = MagicMock()
    db.session = MagicMock()
    db.async_session = AsyncMock()
    return db


class TestUnifiedSignalsWithTradePlanner:
    """Test unified signals integration with TradePlanner."""
    
    def test_trade_planner_initialization_with_unified_signals(self, test_database):
        """Test TradePlanner initializes with unified signals enabled."""
        planner = TradePlanner(
            database=test_database,
            enable_unified_signals=True,
        )
        
        assert planner.enable_unified_signals is True
        assert planner.signal_fusion_engine is not None or not planner.enable_unified_signals
        # If initialization failed, it should disable unified signals gracefully
    
    def test_trade_planner_initialization_without_unified_signals(self, test_database):
        """Test TradePlanner works normally without unified signals."""
        planner = TradePlanner(
            database=test_database,
            enable_unified_signals=False,
        )
        
        assert planner.enable_unified_signals is False
        assert planner.signal_fusion_engine is None
        assert planner.signal_collector is None


class TestSignalAdapter:
    """Test signal adapter compatibility layer."""
    
    def test_unified_to_aggregated_conversion(self):
        """Test converting UnifiedSignal to AggregatedSignal."""
        unified = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="yes",
            direction="BUY",
            strength=0.75,
            confidence=0.8,
            contributing_signals={
                "whale_net_flow": 0.6,
                "orderbook_imbalance": 0.5,
            },
            signal_weights={
                "whale_net_flow": 0.15,
                "orderbook_imbalance": 0.20,
            },
            primary_reason="Strong whale buying",
        )
        
        aggregated = SignalAdapter.unified_to_aggregated(unified)
        
        assert isinstance(aggregated, AggregatedSignal)
        assert aggregated.market_id == "test_market"
        assert aggregated.outcome_id == "yes"
        assert aggregated.direction == SignalDirection.LONG
        assert aggregated.strength == 0.75
        assert aggregated.confidence == 0.8
        assert "whale_net_flow" in aggregated.contributing_strategies
        assert "orderbook_imbalance" in aggregated.contributing_strategies
    
    def test_aggregated_to_unified_conversion(self):
        """Test converting AggregatedSignal to UnifiedSignal."""
        aggregated = AggregatedSignal(
            market_id="test_market",
            outcome_id="yes",
            direction=SignalDirection.LONG,
            strength=0.75,
            confidence=0.8,
            contributing_strategies=["momentum", "trend"],
            strategy_weights={"momentum": 0.5, "trend": 0.5},
        )
        
        unified = SignalAdapter.aggregated_to_unified(
            aggregated,
            sources={"momentum": 0.6, "trend": 0.7},
            signal_id="test_signal_123",
        )
        
        assert isinstance(unified, UnifiedSignal)
        assert unified.market_id == "test_market"
        assert unified.outcome_id == "yes"
        assert unified.direction == "BUY"
        assert unified.strength == 0.75
        assert unified.confidence == 0.8
    
    def test_round_trip_conversion(self):
        """Test AggregatedSignal → UnifiedSignal → AggregatedSignal preserves data."""
        original = AggregatedSignal(
            market_id="test_market",
            outcome_id="yes",
            direction=SignalDirection.LONG,
            strength=0.75,
            confidence=0.8,
            contributing_strategies=["momentum", "trend"],
            strategy_weights={"momentum": 0.5, "trend": 0.5},
        )
        
        # Convert to UnifiedSignal
        unified = SignalAdapter.aggregated_to_unified(
            original,
            sources={"momentum": 0.6, "trend": 0.7},
            signal_id="test_signal_123",
        )
        
        # Convert back to AggregatedSignal
        recovered = SignalAdapter.unified_to_aggregated(unified)
        
        # Verify key properties preserved
        assert recovered.market_id == original.market_id
        assert recovered.outcome_id == original.outcome_id
        assert recovered.direction == original.direction
        assert recovered.strength == original.strength
        assert recovered.confidence == original.confidence


class TestSignalFusionWithStrategies:
    """Test signal fusion engine with strategy signals."""
    
    @pytest.mark.asyncio
    async def test_fusion_engine_with_strategy_signals(self, test_database, test_market):
        """Test fusion engine can incorporate strategy signals."""
        # Create mock collector that returns strategy signals
        collector = MagicMock(spec=SignalCollector)
        collector.collect_signals = AsyncMock(return_value={
            "strategy_signals": {
                "score": 0.7,
                "confidence": 0.75,
                "num_strategies": 3,
                "age_seconds": 10.0,
                "timestamp": datetime.now(timezone.utc),
            },
            "whale_net_flow": {
                "score": 0.6,
                "age_seconds": 15.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })
        
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,
        )
        
        unified_signal = await fusion_engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="yes",
            timeout_ms=1000,
        )
        
        assert unified_signal is not None
        assert len(unified_signal.contributing_signals) >= 2
        assert "strategy_signals" in unified_signal.contributing_signals
        assert "whale_net_flow" in unified_signal.contributing_signals


class TestPerformanceComparison:
    """Test comparing unified signals vs strategy-only performance."""
    
    def test_signal_scoring_comparison(self):
        """Test unified signals generally have higher confidence than single strategies."""
        from polytrader.signals.polymarket.signal_scorer import SignalScorer
        
        scorer = SignalScorer()
        
        # Single-source signal (lower confidence expected)
        single_source = UnifiedSignal.create(
            market_id="test",
            outcome_id="yes",
            direction="BUY",
            strength=0.7,
            confidence=0.65,
            contributing_signals={"whale_net_flow": 0.7},
            signal_weights={"whale_net_flow": 1.0},
            primary_reason="Whale buying",
        )
        
        # Multi-source signal (higher confidence expected)
        multi_source = UnifiedSignal.create(
            market_id="test",
            outcome_id="yes",
            direction="BUY",
            strength=0.75,
            confidence=0.85,
            contributing_signals={
                "whale_net_flow": 0.7,
                "orderbook_imbalance": 0.6,
                "strategy_signals": 0.7,
            },
            signal_weights={
                "whale_net_flow": 0.15,
                "orderbook_imbalance": 0.20,
                "strategy_signals": 0.20,
            },
            primary_reason="Multi-source agreement",
        )
        
        single_score = scorer.score_signal(single_source)
        multi_score = scorer.score_signal(multi_source)
        
        # Multi-source should generally score higher
        assert multi_score > single_score


class TestSignalAgreement:
    """Test signal agreement detection."""
    
    def test_high_agreement_detection(self):
        """Test detecting when multiple sources agree."""
        signal = UnifiedSignal.create(
            market_id="test",
            outcome_id="yes",
            direction="BUY",
            strength=0.8,
            confidence=0.85,
            contributing_signals={
                "whale_net_flow": 0.7,
                "orderbook_imbalance": 0.6,
                "strategy_signals": 0.75,
            },
            signal_weights={
                "whale_net_flow": 0.15,
                "orderbook_imbalance": 0.20,
                "strategy_signals": 0.20,
            },
            primary_reason="Strong agreement",
        )
        
        agreement = signal.get_agreement_score()
        
        # All sources agree (all positive for BUY)
        assert agreement >= 0.9
    
    def test_low_agreement_detection(self):
        """Test detecting when sources disagree."""
        signal = UnifiedSignal.create(
            market_id="test",
            outcome_id="yes",
            direction="BUY",
            strength=0.6,
            confidence=0.55,
            contributing_signals={
                "whale_net_flow": 0.7,
                "orderbook_imbalance": -0.3,  # Contrary signal
                "strategy_signals": 0.5,
            },
            signal_weights={
                "whale_net_flow": 0.15,
                "orderbook_imbalance": 0.20,
                "strategy_signals": 0.20,
            },
            primary_reason="Mixed signals",
        )
        
        agreement = signal.get_agreement_score()
        
        # One source disagrees
        assert agreement < 0.8


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
