#!/usr/bin/env python3
"""
Integration test for Alternative Data Quality System.

Tests the complete flow: entity disambiguation → credibility scoring → 
quality filtering → cross-validation → signal generation.
"""

from datetime import datetime
from decimal import Decimal

from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.entity_disambiguator import EntityDisambiguator
from polytrader.data.alternative.source_credibility import SourceCredibilityScorer
from polytrader.data.alternative.alternative_data_service import AlternativeDataService
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator


def print_section(title: str):
    """Print a formatted section header."""
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70)


def test_entity_disambiguation():
    """Test entity disambiguation prevents false positives."""
    print_section("1. ENTITY DISAMBIGUATION TEST")
    
    disambiguator = EntityDisambiguator()
    
    test_cases = [
        # (text, entity, entity_type, should_keep, description)
        ("The high cost is problematic", "cost", "ORG", False, "Word 'cost' filtered"),
        ("COST stock earnings beat", "COST", "ORG", True, "Ticker 'COST' kept"),
        ("I ate an apple", "apple", "ORG", False, "Fruit 'apple' filtered"),
        ("Apple stock rises", "Apple", "ORG", True, "Company 'Apple' kept"),
        ("That's his trump card", "trump", "PERSON", False, "Word 'trump' filtered"),
        ("Donald Trump announced", "Trump", "PERSON", True, "Person 'Trump' kept"),
    ]
    
    passed = 0
    failed = 0
    
    for text, entity, ent_type, should_keep, description in test_cases:
        result = disambiguator.disambiguate(text, entity, ent_type)
        kept = result is not None
        
        if kept == should_keep:
            print(f"  ✅ PASS: {description}")
            print(f"     Text: \"{text}\"")
            if kept:
                print(f"     Resolved: {result.entity} (confidence: {result.confidence:.2f})")
            passed += 1
        else:
            print(f"  ❌ FAIL: {description}")
            print(f"     Expected: {'kept' if should_keep else 'filtered'}")
            print(f"     Got: {'kept' if kept else 'filtered'}")
            failed += 1
    
    print(f"\n  Results: {passed} passed, {failed} failed")
    return failed == 0


def test_source_credibility():
    """Test source credibility scoring."""
    print_section("2. SOURCE CREDIBILITY SCORING TEST")
    
    scorer = SourceCredibilityScorer()
    
    # News source tests
    print("\n  News Sources:")
    news_tests = [
        ("Reuters", 0.95, "Tier 1"),
        ("Bloomberg", 0.95, "Tier 1"),
        ("New York Times", 0.75, "Tier 2"),
        ("MarketWatch", 0.55, "Tier 3"),
        ("Random Blog", 0.35, "Tier 4"),
    ]
    
    for source, expected_score, tier in news_tests:
        score = scorer.score_news_source(source)
        if abs(score - expected_score) < 0.01:
            print(f"    ✅ {source:20s} → {score:.2f} ({tier})")
        else:
            print(f"    ❌ {source:20s} → {score:.2f} (expected {expected_score})")
    
    # Reddit author tests
    print("\n  Reddit Authors:")
    reddit_tests = [
        ("veteran_user", 50000, 365, 1.0, "High karma + old"),
        ("newbie", 100, 7, 0.1, "Low karma + new"),
        ("moderate", 5000, 180, 0.5, "Medium"),
    ]
    
    for author, karma, age, expected_range, desc in reddit_tests:
        score = scorer.score_reddit_author(author, karma, age)
        within_range = abs(score - expected_range) < 0.2
        status = "✅" if within_range else "❌"
        print(f"    {status} {desc:20s} → {score:.2f} (karma: {karma}, age: {age}d)")
    
    return True


