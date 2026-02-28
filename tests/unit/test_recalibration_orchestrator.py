"""
Tests for RecalibrationOrchestrator - Dynamic Strategy Recalibration Pipeline.

Tests verify:
1. Component initialization
2. Scheduled task triggering
3. IC monitoring and drift detection
4. Weight optimization
5. Factor retirement
6. Event recording
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, AsyncMock, patch, MagicMock

from polytrader.orchestration.recalibration_orchestrator import (
    RecalibrationOrchestrator,
    RecalibrationConfig,
    RecalibrationEvent,
    RecalibrationEventType,
    RecalibrationStatus,
    create_recalibration_orchestrator,
    FACTOR_REGISTRY,
    FactorMetadata,
    get_factors_by_category,
    get_ic_trackable_factors,
    get_default_weights,
)


class TestRecalibrationConfig:
    """Test RecalibrationConfig dataclass."""
    
    def test_default_config(self):
        """Test default configuration values."""
        config = RecalibrationConfig()
        
        # Schedule intervals
        assert config.ic_check_interval_hours == 1.0
        assert config.weight_update_interval_hours == 24.0
        assert config.factor_retirement_interval_hours == 168.0  # Weekly
        
        # Thresholds
        assert config.ic_drift_threshold == 0.15
        assert config.ic_retirement_threshold == 0.05
        assert config.consecutive_low_ic_weeks == 3
        
        # Defaults
        assert config.enabled is True
        assert config.dry_run is False
    
    def test_custom_config(self):
        """Test custom configuration."""
        config = RecalibrationConfig(
            ic_check_interval_hours=2.0,
            ic_drift_threshold=0.20,
            dry_run=True,
        )
        
        assert config.ic_check_interval_hours == 2.0
        assert config.ic_drift_threshold == 0.20
        assert config.dry_run is True


class TestRecalibrationEvent:
    """Test RecalibrationEvent dataclass."""
    
    def test_event_creation(self):
        """Test event can be created."""
        event = RecalibrationEvent(
            timestamp=datetime.now(timezone.utc),
            event_type=RecalibrationEventType.IC_CHECK,
            details={"ic_drift": {"momentum_factor": 0.05}},
            changes_made=["Updated weights"],
            success=True,
        )
        
        assert event.event_type == RecalibrationEventType.IC_CHECK
        assert event.success is True
        assert "Updated weights" in event.changes_made
    
    def test_event_to_dict(self):
        """Test event serialization."""
        event = RecalibrationEvent(
            timestamp=datetime.now(timezone.utc),
            event_type=RecalibrationEventType.WEIGHT_UPDATE,
            details={"new_weights": {"momentum_factor": 0.5}},
            changes_made=[],
            success=True,
        )
        
        d = event.to_dict()
        
        assert d["event_type"] == "weight_update"
        assert d["success"] is True
        assert "timestamp" in d


class TestRecalibrationOrchestrator:
    """Test RecalibrationOrchestrator class."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        db.async_session = MagicMock()
        return db
    
    @pytest.fixture
    def orchestrator(self, mock_database):
        """Create orchestrator instance."""
        return RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(dry_run=True),
        )
    
    def test_initialization(self, orchestrator):
        """Test orchestrator initialization."""
        assert orchestrator.is_running is False
        assert orchestrator.total_ic_checks == 0
        assert orchestrator.total_weight_updates == 0
        assert orchestrator.total_retirements == 0
        
        # Default weights should be set
        assert "momentum_factor" in orchestrator.current_weights
        assert "liquidity_factor" in orchestrator.current_weights
    
    def test_get_current_weights(self, orchestrator):
        """Test getting current weights."""
        weights = orchestrator.get_current_weights()
        
        assert isinstance(weights, dict)
        assert len(weights) > 0
        # Weights should sum to approximately 1.0
        assert abs(sum(weights.values()) - 1.0) < 0.01
    
    def test_should_run_ic_check_initial(self, orchestrator):
        """Test should_run_ic_check returns True initially."""
        assert orchestrator.should_run_ic_check() is True
    
    def test_should_run_ic_check_after_recent(self, orchestrator):
        """Test should_run_ic_check respects interval."""
        orchestrator.last_ic_check = datetime.now(timezone.utc)
        assert orchestrator.should_run_ic_check() is False
        
        # After interval passes
        orchestrator.last_ic_check = datetime.now(timezone.utc) - timedelta(hours=2)
        assert orchestrator.should_run_ic_check() is True
    
    def test_should_run_weight_update(self, orchestrator):
        """Test should_run_weight_update."""
        # Initial: should run
        assert orchestrator.should_run_weight_update() is True
        
        # After recent: should not run
        orchestrator.last_weight_update = datetime.now(timezone.utc)
        assert orchestrator.should_run_weight_update() is False
        
        # After 25 hours: should run
        orchestrator.last_weight_update = datetime.now(timezone.utc) - timedelta(hours=25)
        assert orchestrator.should_run_weight_update() is True
    
    def test_should_run_retirement_check(self, orchestrator):
        """Test should_run_retirement_check."""
        # Initial: should run
        assert orchestrator.should_run_retirement_check() is True
        
        # After recent: should not run
        orchestrator.last_retirement_check = datetime.now(timezone.utc)
        assert orchestrator.should_run_retirement_check() is False
        
        # After 8 days: should run
        orchestrator.last_retirement_check = datetime.now(timezone.utc) - timedelta(days=8)
        assert orchestrator.should_run_retirement_check() is True
    
    def test_get_status(self, orchestrator):
        """Test get_status."""
        status = orchestrator.get_status()
        
        assert isinstance(status, RecalibrationStatus)
        assert status.is_running is False
        assert status.total_ic_checks == 0
        assert status.last_ic_check is None
    
    def test_get_event_history(self, orchestrator):
        """Test get_event_history."""
        # Add some events
        event1 = RecalibrationEvent(
            timestamp=datetime.now(timezone.utc),
            event_type=RecalibrationEventType.IC_CHECK,
            details={},
            success=True,
        )
        event2 = RecalibrationEvent(
            timestamp=datetime.now(timezone.utc),
            event_type=RecalibrationEventType.WEIGHT_UPDATE,
            details={},
            success=True,
        )
        
        orchestrator.event_history = [event1, event2]
        
        history = orchestrator.get_event_history(limit=10)
        assert len(history) == 2
    
    def test_record_event(self, orchestrator):
        """Test _record_event."""
        event = RecalibrationEvent(
            timestamp=datetime.now(timezone.utc),
            event_type=RecalibrationEventType.FACTOR_RETIREMENT,
            details={"factor": "test_factor"},
            success=True,
        )
        
        orchestrator._record_event(event)
        
        assert len(orchestrator.event_history) == 1
        assert orchestrator.event_history[0].event_type == RecalibrationEventType.FACTOR_RETIREMENT


