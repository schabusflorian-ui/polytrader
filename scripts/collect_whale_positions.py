#!/usr/bin/env python3
"""
Collect and track whale trader positions.

Analyzes trade data to identify whale traders and track their positions.

NOTE: Polymarket APIs don't provide public leaderboards or whale discovery endpoints.
This script requires a list of whale wallet addresses to track. Whale addresses can be:
- Manually curated from social media/Discord
- Obtained from on-chain analysis
- Provided by third-party analytics services
- Discovered through orderbook large position analysis

For initial implementation, this script will:
1. Accept a list of wallet addresses to track
2. Fetch their positions via Data API
3. Store position snapshots for historical tracking
4. Classify traders based on position sizes and performance
"""

import argparse
import os
import sys
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Use SQLite database
os.environ["DATABASE_URL"] = "sqlite:///polytrader.db"

from sqlalchemy import create_engine, text
from polytrader.data.polymarket.data_client import DataClient
from polytrader.core.logging import get_logger
from polytrader.core.exceptions import DataError

logger = get_logger(__name__)


# Default whale addresses (example - these should be configured externally)
DEFAULT_WHALE_ADDRESSES = [
    # These are placeholder addresses - in production, load from config file
    # or database table of tracked addresses
    # "0x1234...",  # Example whale 1
    # "0x5678...",  # Example whale 2
]


def classify_trader_tier(total_volume: float, position_value: float, pnl: float) -> str:
    """Classify trader tier based on volume and position size.
    
    Args:
        total_volume: Total trading volume
        position_value: Current position value
        pnl: Profit/loss
        
    Returns:
        Tier classification: 'mega_whale', 'whale', 'large_trader', 'active'
    """
    if total_volume > 100_000 or position_value > 50_000:
        return "mega_whale"
    elif total_volume > 50_000 or position_value > 25_000:
        return "whale"
    elif total_volume > 10_000 or position_value > 5_000:
        return "large_trader"
    else:
        return "active"


