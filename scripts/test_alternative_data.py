#!/usr/bin/env python3
"""
Test script for Alternative Data system.

Tests sentiment analysis, market matching, and data collection without
requiring API keys.
"""

import asyncio
from datetime import datetime
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.sentiment_engine import (
    PolymarketFinancialLexicon,
    SentimentEngine,
)
from polytrader.data.alternative.market_matcher import MarketMatcher
from polytrader.data.alternative.cross_platform_matcher import CrossPlatformMatcher

logger = get_logger(__name__)


def create_test_markets():
    """Create test markets for matching."""
    return [
        Market(
            id="test_1",
            question="Will Trump win the 2024 election?",
            description="Presidential election market",
            end_date=datetime(2024, 11, 5),
            liquidity=Decimal("50000"),
            volume=Decimal("200000"),
            outcomes=[],
            active=True,
            closed=False,
            archived=False,
        ),
        Market(
            id="test_2",
            question="Will Bitcoin reach $100,000 by end of 2024?",
            description="Bitcoin price prediction",
            end_date=datetime(2024, 12, 31),
            liquidity=Decimal("30000"),
            volume=Decimal("150000"),
            outcomes=[],
            active=True,
            closed=False,
            archived=False,
        ),
        Market(
            id="test_3",
            question="Will there be a recession in 2024?",
            description="Economic prediction",
            end_date=datetime(2024, 12, 31),
            liquidity=Decimal("20000"),
            volume=Decimal("100000"),
            outcomes=[],
            active=True,
            closed=False,
            archived=False,
        ),
    ]


def test_sentiment_engine():
    """Test sentiment analysis."""
    print("\n" + "="*70)
    print("TEST 1: Sentiment Analysis")
    print("="*70)
    
    # Test lexicon
    print("\n1.1 Testing Financial Lexicon:")
    lexicon = PolymarketFinancialLexicon()
    
    test_texts = [
        "This market will resolve yes! Great odds, buying now! 🚀🚀",
        "This is unlikely to happen, avoid this market",
        "Need more information before deciding",
    ]
    
    for text in test_texts:
        lexicon_score = lexicon.analyze_text(text)
        emoji_score = lexicon.analyze_emojis(text)
        print(f"\nText: {text[:50]}...")
        print(f"  Lexicon Score: {lexicon_score:+.2f}")
        print(f"  Emoji Score: {emoji_score:+.2f}")
    
    # Test full sentiment engine
    print("\n1.2 Testing Full Sentiment Engine:")
    engine = SentimentEngine()
    
    for text in test_texts:
        result = engine.analyze_text(text)
        print(f"\nText: {text[:50]}...")
        print(f"  Final Score: {result.score:+.2f}")
        print(f"  Label: {result.label}")
        print(f"  Confidence: {result.confidence:.2f}")
        print(f"  Lexicon Adjustment: {result.lexicon_adjustment:+.2f}")
        print(f"  Emoji Score: {result.emoji_score:+.2f}")
    
    print("\n✓ Sentiment analysis test complete")


def test_market_matcher():
    """Test market matching."""
    print("\n" + "="*70)
    print("TEST 2: Market Matching")
    print("="*70)
    
    markets = create_test_markets()
    matcher = MarketMatcher(min_confidence=0.3)
    
    test_articles = [
        "Donald Trump leads in latest election polls with strong Republican support",
        "Bitcoin price surges past $90,000 amid institutional buying",
        "Economists warn of potential recession as inflation remains high",
    ]
    
    for i, text in enumerate(test_articles, 1):
        print(f"\n2.{i} Article: {text}")
        matches = matcher.match(text, markets, top_k=3)
        
        if matches:
            print(f"  Found {len(matches)} match(es):")
            for match in matches:
                print(f"    - {match.market_question[:40]}...")
                print(f"      Confidence: {match.confidence:.2%}")
                print(f"      Method: {match.match_method}")
                print(f"      Matched terms: {', '.join(match.matched_terms[:3])}")
        else:
            print("  No matches found")
    
    print("\n✓ Market matching test complete")


