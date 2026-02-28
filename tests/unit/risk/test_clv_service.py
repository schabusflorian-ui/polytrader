"""
Unit tests for CLV Service.

Tests the CLV-based edge validation system which provides:
1. Statistical CLV tracking
2. Edge validation with significance testing
3. Time-windowed analysis
4. Edge degradation detection
"""

import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.risk.polymarket.clv_service import (
    CLVService,
    CLVRecord,
    CLVStatistics,
    EdgeValidationStatus,
    get_clv_service,
)


class TestCLVRecord:
    """Tests for CLVRecord."""
    
    def test_is_positive_clv(self):
        """Test positive CLV detection."""
        record = CLVRecord(
            bet_id="test-1",
            market_id="market-1",
            outcome_id="yes",
            strategy_name="test_strategy",
            entry_price=Decimal("0.50"),
            closing_price=Decimal("0.55"),
            clv=0.10,  # 10% positive CLV
            clv_dollars=Decimal("10"),
            side="buy",
            bet_size=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
        )
        assert record.is_positive is True
    
    def test_is_negative_clv(self):
        """Test negative CLV detection."""
        record = CLVRecord(
            bet_id="test-2",
            market_id="market-1",
            outcome_id="yes",
            strategy_name="test_strategy",
            entry_price=Decimal("0.55"),
            closing_price=Decimal("0.50"),
            clv=-0.091,  # ~9% negative CLV
            clv_dollars=Decimal("-9.1"),
            side="buy",
            bet_size=Decimal("100"),
            timestamp=datetime.now(timezone.utc),
        )
        assert record.is_positive is False