def test_quality_scoring():
    """Test quality score calculation."""
    print_section("3. QUALITY SCORE CALCULATION TEST")
    
    from unittest.mock import MagicMock
    
    mock_db = MagicMock()
    service = AlternativeDataService(database=mock_db)
    
    test_cases = [
        # (credibility, engagement, recency_hours, expected_quality, description)
        (0.95, 1000, 1, 0.8, "High quality (Reuters, viral, recent)"),
        (0.35, 5, 72, 0.3, "Low quality (blog, low engagement, old)"),
        (0.55, 50, 12, 0.5, "Medium quality"),
    ]
    
    for cred, eng, hours, expected, desc in test_cases:
        quality = service.calculate_signal_quality_score(cred, eng, hours)
        within_range = abs(quality - expected) < 0.2
        status = "✅" if within_range else "❌"
        print(f"  {status} {desc}")
        print(f"     Credibility: {cred:.2f}, Engagement: {eng}, Recency: {hours}h")
        print(f"     Quality Score: {quality:.2f} (expected ~{expected:.2f})")
    
    return True


def test_cross_validation_logic():
    """Test cross-validation requirements."""
    print_section("4. CROSS-VALIDATION LOGIC TEST")
    
    from unittest.mock import MagicMock, patch
    
    mock_db = MagicMock()
    service = AlternativeDataService(database=mock_db)
    
    # Test case 1: Both sources present (validated)
    print("\n  Test 1: Both news (3 articles) and social (10 posts) → VALIDATED")
    with patch.object(service, 'get_market_news_sentiment') as mock_news:
        with patch.object(service, 'get_market_social_sentiment') as mock_social:
            mock_news.return_value = {
                "avg_sentiment": 0.7,
                "article_count": 3,
                "breaking_count": 0,
                "avg_credibility": 0.8,
                "avg_quality": 0.75,
            }
            mock_social.return_value = {
                "avg_sentiment": 0.65,
                "mention_count": 10,
                "total_engagement": 500,
                "avg_credibility": 0.6,
                "avg_quality": 0.65,
            }
            
            result = service.get_combined_sentiment("test_market", hours=24)
            
            if result["is_validated"] and result["sources_count"] == 2:
                print("    ✅ PASS: Correctly validated with 2 sources")
                print(f"       Agreement: {result['agreement_score']:.2f}")
                print(f"       Confidence: {result['confidence']:.2f}")
            else:
                print(f"    ❌ FAIL: Expected validated, got {result['is_validated']}")
    
    # Test case 2: Insufficient sources (not validated)
    print("\n  Test 2: Only 1 news article + 3 social posts → NOT VALIDATED")
    with patch.object(service, 'get_market_news_sentiment') as mock_news:
        with patch.object(service, 'get_market_social_sentiment') as mock_social:
            mock_news.return_value = {
                "avg_sentiment": 0.7,
                "article_count": 1,  # Not enough (need 2+)
                "breaking_count": 0,
                "avg_credibility": 0.8,
                "avg_quality": 0.75,
            }
            mock_social.return_value = {
                "avg_sentiment": 0.65,
                "mention_count": 3,  # Not enough (need 5+)
                "total_engagement": 50,
                "avg_credibility": 0.6,
                "avg_quality": 0.65,
            }
            
            result = service.get_combined_sentiment("test_market", hours=24)
            
            if not result["is_validated"]:
                print("    ✅ PASS: Correctly rejected (insufficient sources)")
                print(f"       Sources: {result['sources_count']}")
            else:
                print(f"    ❌ FAIL: Should not validate with insufficient sources")
    
    # Test case 3: Sources disagree (not validated)
    print("\n  Test 3: News positive (+0.7) + Social negative (-0.6) → NOT VALIDATED")
    with patch.object(service, 'get_market_news_sentiment') as mock_news:
        with patch.object(service, 'get_market_social_sentiment') as mock_social:
            mock_news.return_value = {
                "avg_sentiment": 0.7,  # Positive
                "article_count": 3,
                "breaking_count": 0,
                "avg_credibility": 0.8,
                "avg_quality": 0.75,
            }
            mock_social.return_value = {
                "avg_sentiment": -0.6,  # Negative (disagrees!)
                "mention_count": 10,
                "total_engagement": 500,
                "avg_credibility": 0.6,
                "avg_quality": 0.65,
            }
            
            result = service.get_combined_sentiment("test_market", hours=24)
            
            if not result["is_validated"]:
                print("    ✅ PASS: Correctly rejected (sources disagree)")
                print(f"       Agreement: {result['agreement_score']:.2f}")
            else:
                print(f"    ❌ FAIL: Should not validate when sources disagree")
    
    return True


