"""
View sample alternative data from the database.

Shows actual stored news events, social sentiment, and market matches.
"""

import asyncio
from datetime import datetime, timedelta
from polytrader.data.storage import get_database


async def view_sample_data():
    """Query and display sample alternative data from the database."""
    db = get_database()
    
    print("\n" + "="*70)
    print("SAMPLE DATA FROM DATABASE")
    print("="*70)
    
    async with db.async_session() as session:
        # 1. View active markets with keywords
        print("\n1. MARKETS WITH EXTRACTED KEYWORDS")
        print("-" * 70)
        
        result = await session.execute("""
            SELECT 
                id,
                question,
                category,
                active,
                liquidity::numeric(20,2) as liquidity,
                volume::numeric(20,2) as volume
            FROM markets
            WHERE active = true
            ORDER BY volume DESC
            LIMIT 5
        """)
        
        markets = result.fetchall()
        
        for i, market in enumerate(markets, 1):
            print(f"\n{i}. Market ID: {market['id']}")
            print(f"   Question: {market['question']}")
            print(f"   Category: {market['category']}")
            print(f"   Liquidity: ${market['liquidity']:,.2f}")
            print(f"   Volume: ${market['volume']:,.2f}")
            
            # Extract keywords from question
            from examples.keyword_extraction_demo import extract_keywords, extract_entities_simple
            keywords = extract_keywords(market['question'])
            entities = extract_entities_simple(market['question'])
            
            print(f"   Keywords: {', '.join(keywords[:8])}")
            if entities:
                print(f"   Entities: {entities}")
        
        # 2. View news events if any
        print("\n\n2. NEWS EVENTS (if available)")
        print("-" * 70)
        
        result = await session.execute("""
            SELECT 
                ne.id,
                ne.market_id,
                m.question as market_question,
                ne.title,
                ne.description,
                ne.source,
                ne.published_at,
                ne.sentiment_score,
                ne.sentiment_label,
                ne.confidence,
                ne.is_breaking
            FROM news_events ne
            LEFT JOIN markets m ON ne.market_id = m.id
            ORDER BY ne.published_at DESC
            LIMIT 5
        """)
        
        news_events = result.fetchall()
        
        if news_events:
            for i, news in enumerate(news_events, 1):
                print(f"\n{i}. News ID: {news['id']}")
                print(f"   Title: {news['title']}")
                print(f"   Source: {news['source']}")
                print(f"   Published: {news['published_at']}")
                print(f"   Sentiment: {news['sentiment_label']} ({news['sentiment_score']:.2f})")
                print(f"   Confidence: {news['confidence']:.2f}")
                print(f"   Breaking: {'Yes' if news['is_breaking'] else 'No'}")
                if news['market_question']:
                    print(f"   Matched Market: {news['market_question'][:60]}...")
        else:
            print("   No news events stored yet.")
            print("   Run the news collector to populate data:")
            print("   $ python scripts/collect_alternative_data.py --news")
        
        # 3. View social sentiment if any
        print("\n\n3. SOCIAL SENTIMENT (if available)")
        print("-" * 70)
        
        result = await session.execute("""
            SELECT 
                ss.id,
                ss.market_id,
                m.question as market_question,
                ss.source,
                ss.subreddit,
                ss.timestamp,
                ss.content,
                ss.sentiment_score,
                ss.sentiment_label,
                ss.engagement_score,
                ss.metadata
            FROM social_sentiment ss
            LEFT JOIN markets m ON ss.market_id = m.id
            ORDER BY ss.timestamp DESC
            LIMIT 5
        """)
        
        social_posts = result.fetchall()
        
        if social_posts:
            for i, post in enumerate(social_posts, 1):
                print(f"\n{i}. Post ID: {post['id']}")
                print(f"   Source: {post['source']}")
                if post['subreddit']:
                    print(f"   Subreddit: r/{post['subreddit']}")
                print(f"   Timestamp: {post['timestamp']}")
                print(f"   Content: {post['content'][:100]}...")
                print(f"   Sentiment: {post['sentiment_label']} ({post['sentiment_score']:.2f})")
                print(f"   Engagement: {post['engagement_score']:.0f}")
                
                # Show special features
                metadata = post.get('metadata', {})
                features = []
                if metadata.get('has_rockets'):
                    features.append('🚀 Rockets')
                if metadata.get('mentions_buy'):
                    features.append('Buy Signal')
                if metadata.get('mentions_sell'):
                    features.append('Sell Signal')
                if metadata.get('is_influential'):
                    features.append('Influential')
                
                if features:
                    print(f"   Features: {', '.join(features)}")
                
                if post['market_question']:
                    print(f"   Matched Market: {post['market_question'][:60]}...")
        else:
            print("   No social sentiment data stored yet.")
            print("   Run the social collector to populate data:")
            print("   $ python scripts/collect_alternative_data.py --social")
        
        # 4. View sentiment summary
        print("\n\n4. SENTIMENT SUMMARY BY MARKET")
        print("-" * 70)
        
        result = await session.execute("""
            SELECT 
                m.question,
                ss.source,
                ss.hour,
                ss.avg_sentiment,
                ss.sentiment_volatility,
                ss.total_engagement,
                ss.mention_count
            FROM sentiment_summary ss
            JOIN markets m ON ss.market_id = m.id
            ORDER BY ss.hour DESC
            LIMIT 5
        """)
        
        summaries = result.fetchall()
        
        if summaries:
            for i, summary in enumerate(summaries, 1):
                print(f"\n{i}. Market: {summary['question'][:50]}...")
                print(f"   Source: {summary['source']}")
                print(f"   Hour: {summary['hour']}")
                print(f"   Avg Sentiment: {summary['avg_sentiment']:.2f}")
                print(f"   Volatility: {summary['sentiment_volatility']:.2f}")
                print(f"   Total Engagement: {summary['total_engagement']:.0f}")
                print(f"   Mentions: {summary['mention_count']}")
        else:
            print("   No sentiment summary data yet.")
            print("   Summary is generated from social_sentiment data.")
        
        # 5. View cross-platform data if any
        print("\n\n5. CROSS-PLATFORM MARKETS")
        print("-" * 70)
        
        result = await session.execute("""
            SELECT 
                cpm.id,
                m.question as polymarket_question,
                cpm.platform,
                cpm.platform_ticker,
                cpm.question_similarity,
                cpm.last_synced_at
            FROM cross_platform_markets cpm
            JOIN markets m ON cpm.polymarket_market_id = m.id
            ORDER BY cpm.last_synced_at DESC
            LIMIT 5
        """)
        
        cross_markets = result.fetchall()
        
        if cross_markets:
            for i, cm in enumerate(cross_markets, 1):
                print(f"\n{i}. Platform: {cm['platform'].upper()}")
                print(f"   Ticker: {cm['platform_ticker']}")
                print(f"   Polymarket: {cm['polymarket_question'][:60]}...")
                print(f"   Similarity: {cm['question_similarity']:.2%}")
                print(f"   Last Synced: {cm['last_synced_at']}")
        else:
            print("   No cross-platform market data yet.")
            print("   Run the cross-platform collector:")
            print("   $ python scripts/collect_alternative_data.py --cross-platform")
    
    print("\n" + "="*70)
    print("DATA VIEW COMPLETE")
    print("="*70)
    print()