class TestCLVService:
    """Tests for CLVService."""
    
    def test_record_clv_buy(self):
        """Test CLV recording for buy orders."""
        service = CLVService()
        
        record = service.record_clv(
            bet_id="test-1",
            market_id="market-1",
            outcome_id="yes",
            strategy_name="test_strategy",
            entry_price=Decimal("0.50"),
            closing_price=Decimal("0.55"),
            bet_size=Decimal("100"),
            side="buy",
        )
        
        assert record.clv == pytest.approx(0.10, rel=0.01)  # 10% CLV
        assert record.clv_dollars == Decimal("10")
        assert record.is_positive is True
    
    def test_record_clv_sell(self):
        """Test CLV recording for sell orders."""
        service = CLVService()
        
        # For sell, CLV = (entry - closing) / entry
        # Entry at 0.60, closing at 0.55 = (0.60 - 0.55) / 0.60 = 8.33% CLV
        record = service.record_clv(
            bet_id="test-2",
            market_id="market-1",
            outcome_id="yes",
            strategy_name="test_strategy",
            entry_price=Decimal("0.60"),
            closing_price=Decimal("0.55"),
            bet_size=Decimal("100"),
            side="sell",
        )
        
        assert record.clv == pytest.approx(0.0833, rel=0.01)
        assert record.is_positive is True
    
    def test_get_strategy_statistics_empty(self):
        """Test statistics for empty data."""
        service = CLVService()
        
        stats = service.get_strategy_statistics("nonexistent_strategy")
        
        assert stats.sample_size == 0
        assert stats.validation_status == EdgeValidationStatus.INSUFFICIENT_DATA
    
    def test_get_strategy_statistics_with_data(self):
        """Test statistics calculation with data."""
        import random
        random.seed(42)  # Reproducible randomness
        service = CLVService()
        
        # Add 35 records with positive CLV (>30 for significance testing)
        # Add small variance to enable t-test (t-test requires non-zero std)
        for i in range(35):
            # Base closing price 0.55 with small random noise (+/- 0.01)
            noise = random.uniform(-0.01, 0.01)
            closing_price = Decimal(str(0.55 + noise))
            service.record_clv(
                bet_id=f"test-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="good_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing_price,  # ~10% CLV with variance
                bet_size=Decimal("100"),
                side="buy",
            )
        
        stats = service.get_strategy_statistics("good_strategy", period="30d")
        
        assert stats.sample_size == 35
        assert stats.mean_clv == pytest.approx(0.10, rel=0.05)  # ~10% with tolerance for noise
        assert stats.positive_clv_rate >= 0.95  # Most should be positive
        assert stats.is_significant is True
        assert stats.validation_status == EdgeValidationStatus.VALIDATED
    
    def test_validate_strategy_edge_validated(self):
        """Test edge validation for strategy with significant positive CLV."""
        import random
        random.seed(123)  # Reproducible randomness
        service = CLVService()
        
        # Add records with consistent positive CLV
        # Add small variance to enable t-test (t-test requires non-zero std)
        for i in range(40):
            # Base closing price 0.56 with small random noise (+/- 0.01)
            noise = random.uniform(-0.01, 0.01)
            closing_price = Decimal(str(0.56 + noise))
            service.record_clv(
                bet_id=f"test-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="profitable_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing_price,  # ~12% CLV with variance
                bet_size=Decimal("100"),
                side="buy",
            )
        
        has_edge, status, explanation = service.validate_strategy_edge("profitable_strategy")
        
        assert has_edge is True
        assert status == EdgeValidationStatus.VALIDATED
        assert "validated edge" in explanation.lower()
    
    def test_validate_strategy_edge_insufficient_data(self):
        """Test edge validation with insufficient data."""
        service = CLVService()
        
        # Add only 10 records (below MIN_SAMPLES_FOR_SIGNIFICANCE)
        for i in range(10):
            service.record_clv(
                bet_id=f"test-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="new_strategy",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.55"),
                bet_size=Decimal("100"),
                side="buy",
            )
        
        has_edge, status, explanation = service.validate_strategy_edge("new_strategy")
        
        assert has_edge is False
        assert status == EdgeValidationStatus.PROMISING
        assert "not yet statistically significant" in explanation.lower()
    
    def test_validate_strategy_no_edge(self):
        """Test edge validation for strategy with no edge."""
        service = CLVService()
        
        # Add records with mixed/negative CLV
        for i in range(40):
            # Alternate between positive and negative CLV
            if i % 2 == 0:
                closing = Decimal("0.55")
            else:
                closing = Decimal("0.45")
            
            service.record_clv(
                bet_id=f"test-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="no_edge_strategy",
                entry_price=Decimal("0.50"),
                closing_price=closing,
                bet_size=Decimal("100"),
                side="buy",
            )
        
        has_edge, status, explanation = service.validate_strategy_edge("no_edge_strategy")
        
        # With 50/50 positive/negative, mean CLV should be near 0
        # Strategy should not have validated edge
        assert has_edge is False
    
    def test_strategy_ranking(self):
        """Test strategy ranking by CLV."""
        service = CLVService()
        
        # Strategy 1: 5% CLV
        for i in range(15):
            service.record_clv(
                bet_id=f"s1-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="strategy_5pct",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.525"),  # 5% CLV
                bet_size=Decimal("100"),
                side="buy",
            )
        
        # Strategy 2: 10% CLV
        for i in range(15):
            service.record_clv(
                bet_id=f"s2-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="strategy_10pct",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.55"),  # 10% CLV
                bet_size=Decimal("100"),
                side="buy",
            )
        
        ranking = service.get_strategy_ranking(period="30d", min_samples=10)
        
        assert len(ranking) == 2
        # Strategy with 10% CLV should be ranked first
        assert ranking[0][0] == "strategy_10pct"
        assert ranking[1][0] == "strategy_5pct"
    
    def test_time_windowed_statistics(self):
        """Test time-windowed CLV analysis."""
        service = CLVService()
        
        # Add old records (40 days ago)
        old_time = datetime.now(timezone.utc) - timedelta(days=40)
        for i in range(20):
            service.record_clv(
                bet_id=f"old-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="time_test_strategy",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.45"),  # -10% CLV (bad)
                bet_size=Decimal("100"),
                side="buy",
                timestamp=old_time,
            )
        
        # Add recent records (5 days ago)
        recent_time = datetime.now(timezone.utc) - timedelta(days=5)
        for i in range(20):
            service.record_clv(
                bet_id=f"recent-{i}",
                market_id=f"market-{i}",
                outcome_id="yes",
                strategy_name="time_test_strategy",
                entry_price=Decimal("0.50"),
                closing_price=Decimal("0.55"),  # 10% CLV (good)
                bet_size=Decimal("100"),
                side="buy",
                timestamp=recent_time,
            )
        
        # 7-day window should only include recent (positive) CLV
        stats_7d = service.get_strategy_statistics("time_test_strategy", period="7d")
        assert stats_7d.mean_clv > 0
        
        # All-time should include both (mixed)
        stats_all = service.get_strategy_statistics("time_test_strategy", period="all")
        # Should have 40 total samples
        assert stats_all.sample_size == 40


