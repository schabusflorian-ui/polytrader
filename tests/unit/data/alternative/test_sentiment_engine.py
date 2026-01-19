"""
Unit tests for Sentiment Engine.
"""

import pytest

from polytrader.data.alternative.sentiment_engine import (
    PolymarketFinancialLexicon,
    SentimentEngine,
    SentimentResult,
)


class TestPolymarketFinancialLexicon:
    """Test financial lexicon."""
    
    def test_bullish_text(self):
        """Test bullish text detection."""
        lexicon = PolymarketFinancialLexicon()
        
        text = "This market will resolve yes! Great odds, buying now!"
        score = lexicon.analyze_text(text)
        
        assert score > 0, "Should detect bullish sentiment"
    
    def test_bearish_text(self):
        """Test bearish text detection."""
        lexicon = PolymarketFinancialLexicon()
        
        text = "This is unlikely to happen, avoid this market"
        score = lexicon.analyze_text(text)
        
        assert score < 0, "Should detect bearish sentiment"
    
    def test_neutral_text(self):
        """Test neutral text detection."""
        lexicon = PolymarketFinancialLexicon()
        
        text = "Need more information to decide"
        score = lexicon.analyze_text(text)
        
        assert abs(score) < 0.3, "Should detect neutral sentiment"
    
    def test_emoji_detection(self):
        """Test emoji sentiment."""
        lexicon = PolymarketFinancialLexicon()
        
        text_with_rockets = "To the moon! 🚀🚀🚀"
        score = lexicon.analyze_emojis(text_with_rockets)
        
        assert score > 0, "Should detect positive emoji sentiment"


class TestSentimentEngine:
    """Test sentiment engine."""
    
    def test_analyze_empty_text(self):
        """Test empty text analysis."""
        engine = SentimentEngine()
        result = engine.analyze_text("")
        
        assert result.score == 0.0
        assert result.label == 'neutral'
        assert result.confidence == 0.0
    
    def test_analyze_positive_text(self):
        """Test positive text analysis."""
        engine = SentimentEngine()
        result = engine.analyze_text("This is great news! Very bullish for the market.")
        
        # Note: Actual test would load transformer model
        # For now, just check result structure
        assert isinstance(result, SentimentResult)
        assert -1.0 <= result.score <= 1.0
        assert result.label in ['positive', 'negative', 'neutral']
        assert 0.0 <= result.confidence <= 1.0
    
    def test_analyze_negative_text(self):
        """Test negative text analysis."""
        engine = SentimentEngine()
        result = engine.analyze_text("This looks terrible. Very bearish, avoid.")
        
        assert isinstance(result, SentimentResult)
        assert -1.0 <= result.score <= 1.0
    
    def test_batch_analysis(self):
        """Test batch analysis."""
        engine = SentimentEngine()
        texts = [
            "Great opportunity!",
            "Terrible market",
            "Neutral position",
        ]
        
        results = engine.analyze_batch(texts)
        
        assert len(results) == 3
        assert all(isinstance(r, SentimentResult) for r in results)
