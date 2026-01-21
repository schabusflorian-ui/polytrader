-- Alternative Data Quality Validation Queries
-- 
-- Run these queries to validate that quality filters are working correctly.

-- ============================================
-- 1. CREDIBILITY DISTRIBUTION
-- ============================================

-- News sources by credibility tier
SELECT 
    CASE 
        WHEN credibility_score >= 0.9 THEN 'Tier 1 (Highly Credible)'
        WHEN credibility_score >= 0.7 THEN 'Tier 2 (Credible)'
        WHEN credibility_score >= 0.5 THEN 'Tier 3 (Moderate)'
        ELSE 'Tier 4 (Low Quality)'
    END as tier,
    COUNT(*) as count,
    ROUND(AVG(credibility_score)::numeric, 2) as avg_score,
    ARRAY_AGG(DISTINCT source ORDER BY source) FILTER (WHERE source IS NOT NULL) as sources
FROM news_events
GROUP BY tier
ORDER BY avg_score DESC;

-- Social sentiment by author credibility
SELECT 
    CASE 
        WHEN author_credibility_score >= 0.8 THEN 'High Credibility'
        WHEN author_credibility_score >= 0.5 THEN 'Medium Credibility'
        WHEN author_credibility_score >= 0.3 THEN 'Low Credibility'
        ELSE 'Very Low Credibility'
    END as credibility_tier,
    COUNT(*) as post_count,
    ROUND(AVG(author_credibility_score)::numeric, 2) as avg_credibility,
    ROUND(AVG(engagement_score)::numeric, 0) as avg_engagement
FROM social_sentiment
GROUP BY credibility_tier
ORDER BY avg_credibility DESC;

-- ============================================
-- 2. QUALITY FILTER EFFECTIVENESS
-- ============================================

-- Count of posts filtered by quality thresholds
SELECT 
    'Total News Events' as metric,
    COUNT(*) as count
FROM news_events
UNION ALL
SELECT 
    'News Events >= Tier 3 (credibility >= 0.5)',
    COUNT(*)
FROM news_events
WHERE credibility_score >= 0.5
UNION ALL
SELECT 
    'Total Social Posts',
    COUNT(*)
FROM social_sentiment
UNION ALL
SELECT 
    'Social Posts Meeting Quality Thresholds',
    COUNT(*)
FROM social_sentiment
WHERE author_credibility_score >= 0.3 
  AND engagement_score >= 10;

-- Percentage filtered out
SELECT 
    ROUND((1 - (COUNT(*) FILTER (WHERE credibility_score >= 0.5)::float / COUNT(*))) * 100, 1) as pct_news_filtered,
    ROUND((1 - (COUNT(*) FILTER (WHERE author_credibility_score >= 0.3 AND engagement_score >= 10)::float / COUNT(*))) * 100, 1) as pct_social_filtered
FROM news_events, social_sentiment;

-- ============================================
-- 3. CROSS-VALIDATION CHECK
-- ============================================

-- Markets with cross-validated signals (2+ sources)
SELECT 
    m.id,
    m.question,
    COUNT(DISTINCT ne.source) as news_sources,
    COUNT(DISTINCT ne.id) as news_count,
    COUNT(DISTINCT ss.id) as social_mentions,
    CASE 
        WHEN COUNT(DISTINCT ne.id) >= 2 AND COUNT(DISTINCT ss.id) >= 5 THEN 'Validated'
        ELSE 'Not Validated'
    END as validation_status
FROM markets m
LEFT JOIN news_events ne ON m.id = ne.market_id 
    AND ne.credibility_score >= 0.5
LEFT JOIN social_sentiment ss ON m.id = ss.market_id 
    AND ss.author_credibility_score >= 0.3
    AND ss.engagement_score >= 10
WHERE m.active = TRUE
GROUP BY m.id, m.question
HAVING COUNT(DISTINCT ne.id) > 0 OR COUNT(DISTINCT ss.id) > 0
ORDER BY validation_status DESC, (COUNT(DISTINCT ne.id) + COUNT(DISTINCT ss.id)) DESC
LIMIT 20;

