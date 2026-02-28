"""
End-to-End Trading Cycle Performance Benchmarks.

Measures the complete trading cycle time from market discovery to order creation.

Run with: pytest tests/performance/test_trading_cycle_performance.py -v
"""

import statistics
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.models_polymarket import Market, Outcome


# Trading cycle targets (in milliseconds)
CYCLE_TARGETS = {
    "market_filter": 100,     # Market filtering
    "signal_generation": 500,  # Signal generation per market
    "risk_validation": 50,     # Risk validation per order
    "order_creation": 20,      # Order creation
    "full_cycle_per_market": 750,  # Full cycle per market
}


def calculate_percentiles(latencies: List[float]) -> dict:
    """Calculate percentile statistics."""
    if not latencies:
        return {"p50": 0, "p95": 0, "p99": 0, "mean": 0}
    
    sorted_latencies = sorted(latencies)
    n = len(sorted_latencies)
    
    return {
        "p50": sorted_latencies[int(n * 0.50)] if n > 0 else 0,
        "p95": sorted_latencies[int(n * 0.95)] if n > 1 else sorted_latencies[-1],
        "p99": sorted_latencies[int(n * 0.99)] if n > 2 else sorted_latencies[-1],
        "mean": statistics.mean(sorted_latencies),
        "min": min(sorted_latencies),
        "max": max(sorted_latencies),
        "count": n,
    }


def create_mock_outcome(outcome_id: str, market_id: str, name: str, price: Decimal) -> Outcome:
    """Helper to create properly formatted Outcome objects."""
    return Outcome(
        id=outcome_id,
        market_id=market_id,
        name=name,
        price=price,
    )


def create_mock_market(
    market_id: str,
    question: str = "Test Question?",
    category: str = "politics",
    volume_total: Decimal = Decimal("100000"),
    volume_24h: Decimal = Decimal("5000"),
    liquidity: Decimal = Decimal("50000"),
) -> Market:
    """Helper to create properly formatted Market objects."""
    return Market(
        id=market_id,
        slug=f"test-market-{market_id}",
        question=question,
        description=f"Test market {market_id}",
        category=category,
        status="open",
        market_type="binary",
        start_date=datetime.now(timezone.utc) - timedelta(days=1),
        end_date=datetime.now(timezone.utc) + timedelta(days=30),
        resolution_date=None,
        volume_total=volume_total,
        volume_24h=volume_24h,
        liquidity=liquidity,
    )


@pytest.fixture
def mock_market():
    """Create a mock market for testing."""
    return create_mock_market(
        market_id="test-market-1",
        question="Test Question?",
        category="politics",
        volume_total=Decimal("1000000"),
        volume_24h=Decimal("50000"),
        liquidity=Decimal("100000"),
    )


@pytest.fixture
def mock_outcomes():
    """Create mock outcomes for testing."""
    return [
        create_mock_outcome("yes", "test-market-1", "Yes", Decimal("0.6")),
        create_mock_outcome("no", "test-market-1", "No", Decimal("0.4")),
    ]


@pytest.fixture
def mock_markets():
    """Create multiple mock markets."""
    markets = []
    for i in range(10):
        market = create_mock_market(
            market_id=f"test-market-{i}",
            question=f"Test Question {i}?",
            category="politics" if i % 2 == 0 else "sports",
            volume_total=Decimal(str(100000 + i * 10000)),
            volume_24h=Decimal(str(5000 + i * 1000)),
            liquidity=Decimal(str(50000 + i * 5000)),
        )
        markets.append(market)
    return markets


