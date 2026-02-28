"""
Unit tests for Volatility Smile Analyzer.

Tests implied volatility extraction and smile analysis for prediction markets.
"""

import pytest
import math
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.options_analogs.volatility_smile import (
    VolatilitySmileAnalyzer,
    VolatilitySmile,
    ImpliedVolatility,
    VolatilitySurface,
)


class TestImpliedVolatility:
    """Tests for ImpliedVolatility dataclass."""
    
    def test_create_implied_vol(self):
        """Test creating implied volatility."""
        now = datetime.now(timezone.utc)
        iv = ImpliedVolatility(
            market_id="market_1",
            outcome_id="outcome_1",
            timestamp=now,
            current_price=0.05,
            implied_vol=0.60,
            realized_vol=0.45,
            vol_premium=0.15,
            time_to_resolution_days=30.0
        )
        
        assert iv.market_id == "market_1"
        assert iv.current_price == 0.05
        assert iv.implied_vol == 0.60
        assert iv.realized_vol == 0.45
        assert iv.vol_premium == 0.15
        assert iv.time_to_resolution_days == 30.0


class TestVolatilitySmile:
    """Tests for VolatilitySmile dataclass."""
    
    def test_create_smile(self):
        """Test creating a volatility smile."""
        now = datetime.now(timezone.utc)
        smile = VolatilitySmile(
            market_id="market_1",
            timestamp=now,
            implied_vol_by_level={0.1: 0.55, 0.5: 0.40, 0.9: 0.50},
            skew=0.05,
            smile_curvature=0.25,
            atm_vol=0.40,
            fair_tail_vol=0.50,
            market_tail_vol=0.52,
            mispricing=-0.02,
            category="politics"
        )
        
        assert smile.market_id == "market_1"
        assert smile.skew == 0.05
        assert smile.smile_curvature == 0.25
        assert smile.atm_vol == 0.40
        assert smile.mispricing == -0.02
    
    def test_smile_defaults(self):
        """Test smile default values."""
        now = datetime.now(timezone.utc)
        smile = VolatilitySmile(
            market_id="market_1",
            timestamp=now
        )
        
        assert smile.implied_vol_by_level == {}
        assert smile.skew == 0.0
        assert smile.smile_curvature == 0.0
        assert smile.atm_vol == 0.0


class TestVolatilitySurface:
    """Tests for VolatilitySurface dataclass."""
    
    def test_create_surface(self):
        """Test creating a volatility surface."""
        now = datetime.now(timezone.utc)
        surface = VolatilitySurface(
            category="politics",
            timestamp=now,
            surface={
                0.1: {7.0: 0.60, 30.0: 0.55},
                0.5: {7.0: 0.45, 30.0: 0.40},
                0.9: {7.0: 0.55, 30.0: 0.48}
            },
            term_structure_slope=-0.05,
            smile_intensity=0.2
        )
        
        assert surface.category == "politics"
        assert 0.1 in surface.surface
        assert surface.term_structure_slope == -0.05


