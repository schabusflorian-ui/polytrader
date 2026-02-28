"""
Performance tests for unified signals system.

Tests latency, throughput, and scalability of the unified signals engine.
"""

import pytest
import asyncio
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from polytrader.signals.polymarket.signal_fusion_engine import SignalFusionEngine
from polytrader.signals.polymarket.signal_collector import SignalCollector
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from polytrader.signals.polymarket.signal_scorer import SignalScorer
from polytrader.signals.polymarket.unified_signals import UnifiedSignal
from polytrader.core.models_polymarket import Market, Outcome
from decimal import Decimal


def create_test_market(market_id: str = "test_market") -> Market:
    """Create a test market for performance testing."""
    return Market(
        id=market_id,
        question=f"Test market {market_id}",
        description="Performance test market",
        category="test",
        market_type="binary",
        volume_24h=Decimal("10000"),
        liquidity=Decimal("50000"),
        start_date=datetime.now(timezone.utc) - timedelta(days=1),
        end_date=datetime.now(timezone.utc) + timedelta(days=1),
    )


def create_test_outcome(outcome_id: str, market_id: str, name: str = "Yes", price: Decimal = Decimal("0.6")) -> Outcome:
    """Create a test outcome for performance testing."""
    return Outcome(
        id=outcome_id,
        market_id=market_id,
        name=name,
        price=price,
    )


@pytest.fixture
def mock_collector():
    """Create a mock signal collector."""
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
        "strategy_signals": {
            "score": 0.7,
            "confidence": 0.75,
            "age_seconds": 8.0,
            "timestamp": datetime.now(timezone.utc),
        },
    })
    return collector


@pytest.mark.performance
class TestSignalGenerationLatency:
    """Test signal generation latency requirements."""
    
    @pytest.mark.asyncio
    async def test_single_signal_generation_latency(self, mock_collector):
        """Test single unified signal generation meets latency target (<750ms)."""
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=mock_collector,
            min_sources=2,
        )
        
        start = time.time()
        
        signal = await fusion_engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="yes",
            timeout_ms=750,
        )
        
        duration_ms = (time.time() - start) * 1000
        
        # Should complete within 750ms target
        assert duration_ms < 750, f"Latency {duration_ms:.1f}ms exceeds target"
        assert signal is not None
    
    @pytest.mark.asyncio
    async def test_signal_generation_p95_latency(self, mock_collector):
        """Test p95 latency over multiple signal generations."""
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=mock_collector,
            min_sources=2,
        )
        
        latencies = []
        num_runs = 20
        
        for i in range(num_runs):
            start = time.time()
            
            signal = await fusion_engine.generate_unified_signal(
                market_id=f"test_market_{i}",
                outcome_id="yes",
                timeout_ms=750,
            )
            
            duration_ms = (time.time() - start) * 1000
            latencies.append(duration_ms)
        
        # Calculate p95
        latencies.sort()
        p95_index = int(len(latencies) * 0.95)
        p95_latency = latencies[p95_index]
        
        avg_latency = sum(latencies) / len(latencies)
        max_latency = max(latencies)
        
        print(f"\nLatency stats over {num_runs} runs:")
        print(f"  Average: {avg_latency:.1f}ms")
        print(f"  p95: {p95_latency:.1f}ms")
        print(f"  Max: {max_latency:.1f}ms")
        
        # p95 should be under target
        assert p95_latency < 750, f"p95 latency {p95_latency:.1f}ms exceeds target"


@pytest.mark.performance
class TestParallelSignalGeneration:
    """Test parallel signal generation performance."""
    
    @pytest.mark.asyncio
    async def test_parallel_signal_generation_10_markets(self, mock_collector):
        """Test generating signals for 10 markets in parallel."""
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=mock_collector,
            min_sources=2,
        )
        
        # Create markets and their default outcome IDs
        market_data = [(f"market_{i}", "yes") for i in range(10)]
        
        start = time.time()
        
        signals = await asyncio.gather(*[
            fusion_engine.generate_unified_signal(market_id, outcome_id)
            for market_id, outcome_id in market_data
        ])
        
        duration_seconds = time.time() - start
        
        successful_signals = [s for s in signals if s is not None]
        
        print(f"\nParallel generation (10 markets):")
        print(f"  Duration: {duration_seconds:.2f}s")
        print(f"  Successful: {len(successful_signals)}/{len(market_data)}")
        print(f"  Per-market: {(duration_seconds / len(market_data)) * 1000:.1f}ms avg")
        
        # Should complete 10 markets in reasonable time (< 5 seconds)
        assert duration_seconds < 5
        assert len(successful_signals) > 0
    
    @pytest.mark.asyncio
    async def test_parallel_signal_generation_100_markets(self, mock_collector):
        """Test generating signals for 100 markets in parallel."""
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=mock_collector,
            min_sources=2,
        )
        
        # Create markets and their default outcome IDs
        market_data = [(f"market_{i}", "yes") for i in range(100)]
        
        start = time.time()
        
        signals = await asyncio.gather(*[
            fusion_engine.generate_unified_signal(market_id, outcome_id)
            for market_id, outcome_id in market_data
        ])
        
        duration_seconds = time.time() - start
        
        successful_signals = [s for s in signals if s is not None]
        
        print(f"\nParallel generation (100 markets):")
        print(f"  Duration: {duration_seconds:.2f}s")
        print(f"  Successful: {len(successful_signals)}/{len(market_data)}")
        print(f"  Throughput: {len(market_data) / duration_seconds:.1f} markets/sec")
        
        # Should handle 100 markets in < 30 seconds
        assert duration_seconds < 30
        assert len(successful_signals) > 0


