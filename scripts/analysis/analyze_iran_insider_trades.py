#!/usr/bin/env python3
"""
Analyze Iran-related Polymarket trades for insider trading patterns.

Queries the Goldsky subgraph for all trades on Iran-related markets around
the US-Israeli strikes on Iran (Feb 28, 2026 ~06:15 UTC). Identifies fresh
wallets, scores them using the same logic as the live detection system, and
reports which traders would have been flagged.

Known insiders (from public reporting):
- "Bubblemaps Six": 6 coordinated fresh wallets, bought Yes at ~$0.108, ~$1M profit
- "Magamyman": First trade 71 min before news, $553K profit on Khamenei market

Usage:
    python scripts/analysis/analyze_iran_insider_trades.py
    python scripts/analysis/analyze_iran_insider_trades.py --min-volume 1000
    python scripts/analysis/analyze_iran_insider_trades.py --output reports/analysis/iran_insiders.json
"""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parents[2]))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient

setup_logging()
logger = get_logger(__name__)

# ============================================================================
# Constants
# ============================================================================

# Iran strike event: Feb 28, 2026 ~06:15 UTC
STRIKE_TIME = datetime(2026, 2, 28, 6, 15, tzinfo=timezone.utc)

# Analysis window: 48h before to 6h after strikes
WINDOW_START = datetime(2026, 2, 26, 0, 0, tzinfo=timezone.utc)
WINDOW_END = datetime(2026, 2, 28, 12, 0, tzinfo=timezone.utc)

# Iran-related markets with CTF token IDs (from CLOB API)
# Token IDs are 77-char integers used by the subgraph as makerAssetId/takerAssetId
IRAN_MARKETS = {
    "US strikes Iran by Feb 28": {
        "condition_id": "0x3488f31e6449f9803f99a8b5dd232c7ad883637f1c86e6953305a2ef19c77f20",
        "yes_token": "110790003121442365126855864076707686014650523258783405996925622264696084778807",
        "no_token": "10832696757358093775468120009000761778513405247768868107262967513475277652998",
    },
    "Khamenei out by Feb 28": {
        "condition_id": "0xd4bbf7f6707c67beb736135ad32a41f6db41f8ae52d3ac4919650de9eeb94ed8",
        "yes_token": "39317885422026394259056328144566743331998444273202427934141325790266108570112",
        "no_token": "37975265083682450969967223199653164268542375291978582835346444673615244164455",
    },
    "Khamenei out by Mar 31": {
        "condition_id": "0x70909f0ba8256a89c301da58812ae47203df54957a07c7f8b10235e877ad63c2",
        "yes_token": "70771354585365381988139008309072205730081182435161568795508496003376222185889",
        "no_token": "46746822541461330721074821991383617225657173789584499857683753079229786702095",
    },
}

# Suspicion scoring weights (matching FreshWalletAlerter)
WEIGHTS = {
    "trade_size": 0.30,
    "wallet_age": 0.25,
    "market_liquidity": 0.20,
    "category_specialty": 0.15,
    "timing": 0.10,
}

LARGE_TRADE_USD = Decimal("500")
VERY_LARGE_TRADE_USD = Decimal("2000")


# ============================================================================
# Data Models
# ============================================================================


@dataclass
class TradeRecord:
    """A single trade on an Iran market."""

    tx_hash: str
    timestamp: datetime
    maker: str
    taker: str
    maker_asset_id: str
    taker_asset_id: str
    maker_amount: Decimal  # USD (after /1e6)
    taker_amount: Decimal  # USD (after /1e6)
    side: str  # BUY or SELL (maker perspective)
    size_usd: Decimal
    price: Decimal
    token_id: str  # The CTF token traded
    market_label: str  # Human-readable market name


@dataclass
class WalletProfile:
    """Aggregated profile for a wallet trading Iran markets."""

    address: str
    trades: list[TradeRecord] = field(default_factory=list)
    total_volume_usd: Decimal = Decimal("0")
    trade_count: int = 0
    first_trade_time: Optional[datetime] = None
    last_trade_time: Optional[datetime] = None
    is_fresh_wallet: Optional[bool] = None  # No prior Polymarket history
    earliest_known_trade: Optional[datetime] = None  # Across all markets
    markets_traded: set = field(default_factory=set)
    buy_volume: Decimal = Decimal("0")
    sell_volume: Decimal = Decimal("0")
    suspicion_score: float = 0.0
    suspicion_factors: list[str] = field(default_factory=list)
    hours_before_strike: Optional[float] = None


# ============================================================================
# Suspicion Scoring (replicates FreshWalletAlerter logic)
# ============================================================================


