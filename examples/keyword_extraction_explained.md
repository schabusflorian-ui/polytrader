# Keyword Extraction and Market Matching - Complete Guide

## Overview

The alternative data system extracts keywords and entities from market questions to match them with news articles, social media posts, and cross-platform market data.

---

## Sample Data Structures

### 1. News Event

```json
{
  "id": "uuid-123-456",
  "market_id": "0x1234...",
  "published_at": "2024-11-01T14:30:00Z",
  "collected_at": "2024-11-01T14:35:00Z",
  "title": "Trump Leads in Key Swing State Polls",
  "description": "Latest polls show Trump ahead in Pennsylvania and Michigan",
  "source": "Reuters",
  "url": "https://reuters.com/article/...",
  "sentiment_score": 0.65,
  "sentiment_label": "positive",
  "confidence": 0.82,
  "entity_tags": ["Trump", "Pennsylvania", "Michigan", "polls"],
  "keywords": ["election", "polls", "swing", "state", "lead", "ahead"],
  "is_breaking": false,
  "impact_score": 0.75
}
```

**Key Fields:**
- `market_id`: Links to the matched Polymarket market
- `keywords`: Extracted from title + description
- `entity_tags`: Named entities (people, places, organizations)
- `sentiment_score`: -1 (negative) to +1 (positive)
- `is_breaking`: Detected breaking news

### 2. Social Sentiment (Reddit)

```json
{
  "id": "uuid-789-012",
  "market_id": "0x5678...",
  "source": "reddit",
  "post_id": "abc123",
  "subreddit": "polymarket",
  "timestamp": "2024-11-01T15:00:00Z",
  "title": "Bitcoin to $100k is inevitable 🚀🚀🚀",
  "content": "Just bought YES shares. Bitcoin fundamentals strong...",
  "sentiment_score": 0.85,
  "sentiment_label": "positive",
  "confidence": 0.75,
  "engagement_score": 0.68,
  "author": "crypto_trader_123",
  "author_karma": 15000,
  "is_influential": true,
  "has_rockets": 3,
  "mentions_buy": true,
  "mentions_sell": false
}
```

**Key Fields:**
- `has_rockets`: Count of 🚀 emojis (WSB-style hype indicator)
- `mentions_buy/sell`: Trading action signals
- `is_influential`: High engagement (upvotes > 100 or comments > 50)
- `engagement_score`: Combined upvotes + comments

### 3. Cross-Platform Market

```json
{
  "polymarket_market_id": "0x9abc...",
  "platform": "kalshi",
  "platform_ticker": "RECESS-24",
  "polymarket_price": 0.35,
  "kalshi_price": 0.42,
  "price_differential": 0.07,
  "arbitrage_size": 0.07,
  "question_similarity": 0.82
}
```

**Key Fields:**
- `price_differential`: Raw price difference between platforms
- `arbitrage_size`: After fee adjustment (typically ~2% on each side)
- `question_similarity`: Semantic similarity score (0-1)

---

## Keyword Extraction Pipeline

### Step 1: Text Preprocessing

```python
def extract_keywords(text: str) -> list[str]:
    """Extract keywords from text."""
    
    # 1. Lowercase
    text_lower = text.lower()
    # "Will Trump win the 2024 Presidential Election?"
    # -> "will trump win the 2024 presidential election?"
    
    # 2. Tokenize (split into words)
    words = re.findall(r'\b\w+\b', text_lower)
    # -> ['will', 'trump', 'win', 'the', '2024', 'presidential', 'election']
    
    # 3. Remove stop words
    stop_words = {'the', 'a', 'an', 'and', 'will', 'is', ...}
    keywords = [word for word in words if word not in stop_words]
    # -> ['trump', 'win', '2024', 'presidential', 'election']
    
    return keywords
```

**Stop Words:** Common words that don't carry much meaning:
- Articles: the, a, an
- Conjunctions: and, or, but
- Auxiliary verbs: is, was, will, have
- Pronouns: it, they, them

### Step 2: Entity Extraction (using spaCy)

```python
import spacy

def extract_entities(text: str) -> dict:
    """Extract named entities using spaCy NER."""
    
    nlp = spacy.load("en_core_web_sm")
    doc = nlp(text)
    
    entities = {
        'PERSON': [],    # People: "Trump", "Biden"
        'ORG': [],       # Organizations: "SpaceX", "Fed"
        'GPE': [],       # Geo-political: "US", "Pennsylvania"
        'EVENT': [],     # Events: "Presidential Election"
        'PRODUCT': [],   # Products: "Bitcoin", "iPhone"
    }
    
    for ent in doc.ents:
        if ent.label_ in entities:
            entities[ent.label_].append(ent.text)
    
    return entities
```