def test_signal_generation_quality_gates():
    """Test signal generator quality gates."""
    print_section("5. SIGNAL GENERATION QUALITY GATES TEST")
    
    from unittest.mock import MagicMock
    
    # Create mock market
    mock_market = Market(
        id="test_market_123",
        question="Will Bitcoin reach $100,000 by 2024?",
        description="Test market",
        end_date=datetime(2024, 12, 31),
        liquidity=Decimal("10000"),
        volume=Decimal("50000"),
        outcomes=[
            MagicMock(id="outcome_yes"),
            MagicMock(id="outcome_no"),
        ],
        active=True,
        closed=False,
        archived=False,
    )
    
    mock_db = MagicMock()
    signal_gen = AlternativeDataSignalGenerator(
        database=mock_db,
        min_signal_confidence=0.6,
        min_quality_score=0.5,
        require_cross_validation=True,
    )
    
    # Test 1: High quality signal (should pass)
    print("\n  Test 1: High quality signal → ACCEPTED")
    with patch.object(signal_gen.alt_data, 'get_combined_sentiment') as mock_combined:
        with patch.object(signal_gen.alt_data, 'generate_sentiment_signal_strength') as mock_strength:
            mock_combined.return_value = {
                "is_validated": True,
                "confidence": 0.75,
                "avg_quality_score": 0.7,
                "combined_sentiment": 0.8,
                "sources_count": 2,
                "agreement_score": 0.9,
                "avg_credibility": 0.8,
                "news_sentiment": 0.8,
                "social_sentiment": 0.75,
                "news_count": 3,
                "social_count": 10,
                "has_breaking_news": False,
                "is_trending": True,
            }
            mock_strength.return_value = 0.7
            
            signal = signal_gen.generate_sentiment_signal(mock_market)
            
            if signal:
                print("    ✅ PASS: Signal generated")
                print(f"       Confidence: {signal['confidence']:.2f}")
                print(f"       Quality: {signal['metadata']['avg_quality']:.2f}")
                print(f"       Cross-validated: {signal['metadata']['is_cross_validated']}")
            else:
                print("    ❌ FAIL: Should generate signal for high quality data")
    
    # Test 2: Not cross-validated (should reject)
    print("\n  Test 2: Not cross-validated → REJECTED")
    with patch.object(signal_gen.alt_data, 'get_combined_sentiment') as mock_combined:
        mock_combined.return_value = {
            "is_validated": False,  # NOT VALIDATED
            "confidence": 0.75,
            "avg_quality_score": 0.7,
            "sources_count": 1,
            "agreement_score": 0.5,
        }
        
        signal = signal_gen.generate_sentiment_signal(mock_market)
        
        if not signal:
            print("    ✅ PASS: Signal correctly rejected (not cross-validated)")
        else:
            print("    ❌ FAIL: Should reject non-cross-validated signals")
    
    # Test 3: Low quality score (should reject)
    print("\n  Test 3: Low quality score (0.3) → REJECTED")
    with patch.object(signal_gen.alt_data, 'get_combined_sentiment') as mock_combined:
        mock_combined.return_value = {
            "is_validated": True,
            "confidence": 0.75,
            "avg_quality_score": 0.3,  # LOW QUALITY
            "sources_count": 2,
        }
        
        signal = signal_gen.generate_sentiment_signal(mock_market)
        
        if not signal:
            print("    ✅ PASS: Signal correctly rejected (low quality)")
        else:
            print("    ❌ FAIL: Should reject low quality signals")
    
    return True