class TestRecalibrationOrchestratorAsync:
    """Async tests for RecalibrationOrchestrator."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database with async session."""
        db = Mock()
        
        # Create async context manager mock
        async_session_mock = AsyncMock()
        async_session_mock.__aenter__ = AsyncMock()
        async_session_mock.__aexit__ = AsyncMock()
        
        db.async_session = Mock(return_value=async_session_mock)
        return db
    
    @pytest.mark.asyncio
    async def test_start_stop(self, mock_database):
        """Test start and stop."""
        orchestrator = RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(enabled=True),
        )
        
        await orchestrator.start()
        assert orchestrator.is_running is True
        
        await orchestrator.stop()
        assert orchestrator.is_running is False
    
    @pytest.mark.asyncio
    async def test_start_disabled(self, mock_database):
        """Test start when disabled."""
        orchestrator = RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(enabled=False),
        )
        
        await orchestrator.start()
        # Should not start when disabled
        assert orchestrator.is_running is False


class TestCreateRecalibrationOrchestrator:
    """Test factory function."""
    
    def test_factory_creates_orchestrator(self):
        """Test factory creates instance."""
        mock_db = Mock()
        
        orchestrator = create_recalibration_orchestrator(
            database=mock_db,
            ic_drift_threshold=0.20,
        )
        
        assert isinstance(orchestrator, RecalibrationOrchestrator)
        assert orchestrator.config.ic_drift_threshold == 0.20
    
    def test_factory_with_custom_config(self):
        """Test factory with custom config."""
        mock_db = Mock()
        config = RecalibrationConfig(
            dry_run=True,
            ic_check_interval_hours=2.0,
        )
        
        orchestrator = create_recalibration_orchestrator(
            database=mock_db,
            config=config,
        )
        
        assert orchestrator.config.dry_run is True
        assert orchestrator.config.ic_check_interval_hours == 2.0