**Example:**
```
Text: "Will Trump win the 2024 Presidential Election?"

Entities:
  PERSON: ["Trump"]
  EVENT: ["Presidential Election"]
```

### Step 3: Semantic Embedding

```python
from sentence_transformers import SentenceTransformer

def create_embedding(text: str):
    """Convert text to 384-dimensional vector."""
    
    model = SentenceTransformer('all-MiniLM-L6-v2')
    embedding = model.encode(text)
    
    # Returns: array of 384 floats
    # Example: [0.123, -0.456, 0.789, ...]
    return embedding
```

**How it works:**
- Neural network trained on millions of text pairs
- Similar meanings → similar vectors
- "Trump election" and "Presidential race" have high cosine similarity
- Independent of exact word matches

---

## Matching Algorithm

### 3-Method Ensemble

```python
def match_to_market(text: str, markets: list) -> list[Match]:
    """Match text to markets using 3 methods."""
    
    # Method 1: Keyword Matching (30% weight)
    keyword_score = calculate_jaccard_similarity(
        extract_keywords(text),
        extract_keywords(market.question)
    )
    
    # Method 2: Entity Matching (30% weight)
    entity_score = calculate_entity_overlap(
        extract_entities(text),
        extract_entities(market.question)
    )
    
    # Method 3: Semantic Embedding (40% weight)
    embedding_score = cosine_similarity(
        create_embedding(text),
        create_embedding(market.question)
    )
    
    # Ensemble scoring
    final_score = (
        keyword_score * 0.30 +
        entity_score * 0.30 +
        embedding_score * 0.40
    )
    
    # Return if above threshold
    if final_score >= 0.5:
        return Match(market_id, final_score)
```

### Why Ensemble?

1. **Keywords (Fast but Noisy)**
   - Fast to compute
   - Good for exact term matches
   - Misses synonyms and paraphrases

2. **Entities (Accurate for Proper Nouns)**
   - Very accurate when entities match
   - Captures people, places, organizations
   - Fails for abstract markets ("Will there be a recession?")

3. **Embeddings (Most Accurate)**
   - Captures semantic meaning
   - Handles synonyms and paraphrases
   - Slower to compute (hence caching)
   - Best overall performance

**Combined:** Balances speed, accuracy, and coverage

---

## Real Examples

### Example 1: Election Market

**Market Question:**
```
"Will Trump win the 2024 Presidential Election?"
```

**Extracted:**
- Keywords: `['trump', 'win', '2024', 'presidential', 'election']`
- Entities: `{'PERSON': ['Trump'], 'EVENT': ['Presidential Election']}`

**News Article:**
```
Title: "Trump Leads in Pennsylvania Poll"
Description: "Latest polling shows Trump with 5-point lead in swing state"
```

**Extracted:**
- Keywords: `['trump', 'leads', 'pennsylvania', 'poll', 'latest', 'polling', 'shows', 'point', 'lead', 'swing', 'state']`
- Entities: `{'PERSON': ['Trump'], 'GPE': ['Pennsylvania']}`

**Matching:**
- Keyword overlap: `{'trump'}` → Jaccard = 1/15 = 0.067
- Entity overlap: `{'Trump'}` → 1/1 = 1.00
- Semantic similarity: 0.72 (high - both about Trump election)

**Final Score:**
```
(0.067 * 0.30) + (1.00 * 0.30) + (0.72 * 0.40) = 0.608
```
✅ **MATCH** (above 0.5 threshold)

### Example 2: Bitcoin Market

**Market Question:**
```
"Will Bitcoin reach $100,000 by end of 2024?"
```

**Extracted:**
- Keywords: `['bitcoin', 'reach', '100', '000', 'end', '2024']`
- Entities: `{'PRODUCT': ['Bitcoin']}`

**Reddit Post:**
```
Title: "Bitcoin to $100k is inevitable 🚀🚀🚀"
Content: "Just bought YES shares. Diamond hands on BTC!"
```

**Extracted:**
- Keywords: `['bitcoin', '100k', 'inevitable', 'bought', 'yes', 'shares', 'diamond', 'hands', 'btc']`
- Entities: `{'PRODUCT': ['Bitcoin', 'BTC']}`
- Special: `has_rockets=3, mentions_buy=true`

**Matching:**
- Keyword overlap: `{'bitcoin'}` → Jaccard = 1/14 = 0.071
- Entity overlap: `{'Bitcoin'}` → 1/1 = 1.00 (BTC normalized to Bitcoin)
- Semantic similarity: 0.85 (very high - both about Bitcoin price)