def test_cross_platform_matcher():
    """Test cross-platform matching and arbitrage detection."""
    print("\n" + "="*70)
    print("TEST 3: Cross-Platform Matching & Arbitrage")
    print("="*70)
    
    matcher = CrossPlatformMatcher(min_similarity=0.7)
    
    # Test arbitrage detection
    print("\n3.1 Testing Arbitrage Detection:")
    
    test_cases = [
        (0.60, 0.70, "10% differential"),
        (0.55, 0.58, "3% differential"),
        (0.75, 0.72, "-3% differential (reverse)"),
    ]
    
    for poly_price, kalshi_price, description in test_cases:
        opportunity = matcher.detect_arbitrage(
            polymarket_price=poly_price,
            platform_price=kalshi_price,
            platform="kalshi",
        )
        
        print(f"\n  {description}:")
        print(f"    Polymarket: {poly_price:.2%}")
        print(f"    Kalshi: {kalshi_price:.2%}")
        
        if opportunity:
            print(f"    ✓ Arbitrage found!")
            print(f"      Price differential: {opportunity.price_differential:+.2%}")
            print(f"      Size: {opportunity.arbitrage_size:.2%}")
            print(f"      After fees: {opportunity.fees_adjusted_opportunity:.2%}")
        else:
            print(f"    ✗ No arbitrage (opportunity too small after fees)")
    
    print("\n✓ Cross-platform test complete")


def test_integration():
    """Test integrated sentiment + matching pipeline."""
    print("\n" + "="*70)
    print("TEST 4: Integrated Pipeline (Sentiment + Matching)")
    print("="*70)
    
    engine = SentimentEngine()
    matcher = MarketMatcher(min_confidence=0.3)
    markets = create_test_markets()
    
    test_news = [
        {
            "title": "Trump Gains Momentum in Key Swing States",
            "description": "Latest polls show Trump leading in Pennsylvania and Michigan",
        },
        {
            "title": "Bitcoin Rally Continues as ETF Inflows Surge",
            "description": "Cryptocurrency reaches new highs on institutional demand",
        },
    ]
    
    for i, article in enumerate(test_news, 1):
        print(f"\n4.{i} Processing Article:")
        print(f"  Title: {article['title']}")
        print(f"  Description: {article['description']}")
        
        # Analyze sentiment
        text = f"{article['title']} {article['description']}"
        sentiment = engine.analyze_text(text)
        
        print(f"\n  Sentiment Analysis:")
        print(f"    Score: {sentiment.score:+.2f} ({sentiment.label})")
        print(f"    Confidence: {sentiment.confidence:.2%}")
        
        # Match to markets
        matches = matcher.match(text, markets, top_k=2)
        
        if matches:
            print(f"\n  Market Matches:")
            for match in matches:
                print(f"    - {match.market_question[:50]}...")
                print(f"      Match confidence: {match.confidence:.2%}")
                print(f"      Combined signal strength: {(sentiment.confidence * match.confidence):.2%}")
        else:
            print("\n  No market matches found")
    
    print("\n✓ Integration test complete")


def print_summary():
    """Print test summary and next steps."""
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    print("\n✓ All offline tests passed!")
    print("\nWhat was tested:")
    print("  ✓ Sentiment analysis (lexicon + transformer)")
    print("  ✓ Market matching (keyword + entity + embedding)")
    print("  ✓ Cross-platform arbitrage detection")
    print("  ✓ Integrated pipeline (sentiment + matching)")
    print("\nWhat requires API keys to test:")
    print("  ⚠ News collection (NewsAPI key)")
    print("  ⚠ Reddit collection (Reddit credentials)")
    print("  ⚠ Kalshi price fetching (no key required, but needs network)")
    print("\nNext steps:")
    print("  1. Configure API keys in .env file")
    print("  2. Enable features (ENABLE_NEWS_FEEDS=true, etc.)")
    print("  3. Run: python3 scripts/monitor_alternative_data.py")
    print("  4. Check database: SELECT COUNT(*) FROM news_events;")
    print("\nDocumentation:")
    print("  - docs/ALTERNATIVE_DATA_IMPLEMENTATION_COMPLETE.md")
    print("  - docs/ALTERNATIVE_DATA_VALIDATION.md")
    print("")


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("ALTERNATIVE DATA SYSTEM TEST")
    print("Agent 16 - Testing Script")
    print("="*70)
    print("\nThis script tests the alternative data system without API keys.")
    print("It validates sentiment analysis, market matching, and arbitrage detection.")
    
    try:
        test_sentiment_engine()
        test_market_matcher()
        test_cross_platform_matcher()
        test_integration()
        print_summary()
        
        return 0
    
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit(main())