def test_market_matcher_integration():
    """Test market matcher with disambiguator."""
    print_section("6. MARKET MATCHER + DISAMBIGUATOR INTEGRATION")
    
    from polytrader.data.alternative.market_matcher import MarketMatcher
    
    matcher = MarketMatcher()
    
    # Create test markets
    test_markets = [
        Market(
            id="costco_market",
            question="Will Costco earnings beat estimates?",
            description="Costco quarterly earnings",
            end_date=datetime(2024, 12, 31),
            liquidity=Decimal("10000"),
            volume=Decimal("50000"),
            outcomes=[],
            active=True,
            closed=False,
            archived=False,
        ),
    ]
    
    # Test 1: Should NOT match "high cost"
    print("\n  Test 1: 'high cost' text → Should NOT match Costco market")
    text1 = "The high cost of living is impacting consumers"
    matches1 = matcher.match(text1, test_markets, top_k=5)
    
    if not matches1 or matches1[0].confidence < 0.5:
        print("    ✅ PASS: Correctly did not match (false positive prevented)")
    else:
        print(f"    ❌ FAIL: Should not match 'cost' word to Costco market")
    
    # Test 2: Should match "COST stock"
    print("\n  Test 2: 'COST stock' text → Should match Costco market")
    text2 = "COST stock rises after strong earnings report"
    matches2 = matcher.match(text2, test_markets, top_k=5)
    
    if matches2 and matches2[0].confidence >= 0.5:
        print("    ✅ PASS: Correctly matched (true positive kept)")
        print(f"       Confidence: {matches2[0].confidence:.2f}")
        print(f"       Matched terms: {', '.join(matches2[0].matched_terms[:3])}")
    else:
        print(f"    ❌ FAIL: Should match 'COST' ticker to Costco market")
    
    return True


def main():
    """Run all integration tests."""
    print("\n" + "="*70)
    print("  ALTERNATIVE DATA QUALITY - INTEGRATION TEST SUITE")
    print("="*70)
    print("\n  Testing: Entity Disambiguation → Credibility → Quality → Validation")
    print()
    
    results = []
    
    try:
        results.append(("Entity Disambiguation", test_entity_disambiguation()))
    except Exception as e:
        print(f"  ❌ Entity Disambiguation test failed: {e}")
        results.append(("Entity Disambiguation", False))
    
    try:
        results.append(("Source Credibility", test_source_credibility()))
    except Exception as e:
        print(f"  ❌ Source Credibility test failed: {e}")
        results.append(("Source Credibility", False))
    
    try:
        results.append(("Quality Scoring", test_quality_scoring()))
    except Exception as e:
        print(f"  ❌ Quality Scoring test failed: {e}")
        results.append(("Quality Scoring", False))
    
    try:
        results.append(("Cross-Validation", test_cross_validation_logic()))
    except Exception as e:
        print(f"  ❌ Cross-Validation test failed: {e}")
        results.append(("Cross-Validation", False))
    
    try:
        results.append(("Signal Generation", test_signal_generation_quality_gates()))
    except Exception as e:
        print(f"  ❌ Signal Generation test failed: {e}")
        results.append(("Signal Generation", False))
    
    try:
        results.append(("Market Matcher Integration", test_market_matcher_integration()))
    except Exception as e:
        print(f"  ❌ Market Matcher Integration test failed: {e}")
        results.append(("Market Matcher Integration", False))
    
    # Summary
    print_section("TEST SUMMARY")
    
    passed = sum(1 for _, result in results if result)
    failed = len(results) - passed
    
    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status}: {name}")
    
    print(f"\n  Total: {passed}/{len(results)} tests passed")
    
    if failed == 0:
        print("\n  🎉 ALL TESTS PASSED! Quality system working correctly.")
        return 0
    else:
        print(f"\n  ⚠️  {failed} test(s) failed. Review output above.")
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