**Final Score:**
```
(0.071 * 0.30) + (1.00 * 0.30) + (0.85 * 0.40) = 0.661
```
✅ **STRONG MATCH** (0.66 confidence)

**Bonus Signals:**
- 🚀🚀🚀 (3 rockets) → High community hype
- "bought YES shares" → Direct market participation
- High engagement score → Influential post

### Example 3: Unrelated Content

**Market Question:**
```
"Will SpaceX land on Mars by 2025?"
```

**News Article:**
```
Title: "Fed Raises Interest Rates Amid Inflation Concerns"
```

**Matching:**
- Keyword overlap: `{}` → Jaccard = 0.00
- Entity overlap: `{}` → 0.00
- Semantic similarity: 0.12 (low - different topics)

**Final Score:**
```
(0.00 * 0.30) + (0.00 * 0.30) + (0.12 * 0.40) = 0.048
```
❌ **NO MATCH** (below 0.5 threshold)

---

## Database Queries

### Get News for a Market

```sql
SELECT 
    ne.title,
    ne.source,
    ne.published_at,
    ne.sentiment_score,
    ne.sentiment_label,
    ne.is_breaking
FROM news_events ne
WHERE ne.market_id = '0x1234...'
  AND ne.published_at > NOW() - INTERVAL '24 hours'
ORDER BY ne.published_at DESC;
```

### Get Social Sentiment Summary

```sql
SELECT 
    market_id,
    source,
    DATE_TRUNC('hour', timestamp) AS hour,
    AVG(sentiment_score) AS avg_sentiment,
    STDDEV(sentiment_score) AS sentiment_volatility,
    SUM(engagement_score) AS total_engagement,
    COUNT(*) AS mention_count
FROM social_sentiment
WHERE timestamp > NOW() - INTERVAL '24 hours'
GROUP BY market_id, source, hour
ORDER BY hour DESC;
```

### Get Top Trending Markets

```sql
SELECT 
    m.id,
    m.question,
    COUNT(ss.id) AS mention_count,
    AVG(ss.sentiment_score) AS avg_sentiment,
    SUM(ss.engagement_score) AS total_engagement
FROM markets m
JOIN social_sentiment ss ON m.id = ss.market_id
WHERE ss.timestamp > NOW() - INTERVAL '6 hours'
GROUP BY m.id, m.question
HAVING COUNT(ss.id) >= 10
ORDER BY total_engagement DESC
LIMIT 10;
```

---

## Integration Example

```python
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

# Get service
alt_data = get_alternative_data_service()

# Get combined sentiment for a market
sentiment = await alt_data.get_combined_sentiment(
    market_id="0x1234...",
    hours=24
)

print(f"News Sentiment: {sentiment['news_sentiment']:.2f}")
print(f"Social Sentiment: {sentiment['social_sentiment']:.2f}")
print(f"Combined: {sentiment['combined_score']:.2f}")
print(f"Breaking News: {sentiment['has_breaking_news']}")
print(f"Social Mentions: {sentiment['social_mention_count']}")

# Use in strategy
if sentiment['combined_score'] > 0.6 and sentiment['social_mention_count'] > 50:
    print("🚀 Strong bullish sentiment - consider YES position")
elif sentiment['combined_score'] < -0.6:
    print("📉 Strong bearish sentiment - consider NO position")
```

---

## Summary

### Data Flow

```
1. Market Created
   ↓
2. Question Stored → Keywords/Entities Extractable
   ↓
3. News/Social Collected → Analyzed for Sentiment
   ↓
4. MarketMatcher Runs:
   • Extract keywords from both
   • Extract entities from both
   • Create embeddings for both
   • Calculate 3 similarity scores
   • Combine into final score
   ↓
5. Store with market_id link
   ↓
6. Query via AlternativeDataService
   ↓
7. Use in Strategies
```

### Key Strengths

1. **Multi-Method Matching:** Keyword + Entity + Semantic = High accuracy
2. **Caching:** Market embeddings cached for speed
3. **Threshold Filtering:** Only store confident matches (>0.5)
4. **Rich Metadata:** Sentiment, entities, engagement, breaking news
5. **Real-time Updates:** Continuous collection every 2-5 minutes

### Files to Explore

- **Core:** `src/polytrader/data/alternative/market_matcher.py`
- **Sentiment:** `src/polytrader/data/alternative/sentiment_engine.py`
- **Service:** `src/polytrader/data/alternative/alternative_data_service.py`
- **Demo:** `examples/keyword_extraction_demo.py`