-- Summary of validation status
SELECT 
    CASE 
        WHEN news_count >= 2 AND social_count >= 5 THEN 'Fully Validated (2+ sources)'
        WHEN news_count >= 2 OR social_count >= 5 THEN 'Partially Validated (1 source)'
        ELSE 'Not Validated'
    END as status,
    COUNT(*) as market_count
FROM (
    SELECT 
        m.id,
        COUNT(DISTINCT ne.id) as news_count,
        COUNT(DISTINCT ss.id) as social_count
    FROM markets m
    LEFT JOIN news_events ne ON m.id = ne.market_id AND ne.credibility_score >= 0.5
    LEFT JOIN social_sentiment ss ON m.id = ss.market_id 
        AND ss.author_credibility_score >= 0.3 
        AND ss.engagement_score >= 10
    WHERE m.active = TRUE
    GROUP BY m.id
    HAVING COUNT(DISTINCT ne.id) > 0 OR COUNT(DISTINCT ss.id) > 0
) subq
GROUP BY status
ORDER BY market_count DESC;

-- ============================================
-- 4. FALSE POSITIVE DETECTION
-- ============================================

-- Check for ambiguous entities that might be false positives
-- (This is a manual review aid - check if these make sense)
SELECT 
    m.question as market_question,
    ne.title as news_title,
    ne.entity_tags,
    ne.source,
    ne.credibility_score
FROM markets m
JOIN news_events ne ON m.id = ne.market_id
WHERE ne.entity_tags && ARRAY['cost', 'apple', 'trump', 'target', 'amazon']::text[]
  AND ne.credibility_score >= 0.5
ORDER BY ne.published_at DESC
LIMIT 20;

-- Look for potential false matches (low similarity but matched)
-- This would require semantic similarity scoring in production
SELECT 
    ne.title,
    m.question,
    ne.source,
    ne.credibility_score,
    ne.sentiment_score
FROM news_events ne
JOIN markets m ON ne.market_id = m.id
WHERE ne.credibility_score >= 0.5
ORDER BY ne.published_at DESC
LIMIT 20;

-- ============================================
-- 5. SIGNAL QUALITY METRICS
-- ============================================

-- Average quality scores by market
SELECT 
    m.question,
    ROUND(AVG(ne.quality_score)::numeric, 2) as avg_news_quality,
    ROUND(AVG(ss.quality_score)::numeric, 2) as avg_social_quality,
    COUNT(DISTINCT ne.id) as news_count,
    COUNT(DISTINCT ss.id) as social_count
FROM markets m
LEFT JOIN news_events ne ON m.id = ne.market_id
LEFT JOIN social_sentiment ss ON m.id = ss.market_id
WHERE m.active = TRUE
GROUP BY m.id, m.question
HAVING COUNT(DISTINCT ne.id) > 0 OR COUNT(DISTINCT ss.id) > 0
ORDER BY (AVG(ne.quality_score) + AVG(ss.quality_score)) / 2 DESC NULLS LAST
LIMIT 20;

-- Distribution of quality scores
SELECT 
    CASE 
        WHEN quality_score >= 0.8 THEN 'Excellent (0.8+)'
        WHEN quality_score >= 0.6 THEN 'Good (0.6-0.8)'
        WHEN quality_score >= 0.4 THEN 'Fair (0.4-0.6)'
        ELSE 'Poor (<0.4)'
    END as quality_tier,
    COUNT(*) as count
FROM (
    SELECT quality_score FROM news_events WHERE quality_score IS NOT NULL
    UNION ALL
    SELECT quality_score FROM social_sentiment WHERE quality_score IS NOT NULL
) combined
GROUP BY quality_tier
ORDER BY quality_tier DESC;

-- ============================================
-- 6. ENGAGEMENT AND INFLUENCE METRICS
-- ============================================

-- Top influential social posts (high engagement + credibility)
SELECT 
    ss.title,
    ss.author,
    ss.author_credibility_score,
    ss.engagement_score,
    ss.sentiment_score,
    ss.is_influential,
    ss.has_rockets,
    ss.mentions_buy,
    ss.mentions_sell
FROM social_sentiment ss
WHERE ss.author_credibility_score >= 0.3
  AND ss.engagement_score >= 10
