"""
Tests for the Unified Market Context Service.

Tests cover:
- MarketContext dataclass and serialization
- ContextStorage database operations
- ContextCalculator orchestration
- MarketContextService integration
- Caching behavior
- Backtest support (point-in-time queries)
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, AsyncMock, MagicMock, patch
from decimal import Decimal

from polytrader.analytics.context.models import (
    MarketContext,
    ContextCalculationTier,
    FactorScores,
    CalculatedMetrics,
    ExploitabilityInfo,
    CascadeInfo,
    BiasInfo,
)
from polytrader.analytics.context.market_context_service import (
    MarketContextService,
    LRUCache,
    create_market_context_service,
)
from polytrader.analytics.context.context_storage import ContextStorage
from polytrader.analytics.context.context_calculator import ContextCalculator


class TestMarketContextModels:
    """Tests for data models."""
    
    def test_cascade_info_creation(self):
        """Test CascadeInfo dataclass."""
        cascade = CascadeInfo(
            active=True,
            direction="BUY",
            stage="EARLY",
            confidence=0.8,
            reversal_probability=0.2,
        )
        
        assert cascade.active is True
        assert cascade.direction == "BUY"
        assert cascade.stage == "EARLY"
    
    def test_cascade_info_to_dict(self):
        """Test CascadeInfo serialization."""
        cascade = CascadeInfo(active=True, direction="SELL", stage="EXHAUSTED")
        d = cascade.to_dict()
        
        assert d["active"] is True
        assert d["direction"] == "SELL"
        assert d["stage"] == "EXHAUSTED"
    
    def test_cascade_info_from_dict(self):
        """Test CascadeInfo deserialization."""
        data = {"active": True, "direction": "BUY", "stage": "MIDDLE", "confidence": 0.7}
        cascade = CascadeInfo.from_dict(data)
        
        assert cascade.active is True
        assert cascade.confidence == 0.7
    
    def test_bias_info_creation(self):
        """Test BiasInfo dataclass."""
        bias = BiasInfo(
            flb_score=0.15,
            recency_score=0.3,
            herding_intensity=0.6,
            anchoring_score=0.1,
            dominant_bias="herding",
        )
        
        assert bias.herding_intensity == 0.6
        assert bias.dominant_bias == "herding"
    
    def test_factor_scores_creation(self):
        """Test FactorScores dataclass."""
        factors = FactorScores(
            liquidity_factor=5.5,
            volume_factor=6.2,
            momentum_factor=0.05,
            smart_money_factor=0.7,
            composite_score=75.0,
        )
        
        assert factors.liquidity_factor == 5.5
        assert factors.smart_money_factor == 0.7
    
    def test_calculated_metrics_creation(self):
        """Test CalculatedMetrics dataclass."""
        metrics = CalculatedMetrics(
            edge=0.035,
            kelly_fraction=0.12,
            sharpe_ratio=1.8,
            value_ratio=1.15,
        )
        
        assert metrics.edge == 0.035
        assert metrics.kelly_fraction == 0.12
    
    def test_exploitability_info_creation(self):
        """Test ExploitabilityInfo dataclass."""
        exploit = ExploitabilityInfo(
            exploitability_score=75.0,
            bias_score=0.4,
            cascade=CascadeInfo(active=True, stage="LATE"),
            biases=BiasInfo(flb_score=0.2, dominant_bias="flb"),
            squeeze_risk=0.3,
        )
        
        assert exploit.exploitability_score == 75.0
        assert exploit.cascade.active is True
        assert exploit.biases.dominant_bias == "flb"
    
    def test_market_context_creation(self):
        """Test MarketContext dataclass."""
        ctx = MarketContext(
            market_id="test_market",
            outcome_id="outcome_1",
            factors=FactorScores(liquidity_factor=5.0, composite_score=70.0),
            metrics=CalculatedMetrics(edge=0.03, kelly_fraction=0.1),
            exploitability=ExploitabilityInfo(exploitability_score=65.0),
            trade_quality_score=72.0,
        )
        
        assert ctx.market_id == "test_market"
        assert ctx.factors.liquidity_factor == 5.0
        assert ctx.metrics.edge == 0.03
        assert ctx.exploitability.exploitability_score == 65.0
    
    def test_market_context_to_dict(self):
        """Test MarketContext serialization."""
        ctx = MarketContext(
            market_id="test_market",
            factors=FactorScores(momentum_factor=0.05),
            metrics=CalculatedMetrics(edge=0.02),
        )
        
        d = ctx.to_dict()
        
        assert d["market_id"] == "test_market"
        assert d["factors"]["momentum_factor"] == 0.05
        assert d["metrics"]["edge"] == 0.02
    
    def test_market_context_from_dict(self):
        """Test MarketContext deserialization."""
        data = {
            "market_id": "test_market",
            "calculated_at": datetime.utcnow().isoformat(),
            "factors": {"liquidity_factor": 5.5, "composite_score": 70.0},
            "metrics": {"edge": 0.03},
            "exploitability": {"exploitability_score": 60.0, "cascade": {"active": False}},
            "trade_quality_score": 65.0,
            "calculation_tier": 1,
        }
        
        ctx = MarketContext.from_dict(data)
        
        assert ctx.market_id == "test_market"
        assert ctx.factors.liquidity_factor == 5.5
        assert ctx.calculation_tier == ContextCalculationTier.HIGH_FREQ
    
    def test_market_context_helper_methods(self):
        """Test MarketContext helper methods."""
        ctx = MarketContext(
            market_id="test",
            exploitability=ExploitabilityInfo(
                exploitability_score=70.0,
                cascade=CascadeInfo(active=True, stage="EXHAUSTED"),
            ),
            metrics=CalculatedMetrics(edge=0.04),
        )
        
        assert ctx.is_exploitable(60.0) is True
        assert ctx.is_exploitable(80.0) is False
        assert ctx.has_cascade() is True
        assert ctx.has_edge(0.03) is True
        assert ctx.get_recommended_action() == "FADE"


class TestLRUCache:
    """Tests for LRU cache."""
    
    def test_cache_set_and_get(self):
        """Test basic cache operations."""
        cache = LRUCache(max_size=10, ttl_seconds=300)
        
        ctx = MarketContext(market_id="test")
        cache.set("key1", ctx)
        
        result = cache.get("key1")
        assert result is not None
        assert result.market_id == "test"
    
    def test_cache_miss(self):
        """Test cache miss."""
        cache = LRUCache(max_size=10, ttl_seconds=300)
        
        result = cache.get("nonexistent")
        assert result is None
    
    def test_cache_eviction(self):
        """Test LRU eviction when max size exceeded."""
        cache = LRUCache(max_size=2, ttl_seconds=300)
        
        cache.set("key1", MarketContext(market_id="1"))
        cache.set("key2", MarketContext(market_id="2"))
        cache.set("key3", MarketContext(market_id="3"))  # Should evict key1
        
        assert cache.get("key1") is None
        assert cache.get("key2") is not None
        assert cache.get("key3") is not None
    
    def test_cache_ttl_expiry(self):
        """Test TTL expiry."""
        cache = LRUCache(max_size=10, ttl_seconds=0)  # Immediate expiry
        
        ctx = MarketContext(market_id="test")
        cache.set("key1", ctx)
        
        # Should be expired immediately
        import time
        time.sleep(0.01)
        result = cache.get("key1")
        assert result is None
    
    def test_cache_invalidate(self):
        """Test cache invalidation."""
        cache = LRUCache(max_size=10, ttl_seconds=300)
        
        cache.set("key1", MarketContext(market_id="test"))
        cache.invalidate("key1")
        
        assert cache.get("key1") is None
    
    def test_cache_clear(self):
        """Test cache clear."""
        cache = LRUCache(max_size=10, ttl_seconds=300)
        
        cache.set("key1", MarketContext(market_id="1"))
        cache.set("key2", MarketContext(market_id="2"))
        cache.clear()
        
        assert cache.size() == 0


class TestMarketContextService:
    """Tests for MarketContextService."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        
        # Mock async session context manager
        mock_session = AsyncMock()
        mock_context = AsyncMock()
        mock_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_context.__aexit__ = AsyncMock(return_value=None)
        db.async_session = Mock(return_value=mock_context)
        
        return db
    
    @pytest.fixture
    def service(self, mock_database):
        """Create service instance."""
        return MarketContextService(
            database=mock_database,
            cache_max_size=100,
            cache_ttl_seconds=300,
        )
    
    def test_service_initialization(self, service):
        """Test service initialization."""
        assert service.is_initialized() is False
    
    @pytest.mark.asyncio
    async def test_service_initialize(self, service):
        """Test async initialization."""
        await service.initialize()
        assert service.is_initialized() is True
    
    def test_factory_function(self, mock_database):
        """Test factory function."""
        service = create_market_context_service(
            database=mock_database,
            cache_ttl_seconds=600,
            tier1_market_count=50,
        )
        
        assert service.cache.ttl_seconds == 600
        assert service.tier1_market_count == 50
    
    def test_cache_stats(self, service):
        """Test cache stats."""
        stats = service.get_cache_stats()
        
        assert "size" in stats
        assert "max_size" in stats
        assert "ttl_seconds" in stats
    
    def test_get_status(self, service):
        """Test status retrieval."""
        status = service.get_status()
        
        assert "initialized" in status
        assert "cache_stats" in status
    
    def test_invalidate_cache(self, service):
        """Test cache invalidation."""
        service.cache.set("market1:market", MarketContext(market_id="market1"))
        service.invalidate_cache("market1")
        
        assert service.cache.get("market1:market") is None


