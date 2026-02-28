"""
Integration tests for unified signals system.

Tests end-to-end signal fusion, validation, and monitoring.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.signals.polymarket.unified_signals import UnifiedSignal
from polytrader.signals.polymarket.signal_registry import SignalRegistry, SignalSourceMetadata
from polytrader.signals.polymarket.signal_collector import SignalCollector
from polytrader.signals.polymarket.signal_fusion_engine import SignalFusionEngine
from polytrader.signals.polymarket.signal_scorer import SignalScorer
from polytrader.signals.polymarket.signal_adapter import SignalAdapter
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
from polytrader.core.types import SignalDirection


class TestUnifiedSignalModel:
    """Test UnifiedSignal model."""
    
    def test_create_unified_signal(self):
        """Test creating a unified signal."""
        signal = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="test_outcome",
            direction="BUY",
            strength=0.75,
            confidence=0.8,
            contributing_signals={"whale_net_flow": 0.6, "orderbook_imbalance": 0.5},
            signal_weights={"whale_net_flow": 0.15, "orderbook_imbalance": 0.20},
            primary_reason="Strong whale buying",
            supporting_reasons=["Orderbook imbalance"],
        )
        
        assert signal.market_id == "test_market"
        assert signal.direction == "BUY"
        assert signal.strength == 0.75
        assert signal.confidence == 0.8
        assert signal.is_actionable()
        assert not signal.is_expired()
    
    def test_signal_agreement_score(self):
        """Test agreement score calculation."""
        signal = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="test_outcome",
            direction="BUY",
            strength=0.75,
            confidence=0.8,
            contributing_signals={
                "whale_net_flow": 0.6,
                "orderbook_imbalance": 0.5,
                "insider_risk": -0.2,  # Contrary signal
            },
            signal_weights={"whale_net_flow": 0.15, "orderbook_imbalance": 0.20, "insider_risk": 0.10},
            primary_reason="Test",
        )
        
        agreement = signal.get_agreement_score()
        assert 0.0 <= agreement <= 1.0
        # 2 agreeing, 1 disagreeing = 2/3 = 0.67
        assert abs(agreement - 0.67) < 0.01


class TestSignalRegistry:
    """Test signal source registry."""
    
    def test_get_base_weights(self):
        """Test getting base weights."""
        weights = SignalRegistry.get_base_weights()
        
        assert isinstance(weights, dict)
        assert len(weights) > 0
        
        # Weights should sum to approximately 1.0
        total = sum(weights.values())
        assert abs(total - 1.0) < 0.01
    
    def test_validate_weights(self):
        """Test weight validation."""
        assert SignalRegistry.validate_weights()
    
    def test_get_source(self):
        """Test getting individual source."""
        source = SignalRegistry.get_source("whale_net_flow")
        
        assert source is not None
        assert source.source_id == "whale_net_flow"
        assert 0.0 < source.weight <= 1.0
    
    def test_get_enabled_sources(self):
        """Test getting enabled sources."""
        sources = SignalRegistry.get_enabled_sources()
        
        assert isinstance(sources, dict)
        assert all(s.enabled for s in sources.values())


class TestSignalAdapter:
    """Test signal adapter compatibility layer."""
    
    def test_unified_to_aggregated(self):
        """Test converting UnifiedSignal to AggregatedSignal."""
        unified = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="test_outcome",
            direction="BUY",
            strength=0.75,
            confidence=0.8,
            contributing_signals={"whale_net_flow": 0.6},
            signal_weights={"whale_net_flow": 0.15},
            primary_reason="Test",
        )
        
        aggregated = SignalAdapter.unified_to_aggregated(unified)
        
        assert isinstance(aggregated, AggregatedSignal)
        assert aggregated.market_id == "test_market"
        assert aggregated.outcome_id == "test_outcome"
        assert aggregated.direction == SignalDirection.LONG
        assert aggregated.strength == 0.75
        assert aggregated.confidence == 0.8
    
    def test_aggregated_to_unified(self):
        """Test converting AggregatedSignal to UnifiedSignal."""
        aggregated = AggregatedSignal(
            market_id="test_market",
            outcome_id="test_outcome",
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
        assert unified.direction == "BUY"
        assert unified.strength == 0.75


@pytest.mark.asyncio
class TestSignalFusionEngine:
    """Test signal fusion engine."""
    
    async def test_fuse_signals_basic(self):
        """Test basic signal fusion."""
        # Create mock components
        registry = SignalRegistry()
        
        collector = MagicMock(spec=SignalCollector)
        collector.collect_signals = AsyncMock(return_value={
            "whale_net_flow": {
                "score": 0.6,
                "age_seconds": 10.0,
                "timestamp": datetime.now(timezone.utc),
            },
            "orderbook_imbalance": {
                "score": 0.5,
                "age_seconds": 5.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })
        
        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,
        )
        
        # Generate signal
        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )
        
        assert signal is not None
        assert signal.direction in ["BUY", "SELL", "NEUTRAL"]
        assert 0.0 <= signal.strength <= 1.0
        assert 0.0 <= signal.confidence <= 1.0
        assert len(signal.contributing_signals) >= 2
    
    async def test_insufficient_sources(self):
        """Test fusion with insufficient sources.

        Note: whale_net_flow, insider_risk, and orderbook_imbalance are now
        trusted single sources and will NOT return None. Use a non-trusted
        source to test the insufficient sources behavior.
        """
        registry = SignalRegistry()

        collector = MagicMock(spec=SignalCollector)
        # Use "strategy_signals" which is NOT a trusted single source
        collector.collect_signals = AsyncMock(return_value={
            "strategy_signals": {
                "score": 0.6,
                "age_seconds": 10.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })

        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,
        )

        # Should return None (insufficient sources - strategy_signals is not trusted)
        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )

        assert signal is None

    async def test_trusted_single_source_allowed(self):
        """Test that trusted single sources (whale, insider, orderbook) are allowed.

        Phase 2 paper trading change: whale_net_flow, insider_risk, and
        orderbook_imbalance can generate signals without requiring 2+ sources.
        """
        registry = SignalRegistry()

        collector = MagicMock(spec=SignalCollector)
        # Use whale_net_flow - a trusted single source
        collector.collect_signals = AsyncMock(return_value={
            "whale_net_flow": {
                "score": 0.7,
                "age_seconds": 10.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })

        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,  # Still requires 2 sources normally
        )

        # Should return a valid signal (whale_net_flow is trusted)
        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )

        # Trusted single source should generate a signal
        assert signal is not None
        assert signal.strength > 0

    async def test_signal_staleness(self):
        """Test staleness detection."""
        registry = SignalRegistry()
        
        collector = MagicMock(spec=SignalCollector)
        collector.collect_signals = AsyncMock(return_value={
            "whale_net_flow": {
                "score": 0.6,
                "age_seconds": 400.0,  # Stale (> 300s)
                "timestamp": datetime.now(timezone.utc) - timedelta(seconds=400),
            },
            "orderbook_imbalance": {
                "score": 0.5,
                "age_seconds": 5.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })
        
        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            staleness_threshold_seconds=300,
        )
        
        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )
        
        assert signal is not None
        assert signal.is_stale

    async def test_single_source_agreement_score_is_zero(self):
        """Test that single-source signals get agreement_score = 0.0.

        Regression test: Single sources should NOT get agreement_score = 1.0
        (agreeing with themselves). This ensures the confidence penalty is applied.
        """
        registry = SignalRegistry()

        collector = MagicMock(spec=SignalCollector)
        # Single trusted source
        collector.collect_signals = AsyncMock(return_value={
            "whale_net_flow": {
                "score": 0.7,
                "confidence": 0.8,
                "age_seconds": 0.0,
                "timestamp": datetime.now(timezone.utc),
            },
        })

        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,
        )

        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )

        assert signal is not None
        # Single source should have 0.0 agreement (not 1.0)
        assert signal.get_agreement_score() == 0.0
        # This should trigger the 0.8x confidence penalty
        # Original confidence 0.8 * 0.8 = 0.64 (approximately)
        assert signal.confidence < 0.8  # Less than original due to penalty

    async def test_time_decay_applied_to_old_signals(self):
        """Test that time decay is applied to signals with age_seconds > 0.

        Signals that report age should have reduced influence via exponential decay.
        At 5% decay per day: 7 days old = 0.70 decay factor.
        """
        registry = SignalRegistry()

        collector = MagicMock(spec=SignalCollector)
        # Two sources: one fresh, one 7 days old
        collector.collect_signals = AsyncMock(return_value={
            "whale_net_flow": {
                "score": 0.8,  # Strong positive
                "confidence": 0.8,
                "age_seconds": 7 * 86400,  # 7 days old
                "timestamp": datetime.now(timezone.utc) - timedelta(days=7),
            },
            "orderbook_imbalance": {
                "score": 0.2,  # Weak positive
                "confidence": 0.6,
                "age_seconds": 0.0,  # Fresh
                "timestamp": datetime.now(timezone.utc),
            },
        })

        engine = SignalFusionEngine(
            registry=registry,
            collector=collector,
            min_sources=2,
        )

        signal = await engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="test_outcome",
            timeout_ms=1000,
        )

        assert signal is not None
        # The old whale signal should be decayed, so final strength
        # should be closer to the fresh orderbook signal than the whale signal
        # If no decay, whale would dominate. With decay, orderbook has more influence.
        assert signal.strength < 0.7  # Less than raw whale signal due to decay


class TestSignalScorer:
    """Test signal scorer."""
    
    def test_score_signal(self):
        """Test signal scoring."""
        scorer = SignalScorer()
        
        signal = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="test_outcome",
            direction="BUY",
            strength=0.75,
            confidence=0.8,
            contributing_signals={"whale_net_flow": 0.6},
            signal_weights={"whale_net_flow": 0.15},
            primary_reason="Test",
            signal_quality="high",
            expected_edge=0.12,
        )
        
        score = scorer.score_signal(signal)
        
        assert 0.0 <= score <= 100.0
        # High quality, high edge should have good score
        assert score > 50.0
    
    def test_score_low_quality_signal(self):
        """Test scoring low quality signal."""
        scorer = SignalScorer()
        
        signal = UnifiedSignal.create(
            market_id="test_market",
            outcome_id="test_outcome",
            direction="BUY",
            strength=0.3,
            confidence=0.4,
            contributing_signals={"whale_net_flow": 0.2},
            signal_weights={"whale_net_flow": 0.15},
            primary_reason="Test",
            signal_quality="low",
            expected_edge=0.02,
            is_stale=True,
        )
        
        score = scorer.score_signal(signal)
        
        assert 0.0 <= score <= 100.0
        # Low quality, stale signal should have low score
        assert score < 30.0
    
    @pytest.mark.asyncio
    async def test_rank_signals(self):
        """Test signal ranking."""
        scorer = SignalScorer()
        
        signals = [
            UnifiedSignal.create(
                market_id=f"market_{i}",
                outcome_id="outcome",
                direction="BUY",
                strength=0.5 + i * 0.1,
                confidence=0.6 + i * 0.1,
                contributing_signals={"whale_net_flow": 0.5},
                signal_weights={"whale_net_flow": 0.15},
                primary_reason="Test",
            )
            for i in range(5)
        ]
        
        ranked = await scorer.rank_signals(signals)
        
        assert len(ranked) == len(signals)
        # Should be sorted by score (highest first)
        scores = [scorer.score_signal(s) for s in ranked]
        assert scores == sorted(scores, reverse=True)
    
    def test_filter_actionable(self):
        """Test filtering actionable signals."""
        scorer = SignalScorer()
        
        signals = [
            UnifiedSignal.create(
                market_id="market_1",
                outcome_id="outcome",
                direction="BUY",
                strength=0.8,
                confidence=0.8,
                contributing_signals={"whale_net_flow": 0.6},
                signal_weights={"whale_net_flow": 0.15},
                primary_reason="Strong signal",
            ),
            UnifiedSignal.create(
                market_id="market_2",
                outcome_id="outcome",
                direction="NEUTRAL",  # Not actionable
                strength=0.3,
                confidence=0.4,
                contributing_signals={"whale_net_flow": 0.1},
                signal_weights={"whale_net_flow": 0.15},
                primary_reason="Weak signal",
            ),
        ]
        
        actionable = scorer.filter_actionable(signals, min_score=50.0)
        
        # Only the first signal should be actionable
        assert len(actionable) == 1
        assert actionable[0].market_id == "market_1"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
