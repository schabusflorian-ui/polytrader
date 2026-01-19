# Alternative Data Quality Validation Guide

## Overview

This guide explains how to validate that the alternative data quality controls are working correctly and preventing false positives.

## Quick Validation Checklist

- [ ] Run SQL validation queries
- [ ] Review credibility distribution
- [ ] Check cross-validation rate
- [ ] Verify false positive prevention
- [ ] Review quality score distribution
- [ ] Analyze agreement/disagreement patterns

## Running Validation Queries

```bash
# Run all validation queries
psql $DATABASE_URL -f scripts/validate_alt_data_quality.sql

# Or run specific sections
psql $DATABASE_URL -c "SELECT * FROM ..."
```

## Expected Results

### 1. Credibility Distribution

**Expected:**
- Tier 1 (0.90-0.95): 10-20% of news (Reuters, Bloomberg, AP)
- Tier 2 (0.70-0.80): 30-40% of news (NYTimes, WSJ, BBC)
- Tier 3 (0.50-0.60): 30-40% of news (MarketWatch, Yahoo)
- Tier 4 (<0.50): <10% (should be filtered out)

**Red Flags:**
- Too many Tier 4 sources stored (>10%)
- All sources in single tier (not diverse)
- Average credibility <0.6

### 2. Cross-Validation Rate

**Expected:**
- 60-80% of active markets have 2+ sources
- 40-60% fully validated (news + social)
- <20% single-source only

**Red Flags:**
- <40% cross-validated
- Many high-volume markets with single source
- Zero social validation

### 3. False Positive Prevention

**Manual Review Required:**

Check for these common false positives:

**COST/Costco:**
```sql
SELECT title, entity_tags, source
FROM news_events
WHERE 'cost' = ANY(entity_tags)
ORDER BY published_at DESC
LIMIT 20;
```

Expected: Should only see "COST stock" or "Costco", NOT "high cost" or "total cost"

**Apple (fruit vs company):**
```sql
SELECT title, entity_tags, source
FROM news_events
WHERE 'apple' = ANY(entity_tags)
ORDER BY published_at DESC
LIMIT 20;
```

Expected: Should only see "Apple Inc" or "Apple stock", NOT "eat an apple"

**Trump (word vs person):**
```sql
SELECT title, entity_tags, source
FROM news_events
WHERE 'trump' = ANY(entity_tags)
ORDER BY published_at DESC
LIMIT 20;
```

Expected: Should only see "Donald Trump" or "Trump campaign", NOT "trump card"

### 4. Quality Score Distribution

**Expected:**
- Excellent (0.8+): 15-25%
- Good (0.6-0.8): 40-50%
- Fair (0.4-0.6): 20-30%
- Poor (<0.4): <10% (should be filtered)

**Red Flags:**
- Average quality <0.5
- >20% poor quality signals
- No excellent quality signals

### 5. Engagement Filtering

**Expected:**
- 70-80% of social posts filtered for low engagement (<10)
- Influential posts (>100 engagement) are <5% but high quality
- Average engagement of stored posts: 30-50

**Red Flags:**
- Average engagement <15
- >90% posts filtered (too strict)
- <50% posts filtered (too lenient)

### 6. Agreement Analysis

**Expected:**
- 70-80% of cross-validated markets show agreement
- 10-20% show disagreement (worth investigating)
- Average sentiment difference: <0.3

**Red Flags:**
- >30% disagreement
- Large sentiment gaps (>0.5) on validated markets
- Perfect agreement (100%) - suspicious

## Validation Workflow

### Step 1: Run Full Validation

```bash
./scripts/validate_alt_data_quality.sh
```

This runs all SQL queries and generates a report.

### Step 2: Review Credibility Distribution

Look for:
- Balanced distribution across tiers
- Appropriate filtering of low-quality sources
- Diverse source mix

### Step 3: Check False Positives

Manually review 20 random news events for ambiguous entities:

