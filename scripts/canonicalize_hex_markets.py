#!/usr/bin/env python3
"""One-off script to canonicalize markets with hex (condition_id) primary key.

Reuses MarketRepository.upsert(market): for each hex-PK row with a slug, fetches
numeric market from Gamma by slug, builds Market with numeric id, and calls
repo.upsert(market), which triggers _canonicalize_market_id_to_numeric.

Usage (from repo root, DATABASE_URL or app config set):
  python scripts/canonicalize_hex_markets.py --dry-run           # default: list and report only
  python scripts/canonicalize_hex_markets.py --execute           # perform writes
  python scripts/canonicalize_hex_markets.py --execute --limit 10 --offset 0
  python scripts/canonicalize_hex_markets.py --execute --delay 0.3

Verification after run:
  python scripts/diagnostic/count_hex_markets.py
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Ensure we can import from src
src_root = Path(__file__).resolve().parent.parent / "src"
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.storage import MarketRepository, get_database

logger = get_logger(__name__)


def _numeric_id_from_gamma_response(parsed_id: str | None, slug_data: dict) -> str | None:
    """Extract numeric market id from Gamma response; reject condition_id (0x...)."""
    raw = (
        (parsed_id if parsed_id and not str(parsed_id).strip().lower().startswith("0x") else None)
        or slug_data.get("id")
        or slug_data.get("event_id")
        or slug_data.get("market_id")
    )
    if not raw:
        return None
    s = str(raw).strip()
    if not s or s.lower().startswith("0x") or "-" in s:
        return None
    return s


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Canonicalize markets with hex PK to numeric id via Gamma and repo.upsert."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="List hex rows and report what would be done; no writes (default).",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform canonicalization (writes to DB). Without this, runs in dry-run.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Process at most N hex-PK markets (default: all).",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        metavar="M",
        help="Skip first M hex-PK markets (default: 0).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.3,
        metavar="SECONDS",
        help="Sleep between Gamma API calls in seconds (default: 0.3).",
    )
    args = parser.parse_args()
    dry_run = not args.execute

    db = get_database()

    # Counts for reporting
    with db.session() as session:
        total_hex = session.execute(
            text("SELECT COUNT(*) FROM markets WHERE id LIKE '0x%'")
        ).scalar()
        with_slug = session.execute(
            text(
                "SELECT COUNT(*) FROM markets WHERE id LIKE '0x%' AND slug IS NOT NULL AND slug != ''"
            )
        ).scalar()

    limit = args.limit if args.limit is not None else max(0, total_hex)
    logger.info(
        "canonicalize_hex_markets_start",
        total_hex=total_hex,
        with_slug=with_slug,
        limit=limit,
        offset=args.offset,
        dry_run=dry_run,
    )

    # List hex-PK markets (id, slug only for API lookup)
    with db.session() as session:
        result = session.execute(
            text("""
                SELECT id, slug
                FROM markets
                WHERE id LIKE '0x%'
                ORDER BY id
                LIMIT :limit OFFSET :offset
            """),
            {"limit": limit, "offset": args.offset},
        )
        rows = result.fetchall()

    canonicalized = 0
    skipped_no_slug = 0
    skipped_gamma_fail = 0
    errors = 0
    # Use http2=False so the script runs without requiring httpx[http2]/h2
    gamma_client = GammaClient(http2=False)

    for i, (hex_id, slug) in enumerate(rows):
        if not slug or not str(slug).strip():
            skipped_no_slug += 1
            logger.debug("skipped_no_slug", hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id)
            continue

        try:
            slug_data = gamma_client.get_market_by_slug(slug, use_cache=False)
        except Exception as e:
            logger.warning(
                "gamma_fetch_failed",
                slug=slug,
                hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
                error=str(e),
            )
            skipped_gamma_fail += 1
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        if not slug_data:
            skipped_gamma_fail += 1
            logger.debug("gamma_not_found", slug=slug, hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id)
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        try:
            parsed = gamma_client.parse_market(slug_data)
        except Exception as e:
            logger.warning(
                "parse_market_failed",
                slug=slug,
                hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
                error=str(e),
            )
            skipped_gamma_fail += 1
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        numeric_id = _numeric_id_from_gamma_response(
            getattr(parsed, "id", None), slug_data
        )
        if not numeric_id:
            skipped_gamma_fail += 1
            logger.debug(
                "gamma_returned_condition_id",
                slug=slug,
                hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
            )
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        # Build Market with numeric id for upsert (same slug triggers canonicalize)
        try:
            market = parsed.model_copy(update={"id": numeric_id})
        except Exception as e:
            logger.warning(
                "market_build_failed",
                slug=slug,
                numeric_id=numeric_id,
                error=str(e),
            )
            skipped_gamma_fail += 1
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        if dry_run:
            logger.info(
                "would_canonicalize",
                hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
                numeric_id=numeric_id,
                slug=slug,
            )
            canonicalized += 1
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        try:
            with db.session() as session:
                repo = MarketRepository(session)
                repo.upsert(market)
                session.commit()
            logger.info(
                "market_id_canonicalized",
                old_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
                new_id=numeric_id,
                slug=slug,
            )
            canonicalized += 1
        except Exception as e:
            logger.warning(
                "canonicalize_failed",
                slug=slug,
                hex_id=hex_id[:24] + "..." if len(hex_id) > 24 else hex_id,
                numeric_id=numeric_id,
                error=str(e),
            )
            errors += 1

        if args.delay > 0:
            time.sleep(args.delay)

    logger.info(
        "canonicalize_hex_markets_complete",
        canonicalized=canonicalized,
        skipped_no_slug=skipped_no_slug,
        skipped_gamma_fail=skipped_gamma_fail,
        errors=errors,
        dry_run=dry_run,
    )


if __name__ == "__main__":
    main()
    sys.exit(0)
