"""
Unit tests for correlation arbitrage detection.
"""

import pytest
from decimal import Decimal

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.correlation_arbitrage import CorrelationArbitrageDetector


class TestCorrelationArbitrageDetector:
    """Test suite for CorrelationArbitrageDetector."""
    
    @pytest.fixture
    def detector(self):
        """Create detector instance."""
        return CorrelationArbitrageDetector(
            mispricing_threshold=0.05,
            min_correlation=0.3,
        )
    
    @pytest.fixture
    def sample_markets(self):
        """Create sample markets."""
        market_a = Market(
            id='market_a',
            slug='trump-wins',
            question='Will Trump win 2024?',
            description='Trump 2024 election',
            category='politics',
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        
        market_b = Market(
            id='market_b',
            slug='republican-house',
            question='Will Republicans win House?',
            description='House control 2024',
            category='politics',
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
        )
        
        return market_a, market_b
    
    def test_detect_underpriced_correlation(self, detector, sample_markets):
        """Test detection of underpriced joint probability."""
        market_a, market_b = sample_markets
        
        # High correlation but prices assume independence
        historical_corr = 0.8  # Very high correlation
        price_a = Decimal("0.60")  # 60%
        price_b = Decimal("0.70")  # 70%
        
        # Implied joint: 0.42 (0.6 * 0.7)
        # Expected joint with corr=0.8: ~0.52
        # Mispricing: ~0.10 > 0.05 threshold
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        assert opportunity is not None
        assert opportunity['signal'] == 'BUY_BOTH'
        assert opportunity['mispricing'] > 0.05
        assert opportunity['confidence'] > 0
    
    def test_detect_overpriced_correlation(self, detector, sample_markets):
        """Test detection of overpriced joint probability."""
        market_a, market_b = sample_markets
        
        # Low correlation but prices imply high joint probability
        historical_corr = 0.2  # Low correlation
        price_a = Decimal("0.80")  # 80%
        price_b = Decimal("0.80")  # 80%
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        # With low correlation, expected joint should be less than implied
        if opportunity:
            assert opportunity['mispricing'] > 0
            assert 'signal' in opportunity
    
    def test_low_correlation_ignored(self, detector, sample_markets):
        """Test that low correlation pairs are ignored."""
        market_a, market_b = sample_markets
        
        # Correlation below minimum threshold
        historical_corr = 0.1  # Below min_correlation=0.3
        price_a = Decimal("0.50")
        price_b = Decimal("0.50")
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        assert opportunity is None  # Should be ignored
    
    def test_small_mispricing_ignored(self, detector, sample_markets):
        """Test that small mispricings are ignored."""
        market_a, market_b = sample_markets
        
        # Correlation and prices that result in small mispricing
        historical_corr = 0.5
        price_a = Decimal("0.50")
        price_b = Decimal("0.50")
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        # Small mispricing should be ignored
        if opportunity:
            assert opportunity['mispricing'] >= 0.05
    
    def test_impossible_outcomes(self, detector, sample_markets):
        """Test impossible outcome detection."""
        market_a, market_b = sample_markets
        
        # Mutually exclusive events priced over 100%
        price_a = Decimal("0.60")  # 60%
        price_b = Decimal("0.50")  # 50%
        # Total: 110% > 100% (impossible!)
        
        opportunity = detector.detect_impossible_outcomes(
            market_a, market_b, price_a, price_b,
            relationship='mutually_exclusive'
        )
        
        assert opportunity is not None
        assert opportunity['signal'] == 'SELL_BOTH'
        assert opportunity['total_probability'] > 1.0
        assert opportunity['mispricing'] > 0
    
    def test_scan_portfolio_for_arbitrage(self, detector, sample_markets):
        """Test portfolio-wide arbitrage scanning."""
        market_a, market_b = sample_markets
        
        markets = [market_a, market_b]
        prices = {
            'market_a': Decimal("0.60"),
            'market_b': Decimal("0.70"),
        }
        correlations = {
            ('market_a', 'market_b'): 0.8,
        }
        
        opportunities = detector.scan_portfolio_for_arbitrage(
            markets, prices, correlations
        )
        
        assert isinstance(opportunities, list)
        # May or may not find opportunities depending on mispricing
    
    def test_calculate_arbitrage_profit(self, detector):
        """Test profit calculation."""
        opportunity = {
            'signal': 'BUY_BOTH',
            'mispricing': 0.10,
            'confidence': 0.8,
        }
        
        bet_size = Decimal("1000")
        
        profit_calc = detector.calculate_arbitrage_profit(opportunity, bet_size)
        
        assert 'expected_profit' in profit_calc
        assert 'expected_return' in profit_calc
        assert 'allocation' in profit_calc
        assert 'risk' in profit_calc
        assert profit_calc['expected_profit'] > 0
    
    def test_invalid_probabilities(self, detector, sample_markets):
        """Test handling of invalid probabilities."""
        market_a, market_b = sample_markets
        
        # Invalid price (> 1.0)
        historical_corr = 0.5
        price_a = Decimal("1.5")  # Invalid!
        price_b = Decimal("0.50")
        
        opportunity = detector.detect_mispriced_correlation(
            market_a, market_b, historical_corr, price_a, price_b
        )
        
        assert opportunity is None  # Should handle gracefully