def score_trade_size(trade_size: Decimal) -> float:
    """Score based on trade size. Matches FreshWalletAlerter._calculate_trade_size_score."""
    if trade_size >= VERY_LARGE_TRADE_USD * 2:
        return 1.0  # $4k+
    elif trade_size >= VERY_LARGE_TRADE_USD:
        return 0.85  # $2k-$4k
    elif trade_size >= LARGE_TRADE_USD * 2:
        return 0.7  # $1k-$2k
    elif trade_size >= LARGE_TRADE_USD:
        return 0.5  # $500-$1k
    else:
        return 0.3  # < $500


def score_wallet_age(age_hours: float) -> float:
    """Score based on wallet age. Matches FreshWalletAlerter logic."""
    if age_hours < 24:
        return 1.0
    elif age_hours < 72:
        return 0.9
    elif age_hours < 168:
        return 0.7
    elif age_hours < 336:
        return 0.5
    else:
        return 0.3


def score_timing(trade_time: datetime, event_time: datetime) -> float:
    """Score based on proximity to the event."""
    hours_before = (event_time - trade_time).total_seconds() / 3600
    if hours_before < 0:
        return 0.1  # After the event
    elif hours_before < 2:
        return 1.0  # Within 2h of event
    elif hours_before < 6:
        return 0.85
    elif hours_before < 12:
        return 0.7
    elif hours_before < 24:
        return 0.5
    elif hours_before < 48:
        return 0.3
    else:
        return 0.1


def calculate_suspicion(
    largest_trade_usd: Decimal,
    wallet_age_hours: float,
    trade_time: datetime,
    is_fresh: bool,
) -> tuple[float, list[str]]:
    """Calculate overall suspicion score. Returns (score, factors)."""
    factors = []
    scores = {}

    # Trade size
    ts = score_trade_size(largest_trade_usd)
    scores["trade_size"] = ts
    if largest_trade_usd >= VERY_LARGE_TRADE_USD:
        factors.append(f"Very large trade: ${float(largest_trade_usd):,.0f}")
    elif largest_trade_usd >= LARGE_TRADE_USD:
        factors.append(f"Large trade: ${float(largest_trade_usd):,.0f}")

    # Wallet age
    wa = score_wallet_age(wallet_age_hours)
    scores["wallet_age"] = wa
    if is_fresh:
        factors.append("Brand new wallet (no prior Polymarket history)")
    elif wallet_age_hours < 72:
        factors.append(f"Very fresh wallet ({wallet_age_hours:.0f}h old)")
    elif wallet_age_hours < 168:
        factors.append(f"Fresh wallet ({wallet_age_hours:.0f}h old)")

    # Market liquidity — Iran markets are very liquid, low score
    scores["market_liquidity"] = 0.3
    # Category specialty — single-event bet = high specialty
    scores["category_specialty"] = 0.7 if is_fresh else 0.4
    if is_fresh:
        factors.append("Single-category specialist (Iran events only)")

    # Timing
    tm = score_timing(trade_time, STRIKE_TIME)
    scores["timing"] = tm
    hours_before = (STRIKE_TIME - trade_time).total_seconds() / 3600
    if 0 < hours_before < 24:
        factors.append(f"Trade {hours_before:.1f}h before strikes")

    total = sum(scores[k] * WEIGHTS[k] for k in WEIGHTS)
    return min(total, 1.0), factors


# ============================================================================
# Subgraph Queries
# ============================================================================


def get_token_ids() -> dict[str, list[tuple[str, str]]]:
    """Get CTF token IDs for Iran markets.

    Returns: {market_label: [(token_id, "Yes"), (token_id, "No")]}
    """
    token_map = {}
    for label, info in IRAN_MARKETS.items():
        token_map[label] = [
            (info["yes_token"], "Yes"),
            (info["no_token"], "No"),
        ]
        print(f"  {label}: Yes={info['yes_token'][:20]}..., No={info['no_token'][:20]}...")
    return token_map