```sql
SELECT title, entity_tags, source, credibility_score
FROM news_events
WHERE entity_tags && ARRAY['cost', 'apple', 'trump', 'target']
ORDER BY RANDOM()
LIMIT 20;
```

Flag any obvious false matches for investigation.

### Step 4: Verify Cross-Validation

Check that high-volume markets have multiple sources:

```sql
SELECT m.question, COUNT(DISTINCT ne.source) as sources, COUNT(ss.id) as social
FROM markets m
LEFT JOIN news_events ne ON m.id = ne.market_id
LEFT JOIN social_sentiment ss ON m.id = ss.market_id
WHERE m.volume > 100000
GROUP BY m.id, m.question
HAVING COUNT(DISTINCT ne.source) < 2;
```

Expected: Few results. If many high-volume markets lack cross-validation, investigate.

### Step 5: Quality Trending

Monitor quality over time:

```sql
SELECT 
    DATE(published_at),
    AVG(credibility_score),
    AVG(quality_score)
FROM news_events
WHERE published_at > NOW() - INTERVAL '30 days'
GROUP BY DATE(published_at)
ORDER BY DATE(published_at);
```

Expected: Stable or improving quality over time.

## Common Issues and Fixes

### Issue 1: Too Many False Positives

**Symptoms:**
- Entity tags include obvious false matches
- News about "cost" matching Costco markets

**Fix:**
- Review EntityDisambiguator logic
- Add more ambiguous entities to knowledge base
- Increase min_confidence threshold in MarketMatcher

### Issue 2: Over-Filtering (Too Few Signals)

**Symptoms:**
- <50% of data passing quality filters
- Very few cross-validated markets
- No signals generated

**Fix:**
- Lower credibility thresholds in config
- Reduce min_engagement threshold
- Relax cross-validation requirements (temporarily)

### Issue 3: Low Quality Scores

**Symptoms:**
- Average quality_score <0.5
- Most signals in "Fair" or "Poor" tiers

**Fix:**
- Improve source credibility (add more Tier 1/2 sources)
- Focus on high-engagement content
- Prioritize recent signals

### Issue 4: Source Disagreement

**Symptoms:**
- >30% of cross-validated markets show disagreement
- Large sentiment gaps

**Fix:**
- Review market matching logic (might be mismatched markets)
- Check for timing issues (news vs social lag)
- Investigate specific disagreements manually

## Success Metrics

### Minimum Requirements (Must Pass)

- [ ] Average credibility score ≥0.6
- [ ] False positive rate <5% (manual review)
- [ ] Cross-validation rate ≥50%
- [ ] Average quality score ≥0.5
- [ ] Engagement filtering: 70-90% of posts filtered

### Good Performance

- [ ] Average credibility score ≥0.7
- [ ] False positive rate <2%
- [ ] Cross-validation rate ≥70%
- [ ] Average quality score ≥0.65
- [ ] Agreement rate on validated markets ≥75%

### Excellent Performance

- [ ] Average credibility score ≥0.75
- [ ] False positive rate <1%
- [ ] Cross-validation rate ≥80%
- [ ] Average quality score ≥0.7
- [ ] Agreement rate ≥80%

## Automated Monitoring

Set up automated checks (run daily):

```python
# In scripts/monitor_alt_data_quality.py
from polytrader.data.alternative.alternative_data_service import get_alternative_data_service

alt_data = get_alternative_data_service()

# Check average credibility
# If < 0.6, alert team

# Check false positive rate
# If > 5%, alert team

# Check cross-validation rate
# If < 50%, alert team
```

## Manual Review Schedule

- **Daily:** Quick metrics check (5 min)
- **Weekly:** False positive spot check (20 min)
- **Monthly:** Full validation report (1 hour)
- **Quarterly:** Deep dive and optimization (half day)

## Contact

For questions or issues with alternative data quality:
- See `docs/ALTERNATIVE_DATA_IMPLEMENTATION_COMPLETE.md`
- Review `src/polytrader/data/alternative/` code
- Check unit tests in `tests/unit/data/alternative/`