async def show_keyword_extraction_pipeline():
    """Show the full keyword extraction pipeline."""
    print("\n" + "="*70)
    print("KEYWORD EXTRACTION PIPELINE")
    print("="*70)
    
    print("""
The keyword extraction pipeline works as follows:

1. MARKET INGESTION
   ├─ Market created in database with question
   └─ Question stored as-is (no pre-processing)

2. NEWS/SOCIAL COLLECTION
   ├─ External content collected (news articles, Reddit posts)
   ├─ Content analyzed for sentiment
   └─ Ready for matching

3. KEYWORD EXTRACTION (MarketMatcher)
   ├─ Extract keywords from market question:
   │  ├─ Lowercase
   │  ├─ Remove punctuation
   │  ├─ Tokenize into words
   │  ├─ Remove stop words
   │  └─ Result: clean keyword list
   │
   ├─ Extract keywords from content (same process)
   │
   └─ Calculate overlap:
      └─ Jaccard similarity = overlap / union

4. ENTITY EXTRACTION (spaCy NER)
   ├─ Run Named Entity Recognition on market question
   ├─ Extract: PERSON, ORG, GPE, EVENT, PRODUCT
   ├─ Run NER on content
   └─ Calculate entity overlap

5. SEMANTIC EMBEDDING (sentence-transformers)
   ├─ Convert market question to 384-dim vector
   ├─ Convert content to 384-dim vector
   └─ Calculate cosine similarity

6. ENSEMBLE SCORING
   ├─ Combine all three methods:
   │  └─ Final = (keyword * 0.30) + (entity * 0.30) + (semantic * 0.40)
   └─ Return matches above threshold (default: 0.5)

7. STORAGE
   ├─ Store matched news events with market_id
   ├─ Store matched social sentiment with market_id
   └─ Enable fast lookup: "Get news for market X"
""")


def main():
    """Run the data viewer."""
    # Show the pipeline first
    asyncio.run(show_keyword_extraction_pipeline())
    
    # Then show actual data
    asyncio.run(view_sample_data())
    
    print("\nTo populate data, run:")
    print("  python scripts/collect_alternative_data.py --all")
    print()


if __name__ == "__main__":
    main()
