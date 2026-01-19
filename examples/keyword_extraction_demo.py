"""
Keyword Extraction and Market Matching Demo.

Shows how alternative data extracts keywords from market questions
and matches them to news/social content.
"""

import re
from datetime import datetime
from decimal import Decimal

from polytrader.core.models_polymarket import Market
from polytrader.data.alternative.market_matcher import MarketMatcher


# ============================================
# SAMPLE DATA STRUCTURES
# ============================================

def show_sample_data_structures():
    """Show what alternative data looks like in the database."""
    print("\n" + "="*70)
    print("SAMPLE DATA STRUCTURES")
    print("="*70)
    
    print("\n1. NEWS EVENT SAMPLE:")
    print("-" * 70)
    news_event = {
        "id": "uuid-123-456",
        "market_id": "market_trump_election_2024",
        "published_at": "2024-11-01T14:30:00Z",
        "collected_at": "2024-11-01T14:35:00Z",
        "title": "Trump Leads in Key Swing State Polls",
        "description": "Latest polls show Trump ahead in Pennsylvania and Michigan...",
        "source": "Reuters",
        "url": "https://reuters.com/article/...",
        "author": "John Smith",
        "sentiment_score": 0.65,  # Positive for Trump
        "sentiment_label": "positive",
        "confidence": 0.82,
        "entity_tags": ["Trump", "Pennsylvania", "Michigan", "polls"],
        "keywords": ["election", "polls", "swing state", "lead", "ahead"],
        "is_breaking": False,
        "impact_score": 0.75,
    }
    
    for key, value in news_event.items():
        print(f"  {key:20s}: {value}")
    
    print("\n2. SOCIAL SENTIMENT SAMPLE:")
    print("-" * 70)
    social_post = {
        "id": "uuid-789-012",
        "market_id": "market_bitcoin_100k",
        "source": "reddit",
        "post_id": "abc123",
        "subreddit": "polymarket",
        "timestamp": "2024-11-01T15:00:00Z",
        "title": "Bitcoin to $100k is inevitable 🚀🚀🚀",
        "content": "Just bought YES shares. Bitcoin fundamentals are strong...",
        "sentiment_score": 0.85,  # Very bullish
        "sentiment_label": "positive",
        "confidence": 0.75,
        "engagement_score": 0.68,
        "comment_count": 45,
        "author": "crypto_trader_123",
        "author_karma": 15000,
        "is_influential": True,
        "has_rockets": 3,  # 🚀 count
        "mentions_buy": True,
        "mentions_sell": False,
        "is_dd": False,  # Due diligence post
        "is_yolo": False,
    }
    
    for key, value in social_post.items():
        print(f"  {key:20s}: {value}")
    
    print("\n3. CROSS-PLATFORM ARBITRAGE SAMPLE:")
    print("-" * 70)
    arbitrage = {
        "polymarket_market_id": "market_recession_2024",
        "platform": "kalshi",
        "platform_ticker": "RECESS-24",
        "polymarket_price": 0.35,
        "kalshi_price": 0.42,
        "price_differential": 0.07,  # 7% difference
        "arbitrage_size": 0.07,
        "fees_adjusted_opportunity": -0.02,  # Too small after fees (9%)
    }
    
    for key, value in arbitrage.items():
        print(f"  {key:30s}: {value}")


# ============================================
# KEYWORD EXTRACTION DEMONSTRATION
# ============================================

def demonstrate_keyword_extraction():
    """Show how keywords are extracted from market questions."""
    print("\n" + "="*70)
    print("KEYWORD EXTRACTION FROM MARKETS")
    print("="*70)
    
    # Sample market questions
    sample_markets = [
        "Will Trump win the 2024 Presidential Election?",
        "Will Bitcoin reach $100,000 by end of 2024?",
        "Will there be a US recession in 2024?",
        "Will Taylor Swift and Travis Kelce get engaged in 2024?",
        "Will SpaceX successfully land on Mars by 2025?",
    ]
    
    for i, question in enumerate(sample_markets, 1):
        print(f"\n{i}. Market Question:")
        print(f"   \"{question}\"")
        
        # Extract keywords
        keywords = extract_keywords(question)
        print(f"   Keywords extracted: {keywords}")
        
        # Extract entities (simplified - real version uses spaCy)
        entities = extract_entities_simple(question)
        print(f"   Entities: {entities}")