@pytest.mark.performance
class TestSignalScoringPerformance:
    """Test signal scoring and ranking performance."""
    
    def test_signal_scoring_performance(self):
        """Test scoring performance for many signals."""
        scorer = SignalScorer()
        
        # Create 1000 test signals
        signals = [
            UnifiedSignal.create(
                market_id=f"market_{i}",
                outcome_id="yes",
                direction="BUY",
                strength=0.5 + (i % 50) / 100,
                confidence=0.5 + (i % 40) / 100,
                contributing_signals={"whale_net_flow": 0.5},
                signal_weights={"whale_net_flow": 0.15},
                primary_reason="Test signal",
            )
            for i in range(1000)
        ]
        
        start = time.time()
        
        for signal in signals:
            scorer.score_signal(signal)
        
        duration_ms = (time.time() - start) * 1000
        per_signal_us = (duration_ms * 1000) / len(signals)
        
        print(f"\nScoring performance (1000 signals):")
        print(f"  Total: {duration_ms:.1f}ms")
        print(f"  Per signal: {per_signal_us:.1f}µs")
        
        # Should score 1000 signals quickly (< 100ms)
        assert duration_ms < 100
    
    @pytest.mark.asyncio
    async def test_signal_ranking_performance(self):
        """Test ranking performance for many signals."""
        scorer = SignalScorer()
        
        # Create 1000 test signals with varying quality
        signals = [
            UnifiedSignal.create(
                market_id=f"market_{i}",
                outcome_id="yes",
                direction="BUY",
                strength=0.5 + (i % 50) / 100,
                confidence=0.5 + (i % 40) / 100,
                contributing_signals={"whale_net_flow": 0.5},
                signal_weights={"whale_net_flow": 0.15},
                primary_reason="Test signal",
            )
            for i in range(1000)
        ]
        
        start = time.time()
        
        ranked = await scorer.rank_signals(signals)
        
        duration_ms = (time.time() - start) * 1000
        
        print(f"\nRanking performance (1000 signals):")
        print(f"  Duration: {duration_ms:.1f}ms")
        
        # Should rank 1000 signals quickly (< 200ms)
        assert duration_ms < 200
        assert len(ranked) == len(signals)
        
        # Verify ranking is correct (highest scores first)
        scores = [scorer.score_signal(s) for s in ranked[:10]]
        assert scores == sorted(scores, reverse=True)


@pytest.mark.performance
class TestCircuitBreakerPerformance:
    """Test circuit breaker timeout performance."""
    
    @pytest.mark.asyncio
    async def test_circuit_breaker_timeout_enforcement(self):
        """Test that circuit breakers enforce timeout properly."""
        # Create a slow collector that takes 1 second
        slow_collector = MagicMock(spec=SignalCollector)
        async def slow_collect(*args, **kwargs):
            await asyncio.sleep(1.0)  # 1 second delay
            return {"whale_net_flow": {"score": 0.5, "age_seconds": 0.0, "timestamp": datetime.now(timezone.utc)}}
        
        slow_collector.collect_signals = slow_collect
        
        registry = SignalRegistry()
        fusion_engine = SignalFusionEngine(
            registry=registry,
            collector=slow_collector,
            min_sources=1,
        )
        
        start = time.time()
        
        # Set timeout to 200ms
        signal = await fusion_engine.generate_unified_signal(
            market_id="test_market",
            outcome_id="yes",
            timeout_ms=200,
        )
        
        duration_ms = (time.time() - start) * 1000
        
        print(f"\nCircuit breaker test:")
        print(f"  Duration: {duration_ms:.1f}ms")
        print(f"  Result: {'timeout' if signal is None else 'completed'}")
        
        # Should timeout around 200ms (not wait full 1 second)
        assert duration_ms < 300  # Allow some overhead
        assert signal is None  # Should timeout


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