class TestEdgeTypes:
    """Tests for edge type classification."""
    
    def test_edge_type_imports(self):
        """Test that edge types can be imported."""
        from polytrader.risk.polymarket.edge_types import (
            EdgeType,
            get_edge_type,
            get_strategies_by_edge_type,
        )
        
        # Check that edge types exist
        assert EdgeType.ARBITRAGE is not None
        assert EdgeType.STATISTICAL is not None
        assert EdgeType.BEHAVIORAL is not None
        assert EdgeType.FLOW is not None
    
    def test_get_edge_type_known_strategy(self):
        """Test getting edge type for known strategy."""
        from polytrader.risk.polymarket.edge_types import EdgeType, get_edge_type
        
        # Mean reversion should be STATISTICAL
        edge_type = get_edge_type("mean_reversion_value_strategy")
        assert edge_type == EdgeType.STATISTICAL
        
        # Statistical arbitrage should be ARBITRAGE
        edge_type = get_edge_type("statistical_arbitrage")
        assert edge_type == EdgeType.ARBITRAGE
    
    def test_get_edge_type_unknown_strategy(self):
        """Test getting edge type for unknown strategy (default)."""
        from polytrader.risk.polymarket.edge_types import EdgeType, get_edge_type
        
        edge_type = get_edge_type("unknown_strategy_xyz")
        assert edge_type == EdgeType.STATISTICAL  # Default
    
    def test_edge_type_requires_probability_estimation(self):
        """Test that no edge type requires probability estimation."""
        from polytrader.risk.polymarket.edge_types import EdgeType
        
        # All edge types should return False for requires_probability_estimation
        for edge_type in EdgeType:
            assert edge_type.requires_probability_estimation is False


class TestCLVServiceSingleton:
    """Tests for global CLV service singleton."""
    
    def test_get_clv_service_returns_same_instance(self):
        """Test that get_clv_service returns the same instance."""
        # Reset global
        import polytrader.risk.polymarket.clv_service as clv_module
        clv_module._service = None
        
        service1 = get_clv_service()
        service2 = get_clv_service()
        
        assert service1 is service2


class TestCLVStatisticsToDict:
    """Tests for CLVStatistics.to_dict()."""
    
    def test_to_dict_includes_all_fields(self):
        """Test that to_dict includes all important fields."""
        stats = CLVStatistics(
            strategy_name="test_strategy",
            period="30d",
            sample_size=50,
            first_bet=datetime.now(timezone.utc) - timedelta(days=30),
            last_bet=datetime.now(timezone.utc),
            mean_clv=0.05,
            median_clv=0.04,
            std_clv=0.02,
            positive_clv_rate=0.75,
            total_clv_dollars=Decimal("500"),
            t_statistic=3.5,
            p_value=0.001,
            confidence_interval_lower=0.03,
            confidence_interval_upper=0.07,
            is_significant=True,
            validation_status=EdgeValidationStatus.VALIDATED,
            recent_trend=0.01,
        )
        
        d = stats.to_dict()
        
        assert d["strategy_name"] == "test_strategy"
        assert d["sample_size"] == 50
        assert d["mean_clv"] == 0.05
        assert d["is_significant"] is True
        assert d["validation_status"] == "validated"
        assert d["recent_trend"] == 0.01