class TestVolatilitySmileAnalyzer:
    """Tests for VolatilitySmileAnalyzer class."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.fixture
    def analyzer(self, mock_session):
        """Create an analyzer instance."""
        return VolatilitySmileAnalyzer(
            session=mock_session,
            historical_window_days=90,
            vol_estimation_window_days=30
        )
    
    def test_initialization(self, analyzer):
        """Test analyzer initialization."""
        assert analyzer.historical_window_days == 90
        assert analyzer.vol_estimation_window_days == 30
    
    def test_extract_implied_volatility_basic(self, analyzer):
        """Test basic implied volatility extraction."""
        # Create a price series with some volatility
        prices = [0.50, 0.51, 0.49, 0.52, 0.48, 0.53, 0.50, 0.52, 0.49, 0.51]
        
        iv = analyzer.extract_implied_volatility(
            current_price=0.51,
            price_history=prices,
            time_to_resolution_days=30.0,
            sample_interval_hours=1.0
        )
        
        assert iv > 0  # Should have some volatility
        assert iv < 10  # Should be reasonable (annualized)
    
    def test_extract_implied_volatility_no_history(self, analyzer):
        """Test IV extraction with insufficient history."""
        prices = [0.50]  # Only one price point
        
        iv = analyzer.extract_implied_volatility(
            current_price=0.50,
            price_history=prices,
            time_to_resolution_days=30.0
        )
        
        assert iv == 0.0  # Cannot calculate with single point
    
    def test_extract_implied_volatility_zero_prices(self, analyzer):
        """Test IV extraction handles zero prices."""
        prices = [0.0, 0.0, 0.50, 0.51]  # Some zero prices
        
        # Should not raise exception
        iv = analyzer.extract_implied_volatility(
            current_price=0.51,
            price_history=prices,
            time_to_resolution_days=30.0
        )
        
        assert isinstance(iv, float)
    
    def test_extract_implied_volatility_constant_prices(self, analyzer):
        """Test IV extraction with constant prices (zero vol)."""
        prices = [0.50, 0.50, 0.50, 0.50, 0.50]  # No movement
        
        iv = analyzer.extract_implied_volatility(
            current_price=0.50,
            price_history=prices,
            time_to_resolution_days=30.0
        )
        
        assert iv == 0.0  # Zero volatility
    
    def test_extract_implied_volatility_near_resolution(self, analyzer):
        """Test IV adjustment near resolution."""
        prices = [0.50, 0.52, 0.48, 0.51, 0.50, 0.53, 0.49, 0.52]
        
        # Near resolution (< 7 days)
        iv_near = analyzer.extract_implied_volatility(
            current_price=0.52,
            price_history=prices,
            time_to_resolution_days=3.0  # Close to resolution
        )
        
        # Far from resolution
        iv_far = analyzer.extract_implied_volatility(
            current_price=0.52,
            price_history=prices,
            time_to_resolution_days=30.0  # Far from resolution
        )
        
        # Near resolution should have higher implied vol (time adjustment)
        assert iv_near >= iv_far
    
    def test_detect_smile_mispricing_underpriced_tail(self, analyzer):
        """Test mispricing detection for underpriced tail."""
        mispricing = analyzer.detect_smile_mispricing(
            market_price=0.05,  # Left tail
            implied_vol=0.60,  # High vol
            historical_tail_frequency=0.10,  # Historically 10%
            time_to_resolution_days=30.0
        )
        
        # Price 0.05 vs historical 0.10 = underpriced
        # Plus high vol adds more value to tails
        assert mispricing > 0  # Positive = underpriced
    
    def test_detect_smile_mispricing_overpriced_tail(self, analyzer):
        """Test mispricing detection for overpriced tail."""
        mispricing = analyzer.detect_smile_mispricing(
            market_price=0.08,
            implied_vol=0.30,  # Low vol
            historical_tail_frequency=0.05,  # Historically only 5%
            time_to_resolution_days=30.0
        )
        
        # Price 0.08 vs historical 0.05 = overpriced
        # Low vol reduces tail value further
        assert mispricing < 0  # Negative = overpriced
    
    def test_detect_smile_mispricing_middle(self, analyzer):
        """Test mispricing detection for middle prices (no signal)."""
        mispricing = analyzer.detect_smile_mispricing(
            market_price=0.50,  # Middle price
            implied_vol=0.40,
            historical_tail_frequency=0.10,
            time_to_resolution_days=30.0
        )
        
        # Middle prices don't generate mispricing signal
        assert mispricing == 0.0
    
    def test_detect_smile_mispricing_high_vol_boost(self, analyzer):
        """Test that high volatility boosts tail value."""
        low_vol_mispricing = analyzer.detect_smile_mispricing(
            market_price=0.05,
            implied_vol=0.30,  # Low vol
            historical_tail_frequency=0.08,
            time_to_resolution_days=30.0
        )
        
        high_vol_mispricing = analyzer.detect_smile_mispricing(
            market_price=0.05,
            implied_vol=0.80,  # High vol
            historical_tail_frequency=0.08,
            time_to_resolution_days=30.0
        )
        
        # High vol should increase mispricing (tails more valuable)
        assert high_vol_mispricing > low_vol_mispricing
    
    def test_calculate_smile_characteristics_basic(self, analyzer):
        """Test smile characteristics calculation."""
        vol_by_level = {
            0.1: 0.55,  # Left tail
            0.2: 0.50,
            0.5: 0.40,  # ATM
            0.8: 0.48,
            0.9: 0.52,  # Right tail
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # ATM vol should be near 0.5 level
        assert 0.35 <= smile.atm_vol <= 0.45
        
        # Skew = left tail - right tail
        expected_skew = 0.55 - 0.52
        assert abs(smile.skew - expected_skew) < 0.01
        
        # Market tail vol should be average of tails
        avg_tail = (0.55 + 0.52) / 2
        assert abs(smile.market_tail_vol - avg_tail) < 0.05
    
    def test_calculate_smile_characteristics_empty(self, analyzer):
        """Test smile characteristics with empty data."""
        smile = analyzer._calculate_smile_characteristics({})
        
        assert smile.atm_vol == 0.0
        assert smile.skew == 0.0
        assert smile.smile_curvature == 0.0
    
    def test_calculate_smile_characteristics_skew_positive(self, analyzer):
        """Test positive skew (left tail more expensive)."""
        vol_by_level = {
            0.1: 0.70,  # Left tail very expensive
            0.5: 0.40,  # ATM
            0.9: 0.45,  # Right tail less expensive
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # Positive skew = left tail more expensive
        assert smile.skew > 0
    
    def test_calculate_smile_characteristics_skew_negative(self, analyzer):
        """Test negative skew (right tail more expensive)."""
        vol_by_level = {
            0.1: 0.45,  # Left tail
            0.5: 0.40,  # ATM
            0.9: 0.70,  # Right tail very expensive
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # Negative skew = right tail more expensive
        assert smile.skew < 0
    
    def test_calculate_smile_curvature(self, analyzer):
        """Test smile curvature calculation."""
        # Classic smile: tails higher vol than ATM
        vol_by_level = {
            0.1: 0.60,  # Left tail high
            0.5: 0.40,  # ATM low
            0.9: 0.55,  # Right tail high
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # Curvature = (avg_tail - atm) / atm
        avg_tail = (0.60 + 0.55) / 2
        expected_curvature = (avg_tail - 0.40) / 0.40
        assert abs(smile.smile_curvature - expected_curvature) < 0.1
    
    @pytest.mark.asyncio
    async def test_get_implied_volatility_no_data(self, analyzer, mock_session):
        """Test get_implied_volatility with insufficient data."""
        # Mock query to return few results
        mock_result = MagicMock()
        mock_result.fetchall.return_value = [
            MagicMock(price=0.50, timestamp=datetime.now(timezone.utc))
        ]  # Only one row
        mock_session.execute.return_value = mock_result
        
        result = await analyzer.get_implied_volatility("market_1", "outcome_1")
        
        assert result is None  # Not enough data
    
    @pytest.mark.asyncio
    async def test_build_volatility_smile_no_data(self, analyzer, mock_session):
        """Test build_volatility_smile with insufficient data."""
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []  # No data
        mock_session.execute.return_value = mock_result
        
        result = await analyzer.build_volatility_smile("market_1")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_get_category_smile_no_markets(self, analyzer, mock_session):
        """Test get_category_smile with no markets in category."""
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []  # No markets
        mock_session.execute.return_value = mock_result
        
        result = await analyzer.get_category_smile("nonexistent_category")
        
        assert result is None
    
    @pytest.mark.asyncio
    async def test_find_mispriced_tails_empty(self, analyzer, mock_session):
        """Test find_mispriced_tails with no candidates."""
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []  # No tail candidates
        mock_session.execute.return_value = mock_result
        
        result = await analyzer.find_mispriced_tails(min_mispricing=0.02)
        
        assert result == []


class TestVolatilitySmileAnalyzerEdgeCases:
    """Edge case tests for VolatilitySmileAnalyzer."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.fixture
    def analyzer(self, mock_session):
        """Create an analyzer instance."""
        return VolatilitySmileAnalyzer(session=mock_session)
    
    def test_extract_volatility_high_frequency_data(self, analyzer):
        """Test IV extraction with high-frequency data."""
        # Simulate 1-minute data (60 samples/hour)
        prices = [0.50 + 0.01 * math.sin(i * 0.1) for i in range(100)]
        
        iv = analyzer.extract_implied_volatility(
            current_price=prices[-1],
            price_history=prices,
            time_to_resolution_days=30.0,
            sample_interval_hours=1/60  # 1-minute intervals
        )
        
        assert iv > 0  # Should compute something
    
    def test_extract_volatility_trending_prices(self, analyzer):
        """Test IV extraction with trending prices."""
        # Uptrend
        prices = [0.40 + 0.01 * i for i in range(20)]  # 40% to 60%
        
        iv = analyzer.extract_implied_volatility(
            current_price=prices[-1],
            price_history=prices,
            time_to_resolution_days=30.0
        )
        
        # Trending markets still have some volatility
        assert iv > 0
    
    def test_smile_only_tails_no_atm(self, analyzer):
        """Test smile calculation with only tail data."""
        vol_by_level = {
            0.05: 0.60,  # Only extreme tails
            0.95: 0.55,
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # Should handle missing ATM gracefully
        assert smile.atm_vol == 0  # No ATM data
        assert smile.market_tail_vol > 0  # Has tail data
    
    def test_smile_only_atm(self, analyzer):
        """Test smile calculation with only ATM data."""
        vol_by_level = {
            0.5: 0.40,  # Only ATM
        }
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        assert smile.atm_vol == 0.40
        assert smile.skew == 0  # No tails to compare
    
    def test_mispricing_exact_fair_value(self, analyzer):
        """Test mispricing when price equals historical frequency."""
        mispricing = analyzer.detect_smile_mispricing(
            market_price=0.10,  # Exactly historical rate
            implied_vol=0.50,  # Baseline vol
            historical_tail_frequency=0.10,  # Same as price
            time_to_resolution_days=30.0
        )
        
        # Should be small (only vol adjustment)
        assert abs(mispricing) < 0.05
    
    def test_right_tail_mispricing(self, analyzer):
        """Test mispricing detection for right tail (favorites)."""
        mispricing = analyzer.detect_smile_mispricing(
            market_price=0.92,  # Right tail (betting NO)
            implied_vol=0.40,
            historical_tail_frequency=0.10,
            time_to_resolution_days=30.0
        )
        
        # Right tail formula is different
        assert isinstance(mispricing, float)
    
    def test_custom_window_days(self, mock_session):
        """Test with custom window parameters."""
        analyzer = VolatilitySmileAnalyzer(
            session=mock_session,
            historical_window_days=30,  # Shorter history
            vol_estimation_window_days=7  # Short vol window
        )
        
        assert analyzer.historical_window_days == 30
        assert analyzer.vol_estimation_window_days == 7


class TestVolatilitySmileIntegration:
    """Integration tests for volatility smile analysis."""
    
    @pytest.fixture
    def mock_session(self):
        """Create a mock database session."""
        return AsyncMock()
    
    @pytest.fixture
    def analyzer(self, mock_session):
        """Create an analyzer instance."""
        return VolatilitySmileAnalyzer(session=mock_session)
    
    def test_full_smile_analysis_workflow(self, analyzer):
        """Test complete smile analysis workflow."""
        # 1. Generate synthetic price history
        prices = []
        for i in range(100):
            base = 0.50
            noise = 0.02 * math.sin(i * 0.2) + 0.01 * (i % 5 - 2)
            prices.append(max(0.01, min(0.99, base + noise)))
        
        # 2. Extract IV
        iv = analyzer.extract_implied_volatility(
            current_price=prices[-1],
            price_history=prices,
            time_to_resolution_days=30.0
        )
        assert iv > 0
        
        # 3. Create smile from multiple levels
        vol_by_level = {}
        for level in [0.1, 0.3, 0.5, 0.7, 0.9]:
            # Simulate different volatility at each level
            level_vol = iv * (1.0 + 0.3 * abs(level - 0.5))
            vol_by_level[level] = level_vol
        
        smile = analyzer._calculate_smile_characteristics(vol_by_level)
        
        # 4. Verify smile properties
        assert smile.atm_vol > 0
        assert len(smile.implied_vol_by_level) == 5
        
        # 5. Check for mispricing
        if smile.market_tail_vol > 0:
            mispricing = analyzer.detect_smile_mispricing(
                market_price=0.08,
                implied_vol=smile.market_tail_vol,
                historical_tail_frequency=0.10,
                time_to_resolution_days=30.0
            )
            assert isinstance(mispricing, float)
