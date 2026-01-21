# Critical Fixes for Arbitrage System

## Issue: Invalid Token IDs

**Root Cause:** Markets in `cross_platform_markets` table are old/resolved markets with no active orderbooks

**Evidence:**
- Market 245948: "2022 Norway Chess" (resolved 2+ years ago)
- Market 200261: NBA play-in from past season
- These markets don't have active trading

**Fix Required:**
1. Populate with CURRENT active markets from Polymarket
2. Verify token IDs work before adding to database
3. Periodically refresh market list

**Immediate Action:**
```bash
# Get truly current markets
python scripts/populate_current_markets.py

# Verify they have working orderbooks
python scripts/verify_market_orderbooks.py
```

## Issue: SQLAlchemy Metadata Conflict

**Error:** `Attribute name 'metadata' is reserved when using the Declarative API`

**Location:** `src/polytrader/data/storage/models.py` line 929 (UMADisputeModel)

**Fix Required:**
Rename column from `metadata` to `dispute_metadata` or similar in:
- Database schema
- Model definition
- All code references

## Token ID Format

**Finding:** CLOB API requires token IDs in their stored format (large decimal numbers stored as strings)

**Working Format:** Store as string, pass as-is to API
**Not Working:** Converting to hex or int

## Next Steps

1. Fix metadata column conflict in models.py
2. Create script to populate ONLY currently active markets
3. Test each market's orderbook before adding to database
4. Restart collector with valid markets
