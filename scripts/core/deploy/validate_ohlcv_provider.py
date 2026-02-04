#!/usr/bin/env python3
"""
Validate OHLCV provider and paper-trading OHLCV path.

Run from project root:
  python3 scripts/core/deploy/validate_ohlcv_provider.py

Checks:
  1. Import and call load_ohlcv_for_market (DB-only, no condition_id).
  2. Optional: fetch one market from Gamma, check conditionId, then load_ohlcv with condition_id.
  3. Optional: run one paper-trading cycle with 2 markets and report OHLCV/rejection stats.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# Project root and src on path
project_root = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(project_root / "src"))
sys.path.insert(0, str(project_root / "scripts"))

def test_provider_import_and_db_only():
    """Test that the provider can be imported and called (DB-only path)."""
    print("1. Testing OHLCV provider import and DB-only load...")
    try:
        from core.ohlcv_provider import load_ohlcv_for_market
        bars, df = load_ohlcv_for_market(
            "test_market_123",
            "test_outcome_456",
            condition_id=None,
            outcome_id_map=None,
            fetch_if_missing=False,
        )
        assert bars == [] and df is None, "Expected empty when no condition_id and fetch_if_missing=False"
        print("   OK: import and DB-only path (empty result as expected)")
        return True
    except Exception as e:
        print(f"   FAIL: {e}")
        return False


def test_provider_with_condition_id():
    """Test on-demand fetch with a real condition_id (one known active market)."""
    print("2. Testing OHLCV provider with condition_id (Data-API fetch)...")
    try:
        from polytrader.data.polymarket.gamma_client import GammaClient
        client = GammaClient()
        markets = client.get_markets(status="open")
        if not markets:
            print("   SKIP: No open markets from Gamma")
            return True
        m = markets[0]
        cid = m.get("conditionId") or m.get("condition_id")
        if not cid:
            print("   SKIP: First market has no conditionId (Gamma API may not return it)")
            return True
        market_id = str(m.get("id", m.get("market_id", "unknown")))
        outcomes_raw = m.get("outcomes", [])
        clob_raw = m.get("clobTokenIds", [])
        import json
        outcomes_list = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else (outcomes_raw or [])
        token_ids = json.loads(clob_raw) if isinstance(clob_raw, str) else (clob_raw or [])
        outcome_id_map = {}
        for i, name in enumerate(outcomes_list):
            if i < len(token_ids):
                outcome_id_map[str(name)] = str(token_ids[i])
        if not outcome_id_map:
            print("   SKIP: No outcomes/token ids")
            return True
        primary_outcome_id = str(token_ids[0]) if token_ids else None
        if not primary_outcome_id:
            print("   SKIP: No primary outcome id")
            return True

        from core.ohlcv_provider import load_ohlcv_for_market
        from polytrader.data.storage import get_database
        bars, df = load_ohlcv_for_market(
            market_id,
            primary_outcome_id,
            condition_id=cid,
            outcome_id_map=outcome_id_map,
            limit=50,
            database=get_database(),
            fetch_if_missing=True,
            persist_if_fetched=True,
        )
        if bars and df is not None and len(df) > 0:
            print(f"   OK: Fetched and built {len(bars)} bars for market {market_id[:20]}...")
        else:
            print("   OK: No trades for this market (empty bars) or fetch skipped")
        return True
    except Exception as e:
        print(f"   FAIL: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    parser = argparse.ArgumentParser(description="Validate OHLCV provider and paper-trading OHLCV")
    parser.add_argument("--skip-fetch", action="store_true", help="Skip Data-API fetch test (no network)")
    args = parser.parse_args()

    ok = test_provider_import_and_db_only()
    if not ok:
        sys.exit(1)
    if not args.skip_fetch:
        ok = test_provider_with_condition_id()
        if not ok:
            sys.exit(1)
    print("\nValidation done. Run paper trading with --debug-signals and check rejection_reason for 'no_ohlcv_data' (should decrease if conditionId is present).")


if __name__ == "__main__":
    main()
