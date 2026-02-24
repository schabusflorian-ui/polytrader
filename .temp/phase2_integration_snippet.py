# Phase 2 Integration Snippet - to be inserted into market_discovery.py
# This replaces the individual upsert loop with batch upsert

# OLD CODE (line ~540-545):
#                             try:
#                                 # Parse market from API response
#                                 market = self.gamma_client.parse_market(market_data)
#
#                                 # Upsert market - handles ID/slug conflicts and always updates data
#                                 try:
#                                     db_market = market_repo.upsert(market)

# NEW CODE:
# Step 1: Accumulate all markets to upsert (placed before the event_data loop)
markets_to_process: list[tuple[Market, dict, str, bool]] = []  # (market, market_data, market_id, market_exists)

# Step 2: Inside the loop, collect instead of upsert
for market_data in event_markets:
    market_id = market_data.get("id") or market_data.get("event_id")
    if not market_id:
        continue

    # ... (filtering logic stays the same) ...

    # Enhanced incremental check
    market_exists = False
    if incremental:
        market_exists = (
            market_id in existing_market_ids or
            market_data.get("slug") in existing_market_slugs
        )

    try:
        # Parse market from API response
        market = self.gamma_client.parse_market(market_data)
        markets_to_process.append((market, market_data, market_id, market_exists))
    except Exception as parse_error:
        logger.warning("market_parse_failed", market_id=market_id, error=str(parse_error))
        continue

# Step 3: After collecting all markets, batch upsert them
if markets_to_process:
    try:
        # Batch upsert with canonicalization
        markets_only = [m[0] for m in markets_to_process]
        db_markets = market_repo.upsert_batch(markets_only, batch_canonicalize=True)
        session.commit()

        logger.info("batch_upsert_complete", markets_upserted=len(db_markets), offset=current_offset)

        # Step 4: Process outcomes for each upserted market
        for (market, market_data, market_id, market_exists), db_market in zip(markets_to_process, db_markets):
            if market_exists:
                batch_skipped += 1
                continue

            # ... (outcome processing logic stays the same) ...

            batch_synced += 1

    except Exception as batch_error:
        session.rollback()
        logger.error("batch_upsert_failed", batch_size=len(markets_to_process), error=str(batch_error)[:500])
        # Fall back to individual processing
        # ... (existing individual upsert code as fallback) ...