async def fetch_trades_for_token(
    client: PolymarketSubgraphClient,
    token_id: str,
    market_label: str,
    since: datetime,
    until: datetime,
) -> list[TradeRecord]:
    """Fetch all OrderFilledEvents for a token in the time window, with pagination."""
    all_trades = []
    skip = 0
    page_size = 1000

    while True:
        events = await client.query_order_filled_events(
            token_id=token_id,
            since=since,
            until=until,
            limit=page_size,
            skip=skip,
        )

        for e in events:
            maker_asset = e.maker_asset_id
            taker_asset = e.taker_asset_id
            is_sell = maker_asset != "0"

            # Raw amounts are in wei (1e6 = $1 USDC, 1e6 = 1 CTF token)
            maker_raw = e.maker_amount_filled
            taker_raw = e.taker_amount_filled

            if is_sell:
                # Maker provides tokens, taker provides USDC
                tokens = maker_raw / Decimal(1_000_000)
                usd_value = taker_raw / Decimal(1_000_000)
                price = usd_value / tokens if tokens > 0 else Decimal(0)
            else:
                # Maker provides USDC, taker provides tokens
                usd_value = maker_raw / Decimal(1_000_000)
                tokens = taker_raw / Decimal(1_000_000)
                price = usd_value / tokens if tokens > 0 else Decimal(0)

            trade = TradeRecord(
                tx_hash=e.transaction_hash,
                timestamp=e.timestamp,
                maker=e.maker.lower(),
                taker=e.taker.lower(),
                maker_asset_id=maker_asset,
                taker_asset_id=taker_asset,
                maker_amount=maker_raw / Decimal(1_000_000),
                taker_amount=taker_raw / Decimal(1_000_000),
                side="SELL" if is_sell else "BUY",
                size_usd=usd_value,
                price=price,
                token_id=token_id,
                market_label=market_label,
            )
            all_trades.append(trade)

        if len(events) < page_size:
            break
        skip += page_size
        await asyncio.sleep(0.3)

    return all_trades


async def check_wallet_freshness(
    client: PolymarketSubgraphClient,
    address: str,
    before: datetime,
) -> tuple[bool, Optional[datetime]]:
    """Check if a wallet has any Polymarket trades before the given time.

    Returns: (is_fresh, earliest_known_trade_time)
    """
    # Query earliest trades for this address (ascending order)
    # We use a raw query since query_trades_by_address doesn't support 'until'
    where_str = f'maker: "{address.lower()}", timestamp_lt: {int(before.timestamp())}'
    query = f"""
    {{
      orderFilledEvents(
        where: {{{where_str}}}
        orderBy: timestamp
        orderDirection: asc
        first: 1
      ) {{
        timestamp
      }}
    }}
    """
    try:
        data = await client._query(query, subgraph_type="orders")
        events = data.get("orderFilledEvents", [])
        if events:
            earliest = datetime.fromtimestamp(int(events[0]["timestamp"]), tz=timezone.utc)
            return False, earliest  # Not fresh — has prior history
        else:
            return True, None  # Fresh wallet
    except Exception as e:
        logger.debug("freshness_check_failed", address=address[:10], error=str(e))
        return True, None  # Assume fresh on error (conservative)


# ============================================================================
# Main Analysis
# ============================================================================


