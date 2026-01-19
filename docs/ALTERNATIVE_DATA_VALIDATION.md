# Alternative Data Validation Guide

## Overview

This document describes validation procedures for the alternative data system.

## Automated Tests

### Unit Tests

Run unit tests for individual modules:

```bash
# Test sentiment engine
python3 -m pytest tests/unit/data/alternative/test_sentiment_engine.py -v

# Test market matcher
python3 -m pytest tests/unit/data/alternative/test_market_matcher.py -v
```

### Integration Tests

Run integration tests for end-to-end pipelines:

```bash
# Test full alternative data pipeline
python3 -m pytest tests/integration/test_alternative_data_pipeline.py -v
```

## Manual Validation

### 1. Sentiment Analysis Accuracy

**Sample Size**: 50 news articles/posts

**Procedure**:
1. Collect 50 random news articles from various sources
2. Run sentiment analysis
3. Manually review and rate sentiment (positive/negative/neutral)
4. Compare automated scores with manual ratings
5. Calculate accuracy: `(correct predictions / total) * 100`

**Success Criteria**: >75% accuracy

**SQL Query to Sample Data**:
```sql
SELECT 
    id,
    title,
    description,
    sentiment_score,
    sentiment_label,
    confidence
FROM news_events
ORDER BY RANDOM()
LIMIT 50;
```

### 2. Market Matching Accuracy

**Sample Size**: 20 markets

**Procedure**:
1. Select 20 diverse markets
2. Collect news/social posts
3. Run market matching
4. Manually review matches
5. Calculate precision: `(correct matches / total matches) * 100`

**Success Criteria**: >70% precision for top 50 markets

**SQL Query to Review Matches**:
```sql
SELECT 
    m.question,
    ne.title,
    ne.source
FROM news_events ne
JOIN markets m ON m.id = ne.market_id
ORDER BY ne.collected_at DESC
LIMIT 100;
```

### 3. Breaking News Detection

**Procedure**:
1. Monitor breaking news flags
2. Verify timeliness (<5 minutes from publication)
3. Check accuracy of breaking news classification

**SQL Query**:
```sql
SELECT 
    title,
    published_at,
    collected_at,
    EXTRACT(EPOCH FROM (collected_at - published_at)) / 60 AS latency_minutes
FROM news_events
WHERE is_breaking = TRUE
ORDER BY published_at DESC
LIMIT 20;
```

### 4. Cross-Platform Price Accuracy

**Procedure**:
1. Manually verify 10 cross-platform matches
2. Compare prices between platforms
3. Verify arbitrage opportunity calculations

**SQL Query**:
```sql
SELECT 
    cpm.platform,
    cpm.platform_ticker,
    m.question,
    cpp.price AS platform_price,
    cpp.price_differential,
    cpp.timestamp
FROM cross_platform_prices cpp
JOIN cross_platform_markets cpm ON cpm.id = cpp.cross_platform_market_id
JOIN markets m ON m.id = cpm.polymarket_market_id
WHERE ABS(cpp.price_differential) >= 0.05
ORDER BY cpp.timestamp DESC
LIMIT 20;
```

## Performance Metrics

### Data Collection Metrics

**News Collection**:
- Target: >100 articles/day
- Latency: <5 minutes from publication
- Coverage: >80% of top 50 markets

**Social Sentiment**:
- Target: >50 posts/day
- Latency: <10 minutes from post
- Coverage: Top 20 markets

**Cross-Platform**:
- Target: >30 matched markets
- Update frequency: Every 60 seconds
- Arbitrage detection: >3 opportunities/week

### SQL Queries for Metrics

```sql
-- News collection metrics (last 24 hours)
SELECT 
    COUNT(*) as article_count,
    COUNT(DISTINCT market_id) as markets_covered,
    AVG(impact_score) as avg_impact,
    SUM(CASE WHEN is_breaking THEN 1 ELSE 0 END) as breaking_count
FROM news_events
WHERE collected_at > NOW() - INTERVAL '24 hours';

-- Social sentiment metrics (last 24 hours)
SELECT 
    source,
    COUNT(*) as post_count,
    COUNT(DISTINCT market_id) as markets_covered,
    AVG(sentiment_score) as avg_sentiment,
    AVG(engagement_score) as avg_engagement
FROM social_sentiment
WHERE collected_at > NOW() - INTERVAL '24 hours'
GROUP BY source;

-- Cross-platform metrics
SELECT 
    cpm.platform,
    COUNT(DISTINCT cpm.id) as matched_markets,
    COUNT(cpp.id) as price_updates,
    AVG(ABS(cpp.price_differential)) as avg_price_diff,
    SUM(CASE WHEN ABS(cpp.price_differential) >= 0.05 THEN 1 ELSE 0 END) as arbitrage_opportunities
FROM cross_platform_markets cpm
LEFT JOIN cross_platform_prices cpp ON cpp.cross_platform_market_id = cpm.id
    AND cpp.timestamp > NOW() - INTERVAL '24 hours'
GROUP BY cpm.platform;
```

## Quality Checks

### Daily Checks

1. **Data Freshness**: Verify data is being collected continuously
2. **Error Rate**: Check logs for collection errors
3. **Coverage**: Ensure high-value markets have data
4. **Latency**: Monitor time from event to database

### Weekly Checks

1. **Sentiment Calibration**: Sample review of sentiment accuracy
2. **Market Matching**: Review match quality
3. **Breaking News**: Verify breaking news detection
4. **Arbitrage**: Check arbitrage opportunity accuracy

## Troubleshooting

### Low News Collection

**Symptoms**: <50 articles/day
**Possible Causes**:
- API rate limits exceeded
- API key expired
- RSS feeds down
- Market keywords too narrow

**Solutions**:
- Check API quotas
- Verify API keys in config
- Test RSS feeds manually
- Broaden search queries

### Poor Market Matching

**Symptoms**: <50% match accuracy
**Possible Causes**:
- Min confidence threshold too low
- Market questions too generic
- Text preprocessing issues

**Solutions**:
- Increase `sentiment_min_confidence` in config
- Review market questions
- Test with diverse article samples

### High Latency

**Symptoms**: >10 minute delay from publication
**Possible Causes**:
- Collection interval too long
- Processing bottlenecks
- Database write issues

**Solutions**:
- Decrease `news_update_interval_minutes`
- Profile sentiment analysis performance
- Check database indexes

## Validation Checklist

- [ ] Unit tests passing (all modules)
- [ ] Integration tests passing (full pipeline)
- [ ] Sentiment accuracy >75% (manual review)
- [ ] Market matching precision >70% (manual review)
- [ ] News collection >100 articles/day
- [ ] Social sentiment >50 posts/day
- [ ] Breaking news latency <5 minutes
- [ ] Cross-platform matches >30 markets
- [ ] Arbitrage detection working
- [ ] No errors in logs (past 24 hours)

## Next Steps After Validation

1. **Production Deployment**:
   - Enable alternative data in config
   - Configure API keys
   - Set collection intervals
   - Enable monitoring

2. **Optimization**:
   - Tune sentiment model
   - Improve market matching
   - Optimize collection frequency
   - Add more data sources

3. **Signal Integration**:
   - Create sentiment-based signals
   - Integrate news impact scores
   - Use arbitrage opportunities
   - Build composite signals