ORDER BY (ss.author_credibility_score * ss.engagement_score) DESC
LIMIT 20;

-- Breaking news analysis
SELECT 
    ne.title,
    ne.source,
    ne.credibility_score,
    ne.impact_score,
    ne.sentiment_score,
    ne.published_at,
    m.question
FROM news_events ne
JOIN markets m ON ne.market_id = m.id
WHERE ne.is_breaking = TRUE
  AND ne.credibility_score >= 0.5
ORDER BY ne.published_at DESC
LIMIT 10;

-- ============================================
-- 7. TIME-BASED QUALITY ANALYSIS
-- ============================================

-- Quality trends over time (last 7 days)
SELECT 
    DATE(published_at) as date,
    COUNT(*) as news_count,
    ROUND(AVG(credibility_score)::numeric, 2) as avg_credibility,
    ROUND(AVG(quality_score)::numeric, 2) as avg_quality,
    COUNT(*) FILTER (WHERE credibility_score >= 0.7) as tier2_plus_count
FROM news_events
WHERE published_at > NOW() - INTERVAL '7 days'
GROUP BY date
ORDER BY date DESC;

-- Social engagement trends
SELECT 
    DATE(timestamp) as date,
    COUNT(*) as post_count,
    ROUND(AVG(author_credibility_score)::numeric, 2) as avg_credibility,
    ROUND(AVG(engagement_score)::numeric, 0) as avg_engagement,
    COUNT(*) FILTER (WHERE is_influential = TRUE) as influential_count
FROM social_sentiment
WHERE timestamp > NOW() - INTERVAL '7 days'
GROUP BY date
ORDER BY date DESC;

-- ============================================
-- 8. AGREEMENT AND DISAGREEMENT ANALYSIS
-- ============================================

-- Markets where news and social sentiment agree/disagree
SELECT 
    m.question,
    ROUND(AVG(ne.sentiment_score)::numeric, 2) as news_sentiment,
    ROUND(AVG(ss.sentiment_score)::numeric, 2) as social_sentiment,
    CASE 
        WHEN SIGN(AVG(ne.sentiment_score)) = SIGN(AVG(ss.sentiment_score)) 
            THEN 'Agreement'
        WHEN SIGN(AVG(ne.sentiment_score)) = -SIGN(AVG(ss.sentiment_score))
            THEN 'Disagreement'
        ELSE 'Neutral'
    END as sentiment_alignment,
    COUNT(DISTINCT ne.id) as news_count,
    COUNT(DISTINCT ss.id) as social_count
FROM markets m
JOIN news_events ne ON m.id = ne.market_id
JOIN social_sentiment ss ON m.id = ss.market_id
WHERE m.active = TRUE
  AND ne.credibility_score >= 0.5
  AND ss.author_credibility_score >= 0.3
GROUP BY m.id, m.question
HAVING COUNT(DISTINCT ne.id) >= 2 AND COUNT(DISTINCT ss.id) >= 5
ORDER BY sentiment_alignment, ABS(AVG(ne.sentiment_score) - AVG(ss.sentiment_score)) DESC;

-- ============================================
-- 9. DATA QUALITY SUMMARY
-- ============================================

-- Overall quality summary
SELECT 
    'News Events' as source,
    COUNT(*) as total,
    COUNT(*) FILTER (WHERE credibility_score >= 0.5) as quality_filtered,
    ROUND((COUNT(*) FILTER (WHERE credibility_score >= 0.5)::float / COUNT(*)) * 100, 1) as pct_passing,
    ROUND(AVG(credibility_score)::numeric, 2) as avg_credibility,
    ROUND(AVG(quality_score)::numeric, 2) as avg_quality
FROM news_events
UNION ALL
SELECT 
    'Social Sentiment',
    COUNT(*),
    COUNT(*) FILTER (WHERE author_credibility_score >= 0.3 AND engagement_score >= 10),
    ROUND((COUNT(*) FILTER (WHERE author_credibility_score >= 0.3 AND engagement_score >= 10)::float / COUNT(*)) * 100, 1),
    ROUND(AVG(author_credibility_score)::numeric, 2),
    ROUND(AVG(quality_score)::numeric, 2)
FROM social_sentiment;