def collect_whale_positions(
    wallet_addresses: list[str],
    snapshot_timestamp: Optional[datetime] = None,
    dry_run: bool = False,
) -> dict:
    """Collect current positions for specified whale addresses.
    
    Args:
        wallet_addresses: List of wallet addresses to track
        snapshot_timestamp: Timestamp for snapshot (defaults to now)
        dry_run: If True, don't write to database
        
    Returns:
        Dictionary with collection statistics
    """
    if not wallet_addresses:
        logger.warning("No whale addresses provided")
        return {"error": "No addresses provided"}
    
    snapshot_timestamp = snapshot_timestamp or datetime.now(timezone.utc)
    data_client = DataClient()
    
    # Connect to database
    db_path = Path(__file__).parent.parent / "polytrader.db"
    engine = create_engine(f"sqlite:///{db_path}")
    
    stats = {
        "snapshot_timestamp": snapshot_timestamp.isoformat(),
        "addresses_tracked": 0,
        "positions_collected": 0,
        "total_position_value": 0.0,
        "errors": 0,
    }
    
    for address in wallet_addresses:
        try:
            logger.info(f"Fetching positions for {address[:10]}...")
            
            # Fetch user positions
            positions = data_client.get_user_positions(
                user=address,
                size_threshold=1.0,  # Minimum $1 position
                limit=500,
            )
            
            if not positions:
                logger.info(f"No positions found for {address[:10]}")
                continue
            
            stats["addresses_tracked"] += 1
            
            # Calculate total metrics for trader classification
            total_volume = 0.0
            total_position_value = 0.0
            total_pnl = 0.0
            
            for pos in positions:
                # Extract position data
                market_id = pos.get("conditionId", "")
                # For outcome_id, we need to map from asset/outcome data
                # The API returns asset ID but we need outcome ID for our schema
                # This is a simplification - in production, map asset to outcome
                outcome_id = pos.get("asset", "")[:66]  # Use asset as proxy for outcome
                
                shares = float(pos.get("size", 0))
                entry_price = float(pos.get("avgPrice", 0))
                current_price = float(pos.get("curPrice", 0))
                position_value = float(pos.get("currentValue", 0))
                unrealized_pnl = float(pos.get("cashPnl", 0))
                
                total_volume += float(pos.get("initialValue", 0))
                total_position_value += position_value
                total_pnl += unrealized_pnl
                
                # Classify trader
                trader_tier = classify_trader_tier(total_volume, position_value, total_pnl)
                
                # Store snapshot
                if not dry_run:
                    snapshot_id = str(uuid.uuid4())
                    
                    with engine.begin() as conn:
                        conn.execute(
                            text("""
                                INSERT OR REPLACE INTO whale_position_snapshots
                                (id, snapshot_timestamp, trader_address, market_id, outcome_id,
                                 shares, entry_price, current_price, position_value_usd, 
                                 unrealized_pnl, trader_tier, market_title, outcome_title, created_at)
                                VALUES
                                (:id, :snapshot_timestamp, :trader_address, :market_id, :outcome_id,
                                 :shares, :entry_price, :current_price, :position_value_usd,
                                 :unrealized_pnl, :trader_tier, :market_title, :outcome_title, :created_at)
                            """),
                            {
                                "id": snapshot_id,
                                "snapshot_timestamp": snapshot_timestamp,
                                "trader_address": address,
                                "market_id": market_id,
                                "outcome_id": outcome_id,
                                "shares": shares,
                                "entry_price": entry_price,
                                "current_price": current_price,
                                "position_value_usd": position_value,
                                "unrealized_pnl": unrealized_pnl,
                                "trader_tier": trader_tier,
                                "market_title": pos.get("title", ""),
                                "outcome_title": pos.get("outcome", ""),
                                "created_at": datetime.now(timezone.utc),
                            }
                        )
                
                stats["positions_collected"] += 1
                stats["total_position_value"] += position_value
            
            # Update or create trader profile
            if not dry_run and total_volume > 0:
                with engine.begin() as conn:
                    # Check if profile exists
                    result = conn.execute(
                        text("SELECT id FROM trader_profiles WHERE trader_id = :trader_id"),
                        {"trader_id": address}
                    )
                    exists = result.fetchone()
                    
                    if exists:
                        # Update existing profile
                        conn.execute(
                            text("""
                                UPDATE trader_profiles
                                SET total_volume_traded = :volume,
                                    total_pnl = :total_pnl,
                                    total_trades = total_trades + :new_trades,
                                    avg_position_size = :avg_position_size,
                                    trader_tier = :tier,
                                    last_trade_date = :last_trade,
                                    updated_at = :updated_at,
                                    api_last_updated = :api_updated
                                WHERE trader_id = :trader_id
                            """),
                            {
                                "volume": total_volume,
                                "total_pnl": total_pnl,
                                "new_trades": len(positions),
                                "avg_position_size": total_position_value / len(positions) if positions else 0,
                                "tier": classify_trader_tier(total_volume, total_position_value, total_pnl),
                                "last_trade": snapshot_timestamp,
                                "updated_at": datetime.now(timezone.utc),
                                "api_updated": datetime.now(timezone.utc),
                                "trader_id": address,
                            }
                        )
                    else:
                        # Create new profile
                        conn.execute(
                            text("""
                                INSERT INTO trader_profiles
                                (trader_id, total_volume_traded, total_pnl, total_trades, 
                                 avg_position_size, trader_tier, first_trade_date, last_trade_date, 
                                 created_at, updated_at, api_last_updated)
                                VALUES
                                (:trader_id, :volume, :total_pnl, :total_trades, :avg_position_size,
                                 :tier, :first_trade, :last_trade, :created_at, :updated_at, :api_updated)
                            """),
                            {
                                "trader_id": address,
                                "volume": total_volume,
                                "total_pnl": total_pnl,
                                "total_trades": len(positions),
                                "avg_position_size": total_position_value / len(positions) if positions else 0,
                                "tier": classify_trader_tier(total_volume, total_position_value, total_pnl),
                                "first_trade": snapshot_timestamp,
                                "last_trade": snapshot_timestamp,
                                "created_at": datetime.now(timezone.utc),
                                "updated_at": datetime.now(timezone.utc),
                                "api_updated": datetime.now(timezone.utc),
                            }
                        )
            
            # NEW: Update trader_market_activity table
            if not dry_run and positions:
                # Group positions by market
                market_positions = {}
                for pos in positions:
                    market_id = pos.get("conditionId", "")
                    if market_id not in market_positions:
                        market_positions[market_id] = []
                    market_positions[market_id].append(pos)
                
                # Store activity for each market
                for market_id, market_positions_list in market_positions.items():
                    market_volume = sum(float(p.get("initialValue", 0)) for p in market_positions_list)
                    avg_position_value = sum(float(p.get("currentValue", 0)) for p in market_positions_list) / len(market_positions_list)
                    
                    with engine.begin() as conn:
                        conn.execute(
                            text("""
                                INSERT INTO trader_market_activity
                                (trader_id, market_id, position_count, total_volume, 
                                 avg_position_value, last_activity, created_at, updated_at)
                                VALUES
                                (:trader_id, :market_id, :position_count, :total_volume,
                                 :avg_position_value, :last_activity, :created_at, :updated_at)
                                ON CONFLICT (trader_id, market_id) 
                                DO UPDATE SET
                                    position_count = EXCLUDED.position_count,
                                    total_volume = EXCLUDED.total_volume,
                                    avg_position_value = EXCLUDED.avg_position_value,
                                    last_activity = EXCLUDED.last_activity,
                                    updated_at = EXCLUDED.updated_at
                            """),
                            {
                                "trader_id": address,
                                "market_id": market_id,
                                "position_count": len(market_positions_list),
                                "total_volume": market_volume,
                                "avg_position_value": avg_position_value,
                                "last_activity": snapshot_timestamp,
                                "created_at": datetime.now(timezone.utc),
                                "updated_at": datetime.now(timezone.utc),
                            }
                        )
            
            logger.info(
                f"Collected {len(positions)} positions for {address[:10]}, "
                f"total value: ${total_position_value:,.2f}, tier: {trader_tier}"
            )
            
        except DataError as e:
            logger.error(f"Failed to fetch positions for {address[:10]}: {e}")
            stats["errors"] += 1
        except Exception as e:
            logger.error(f"Unexpected error for {address[:10]}: {e}", exc_info=True)
            stats["errors"] += 1
    
    engine.dispose()
    return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Collect whale trader positions")
    parser.add_argument(
        "--addresses",
        nargs="+",
        help="Wallet addresses to track (space-separated)",
    )
    parser.add_argument(
        "--addresses-file",
        type=str,
        help="Path to file containing wallet addresses (one per line)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run - don't write to database",
    )
    parser.add_argument(
        "--historical",
        action="store_true",
        help="Historical mode - collect data over time range",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days to collect (for historical mode)",
    )
    
    args = parser.parse_args()
    
    # Collect addresses from arguments or file
    addresses = args.addresses or []
    if args.addresses_file:
        with open(args.addresses_file) as f:
            file_addresses = [line.strip() for line in f if line.strip() and not line.startswith("#")]
            addresses.extend(file_addresses)
    
    # If no addresses provided, use defaults (which may be empty)
    if not addresses:
        addresses = DEFAULT_WHALE_ADDRESSES
    
    if not addresses:
        logger.error(
            "No whale addresses provided. Please specify addresses via:\n"
            "  --addresses 0x123... 0x456...\n"
            "  --addresses-file path/to/addresses.txt\n"
            "\nOr configure DEFAULT_WHALE_ADDRESSES in this script.\n"
            "\nNote: Polymarket does not provide public leaderboards. Whale addresses must be:\n"
            "  - Manually curated from community sources\n"
            "  - Obtained from on-chain analysis\n"
            "  - Provided by third-party analytics services"
        )
        sys.exit(1)
    
    logger.info(f"Starting whale position collection for {len(addresses)} addresses")
    logger.info(f"Dry run: {args.dry_run}")
    
    if args.historical:
        logger.warning("Historical mode not yet implemented - collecting current snapshot only")
    
    # Collect positions
    stats = collect_whale_positions(
        wallet_addresses=addresses,
        dry_run=args.dry_run,
    )
    
    # Print summary
    print("\n" + "="*70)
    print("WHALE POSITION COLLECTION SUMMARY")
    print("="*70)
    print(f"Snapshot timestamp: {stats.get('snapshot_timestamp', 'N/A')}")
    print(f"Addresses tracked:  {stats.get('addresses_tracked', 0)}")
    print(f"Positions collected: {stats.get('positions_collected', 0)}")
    print(f"Total position value: ${stats.get('total_position_value', 0):,.2f}")
    print(f"Errors: {stats.get('errors', 0)}")
    print("="*70)
    
    if stats.get("errors", 0) > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