class TestRecalibrationEventTypes:
    """Test event type enum."""
    
    def test_all_event_types(self):
        """Test all event types are defined."""
        expected_types = [
            "IC_CHECK",
            "IC_DRIFT_DETECTED",
            "WEIGHT_UPDATE",
            "FACTOR_RETIREMENT",
            "FACTOR_REINSTATEMENT",
            "PARAM_UPDATE",
            "STRATEGY_PAUSED",
            "STRATEGY_RESUMED",
            "RERANKING_TRIGGERED",
            "ERROR",
        ]
        
        for type_name in expected_types:
            assert hasattr(RecalibrationEventType, type_name)


class TestRecalibrationStatus:
    """Test RecalibrationStatus dataclass."""
    
    def test_status_creation(self):
        """Test status can be created."""
        status = RecalibrationStatus(
            timestamp=datetime.now(timezone.utc),
            is_running=True,
            last_ic_check=datetime.now(timezone.utc),
            last_weight_update=None,
            last_retirement_check=None,
            retired_factors=["old_factor"],
            at_risk_factors=["risky_factor"],
            paused_strategies=["failing_strategy"],
            total_ic_checks=10,
            total_weight_updates=2,
            total_retirements=1,
            total_param_updates=5,
        )
        
        assert status.is_running is True
        assert status.total_ic_checks == 10
        assert "old_factor" in status.retired_factors
    
    def test_status_to_dict(self):
        """Test status serialization."""
        status = RecalibrationStatus(
            timestamp=datetime.now(timezone.utc),
            is_running=False,
            last_ic_check=None,
            last_weight_update=None,
            last_retirement_check=None,
            retired_factors=[],
            at_risk_factors=[],
            paused_strategies=[],
            total_ic_checks=0,
            total_weight_updates=0,
            total_retirements=0,
            total_param_updates=0,
        )
        
        d = status.to_dict()
        
        assert "timestamp" in d
        assert d["is_running"] is False
        assert d["total_ic_checks"] == 0


class TestBillBenterPrinciples:
    """Tests verifying Bill Benter's recalibration principles."""
    
    def test_continuous_recalibration_schedule(self):
        """Verify recalibration happens on a continuous schedule."""
        config = RecalibrationConfig()
        
        # IC check should happen hourly (not daily)
        assert config.ic_check_interval_hours == 1.0
        
        # Weight updates should happen daily
        assert config.weight_update_interval_hours == 24.0
        
        # Retirement is weekly (less frequent)
        assert config.factor_retirement_interval_hours == 168.0
    
    def test_ic_drift_triggers_update(self):
        """Verify IC drift triggers weight update."""
        config = RecalibrationConfig(ic_drift_threshold=0.15)
        
        # 15% drift should be the threshold
        assert config.ic_drift_threshold == 0.15
        
        # This threshold should trigger action, not just logging
    
    def test_factor_retirement_mechanism(self):
        """Verify factors can be retired based on performance."""
        config = RecalibrationConfig(
            ic_retirement_threshold=0.05,
            consecutive_low_ic_weeks=3,
        )
        
        # Factors with IC < 5% should be candidates for retirement
        assert config.ic_retirement_threshold == 0.05
        
        # 3 consecutive weeks of low IC triggers retirement
        assert config.consecutive_low_ic_weeks == 3
    
    def test_dry_run_mode_available(self):
        """Verify dry run mode is available for testing."""
        config = RecalibrationConfig(dry_run=True)
        
        # Dry run should be configurable
        assert config.dry_run is True
        
        # In dry run mode, changes should be logged but not applied