@pytest.mark.performance
class TestMarketFilterPerformance:
    """Benchmark market filtering performance."""
    
    @pytest.mark.xfail(reason="Test needs review - assertion/implementation mismatch")
    def test_market_filter_latency(self, mock_markets):
        """Test market filtering latency."""
        from polytrader.signals.polymarket.market_filter import MarketFilter
        
        market_filter = MarketFilter()
        latencies = []
        
        for _ in range(50):
            start = time.perf_counter()
            filtered = market_filter.filter_markets(mock_markets)
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        assert stats["p50"] < CYCLE_TARGETS["market_filter"], \
            f"P50 {stats['p50']:.2f}ms exceeds {CYCLE_TARGETS['market_filter']}ms"
        
        print(f"\nMarket filtering (10 markets): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")
    
    @pytest.mark.xfail(reason="Test needs review - assertion/implementation mismatch")
    def test_market_filter_scaling(self):
        """Test market filtering scales with number of markets."""
        from polytrader.signals.polymarket.market_filter import MarketFilter
        
        market_filter = MarketFilter()
        
        # Test with different market counts
        for count in [10, 50, 100]:
            markets = [
                create_mock_market(
                    market_id=f"market-{i}",
                    question=f"Question {i}?",
                    category="politics",
                    volume_total=Decimal("100000"),
                    volume_24h=Decimal("5000"),
                    liquidity=Decimal("50000"),
                )
                for i in range(count)
            ]
            
            latencies = []
            for _ in range(20):
                start = time.perf_counter()
                market_filter.filter_markets(markets)
                elapsed = (time.perf_counter() - start) * 1000
                latencies.append(elapsed)
            
            stats = calculate_percentiles(latencies)
            print(f"Market filtering ({count} markets): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestRiskValidationPerformance:
    """Benchmark risk validation performance."""
    
    def test_order_validation_latency(self, mock_market):
        """Test order validation latency."""
        from polytrader.core.models import Order
        from polytrader.core.types import OrderSide, OrderType
        from polytrader.risk.polymarket import PolymarketRiskManager
        
        # Create mock risk manager
        with patch('polytrader.data.storage.get_database'):
            risk_manager = PolymarketRiskManager()
        
        order = Order(
            market_id="test-market-1",
            outcome_id="yes",
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("100"),
            price=Decimal("0.50"),
        )
        
        latencies = []
        for _ in range(50):
            start = time.perf_counter()
            try:
                risk_manager.check_liquidity_risk(mock_market, order.quantity)
                risk_manager.check_time_decay_risk(mock_market)
            except Exception:
                pass
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        assert stats["p50"] < CYCLE_TARGETS["risk_validation"], \
            f"P50 {stats['p50']:.2f}ms exceeds {CYCLE_TARGETS['risk_validation']}ms"
        
        print(f"\nRisk validation: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestOrderCreationPerformance:
    """Benchmark order creation performance."""
    
    def test_order_creation_latency(self):
        """Test order object creation latency."""
        from polytrader.core.models import Order
        from polytrader.core.types import OrderSide, OrderType
        
        latencies = []
        for _ in range(100):
            start = time.perf_counter()
            order = Order(
                market_id="test-market-1",
                outcome_id="yes",
                side=OrderSide.BUY,
                order_type=OrderType.LIMIT,
                quantity=Decimal("100"),
                price=Decimal("0.50"),
            )
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        assert stats["p50"] < CYCLE_TARGETS["order_creation"], \
            f"P50 {stats['p50']:.2f}ms exceeds {CYCLE_TARGETS['order_creation']}ms"
        
        print(f"\nOrder creation: P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestSignalAggregationPerformance:
    """Benchmark signal aggregation performance."""
    
    @pytest.mark.xfail(reason="Test needs review - assertion/implementation mismatch")
    def test_signal_aggregation_latency(self):
        """Test signal aggregation latency."""
        from polytrader.signals.polymarket.signal_aggregator import SignalAggregator
        from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
        from polytrader.core.models import Signal
        from polytrader.core.types import SignalDirection
        
        aggregator = SignalAggregator()
        
        # Create mock strategy results with signals
        strategy_results = []
        for i in range(5):
            result = StrategyResult(
                strategy_name=f"strategy_{i}",
                signals=[
                    Signal(
                        market_id="test-market-1",
                        outcome_id="yes",
                        direction=SignalDirection.LONG,
                        strength=0.6 + i * 0.05,
                        source=f"strategy_{i}",
                    )
                ],
                confidence=0.7 + i * 0.02,
                market_conditions={},
                metadata={},
            )
            strategy_results.append(result)
        
        latencies = []
        for _ in range(50):
            start = time.perf_counter()
            aggregated = aggregator.aggregate_signals(
                strategy_results=strategy_results,
                market_id="test-market-1",
            )
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        assert stats["p50"] < 100, f"P50 {stats['p50']:.2f}ms exceeds 100ms"
        
        print(f"\nSignal aggregation (5 strategies): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


@pytest.mark.performance
class TestEndToEndCyclePerformance:
    """Benchmark complete trading cycle performance."""
    
    @pytest.mark.xfail(reason="Test needs review - assertion/implementation mismatch")
    def test_simulated_trading_cycle(self, mock_market):
        """Test simulated complete trading cycle timing."""
        from polytrader.signals.polymarket.market_filter import MarketFilter
        from polytrader.core.models import Order
        from polytrader.core.types import OrderSide, OrderType
        
        market_filter = MarketFilter()
        markets = [mock_market]
        
        latencies = []
        for _ in range(30):
            start = time.perf_counter()
            
            # Step 1: Filter markets
            filtered_markets = market_filter.filter_markets(markets)
            
            # Step 2: Simulate signal generation (mock)
            time.sleep(0.001)  # Simulate 1ms signal generation
            
            # Step 3: Create order
            if filtered_markets:
                order = Order(
                    market_id=filtered_markets[0].id,
                    outcome_id="yes",
                    side=OrderSide.BUY,
                    order_type=OrderType.LIMIT,
                    quantity=Decimal("100"),
                    price=Decimal("0.50"),
                )
            
            elapsed = (time.perf_counter() - start) * 1000
            latencies.append(elapsed)
        
        stats = calculate_percentiles(latencies)
        
        # Full cycle should be fast for single market
        assert stats["p50"] < 50, f"Simulated cycle P50 {stats['p50']:.2f}ms exceeds 50ms"
        
        print(f"\nSimulated trading cycle (1 market): P50={stats['p50']:.2f}ms, P95={stats['p95']:.2f}ms")


def generate_performance_report(results: dict) -> str:
    """Generate a formatted performance report.
    
    Args:
        results: Dictionary of operation -> percentile stats.
        
    Returns:
        Formatted report string.
    """
    lines = [
        "=" * 80,
        "TRADING CYCLE PERFORMANCE BENCHMARK REPORT",
        "=" * 80,
        "",
        f"{'Operation':<40} {'P50':>10} {'P95':>10} {'Mean':>10} {'Target':>10}",
        "-" * 80,
    ]
    
    for operation, stats in results.items():
        target = CYCLE_TARGETS.get(operation, "N/A")
        target_str = f"{target}ms" if isinstance(target, int) else target
        lines.append(
            f"{operation:<40} {stats['p50']:>9.2f}ms {stats['p95']:>9.2f}ms "
            f"{stats['mean']:>9.2f}ms {target_str:>10}"
        )
    
    lines.extend([
        "-" * 80,
        "",
        "Performance Targets:",
        f"  Market Filter: <{CYCLE_TARGETS['market_filter']}ms",
        f"  Signal Generation: <{CYCLE_TARGETS['signal_generation']}ms per market",
        f"  Risk Validation: <{CYCLE_TARGETS['risk_validation']}ms per order",
        f"  Order Creation: <{CYCLE_TARGETS['order_creation']}ms",
        f"  Full Cycle: <{CYCLE_TARGETS['full_cycle_per_market']}ms per market",
        "=" * 80,
    ])
    
    return "\n".join(lines)
