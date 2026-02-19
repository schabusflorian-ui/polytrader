# Whale Pattern Analysis Report

Generated: 2026-02-19T07:57:53.034590Z

---

## Executive Summary

This analysis examines trading patterns of 6 whales with current position data
to inform threshold calibration. Key insights from Polywhaler methodology applied.

## 1. Whale Overview

| Whale | Positions | Total Value | Avg Size | Avg Entry | Avg Current |
|-------|-----------|-------------|----------|-----------|-------------|
| 0x507e52ef684ca... | 100 | $64,907 | $649 | 53.39% | 59.94% |
| RN1 - RANK #17 | 97 | $80,290 | $828 | 46.88% | 53.25% |
| weflyhigh (30d #8) | 18 | $342,813 | $19,045 | 62.77% | 62.23% |
| 0xc2e7800b5af46... | 2 | $8,321 | $4,161 | 29.55% | 23.57% |
| FeatherLeather (30d #6) ⚠ | 1 | $169 | $169 | 61.99% | 99.40% |
| Anonymous Mega-Whale - RA | 1 | $842 | $842 | 51.78% | 47.00% |

---

## 2. Position Size Distribution (Polywhaler Benchmark: $10K)

| Size Bucket | Positions | Avg Size | Avg P&L |
|-------------|-----------|----------|---------|
| $50K+ | 1 | $177,212 | N/A |
| $10K-50K | 7 | $22,194 | N/A |
| $5K-10K | 10 | $7,292 | N/A |
| $1K-5K | 30 | $2,224 | N/A |
| <$1K | 171 | $147 | N/A |

**Finding:** Only 3.7% of positions meet Polywhaler's $10K threshold.

---

## 3. Underdog Bet Analysis (Key Polywhaler Factor)

**Insight:** Betting on unlikely outcomes (< 20% odds) that win is a strong insider signal.

### Entry Odds Distribution

| Odds Bucket | Positions | Avg Size | Avg Price Movement |
|-------------|-----------|----------|-------------------|
| < 10% (extreme underdog) | 11 | $1,798 | +33.5% |
| 10-20% (underdog) | 12 | $382 | +2.9% |
| 20-35% (slight underdog) | 35 | $1,714 | +7.2% |
| 35-50% (even odds) | 54 | $4,134 | +7.5% |
| 50-65% (slight favorite) | 34 | $1,549 | +3.2% |
| 65-80% (favorite) | 42 | $911 | +3.1% |
| 80%+ (heavy favorite) | 31 | $3,188 | -0.6% |

### Underdog Bets by Whale (Entry < 20%)

| Whale | Underdog Bets | Avg Entry | Avg Current | Avg Gain | Total Value |
|-------|---------------|-----------|-------------|----------|-------------|
| RN1 - RANK #17 ⚠️ | 17 | 8.6% | 32.1% | +23.5% | $3,284 |
| 0x507e52ef684ca | 3 | 16.0% | 17.2% | +1.2% | $414 |
| weflyhigh (30d #8) | 2 | 13.4% | 14.0% | +0.6% | $12,426 |
| 0xc2e7800b5af46 | 1 | 4.1% | 3.5% | -0.6% | $8,242 |

---

## 4. ROI Analysis (Polywhaler Smart Money Thresholds)

- **Strong Alpha:** ROI >= 25%
- **Potential Insider:** ROI >= 40%

| Whale | Positions | Current Value | Est Entry Value | ROI | Flag |
|-------|-----------|---------------|-----------------|-----|------|
| FeatherLeather (30d  | 1 | $169 | $105 | 60.3% | 🔴 INSIDER? |
| 0x507e52ef684ca | 100 | $64,907 | $56,996 | 13.9% | 🟢 SOLID |
| RN1 - RANK #17 | 97 | $80,290 | $74,961 | 7.1% | ⚪ NEUTRAL |
| weflyhigh (30d #8) | 18 | $342,813 | $332,187 | 3.2% | ⚪ NEUTRAL |
| Anonymous Mega-Whale | 1 | $842 | $927 | -9.2% | ⚫ NEGATIVE |
| 0xc2e7800b5af46 | 2 | $8,321 | $9,646 | -13.7% | ⚫ NEGATIVE |

---

## 5. Threshold Recommendations

### Position Size

**Finding:** Only 3.7% of positions are >= $10K (Polywhaler threshold)
- Current: $1K threshold
- Proposed: $5K threshold (balance noise reduction with coverage)
- Rationale: Most whale positions are small; $10K would miss 96% of data

### Underdog Detection

**Finding:** 1 whales have profitable underdog bets (avg gain > 10%)
- Current: Not tracking entry odds
- Proposed: Add underdog bet detection: entry_price < 0.20 with positive outcome
- Rationale: Polywhaler's key factor - betting on unlikely outcomes that win

**Finding:** RN1 - RANK #17 leads with 23.5% avg gain on underdog bets
- **Action:** Flag this whale for smart money status

### Roi Scoring

**Finding:** 1 whales have ROI >= 25% (smart money threshold)
- Current: ROI not directly used in scoring
- Proposed: Add ROI as scoring factor: weight 20%
- Rationale: Polywhaler insight: ROI better indicator than win rate alone

### Smart Money Flags

- **FeatherLeather (30d #6) ⚠️ SMART MONEY** (0xd25c72ac09283...): 60.3% ROI → POTENTIAL_INSIDER

---

## 6. Action Items

### Immediate (threshold adjustments)
1. Add ROI as scoring factor in whale_quality_scorer.py (weight: 20%)
2. Add underdog bet detection: flag positions where entry_price < 0.20
3. Consider raising min trade threshold from $1K to $5K

### Smart Money Flags
- **FeatherLeather (30d #6) ⚠️ SMART MONEY**: 60.3% ROI → POTENTIAL_INSIDER

### Data Gaps
- 19 curated whales have no open positions (API limitation)
- Need CLOB API or continuous monitoring for full coverage