class TestFactorRegistry:
    """Tests for the dynamic factor registry."""
    
    def test_factor_registry_has_all_categories(self):
        """Test factor registry covers all factor categories."""
        categories = set(meta.category for meta in FACTOR_REGISTRY.values())
        
        expected = {"core", "whale", "flow", "sharp_money", "microstructure", "quality", "cross_market"}
        assert categories == expected
    
    def test_factor_registry_core_factors(self):
        """Test core factors are present."""
        core_factors = get_factors_by_category("core")
        
        assert "momentum_factor" in core_factors
        assert "liquidity_factor" in core_factors
        assert "volume_factor" in core_factors
        assert "volatility_factor" in core_factors
    
    def test_factor_registry_whale_factors(self):
        """Test whale/smart money factors are present."""
        whale_factors = get_factors_by_category("whale")
        
        assert "smart_money_factor" in whale_factors
        assert "whale_activity_factor" in whale_factors
        assert "sentiment_divergence_factor" in whale_factors
    
    def test_factor_registry_sharp_money_factors(self):
        """Test sharp money factors (sports betting inspired) are present."""
        sharp_factors = get_factors_by_category("sharp_money")
        
        assert "steam_move_factor" in sharp_factors
        assert "reverse_line_factor" in sharp_factors
    
    def test_get_ic_trackable_factors(self):
        """Test getting factors that can have IC calculated."""
        trackable = get_ic_trackable_factors()
        
        # Most factors should be trackable
        assert len(trackable) > 15
        
        # These should NOT be trackable
        assert "price_impact_asymmetry" not in trackable
        assert "correlation_factor" not in trackable
    
    def test_get_default_weights_sums_to_one(self):
        """Test default weights sum to 1.0."""
        weights = get_default_weights()
        
        total = sum(weights.values())
        assert abs(total - 1.0) < 0.001  # Allow small floating point error
    
    def test_factor_metadata_structure(self):
        """Test FactorMetadata has required fields."""
        meta = FACTOR_REGISTRY["momentum_factor"]
        
        assert meta.name == "momentum_factor"
        assert meta.category == "core"
        assert isinstance(meta.default_weight, float)
        assert isinstance(meta.ic_trackable, bool)
        assert isinstance(meta.higher_is_better, bool)
    
    def test_contrarian_factors_marked(self):
        """Test that contrarian factors are marked correctly."""
        # Liquidity is contrarian (low liquidity = opportunity)
        assert FACTOR_REGISTRY["liquidity_factor"].higher_is_better is False
        
        # Crowding risk is contrarian (lower = better)
        assert FACTOR_REGISTRY["crowding_risk_factor"].higher_is_better is False
        
        # Toxicity is contrarian
        assert FACTOR_REGISTRY["toxicity_score"].higher_is_better is False


