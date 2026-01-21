#!/usr/bin/env python3
"""
Fetch whale addresses from Polywhaler.com leaderboard.

Polywhaler is a third-party analytics service that tracks Polymarket whale traders
by "smart money score" - a composite metric of their trading performance.

Source: https://www.polywhaler.com/leaderboard

Usage:
    python3 scripts/fetch_polywhaler_leaderboard.py
    
Note: This script may require authentication or API access if Polywhaler provides one.
For now, it provides a template for manual data entry from their public leaderboard.
"""

import os
import sys
from pathlib import Path
from typing import List, Dict, Optional
import json

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.analytics.factors.curated_whales import get_whale_manager, WhaleInfo

logger = get_logger(__name__)


def fetch_polywhaler_leaderboard_manual() -> List[Dict[str, any]]:
    """
    Template for manually entering Polywhaler leaderboard data.
    
    Visit https://www.polywhaler.com/leaderboard and enter the top traders here.
    
    Returns:
        List of whale dictionaries with address and metadata
    """
    # MANUAL ENTRY: Visit Polywhaler and fill this in
    # Replace with actual data from the leaderboard
    
    polywhaler_whales = [
        # Template - replace with actual addresses from Polywhaler
        {
            "address": "0xEXAMPLE_WHALE_ADDRESS_1",  # Replace with real address
            "rank": 1,
            "name": "Polywhaler Rank #1",
            "smart_money_score": None,  # If shown on site
            "total_pnl": None,  # If shown on site
            "win_rate": None,  # If shown on site
            "notes": "Top whale from Polywhaler leaderboard"
        },
        {
            "address": "0xEXAMPLE_WHALE_ADDRESS_2",  # Replace with real address
            "rank": 2,
            "name": "Polywhaler Rank #2",
            "smart_money_score": None,
            "total_pnl": None,
            "win_rate": None,
            "notes": "High-performing whale from Polywhaler"
        },
        # Add more whales from the leaderboard...
    ]
    
    return polywhaler_whales


def fetch_polywhaler_leaderboard_api() -> Optional[List[Dict[str, any]]]:
    """
    Fetch leaderboard data from Polywhaler API (if available).
    
    Note: As of January 2026, Polywhaler may not have a public API.
    Check their documentation or contact them for API access.
    
    Returns:
        List of whale dictionaries if API is available, None otherwise
    """
    # Check if Polywhaler provides an API endpoint
    # This would need to be implemented based on their API documentation
    
    logger.warning(
        "Polywhaler API integration not yet implemented. "
        "Use manual entry via fetch_polywhaler_leaderboard_manual() or "
        "visit https://www.polywhaler.com/leaderboard directly."
    )
    
    return None


def import_polywhaler_whales(whales: List[Dict[str, any]], save_to_file: bool = True) -> int:
    """
    Import whale addresses from Polywhaler into the curated whale system.
    
    Args:
        whales: List of whale dictionaries from Polywhaler
        save_to_file: If True, also save to a JSON file for backup
        
    Returns:
        Number of whales imported
    """
    whale_manager = get_whale_manager()
    imported_count = 0
    
    for whale_data in whales:
        address = whale_data.get("address")
        
        # Skip template/example addresses
        if not address or address.startswith("0xEXAMPLE"):
            logger.warning(f"Skipping template address: {address}")
            continue
        
        # Validate address format (basic check)
        if not address.startswith("0x") or len(address) != 42:
            logger.warning(f"Invalid address format: {address}")
            continue
        
        # Add to whale manager
        try:
            whale_manager.add_whale(
                address=address,
                name=whale_data.get("name", f"Polywhaler Rank #{whale_data.get('rank', '?')}"),
                source="polywhaler.com/leaderboard",
                category="known_whale",
                notable_bets=[],
                estimated_volume=whale_data.get("total_pnl"),
                notes=(
                    f"Polywhaler rank: #{whale_data.get('rank', '?')}. "
                    f"Smart money score: {whale_data.get('smart_money_score', 'N/A')}. "
                    f"{whale_data.get('notes', '')}"
                )
            )
            
            imported_count += 1
            logger.info(f"Imported whale: {address[:10]}... (Rank #{whale_data.get('rank', '?')})")
            
        except Exception as e:
            logger.error(f"Failed to import whale {address}: {e}")
    
    # Optionally save to JSON backup
    if save_to_file:
        output_file = Path(__file__).parent.parent / "config" / "polywhaler_whales.json"
        output_file.parent.mkdir(exist_ok=True)
        
        with open(output_file, "w") as f:
            json.dump(whales, f, indent=2)
        
        logger.info(f"Saved whale data to {output_file}")
    
    return imported_count


def main():
    """Main entry point."""
    print("=" * 80)
    print("🐋 POLYWHALER LEADERBOARD IMPORT")
    print("=" * 80)
    print()
    print("Source: https://www.polywhaler.com/leaderboard")
    print()
    
    # Try API first (will likely fail)
    whales = fetch_polywhaler_leaderboard_api()
    
    # Fall back to manual entry
    if not whales:
        print("⚠️  Polywhaler API not available")
        print("📝 Using manual entry template")
        print()
        print("ACTION REQUIRED:")
        print("1. Visit https://www.polywhaler.com/leaderboard")
        print("2. Edit this script and fill in fetch_polywhaler_leaderboard_manual()")
        print("3. Add top 10-20 whale addresses from the leaderboard")
        print("4. Run this script again")
        print()
        
        whales = fetch_polywhaler_leaderboard_manual()
        
        # Check if user has filled in the template
        if whales and whales[0]["address"].startswith("0xEXAMPLE"):
            print("❌ Template not filled in yet!")
            print()
            print("Please edit fetch_polywhaler_leaderboard_manual() in this script")
            print("and replace the example addresses with real ones from Polywhaler.")
            sys.exit(1)
    
    # Import whales
    if whales:
        print(f"Found {len(whales)} whales from Polywhaler")
        print()
        
        imported = import_polywhaler_whales(whales)
        
        print()
        print("=" * 80)
        print("IMPORT COMPLETE")
        print("=" * 80)
        print(f"Successfully imported: {imported} whales")
        print()
        print("Next steps:")
        print("1. Run: python3 scripts/collect_whale_data.py")
        print("2. Run: python3 scripts/populate_agent04_factors.py")
        print()
    else:
        print("⚠️  No whale data available")
        sys.exit(1)


if __name__ == "__main__":
    main()