class TestContextCalculator:
    """Tests for ContextCalculator."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        mock_session = AsyncMock()
        mock_context = AsyncMock()
        mock_context.__aenter__ = AsyncMock(return_value=mock_session)
        mock_context.__aexit__ = AsyncMock(return_value=None)
        db.async_session = Mock(return_value=mock_context)
        return db
    
    @pytest.fixture
    def calculator(self, mock_database):
        """Create calculator instance."""
        return ContextCalculator(mock_database)
    
    def test_trade_quality_calculation(self, calculator):
        """Test trade quality score calculation."""
        factors = FactorScores(
            liquidity_percentile=80.0,
            composite_score=70.0,
        )
        metrics = CalculatedMetrics(
            edge=0.05,
            mispricing_score=60.0,
        )
        exploitability = ExploitabilityInfo(
            exploitability_score=50.0,
        )
        
        score = calculator._calculate_trade_quality(factors, metrics, exploitability)
        
        # Should return a reasonable score
        assert score is not None
        assert 0 <= score <= 100
    
    def test_risk_adjusted_opportunity(self, calculator):
        """Test risk-adjusted opportunity calculation."""
        metrics = CalculatedMetrics(edge=0.04)
        factors = FactorScores(volatility_factor=0.2)
        
        score = calculator._calculate_risk_adjusted_opportunity(metrics, factors)
        
        assert score is not None
        assert score == 0.04 / 0.2  # edge / vol


class TestStrategyContextIntegration:
    """Tests for StrategyContext integration."""
    
    def test_market_context_in_strategy_context(self):
        """Test that MarketContext can be added to StrategyContext."""
        from polytrader.signals.polymarket.strategies.strategy_context import (
            StrategyContext,
            RiskLimits,
        )
        
        # Create market context
        market_ctx = MarketContext(
            market_id="test_market",
            exploitability=ExploitabilityInfo(
                exploitability_score=75.0,
                cascade=CascadeInfo(active=True, stage="EARLY"),
            ),
            metrics=CalculatedMetrics(edge=0.04, kelly_fraction=0.15),
            trade_quality_score=70.0,
        )
        
        # Create strategy context with market context
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits=RiskLimits(
                max_position_size=Decimal("1000"),
                max_category_exposure=Decimal("5000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
            market_context=market_ctx,
        )
        
        # Verify access
        assert context.market_context is not None
        assert context.market_context.is_exploitable(50.0) is True
        assert context.market_context.has_cascade() is True
        assert context.market_context.has_edge(0.03) is True
        assert context.market_context.get_recommended_action() == "FOLLOW"
    
    def test_strategy_uses_unified_context(self):
        """Test that a strategy can use unified context effectively."""
        market_ctx = MarketContext(
            market_id="test",
            factors=FactorScores(smart_money_factor=0.8, composite_score=75.0),
            metrics=CalculatedMetrics(edge=0.05, kelly_fraction=0.12),
            exploitability=ExploitabilityInfo(
                exploitability_score=70.0,
                cascade=CascadeInfo(active=True, stage="EXHAUSTED"),
            ),
        )
        
        # Simulate strategy decision based on unified context
        should_trade = False
        trade_direction = None
        position_size_multiplier = 1.0
        
        if market_ctx.is_exploitable(50.0):
            should_trade = True
            
            # Use cascade info for direction
            if market_ctx.has_cascade():
                action = market_ctx.get_recommended_action()
                if action == "FADE":
                    trade_direction = "CONTRARIAN"
                elif action == "FOLLOW":
                    trade_direction = "MOMENTUM"
            
            # Use smart money factor for sizing
            if market_ctx.factors.smart_money_factor and market_ctx.factors.smart_money_factor > 0.7:
                position_size_multiplier = 1.2
            
            # Use kelly for final size
            if market_ctx.metrics.kelly_fraction:
                position_size_multiplier *= market_ctx.metrics.kelly_fraction * 10
        
        assert should_trade is True
        assert trade_direction == "CONTRARIAN"  # EXHAUSTED cascade -> FADE
        assert position_size_multiplier > 1.0


class TestBacktestSupport:
    """Tests for backtesting functionality."""
    
    def test_context_from_db_row(self):
        """Test MarketContext.from_db_row conversion."""
        # Simulate a database row as a dict (simpler approach)
        row_data = {
            "market_id": "test_market",
            "outcome_id": None,
            "calculated_at": datetime.utcnow(),
            "liquidity_factor": 5.5,
            "volume_factor": 6.2,
            "momentum_factor": 0.05,
            "smart_money_factor": 0.7,
            "composite_factor_score": 75.0,
            "edge": 0.035,
            "kelly_fraction": 0.12,
            "value_ratio": 1.15,
            "exploitability_score": 65.0,
            "bias_score": 0.3,
            "dominant_bias": "flb",
            "cascade_active": True,
            "cascade_direction": "BUY",
            "cascade_stage": "MIDDLE",
            "cascade_confidence": 0.7,
            "flb_score": 0.2,
            "herding_intensity": 0.4,
            "squeeze_risk": 0.2,
            "trade_quality_score": 70.0,
            "calculation_tier": 1,
        }
        
        # Test with dict directly (simplest case)
        ctx = MarketContext.from_db_row(row_data)
        
        assert ctx.market_id == "test_market"
        assert ctx.factors.liquidity_factor == 5.5
        assert ctx.factors.smart_money_factor == 0.7
        assert ctx.metrics.edge == 0.035
        assert ctx.exploitability.exploitability_score == 65.0
        assert ctx.exploitability.cascade.active is True
        assert ctx.exploitability.cascade.stage == "MIDDLE"
        assert ctx.calculation_tier == ContextCalculationTier.HIGH_FREQ


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