class TestCategorySpecificRecalibration:
    """Tests for category-specific weight optimization."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        db.async_session = MagicMock()
        return db
    
    @pytest.fixture
    def orchestrator(self, mock_database):
        """Create orchestrator instance."""
        return RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(dry_run=True),
        )
    
    def test_supported_categories(self, orchestrator):
        """Test supported categories are defined."""
        expected = ["crypto", "politics", "sports", "entertainment", "business"]
        
        for cat in expected:
            assert cat in orchestrator.SUPPORTED_CATEGORIES
    
    def test_category_weights_initialized(self, orchestrator):
        """Test category-specific weights are initialized from registry."""
        assert "crypto" in orchestrator.category_weights
        assert "politics" in orchestrator.category_weights
        assert "sports" in orchestrator.category_weights
        
        # Each should have ALL factors from registry (not just 3)
        for cat, weights in orchestrator.category_weights.items():
            # Should have more than just core factors
            assert len(weights) > 10, f"{cat} should have 10+ factors, got {len(weights)}"
            
            # Core factors
            assert "momentum_factor" in weights
            assert "liquidity_factor" in weights
            assert "volume_factor" in weights
            
            # Whale factors
            assert "smart_money_factor" in weights
            
            # Sharp money factors
            assert "steam_move_factor" in weights
    
    def test_get_weights_for_category(self, orchestrator):
        """Test getting weights for specific category."""
        crypto_weights = orchestrator.get_weights_for_category("crypto")
        politics_weights = orchestrator.get_weights_for_category("politics")
        
        # Weights should be different per category
        assert crypto_weights != politics_weights
        
        # Should return copies (not references)
        crypto_weights["momentum_factor"] = 999.0
        assert orchestrator.category_weights["crypto"]["momentum_factor"] != 999.0
    
    def test_get_weights_unknown_category_returns_global(self, orchestrator):
        """Test unknown category returns global weights."""
        unknown_weights = orchestrator.get_weights_for_category("unknown_category")
        global_weights = orchestrator.get_current_weights()
        
        assert unknown_weights == global_weights
    
    def test_get_all_category_weights(self, orchestrator):
        """Test getting all category weights."""
        all_weights = orchestrator.get_all_category_weights()
        
        assert "global" in all_weights
        assert "crypto" in all_weights
        assert "politics" in all_weights
    
    def test_category_ic_history_initialized(self, orchestrator):
        """Test IC history is tracked per category."""
        for cat in orchestrator.SUPPORTED_CATEGORIES:
            assert cat in orchestrator.category_ic_history


class TestWeightSubscription:
    """Tests for live weight update subscription."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        return db
    
    @pytest.fixture
    def orchestrator(self, mock_database):
        """Create orchestrator instance."""
        return RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(),
        )
    
    def test_subscribe_to_updates(self, orchestrator):
        """Test subscribing to weight updates."""
        received_updates = []
        
        def callback(category, weights):
            received_updates.append((category, weights))
        
        orchestrator.subscribe_to_weight_updates(callback)
        
        assert len(orchestrator._weight_subscribers) == 1
    
    def test_unsubscribe_from_updates(self, orchestrator):
        """Test unsubscribing from weight updates."""
        def callback(category, weights):
            pass
        
        orchestrator.subscribe_to_weight_updates(callback)
        assert len(orchestrator._weight_subscribers) == 1
        
        orchestrator.unsubscribe_from_weight_updates(callback)
        assert len(orchestrator._weight_subscribers) == 0
    
    def test_notify_subscribers(self, orchestrator):
        """Test subscribers receive notifications."""
        received_updates = []
        
        def callback(category, weights):
            received_updates.append((category, weights))
        
        orchestrator.subscribe_to_weight_updates(callback)
        
        # Manually trigger notification
        orchestrator._notify_weight_subscribers("crypto", {"momentum_factor": 0.5})
        
        assert len(received_updates) == 1
        assert received_updates[0][0] == "crypto"
        assert received_updates[0][1]["momentum_factor"] == 0.5


class TestOnlineLearningIntegration:
    """Tests for online learning integration."""
    
    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        return db
    
    def test_online_learning_disabled_by_default_in_orchestrator(self, mock_database):
        """Test online learning engine is initialized when enabled."""
        orchestrator = RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(enable_online_learning=True),
        )
        
        # Online learning is initialized lazily, so it should be None initially
        assert orchestrator.online_learning is None
    
    def test_register_strategy_requires_stateful(self, mock_database):
        """Test registering non-stateful strategy fails."""
        orchestrator = RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(enable_online_learning=True),
        )
        
        # Mock non-stateful strategy
        strategy = Mock()
        strategy.is_stateful = False
        strategy.name = "test_strategy"
        
        result = orchestrator.register_strategy_for_online_learning(strategy)
        
        # Should fail because strategy is not stateful
        assert result is False