def extract_keywords(text: str) -> list[str]:
    """
    Extract keywords from text.
    
    Process:
    1. Lowercase and tokenize
    2. Remove stop words
    3. Remove punctuation
    4. Return significant words
    """
    # Lowercase
    text_lower = text.lower()
    
    # Remove punctuation and tokenize
    words = re.findall(r'\b\w+\b', text_lower)
    
    # Stop words (common words to ignore)
    stop_words = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'be',
        'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will',
        'would', 'could', 'should', 'may', 'might', 'can', 'this', 'that',
        'these', 'those', 'it', 'its', 'they', 'them', 'their',
    }
    
    # Filter out stop words
    keywords = [word for word in words if word not in stop_words and len(word) > 2]
    
    return keywords


def extract_entities_simple(text: str) -> dict:
    """
    Simple entity extraction (real version uses spaCy NER).
    
    Entity types:
    - PERSON: Names of people
    - ORG: Organizations, companies
    - GPE: Countries, cities, states
    - EVENT: Named events
    - PRODUCT: Products, cryptocurrencies
    """
    entities = {
        'PERSON': [],
        'ORG': [],
        'GPE': [],
        'EVENT': [],
        'PRODUCT': [],
    }
    
    # Simple pattern matching (real version uses spaCy)
    # Check for known entities
    
    # People
    people_patterns = ['Trump', 'Biden', 'Taylor Swift', 'Travis Kelce']
    for person in people_patterns:
        if person in text:
            entities['PERSON'].append(person)
    
    # Organizations
    org_patterns = ['SpaceX', 'Tesla', 'Apple', 'Microsoft']
    for org in org_patterns:
        if org in text:
            entities['ORG'].append(org)
    
    # Countries/Places
    gpe_patterns = ['US', 'USA', 'United States', 'China', 'Mars', 'Pennsylvania', 'Michigan']
    for gpe in gpe_patterns:
        if gpe in text:
            entities['GPE'].append(gpe)
    
    # Events
    event_patterns = ['Presidential Election', 'Olympics', 'Super Bowl']
    for event in event_patterns:
        if event in text:
            entities['EVENT'].append(event)
    
    # Products (including cryptocurrencies)
    product_patterns = ['Bitcoin', 'Ethereum', 'iPhone', 'ChatGPT']
    for product in product_patterns:
        if product in text:
            entities['PRODUCT'].append(product)
    
    # Remove empty categories
    return {k: v for k, v in entities.items() if v}


# ============================================
# MATCHING DEMONSTRATION
# ============================================

def demonstrate_market_matching():
    """Show how news/social content is matched to markets."""
    print("\n" + "="*70)
    print("MARKET MATCHING DEMONSTRATION")
    print("="*70)
    
    # Create sample markets
    markets = [
        create_sample_market(
            "market_1",
            "Will Trump win the 2024 Presidential Election?"
        ),
        create_sample_market(
            "market_2",
            "Will Bitcoin reach $100,000 by end of 2024?"
        ),
        create_sample_market(
            "market_3",
            "Will there be a US recession in 2024?"
        ),
    ]
    
    # Sample news articles/posts
    test_articles = [
        {
            "title": "Trump Leads in Pennsylvania Poll",
            "description": "Latest polling shows Trump with 5-point lead in key swing state",
        },
        {
            "title": "Bitcoin Surges Past $90,000",
            "description": "Cryptocurrency hits new high as institutional buying accelerates",
        },
        {
            "title": "Fed Raises Interest Rates Amid Inflation Concerns",
            "description": "Central bank action raises recession fears among economists",
        },
        {
            "title": "Taylor Swift Concert Breaks Records",
            "description": "Pop star's tour becomes highest-grossing of all time",
        },
    ]
    
    # Initialize matcher
    matcher = MarketMatcher(min_confidence=0.3)
    
    # Match each article to markets
    for i, article in enumerate(test_articles, 1):
        print(f"\n{i}. Article: \"{article['title']}\"")
        print(f"   Description: \"{article['description']}\"")
        
        # Combine title and description
        text = f"{article['title']} {article['description']}"
        
        # Extract keywords from article
        article_keywords = extract_keywords(text)
        print(f"   Article keywords: {article_keywords[:5]}...")
        
        # Match to markets
        matches = matcher.match(text, markets, top_k=3)
        
        if matches:
            print(f"   ✓ Matched to {len(matches)} market(s):")
            for match in matches:
                print(f"     - Market: {match.market_question[:50]}...")
                print(f"       Confidence: {match.confidence:.2%}")
                print(f"       Method: {match.match_method}")
                print(f"       Matched terms: {', '.join(match.matched_terms[:3])}")
        else:
            print(f"   ✗ No matches found (no relevant markets)")