async def run_analysis(
    min_volume: float = 500,
    check_freshness: bool = True,
    output_path: Optional[str] = None,
    max_freshness_checks: int = 200,
):
    """Run the full Iran insider trade analysis."""

    print("\n" + "=" * 74)
    print("  IRAN INSIDER TRADE ANALYSIS")
    print("  US-Israeli strikes on Iran — Feb 28, 2026 ~06:15 UTC")
    print("=" * 74)
    print(f"  Window:     {WINDOW_START.strftime('%Y-%m-%d %H:%M UTC')} → {WINDOW_END.strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  Markets:    {len(IRAN_MARKETS)}")
    print(f"  Min volume: ${min_volume:,.0f}")
    print("=" * 74)

    # Step 1: Get token IDs
    print("\n[1/5] Loading token IDs...")
    token_map = get_token_ids()

    # Step 2: Fetch all trades from subgraph
    print(f"\n[2/5] Fetching trades from Goldsky subgraph...")
    client = PolymarketSubgraphClient()

    all_trades: list[TradeRecord] = []
    for market_label, tokens in token_map.items():
        for tid, outcome_name in tokens:
            print(f"  Querying {market_label} [{outcome_name}] token {tid[:20]}...")
            trades = await fetch_trades_for_token(
                client, tid, f"{market_label} [{outcome_name}]", WINDOW_START, WINDOW_END,
            )
            print(f"    → {len(trades)} trades")
            all_trades.extend(trades)
            await asyncio.sleep(0.3)

    print(f"\n  Total trades fetched: {len(all_trades)}")

    # Step 3: Group by wallet address
    print(f"\n[3/5] Grouping by wallet address...")
    wallets: dict[str, WalletProfile] = {}

    for trade in all_trades:
        # Both maker and taker are participants
        for addr in [trade.maker, trade.taker]:
            if addr not in wallets:
                wallets[addr] = WalletProfile(address=addr)

            w = wallets[addr]
            w.trades.append(trade)
            w.total_volume_usd += trade.size_usd
            w.trade_count += 1
            w.markets_traded.add(trade.market_label)

            if addr == trade.maker:
                if trade.side == "BUY":
                    w.buy_volume += trade.size_usd
                else:
                    w.sell_volume += trade.size_usd
            else:
                # Taker is on the opposite side
                if trade.side == "BUY":
                    w.sell_volume += trade.size_usd
                else:
                    w.buy_volume += trade.size_usd

            if w.first_trade_time is None or trade.timestamp < w.first_trade_time:
                w.first_trade_time = trade.timestamp
            if w.last_trade_time is None or trade.timestamp > w.last_trade_time:
                w.last_trade_time = trade.timestamp

    # Filter by minimum volume
    significant_wallets = {
        addr: w for addr, w in wallets.items()
        if float(w.total_volume_usd) >= min_volume
    }

    print(f"  Unique wallets: {len(wallets)}")
    print(f"  Significant (>=${min_volume}): {len(significant_wallets)}")

    # Step 4: Check wallet freshness
    if check_freshness and significant_wallets:
        print(f"\n[4/5] Checking wallet freshness ({min(len(significant_wallets), max_freshness_checks)} wallets)...")

        # Sort by volume descending, check the largest traders first
        sorted_addrs = sorted(
            significant_wallets.keys(),
            key=lambda a: float(significant_wallets[a].total_volume_usd),
            reverse=True,
        )

        checked = 0
        fresh_count = 0
        for addr in sorted_addrs[:max_freshness_checks]:
            w = significant_wallets[addr]
            is_fresh, earliest = await check_wallet_freshness(client, addr, WINDOW_START)
            w.is_fresh_wallet = is_fresh
            w.earliest_known_trade = earliest

            if is_fresh:
                fresh_count += 1

            checked += 1
            if checked % 25 == 0:
                print(f"    Checked {checked}/{min(len(sorted_addrs), max_freshness_checks)} "
                      f"({fresh_count} fresh so far)")
            await asyncio.sleep(0.3)

        print(f"  Fresh wallets found: {fresh_count} / {checked} checked")
    else:
        print("\n[4/5] Skipping freshness check")

    # Step 5: Score and report
    print(f"\n[5/5] Scoring wallets...")

    for w in significant_wallets.values():
        # Calculate hours before strike
        if w.first_trade_time and w.first_trade_time < STRIKE_TIME:
            w.hours_before_strike = (STRIKE_TIME - w.first_trade_time).total_seconds() / 3600

        # Wallet age: hours between earliest known trade and first Iran trade
        if w.is_fresh_wallet:
            wallet_age_hours = 0.0
        elif w.earliest_known_trade:
            wallet_age_hours = (w.first_trade_time - w.earliest_known_trade).total_seconds() / 3600
        else:
            wallet_age_hours = 999.0  # Unknown, assume old

        largest_trade = max(t.size_usd for t in w.trades)

        score, factors = calculate_suspicion(
            largest_trade_usd=largest_trade,
            wallet_age_hours=wallet_age_hours,
            trade_time=w.first_trade_time or WINDOW_START,
            is_fresh=bool(w.is_fresh_wallet),
        )
        w.suspicion_score = score
        w.suspicion_factors = factors

    # Sort by suspicion score
    scored_wallets = sorted(
        significant_wallets.values(),
        key=lambda w: w.suspicion_score,
        reverse=True,
    )

    # ========================================================================
    # Report
    # ========================================================================

    print("\n" + "=" * 74)
    print("  RESULTS")
    print("=" * 74)

    # Fresh wallets section
    fresh_wallets = [w for w in scored_wallets if w.is_fresh_wallet]
    flagged_fresh = [w for w in fresh_wallets if w.suspicion_score >= 0.55]

    print(f"\n--- FRESH WALLETS ({len(fresh_wallets)} found) ---")
    if fresh_wallets:
        for i, w in enumerate(sorted(fresh_wallets, key=lambda x: x.suspicion_score, reverse=True), 1):
            flag = " *** FLAGGED ***" if w.suspicion_score >= 0.55 else ""
            print(f"\n  {i}. {w.address}{flag}")
            print(f"     First trade: {w.first_trade_time.strftime('%Y-%m-%d %H:%M UTC') if w.first_trade_time else 'N/A'}"
                  f" ({w.hours_before_strike:.1f}h before strikes)" if w.hours_before_strike else "")
            print(f"     Volume: ${float(w.total_volume_usd):,.0f} across {w.trade_count} trades")
            print(f"     Buy/Sell: ${float(w.buy_volume):,.0f} / ${float(w.sell_volume):,.0f}")
            print(f"     Markets: {', '.join(list(w.markets_traded)[:2])}")
            print(f"     Suspicion: {w.suspicion_score:.2f}")
            print(f"     Factors: {'; '.join(w.suspicion_factors)}")
    else:
        print("  None found.")

    # All high-suspicion wallets
    high_suspicion = [w for w in scored_wallets if w.suspicion_score >= 0.55]
    print(f"\n--- ALL HIGH-SUSPICION WALLETS (score >= 0.55): {len(high_suspicion)} ---")
    for i, w in enumerate(high_suspicion[:30], 1):
        fresh_tag = " [FRESH]" if w.is_fresh_wallet else ""
        print(f"  {i}. {w.address[:16]}...{fresh_tag}")
        print(f"     Score: {w.suspicion_score:.2f} | Vol: ${float(w.total_volume_usd):,.0f} "
              f"| Trades: {w.trade_count}"
              f" | {w.hours_before_strike:.1f}h before" if w.hours_before_strike else "")

    # Top traders by volume
    by_volume = sorted(significant_wallets.values(), key=lambda w: float(w.total_volume_usd), reverse=True)
    print(f"\n--- TOP 20 TRADERS BY VOLUME ---")
    for i, w in enumerate(by_volume[:20], 1):
        fresh_tag = " [FRESH]" if w.is_fresh_wallet else ""
        age_tag = ""
        if w.earliest_known_trade:
            age_days = (w.first_trade_time - w.earliest_known_trade).total_seconds() / 86400
            age_tag = f" | Age: {age_days:.0f}d"
        print(f"  {i}. {w.address[:16]}...{fresh_tag}")
        print(f"     Vol: ${float(w.total_volume_usd):,.0f} | Trades: {w.trade_count} "
              f"| Score: {w.suspicion_score:.2f}{age_tag}")

    # Summary
    print(f"\n{'=' * 74}")
    print(f"  SUMMARY")
    print(f"{'=' * 74}")
    print(f"  Total trades in window:         {len(all_trades)}")
    print(f"  Unique wallets:                 {len(wallets)}")
    print(f"  Significant (>=${min_volume}):     {len(significant_wallets)}")
    print(f"  Fresh wallets:                  {len(fresh_wallets)}")
    print(f"  Flagged (suspicion >= 0.55):     {len(high_suspicion)}")
    print(f"  Fresh + flagged:                {len(flagged_fresh)}")
    print(f"{'=' * 74}")

    # Save JSON report
    if output_path:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "event": "US-Israeli strikes on Iran",
            "event_time": STRIKE_TIME.isoformat(),
            "window_start": WINDOW_START.isoformat(),
            "window_end": WINDOW_END.isoformat(),
            "markets": IRAN_MARKETS,
            "total_trades": len(all_trades),
            "unique_wallets": len(wallets),
            "significant_wallets": len(significant_wallets),
            "fresh_wallets": len(fresh_wallets),
            "flagged_wallets": len(high_suspicion),
            "wallets": [
                {
                    "address": w.address,
                    "total_volume_usd": float(w.total_volume_usd),
                    "trade_count": w.trade_count,
                    "buy_volume": float(w.buy_volume),
                    "sell_volume": float(w.sell_volume),
                    "first_trade": w.first_trade_time.isoformat() if w.first_trade_time else None,
                    "hours_before_strike": w.hours_before_strike,
                    "is_fresh_wallet": w.is_fresh_wallet,
                    "suspicion_score": w.suspicion_score,
                    "suspicion_factors": w.suspicion_factors,
                    "markets_traded": list(w.markets_traded),
                }
                for w in scored_wallets
            ],
        }
        with open(output_path, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\n  Report saved to: {output_path}")


async def main():
    parser = argparse.ArgumentParser(description="Analyze Iran insider trades")
    parser.add_argument(
        "--min-volume", type=float, default=500,
        help="Minimum USD volume to include a wallet (default: 500)",
    )
    parser.add_argument(
        "--no-freshness", action="store_true",
        help="Skip wallet freshness checks (faster but less info)",
    )
    parser.add_argument(
        "--max-freshness-checks", type=int, default=200,
        help="Max wallets to check for freshness (default: 200)",
    )
    parser.add_argument(
        "--output", type=str, default="reports/analysis/iran_insiders.json",
        help="Output JSON file path",
    )
    args = parser.parse_args()

    await run_analysis(
        min_volume=args.min_volume,
        check_freshness=not args.no_freshness,
        output_path=args.output,
        max_freshness_checks=args.max_freshness_checks,
    )


if __name__ == "__main__":
    asyncio.run(main())