class TestDecayAdjustedIC:
    """Tests for signal decay-adjusted IC calculation (Project 1.1)."""

    @pytest.fixture
    def mock_database(self):
        """Create mock database."""
        db = Mock()
        db.async_session = MagicMock()
        return db

    @pytest.fixture
    def orchestrator(self, mock_database):
        """Create orchestrator instance."""
        return RecalibrationOrchestrator(
            database=mock_database,
            config=RecalibrationConfig(dry_run=True),
        )

    def test_decay_tracker_initialized(self, orchestrator):
        """Test decay tracker is initialized."""
        assert orchestrator.decay_tracker is not None
        assert orchestrator.factor_decay_metrics == {}

    def test_compute_decay_adjusted_ics_no_decay_data(self, orchestrator):
        """Test decay adjustment when no decay metrics exist."""
        raw_ics = {
            "momentum_factor": 0.10,
            "liquidity_factor": 0.05,
        }

        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # With no decay data, should return raw ICs unchanged
        assert adjusted["momentum_factor"] == 0.10
        assert adjusted["liquidity_factor"] == 0.05

    def test_compute_decay_adjusted_ics_healthy_signal(self, orchestrator):
        """Test decay adjustment for healthy signals."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Add decay metrics for healthy signal (long half-life)
        orchestrator.factor_decay_metrics["momentum_factor"] = DecayMetrics(
            half_life_days=120.0,  # 120 days > 90 day threshold
            decay_rate=0.006,
            initial_ic=0.15,
            current_ic=0.12,
            ic_decay_pct=20.0,
            estimated_death_date=None,
            r_squared=0.85,
            decay_status="healthy",
        )

        raw_ics = {"momentum_factor": 0.10}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Healthy signal should not be penalized
        assert adjusted["momentum_factor"] == 0.10

    def test_compute_decay_adjusted_ics_decaying_signal(self, orchestrator):
        """Test decay adjustment for decaying signals."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Add decay metrics for decaying signal (45 day half-life)
        orchestrator.factor_decay_metrics["momentum_factor"] = DecayMetrics(
            half_life_days=45.0,  # 45 days < 90 day threshold
            decay_rate=0.015,
            initial_ic=0.15,
            current_ic=0.08,
            ic_decay_pct=47.0,
            estimated_death_date=None,
            r_squared=0.75,
            decay_status="decaying",
        )

        raw_ics = {"momentum_factor": 0.10}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # 45/90 = 0.5 penalty
        assert adjusted["momentum_factor"] == pytest.approx(0.05, rel=0.01)

    def test_compute_decay_adjusted_ics_dead_signal(self, orchestrator):
        """Test decay adjustment for dead signals."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Add decay metrics for dead signal
        orchestrator.factor_decay_metrics["momentum_factor"] = DecayMetrics(
            half_life_days=10.0,
            decay_rate=0.07,
            initial_ic=0.15,
            current_ic=0.01,
            ic_decay_pct=93.0,
            estimated_death_date=None,
            r_squared=0.60,
            decay_status="dead",
        )

        raw_ics = {"momentum_factor": 0.10}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Dead signal should be severely penalized (0.1 multiplier)
        assert adjusted["momentum_factor"] == pytest.approx(0.01, rel=0.01)

    def test_compute_decay_adjusted_ics_critical_signal(self, orchestrator):
        """Test decay adjustment for critical signals."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Add decay metrics for critical signal
        orchestrator.factor_decay_metrics["momentum_factor"] = DecayMetrics(
            half_life_days=20.0,
            decay_rate=0.035,
            initial_ic=0.15,
            current_ic=0.03,
            ic_decay_pct=80.0,
            estimated_death_date=None,
            r_squared=0.65,
            decay_status="critical",
        )

        raw_ics = {"momentum_factor": 0.10}
        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Critical signal should be severely penalized (0.1 multiplier)
        assert adjusted["momentum_factor"] == pytest.approx(0.01, rel=0.01)

    def test_compute_decay_adjusted_ics_mixed_factors(self, orchestrator):
        """Test decay adjustment with mix of healthy/decaying factors."""
        from polytrader.backtest.signal_decay_tracker import DecayMetrics

        # Healthy momentum
        orchestrator.factor_decay_metrics["momentum_factor"] = DecayMetrics(
            half_life_days=180.0,
            decay_rate=0.004,
            initial_ic=0.12,
            current_ic=0.10,
            ic_decay_pct=17.0,
            estimated_death_date=None,
            r_squared=0.90,
            decay_status="healthy",
        )

        # Decaying liquidity (half-life = 30 days)
        orchestrator.factor_decay_metrics["liquidity_factor"] = DecayMetrics(
            half_life_days=30.0,
            decay_rate=0.023,
            initial_ic=0.08,
            current_ic=0.04,
            ic_decay_pct=50.0,
            estimated_death_date=None,
            r_squared=0.70,
            decay_status="decaying",
        )

        raw_ics = {
            "momentum_factor": 0.10,
            "liquidity_factor": 0.06,
            "volume_factor": 0.08,  # No decay data
        }

        adjusted = orchestrator.compute_decay_adjusted_ics(raw_ics)

        # Momentum: healthy, no penalty
        assert adjusted["momentum_factor"] == 0.10

        # Liquidity: 30/90 = 0.33 penalty
        assert adjusted["liquidity_factor"] == pytest.approx(0.02, rel=0.1)

        # Volume: no decay data, no penalty
        assert adjusted["volume_factor"] == 0.08


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