def create_sample_market(market_id: str, question: str) -> Market:
    """Create a sample market for testing."""
    return Market(
        id=market_id,
        question=question,
        description=f"Market about: {question}",
        end_date=datetime(2024, 12, 31),
        liquidity=Decimal("10000"),
        volume=Decimal("50000"),
        outcomes=[],
        active=True,
        closed=False,
        archived=False,
    )


# ============================================
# MATCHING ALGORITHM DETAILS
# ============================================

def explain_matching_algorithm():
    """Explain how the matching algorithm works."""
    print("\n" + "="*70)
    print("HOW MARKET MATCHING WORKS")
    print("="*70)
    
    print("""
The market matcher uses three approaches combined:

1. KEYWORD MATCHING (30% weight) - Fast Baseline
   ├─ Extract keywords from market question
   ├─ Extract keywords from news/social text
   ├─ Calculate Jaccard similarity: overlap / union
   └─ Boost if exact phrase match

2. ENTITY EXTRACTION (30% weight) - Better Accuracy
   ├─ Use spaCy NER to extract entities
   │  └─ PERSON, ORG, GPE, EVENT, PRODUCT
   ├─ Match entities between text and market
   ├─ Weight by entity importance
   └─ Calculate weighted overlap score

3. SEMANTIC SIMILARITY (40% weight) - Most Accurate
   ├─ Use sentence-transformers to create embeddings
   ├─ Convert text to 384-dimensional vector
   ├─ Calculate cosine similarity
   └─ Return similarity score (0-1)

ENSEMBLE SCORING:
   Final Score = (keyword * 0.30) + (entity * 0.30) + (semantic * 0.40)
   
   Only return matches above min_confidence threshold (default: 0.5)
""")
    
    print("\nEXAMPLE:")
    print("-" * 70)
    
    market = "Will Bitcoin reach $100,000 by end of 2024?"
    news = "Bitcoin surges to $95,000 as institutional investors buy"
    
    print(f"Market:  \"{market}\"")
    print(f"News:    \"{news}\"")
    print()
    
    # Extract keywords
    market_keywords = set(extract_keywords(market))
    news_keywords = set(extract_keywords(news))
    
    print(f"Market keywords: {market_keywords}")
    print(f"News keywords:   {news_keywords}")
    print()
    
    # Calculate overlap
    overlap = market_keywords & news_keywords
    union = market_keywords | news_keywords
    jaccard = len(overlap) / len(union) if union else 0
    
    print(f"Overlap: {overlap}")
    print(f"Jaccard similarity: {jaccard:.2%}")
    print()
    
    # Entities
    market_entities = extract_entities_simple(market)
    news_entities = extract_entities_simple(news)
    
    print(f"Market entities: {market_entities}")
    print(f"News entities:   {news_entities}")
    print()
    
    # Check entity overlap
    entity_overlap = []
    for entity_type in market_entities:
        if entity_type in news_entities:
            overlap_items = set(market_entities[entity_type]) & set(news_entities[entity_type])
            if overlap_items:
                entity_overlap.extend(overlap_items)
    
    if entity_overlap:
        print(f"Entity overlap: {entity_overlap}")
        print("✓ STRONG MATCH - Entities align")
    else:
        print("Entity overlap: None")
    
    print()
    print("Final: This news would match the Bitcoin market with ~70-80% confidence")


# ============================================
# MAIN DEMO
# ============================================

def main():
    """Run all demonstrations."""
    print("\n" + "="*70)
    print("ALTERNATIVE DATA: KEYWORD EXTRACTION & MATCHING DEMO")
    print("="*70)
    
    # Show sample data structures
    show_sample_data_structures()
    
    # Show keyword extraction
    demonstrate_keyword_extraction()
    
    # Show market matching
    demonstrate_market_matching()
    
    # Explain algorithm
    explain_matching_algorithm()
    
    print("\n" + "="*70)
    print("DEMO COMPLETE")
    print("="*70)
    print()
    print("Key Takeaways:")
    print("  1. Keywords extracted by removing stop words and punctuation")
    print("  2. Entities extracted using NLP (PERSON, ORG, GPE, EVENT, PRODUCT)")
    print("  3. Matching uses ensemble of keyword + entity + semantic similarity")
    print("  4. Confidence threshold ensures only relevant matches")
    print()
    print("See market_matcher.py for full implementation")
    print()


if __name__ == "__main__":
    main()
