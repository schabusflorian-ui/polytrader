#!/usr/bin/env python3
"""
Run whale position snapshot collection (one-shot).

Uses the app's WhalePositionMonitor to fetch positions for all known whales
and save snapshots to whale_position_snapshots. Use this to populate the table
for Agent 4 strategies when whale/flow data is empty.

Usage:
    From project root:
    python scripts/analysis/run_whale_position_snapshots.py
    python scripts/analysis/run_whale_position_snapshots.py --dry-run

Configuration:
    Whale addresses: uses curated_whales.get_all_whale_addresses() by default.
    Optional: config/whale_addresses.txt (one address per line) if provided.
"""

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Optional

# Ensure project root and src are on path
_project_root = Path(__file__).resolve().parent.parent.parent
_src = _project_root / "src"
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_src))

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.whale_position_monitor import WhalePositionMonitor
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses

logger = get_logger(__name__)


def load_whale_addresses_from_file(path: Path) -> list[str]:
    """Load whale addresses from a file (one per line, # = comment)."""
    if not path.exists():
        return []
    addresses = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                addresses.append(line)
    return addresses


async def run_whale_position_snapshots(
    whale_addresses_file: Optional[Path] = None,
    dry_run: bool = False,
) -> dict:
    """
    Capture and save whale position snapshots for all known whales.

    Args:
        whale_addresses_file: Optional path to file with whale addresses.
        dry_run: If True, fetch positions but do not write to DB.

    Returns:
        Stats dict: whales_processed, snapshots_saved, errors.
    """
    stats = {"whales_processed": 0, "snapshots_saved": 0, "errors": 0}

    # Resolve whale addresses
    addresses = []
    if whale_addresses_file and whale_addresses_file.exists():
        addresses = load_whale_addresses_from_file(whale_addresses_file)
        logger.info("loaded_whale_addresses_from_file", path=str(whale_addresses_file), count=len(addresses))
    if not addresses:
        addresses = get_all_whale_addresses()
        logger.info("using_curated_whales", count=len(addresses))

    if not addresses:
        logger.warning("no_whale_addresses_available")
        return stats

    if dry_run:
        stats["whales_processed"] = len(addresses)
        logger.info("dry_run_whale_snapshots", address_count=len(addresses))
        return stats

    db = get_database()
    async with db.async_session() as session:
        monitor = WhalePositionMonitor(session=session)
        # Use save_historical_snapshots() which actually saves positions to DB
        # monitor_all_whales() only monitors for changes, doesn't save snapshots
        results = await monitor.save_historical_snapshots(whale_addresses=addresses)
        stats["whales_processed"] = results.get("whales_processed", 0)
        stats["snapshots_saved"] = results.get("total_positions_saved", 0)
        stats["errors"] = results.get("errors", 0)
        logger.info(
            "whale_snapshots_complete",
            whales_processed=stats["whales_processed"],
            snapshots_saved=stats["snapshots_saved"],
            errors=stats["errors"],
        )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Run whale position snapshot collection")
    parser.add_argument(
        "--whale-addresses",
        type=Path,
        default=None,
        help="Path to file with whale addresses (one per line). Default: curated list.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Do not write to database")
    args = parser.parse_args()

    whale_file = args.whale_addresses
    if whale_file is None:
        config_dir = _project_root / "config"
        whale_file = config_dir / "whale_addresses.txt"

    stats = asyncio.run(
        run_whale_position_snapshots(
            whale_addresses_file=whale_file,
            dry_run=args.dry_run,
        )
    )
    print(f"\nWhale snapshots: processed={stats['whales_processed']}, saved={stats['snapshots_saved']}, errors={stats['errors']}\n")
    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
