#!/usr/bin/env python3
"""
Backfill market categories from Polymarket Gamma API event tags.

Fetches events from the Gamma /events endpoint, extracts tags, maps to
internal categories, and batch-updates the markets table.

Usage:
    python scripts/backfill_market_categories.py [--dry-run] [--limit 1000] [--batch-size 50]

Requires DATABASE_URL environment variable.
"""

import argparse
import os
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.data.polymarket.gamma_client import map_tags_to_category


GAMMA_API_BASE = "https://gamma-api.polymarket.com"
RATE_LIMIT_DELAY = 0.3  # seconds between API calls


def get_session() -> Session:
    """Create synchronous database session."""
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Ensure sync driver
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    elif "asyncpg" in database_url:
        database_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)

    engine = create_engine(database_url, echo=False, pool_recycle=280)
    session_factory = sessionmaker(engine)
    return session_factory()


def fetch_events_page(client: httpx.Client, offset: int, limit: int) -> list[dict]:
    """Fetch a page of events from Gamma API."""
    params = {"limit": limit, "offset": offset}
    response = client.get(f"{GAMMA_API_BASE}/events", params=params)
    if response.status_code == 200:
        data = response.json()
        return data if isinstance(data, list) else data.get("data", [])
    elif response.status_code == 429:
        print(f"  Rate limited at offset {offset}, waiting 60s...")
        time.sleep(60)
        return fetch_events_page(client, offset, limit)
    else:
        print(f"  API error {response.status_code} at offset {offset}")
        return []


def backfill(dry_run: bool = False, limit: int = 0, batch_size: int = 50):
    """Backfill market categories from event tags."""
    session = get_session()
    client = httpx.Client(timeout=30)

    # Get count of markets without categories
    result = session.execute(text(
        "SELECT COUNT(*) FROM markets WHERE category IS NULL OR category = ''"
    ))
    null_count = result.scalar()
    print(f"Markets without category: {null_count}")

    # Get all market slugs without categories for matching
    result = session.execute(text(
        "SELECT id, slug FROM markets WHERE (category IS NULL OR category = '') "
        "AND slug IS NOT NULL"
    ))
    markets_to_update: dict[str, str] = {}  # slug -> market_id
    for row in result.fetchall():
        if row.slug:
            markets_to_update[row.slug] = row.id

    print(f"Markets with slugs to match: {len(markets_to_update)}")

    updated = 0
    matched = 0
    processed_events = 0
    offset = 0
    api_batch_size = 100

    while True:
        if limit > 0 and updated >= limit:
            print(f"Reached limit of {limit} updates")
            break

        events = fetch_events_page(client, offset, api_batch_size)
        if not events:
            print(f"No more events at offset {offset}")
            break

        batch_updates: list[tuple[str, str]] = []  # (market_id, category)

        for event in events:
            category = map_tags_to_category(event.get("tags"))
            if not category:
                continue

            # Match child markets by slug
            event_markets = event.get("markets", [])
            for market in event_markets:
                slug = market.get("slug")
                if slug and slug in markets_to_update:
                    batch_updates.append((markets_to_update[slug], category))
                    matched += 1

            # Also check if event itself matches a market slug
            event_slug = event.get("slug")
            if event_slug and event_slug in markets_to_update:
                batch_updates.append((markets_to_update[event_slug], category))
                matched += 1

        # Apply batch updates
        if batch_updates and not dry_run:
            for market_id, category in batch_updates:
                session.execute(
                    text("UPDATE markets SET category = :cat WHERE id = :id AND (category IS NULL OR category = '')"),
                    {"cat": category, "id": market_id},
                )
            session.commit()
            updated += len(batch_updates)
        elif batch_updates and dry_run:
            updated += len(batch_updates)
            for market_id, category in batch_updates[:3]:
                print(f"  [dry-run] Would set market {market_id} → {category}")
            if len(batch_updates) > 3:
                print(f"  [dry-run] ... and {len(batch_updates) - 3} more")

        processed_events += len(events)
        offset += api_batch_size
        time.sleep(RATE_LIMIT_DELAY)

        if processed_events % 500 == 0:
            print(f"  Processed {processed_events} events, matched {matched}, updated {updated}")

    prefix = "[DRY RUN] " if dry_run else ""
    print(f"\n{prefix}Done. Processed {processed_events} events, matched {matched}, updated {updated}")

    client.close()
    session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill market categories from event tags")
    parser.add_argument("--dry-run", action="store_true", help="Don't write to database")
    parser.add_argument("--limit", type=int, default=0, help="Max updates (0=unlimited)")
    parser.add_argument("--batch-size", type=int, default=50, help="DB batch size")
    args = parser.parse_args()

    backfill(dry_run=args.dry_run, limit=args.limit, batch_size=args.batch_size)
