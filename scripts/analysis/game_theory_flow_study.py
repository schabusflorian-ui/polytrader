#!/usr/bin/env python3
"""
Game-Theoretic Flow Asymmetry Study

Validates whether our detection signals (fresh wallet alerts, insider signals)
actually predict market outcomes, and tests flow-based hypotheses about
information asymmetry in Polymarket trade data.

Five hypotheses:
  H1: Fresh Wallet Signal Validation — do high-suspicion alerts predict winners?
  H2: Smart Entry Timing — do quality traders enter markets before retail?
  H3: Trade Size Information Content — do larger trades carry more signal?
  H4: Multi-Trader Consensus — does agreement among smart traders amplify signal?
  H5: Flow Direction Persistence — does early flow predict late flow?

Usage:
    python scripts/analysis/game_theory_flow_study.py
    python scripts/analysis/game_theory_flow_study.py --output reports/analysis/game_theory_flow_study.json
"""

import argparse
import json
import sys
import time as _time
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parents[2]))

import logging
import os

# Suppress SQLAlchemy echo noise
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)

from contextlib import contextmanager
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

logger = logging.getLogger(__name__)


@contextmanager
def get_session():
    """Create a lean DB session with pool_size=1 to avoid connection exhaustion."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        # Fallback to polytrader database module
        sys.path.insert(0, str(Path(__file__).parents[2]))
        from polytrader.data.storage import get_database
        db = get_database()
        if hasattr(db, '_sync_engine') and db._sync_engine is not None:
            db._sync_engine.echo = False
        with db.session() as session:
            yield session
        return

    engine = create_engine(
        url,
        pool_size=1,
        max_overflow=0,
        pool_recycle=280,
        pool_pre_ping=True,
        echo=False,
        connect_args={
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
            "connect_timeout": 10,
            "options": "-c statement_timeout=300000",  # 300s global fallback
        },
    )
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()


# ============================================================================
# Constants
# ============================================================================

# Suspicion score buckets for H1
SUSPICION_BUCKETS = [
    ("low", 0.0, 0.5),
    ("medium", 0.5, 0.7),
    ("high", 0.7, 0.9),
    ("very_high", 0.9, 1.01),
]

# Trade size buckets for H3 (USD)
SIZE_BUCKETS = [
    ("small", 0, 100),
    ("medium", 100, 1_000),
    ("large", 1_000, 10_000),
    ("whale", 10_000, float("inf")),
]

# Minimum wallet_trades per outcome for H5
MIN_TRADES_FOR_FLOW = 20

# Smart trader thresholds for H2/H4
SMART_WIN_RATE_THRESHOLD = 0.55
SMART_TIERS = {"whale", "profitable"}

# Decision gate thresholds
H1_MIN_WIN_RATE = 0.58
H1_MIN_SAMPLE = 30
H2_MIN_WIN_RATE = 0.58
H2_MIN_TIME_ADVANTAGE_HOURS = 4.0
H2_MIN_SAMPLE = 30
H3_MIN_WIN_RATE = 0.58
H4_MIN_WIN_RATE = 0.62
H4_MIN_MULTIPLIER = 1.15
H5_MIN_AGREEMENT = 0.60
H5_MIN_CASCADE = 0.55


# ============================================================================
# Lookup Builders
# ============================================================================


def build_resolution_lookup(session) -> dict:
    """Build {clob_token_id → {is_winner, market_id, question}} from outcomes + markets.

    Join path: outcomes.market_id → markets.id WHERE markets.status = 'resolved'.
    """
    from sqlalchemy import text

    print("  Loading resolution lookup...", flush=True)
    rows = session.execute(text("""
        SELECT o.clob_token_id,
               o.is_winning,
               o.id AS outcome_id,
               m.id AS market_id,
               m.question,
               m.resolved_outcome_id
        FROM outcomes o
        JOIN markets m ON o.market_id = m.id
        WHERE m.status = 'resolved'
          AND o.clob_token_id IS NOT NULL
    """)).fetchall()

    lookup = {}
    for r in rows:
        # Determine winner: use is_winning if populated, else check resolved_outcome_id
        if r.is_winning is not None:
            is_winner = bool(r.is_winning)
        elif r.resolved_outcome_id is not None:
            is_winner = str(r.outcome_id) == str(r.resolved_outcome_id)
        else:
            is_winner = None  # Truly unknown

        lookup[str(r.clob_token_id)] = {
            "is_winner": is_winner,
            "market_id": str(r.market_id),
            "question": r.question,
        }

    # Count usable entries
    usable = sum(1 for v in lookup.values() if v["is_winner"] is not None)
    print(f"  Resolution lookup: {len(lookup)} outcomes, {usable} with known winner", flush=True)
    logger.info("resolution_lookup_built", total=len(lookup), usable=usable)
    return lookup


def build_trader_lookup(session) -> dict:
    """Build {trader_address → {tier, win_rate, composite, pnl}} from trader_profiles.

    LEFT JOINs trader_composite_scores for composite score.
    """
    from sqlalchemy import text

    print("  Loading trader quality lookup...", flush=True)
    rows = session.execute(text("""
        SELECT tp.trader_id,
               tp.trader_tier,
               tp.win_rate,
               tp.total_pnl,
               tcs.composite_score
        FROM trader_profiles tp
        LEFT JOIN trader_composite_scores tcs ON tp.trader_id = tcs.trader_id
    """)).fetchall()

    lookup = {}
    for r in rows:
        lookup[r.trader_id] = {
            "tier": r.trader_tier,
            "win_rate": float(r.win_rate) if r.win_rate is not None else None,
            "composite": float(r.composite_score) if r.composite_score is not None else None,
            "pnl": float(r.total_pnl) if r.total_pnl is not None else None,
        }

    smart_count = sum(1 for v in lookup.values() if is_smart_trader(v))
    print(f"  Trader lookup: {len(lookup)} profiles, {smart_count} classified as smart", flush=True)
    logger.info("trader_lookup_built", total=len(lookup), smart=smart_count)
    return lookup


def build_resolved_market_outcomes(resolution_lookup: dict) -> dict:
    """Build {market_id → [clob_token_ids]} for resolved markets that have wallet_trades potential."""
    markets = defaultdict(list)
    for clob_id, info in resolution_lookup.items():
        if info["is_winner"] is not None:
            markets[info["market_id"]].append(clob_id)
    return dict(markets)


def is_smart_trader(profile: Optional[dict]) -> bool:
    """Classify trader as 'smart' based on profile data."""
    if not profile:
        return False
    tier = profile.get("tier")
    win_rate = profile.get("win_rate")
    if tier in SMART_TIERS:
        return True
    if win_rate is not None and win_rate >= SMART_WIN_RATE_THRESHOLD:
        return True
    return False


# ============================================================================
# H1: Fresh Wallet Signal Validation
# ============================================================================


def run_h1_fresh_wallet(session, resolution_lookup: dict) -> dict:
    """Validate fresh_wallet_alerts against market resolution.

    For each alert with a known outcome_id:
    - If trade_side='buy' and outcome won → profitable
    - If trade_side='sell' and outcome lost → profitable
    """
    from sqlalchemy import text

    print("\n" + "=" * 60, flush=True)
    print("H1: Fresh Wallet Signal Validation", flush=True)
    print("=" * 60, flush=True)

    # Load all fresh wallet alerts
    print("  Loading fresh_wallet_alerts...", flush=True)
    alerts = session.execute(text("""
        SELECT outcome_id, trade_side, suspicion_score, trade_size_usd,
               trade_price, trader_address
        FROM fresh_wallet_alerts
        WHERE outcome_id IS NOT NULL
    """)).fetchall()

    print(f"  Total alerts loaded: {len(alerts)}", flush=True)

    # Match against resolution
    total = len(alerts)
    matched = 0
    with_side = 0
    profitable = 0
    unprofitable = 0

    # Per-bucket tracking
    bucket_stats = {name: {"correct": 0, "incorrect": 0, "total": 0}
                    for name, _, _ in SUSPICION_BUCKETS}
    correct_scores = []
    incorrect_scores = []

    for alert in alerts:
        outcome_id = str(alert.outcome_id) if alert.outcome_id else None
        if not outcome_id:
            continue

        resolution = resolution_lookup.get(outcome_id)
        if not resolution or resolution["is_winner"] is None:
            continue
        matched += 1

        side = alert.trade_side
        if not side:
            continue
        with_side += 1

        is_winner = resolution["is_winner"]
        score = float(alert.suspicion_score) if alert.suspicion_score is not None else 0.0

        # Determine profitability
        if side.lower() == "buy":
            is_profitable = is_winner
        elif side.lower() == "sell":
            is_profitable = not is_winner
        else:
            continue

        if is_profitable:
            profitable += 1
            correct_scores.append(score)
        else:
            unprofitable += 1
            incorrect_scores.append(score)

        # Bucket
        for bname, bmin, bmax in SUSPICION_BUCKETS:
            if bmin <= score < bmax:
                bucket_stats[bname]["total"] += 1
                if is_profitable:
                    bucket_stats[bname]["correct"] += 1
                else:
                    bucket_stats[bname]["incorrect"] += 1
                break

    # Compute metrics
    evaluated = profitable + unprofitable
    overall_win_rate = profitable / evaluated if evaluated > 0 else 0.0
    avg_score_correct = sum(correct_scores) / len(correct_scores) if correct_scores else 0.0
    avg_score_incorrect = sum(incorrect_scores) / len(incorrect_scores) if incorrect_scores else 0.0

    bucket_results = {}
    for bname, bmin, bmax in SUSPICION_BUCKETS:
        bs = bucket_stats[bname]
        wr = bs["correct"] / bs["total"] if bs["total"] > 0 else None
        bucket_results[bname] = {
            "range": f"{bmin:.1f}-{bmax:.1f}",
            "total": bs["total"],
            "correct": bs["correct"],
            "incorrect": bs["incorrect"],
            "win_rate": wr,
        }

    # Decision gate: high suspicion (>=0.8) win rate >= 58% AND sample >= 30
    very_high = bucket_stats["very_high"]
    high = bucket_stats["high"]
    high_suspicion_total = very_high["total"] + high["total"]
    high_suspicion_correct = very_high["correct"] + high["correct"]
    high_suspicion_wr = high_suspicion_correct / high_suspicion_total if high_suspicion_total > 0 else 0.0

    if high_suspicion_wr >= H1_MIN_WIN_RATE and high_suspicion_total >= H1_MIN_SAMPLE:
        decision = "PROCEED"
        reason = (f"High-suspicion (>=0.7) win rate {high_suspicion_wr:.1%} >= {H1_MIN_WIN_RATE:.0%} "
                  f"with {high_suspicion_total} samples >= {H1_MIN_SAMPLE}")
    else:
        decision = "SKIP"
        reason = (f"High-suspicion win rate {high_suspicion_wr:.1%} "
                  f"(need >= {H1_MIN_WIN_RATE:.0%}) with {high_suspicion_total} samples "
                  f"(need >= {H1_MIN_SAMPLE})")

    result = {
        "hypothesis": "H1: Fresh Wallet Signal Validation",
        "question": "Do high-suspicion fresh wallet alerts predict winning outcomes?",
        "total_alerts": total,
        "matched_to_resolution": matched,
        "with_trade_side": with_side,
        "evaluated": evaluated,
        "profitable": profitable,
        "unprofitable": unprofitable,
        "overall_win_rate": overall_win_rate,
        "avg_suspicion_correct": avg_score_correct,
        "avg_suspicion_incorrect": avg_score_incorrect,
        "suspicion_score_lift": avg_score_correct - avg_score_incorrect,
        "bucket_results": bucket_results,
        "high_suspicion_win_rate": high_suspicion_wr,
        "high_suspicion_sample": high_suspicion_total,
        "decision": decision,
        "reason": reason,
    }

    # Print summary
    print(f"\n  Alerts: {total} total → {matched} matched → {with_side} with side → {evaluated} evaluated", flush=True)
    print(f"  Overall win rate: {overall_win_rate:.1%} (baseline: 50%)", flush=True)
    print(f"  Avg suspicion (correct): {avg_score_correct:.3f}", flush=True)
    print(f"  Avg suspicion (incorrect): {avg_score_incorrect:.3f}", flush=True)
    print(f"  Buckets:", flush=True)
    for bname, bmin, bmax in SUSPICION_BUCKETS:
        bs = bucket_results[bname]
        wr_str = f"{bs['win_rate']:.1%}" if bs['win_rate'] is not None else "N/A"
        print(f"    {bname:12s} ({bmin:.1f}-{bmax:.1f}): "
              f"n={bs['total']:5d}, win_rate={wr_str}", flush=True)
    print(f"\n  Decision: {decision}", flush=True)
    print(f"  Reason: {reason}", flush=True)

    return result


# ============================================================================
# H2: Smart Entry Timing
# ============================================================================


def analyze_h2_smart_timing(trades: list, resolution_lookup: dict,
                            trader_lookup: dict, outcome_ids: list) -> dict:
    """For a single market, compare smart vs retail entry timing.

    Returns per-outcome timing data or None if insufficient data.
    """
    # Separate trades by outcome
    outcome_trades = defaultdict(list)
    for t in trades:
        outcome_trades[str(t["outcome_id"])].append(t)

    timing_data = []
    for oid in outcome_ids:
        oid_str = str(oid)
        ot = outcome_trades.get(oid_str, [])
        if not ot:
            continue

        resolution = resolution_lookup.get(oid_str)
        if not resolution or resolution["is_winner"] is None:
            continue

        # Sort by timestamp
        ot.sort(key=lambda x: x["timestamp"])

        # Find first smart and first retail entry
        first_smart_ts = None
        first_smart_side = None
        first_retail_ts = None
        smart_buy_count = 0
        smart_sell_count = 0

        for trade in ot:
            addr = trade["trader_address"]
            profile = trader_lookup.get(addr)
            is_smart = is_smart_trader(profile)
            side = trade["side"]

            if is_smart:
                if first_smart_ts is None:
                    first_smart_ts = trade["timestamp"]
                    first_smart_side = side
                if side and side.lower() == "buy":
                    smart_buy_count += 1
                elif side and side.lower() == "sell":
                    smart_sell_count += 1
            else:
                if first_retail_ts is None:
                    first_retail_ts = trade["timestamp"]

        if first_smart_ts is None or first_retail_ts is None:
            continue

        # Smart direction = net direction
        smart_direction = "buy" if smart_buy_count >= smart_sell_count else "sell"
        direction_correct = (
            (smart_direction == "buy" and resolution["is_winner"]) or
            (smart_direction == "sell" and not resolution["is_winner"])
        )

        time_advantage_hours = (first_retail_ts - first_smart_ts).total_seconds() / 3600.0

        timing_data.append({
            "outcome_id": oid_str,
            "is_winner": resolution["is_winner"],
            "time_advantage_hours": time_advantage_hours,
            "smart_direction": smart_direction,
            "direction_correct": direction_correct,
            "smart_buy_count": smart_buy_count,
            "smart_sell_count": smart_sell_count,
        })

    return timing_data


# ============================================================================
# H3: Trade Size Information Content
# ============================================================================


def analyze_h3_size_info(trades: list, resolution_lookup: dict,
                         outcome_ids: list) -> dict:
    """For a single market, check if larger trades carry more directional info.

    Returns per-outcome, per-bucket direction data.
    """
    outcome_trades = defaultdict(list)
    for t in trades:
        outcome_trades[str(t["outcome_id"])].append(t)

    size_data = []
    for oid in outcome_ids:
        oid_str = str(oid)
        ot = outcome_trades.get(oid_str, [])
        if not ot:
            continue

        resolution = resolution_lookup.get(oid_str)
        if not resolution or resolution["is_winner"] is None:
            continue

        # Per-bucket net direction
        for bname, bmin, bmax in SIZE_BUCKETS:
            bucket_trades = [t for t in ot
                             if t["size_usd"] is not None
                             and bmin <= float(t["size_usd"]) < bmax]
            if not bucket_trades:
                continue

            buy_vol = sum(float(t["size_usd"]) for t in bucket_trades
                          if t["side"] and t["side"].lower() == "buy")
            sell_vol = sum(float(t["size_usd"]) for t in bucket_trades
                           if t["side"] and t["side"].lower() == "sell")
            net_direction = "buy" if buy_vol >= sell_vol else "sell"
            direction_correct = (
                (net_direction == "buy" and resolution["is_winner"]) or
                (net_direction == "sell" and not resolution["is_winner"])
            )

            size_data.append({
                "outcome_id": oid_str,
                "bucket": bname,
                "n_trades": len(bucket_trades),
                "buy_vol": buy_vol,
                "sell_vol": sell_vol,
                "net_direction": net_direction,
                "direction_correct": direction_correct,
            })

    return size_data


# ============================================================================
# H4: Multi-Trader Consensus
# ============================================================================


def analyze_h4_consensus(trades: list, resolution_lookup: dict,
                         trader_lookup: dict, outcome_ids: list) -> dict:
    """For a single market, check if smart trader consensus is stronger signal.

    Returns per-outcome consensus data.
    """
    outcome_trades = defaultdict(list)
    for t in trades:
        outcome_trades[str(t["outcome_id"])].append(t)

    consensus_data = []
    for oid in outcome_ids:
        oid_str = str(oid)
        ot = outcome_trades.get(oid_str, [])
        if not ot:
            continue

        resolution = resolution_lookup.get(oid_str)
        if not resolution or resolution["is_winner"] is None:
            continue

        # Count distinct smart traders per direction
        smart_buyers = set()
        smart_sellers = set()
        for trade in ot:
            addr = trade["trader_address"]
            profile = trader_lookup.get(addr)
            if not is_smart_trader(profile):
                continue
            side = trade["side"]
            if side and side.lower() == "buy":
                smart_buyers.add(addr)
            elif side and side.lower() == "sell":
                smart_sellers.add(addr)

        n_smart_buy = len(smart_buyers)
        n_smart_sell = len(smart_sellers)
        total_smart = n_smart_buy + n_smart_sell

        if total_smart == 0:
            continue

        consensus_direction = "buy" if n_smart_buy >= n_smart_sell else "sell"
        consensus_count = max(n_smart_buy, n_smart_sell)
        direction_correct = (
            (consensus_direction == "buy" and resolution["is_winner"]) or
            (consensus_direction == "sell" and not resolution["is_winner"])
        )

        consensus_data.append({
            "outcome_id": oid_str,
            "n_smart_buy": n_smart_buy,
            "n_smart_sell": n_smart_sell,
            "consensus_direction": consensus_direction,
            "consensus_count": consensus_count,
            "direction_correct": direction_correct,
        })

    return consensus_data


# ============================================================================
# H2-H4 Orchestrator (shared per-market query)
# ============================================================================


def run_h2_h3_h4(session, resolution_lookup: dict, trader_lookup: dict) -> tuple:
    """Run H2, H3, H4 using shared per-market wallet_trades queries.

    Pre-filters to only resolved markets that actually have wallet_trades data,
    to avoid iterating over 192K+ resolved markets with no trade data.

    Returns (h2_result, h3_result, h4_result).
    """
    from sqlalchemy import text

    print("\n" + "=" * 60, flush=True)
    print("H2-H4: Per-Market Analysis (Smart Entry, Size Info, Consensus)", flush=True)
    print("=" * 60, flush=True)

    # Step 1: Find outcome_ids that exist in BOTH wallet_trades AND resolution
    print("  Finding outcome_ids with wallet_trades AND resolution...", flush=True)
    session.execute(text("SET LOCAL statement_timeout = '60s'"))
    wt_outcome_ids = session.execute(text(
        "SELECT DISTINCT outcome_id FROM wallet_trades"
    )).fetchall()
    wt_oids = {str(r[0]) for r in wt_outcome_ids}
    print(f"  Distinct outcome_ids in wallet_trades: {len(wt_oids)}", flush=True)

    # Intersect with resolution lookup
    resolved_wt_oids = wt_oids & set(resolution_lookup.keys())
    resolved_with_winner = {oid for oid in resolved_wt_oids
                            if resolution_lookup[oid]["is_winner"] is not None}
    print(f"  Resolved with known winner AND wallet_trades: {len(resolved_with_winner)}", flush=True)

    # Group by market_id
    market_outcomes = defaultdict(list)
    for oid in resolved_with_winner:
        mid = resolution_lookup[oid]["market_id"]
        market_outcomes[mid].append(oid)
    market_outcomes = dict(market_outcomes)
    print(f"  Resolved markets to process: {len(market_outcomes)}", flush=True)

    # Aggregate results across markets
    all_h2_timing = []
    all_h3_size = []
    all_h4_consensus = []

    processed = 0
    skipped = 0
    scan_start = _time.monotonic()

    session.execute(text("SET LOCAL statement_timeout = '10s'"))

    for market_id, outcome_ids in market_outcomes.items():
        try:
            # Fetch all wallet_trades for this market's outcomes
            placeholders = ", ".join(f":oid_{i}" for i in range(len(outcome_ids)))
            params = {f"oid_{i}": oid for i, oid in enumerate(outcome_ids)}

            rows = session.execute(text(f"""
                SELECT trader_address, outcome_id, side, size_usd, price, timestamp
                FROM wallet_trades
                WHERE outcome_id IN ({placeholders})
                ORDER BY timestamp
            """), params).fetchall()

        except Exception:
            skipped += 1
            session.rollback()
            session.execute(text("SET LOCAL statement_timeout = '10s'"))
            continue

        if not rows:
            processed += 1
            continue

        # Convert to dicts for analysis
        trades = [
            {
                "trader_address": r.trader_address,
                "outcome_id": r.outcome_id,
                "side": r.side,
                "size_usd": r.size_usd,
                "price": r.price,
                "timestamp": r.timestamp,
            }
            for r in rows
        ]

        # Run all three hypotheses on same trade data
        h2_data = analyze_h2_smart_timing(trades, resolution_lookup, trader_lookup, outcome_ids)
        h3_data = analyze_h3_size_info(trades, resolution_lookup, outcome_ids)
        h4_data = analyze_h4_consensus(trades, resolution_lookup, trader_lookup, outcome_ids)

        all_h2_timing.extend(h2_data)
        all_h3_size.extend(h3_data)
        all_h4_consensus.extend(h4_data)

        processed += 1
        if processed % 20 == 0:
            elapsed = _time.monotonic() - scan_start
            print(f"  Progress: {processed}/{len(market_outcomes)} markets | "
                  f"skipped={skipped} | "
                  f"h2={len(all_h2_timing)} h3={len(all_h3_size)} h4={len(all_h4_consensus)} | "
                  f"elapsed={elapsed:.0f}s", flush=True)

    print(f"\n  Completed: {processed}/{len(market_outcomes)} markets, skipped={skipped}", flush=True)

    # Reset timeout
    session.execute(text("SET LOCAL statement_timeout = '30s'"))

    h2_result = _summarize_h2(all_h2_timing)
    h3_result = _summarize_h3(all_h3_size)
    h4_result = _summarize_h4(all_h4_consensus)

    return h2_result, h3_result, h4_result


def _summarize_h2(timing_data: list) -> dict:
    """Summarize H2 smart entry timing results."""
    print("\n--- H2: Smart Entry Timing ---", flush=True)

    if not timing_data:
        print("  No data — SKIP", flush=True)
        return {
            "hypothesis": "H2: Smart Entry Timing",
            "question": "Do higher-quality traders enter markets earlier than retail?",
            "n_observations": 0,
            "decision": "SKIP",
            "reason": "No observations with both smart and retail entries",
        }

    advantages = [d["time_advantage_hours"] for d in timing_data]
    correct_count = sum(1 for d in timing_data if d["direction_correct"])
    total = len(timing_data)
    win_rate = correct_count / total if total > 0 else 0.0

    # Median time advantage
    advantages_sorted = sorted(advantages)
    median_advantage = advantages_sorted[len(advantages_sorted) // 2]
    mean_advantage = sum(advantages) / len(advantages)

    # Positive advantage = smart enters before retail
    positive_pct = sum(1 for a in advantages if a > 0) / total if total > 0 else 0.0

    if (win_rate >= H2_MIN_WIN_RATE and
            median_advantage >= H2_MIN_TIME_ADVANTAGE_HOURS and
            total >= H2_MIN_SAMPLE):
        decision = "PROCEED"
        reason = (f"Smart win rate {win_rate:.1%} >= {H2_MIN_WIN_RATE:.0%}, "
                  f"median advantage {median_advantage:.1f}h >= {H2_MIN_TIME_ADVANTAGE_HOURS}h, "
                  f"n={total} >= {H2_MIN_SAMPLE}")
    else:
        decision = "SKIP"
        reason = (f"Smart win rate {win_rate:.1%} (need {H2_MIN_WIN_RATE:.0%}), "
                  f"median advantage {median_advantage:.1f}h (need {H2_MIN_TIME_ADVANTAGE_HOURS}h), "
                  f"n={total} (need {H2_MIN_SAMPLE})")

    result = {
        "hypothesis": "H2: Smart Entry Timing",
        "question": "Do higher-quality traders enter markets earlier than retail?",
        "n_observations": total,
        "smart_direction_win_rate": win_rate,
        "median_time_advantage_hours": median_advantage,
        "mean_time_advantage_hours": mean_advantage,
        "smart_enters_first_pct": positive_pct,
        "decision": decision,
        "reason": reason,
    }

    print(f"  Observations: {total}", flush=True)
    print(f"  Smart direction win rate: {win_rate:.1%}", flush=True)
    print(f"  Median time advantage: {median_advantage:.1f}h", flush=True)
    print(f"  Smart enters first: {positive_pct:.1%}", flush=True)
    print(f"  Decision: {decision}", flush=True)

    return result


def _summarize_h3(size_data: list) -> dict:
    """Summarize H3 trade size information content results."""
    print("\n--- H3: Trade Size Information Content ---", flush=True)

    if not size_data:
        print("  No data — SKIP", flush=True)
        return {
            "hypothesis": "H3: Trade Size Information Content",
            "question": "Do larger trades carry more directional information?",
            "n_observations": 0,
            "decision": "SKIP",
            "reason": "No observations",
        }

    # Win rate per bucket
    bucket_stats = {}
    for bname, _, _ in SIZE_BUCKETS:
        bucket_entries = [d for d in size_data if d["bucket"] == bname]
        if not bucket_entries:
            bucket_stats[bname] = {"n": 0, "win_rate": None}
            continue
        correct = sum(1 for d in bucket_entries if d["direction_correct"])
        total = len(bucket_entries)
        bucket_stats[bname] = {
            "n": total,
            "win_rate": correct / total if total > 0 else None,
        }

    # Monotonicity check
    win_rates = [bucket_stats[b]["win_rate"] for b, _, _ in SIZE_BUCKETS
                 if bucket_stats[b]["win_rate"] is not None]
    is_monotonic = all(a <= b for a, b in zip(win_rates, win_rates[1:])) if len(win_rates) >= 2 else False

    # Information ratio
    small_wr = bucket_stats["small"]["win_rate"]
    whale_wr = bucket_stats["whale"]["win_rate"]
    info_ratio = None
    if small_wr is not None and whale_wr is not None and small_wr > 0:
        info_ratio = (whale_wr - small_wr) / small_wr

    total_obs = sum(bs["n"] for bs in bucket_stats.values())

    if (whale_wr is not None and whale_wr >= H3_MIN_WIN_RATE and is_monotonic):
        decision = "PROCEED"
        reason = (f"Whale win rate {whale_wr:.1%} >= {H3_MIN_WIN_RATE:.0%} "
                  f"and monotonically increasing")
    else:
        decision = "SKIP"
        reason = (f"Whale win rate {whale_wr if whale_wr is not None else 'N/A'}"
                  f"{f' ({whale_wr:.1%})' if whale_wr is not None else ''}, "
                  f"monotonic={is_monotonic}")

    result = {
        "hypothesis": "H3: Trade Size Information Content",
        "question": "Do larger trades carry more directional information?",
        "n_observations": total_obs,
        "bucket_win_rates": {k: v["win_rate"] for k, v in bucket_stats.items()},
        "bucket_counts": {k: v["n"] for k, v in bucket_stats.items()},
        "is_monotonic": is_monotonic,
        "information_ratio": info_ratio,
        "decision": decision,
        "reason": reason,
    }

    print(f"  Total observations: {total_obs}", flush=True)
    for bname, _, _ in SIZE_BUCKETS:
        bs = bucket_stats[bname]
        wr_str = f"{bs['win_rate']:.1%}" if bs['win_rate'] is not None else "N/A"
        print(f"    {bname:8s}: n={bs['n']:5d}, win_rate={wr_str}", flush=True)
    print(f"  Monotonic: {is_monotonic}", flush=True)
    print(f"  Info ratio: {info_ratio:.3f}" if info_ratio is not None else "  Info ratio: N/A", flush=True)
    print(f"  Decision: {decision}", flush=True)

    return result


def _summarize_h4(consensus_data: list) -> dict:
    """Summarize H4 multi-trader consensus results."""
    print("\n--- H4: Multi-Trader Consensus ---", flush=True)

    if not consensus_data:
        print("  No data — SKIP", flush=True)
        return {
            "hypothesis": "H4: Multi-Trader Consensus",
            "question": "When multiple smart traders agree, is the signal stronger?",
            "n_observations": 0,
            "decision": "SKIP",
            "reason": "No observations",
        }

    # Bucket by consensus count
    buckets = {"1": [], "2-4": [], "5+": []}
    for d in consensus_data:
        cc = d["consensus_count"]
        if cc == 1:
            buckets["1"].append(d)
        elif cc <= 4:
            buckets["2-4"].append(d)
        else:
            buckets["5+"].append(d)

    bucket_results = {}
    for bname, entries in buckets.items():
        if not entries:
            bucket_results[bname] = {"n": 0, "win_rate": None}
            continue
        correct = sum(1 for d in entries if d["direction_correct"])
        total = len(entries)
        bucket_results[bname] = {
            "n": total,
            "win_rate": correct / total if total > 0 else None,
        }

    # Compute multiplier: 2+ vs 1
    wr_1 = bucket_results["1"]["win_rate"]
    wr_2plus_entries = buckets["2-4"] + buckets["5+"]
    if wr_2plus_entries:
        wr_2plus = sum(1 for d in wr_2plus_entries if d["direction_correct"]) / len(wr_2plus_entries)
    else:
        wr_2plus = None

    multiplier = None
    if wr_1 is not None and wr_2plus is not None and wr_1 > 0:
        multiplier = wr_2plus / wr_1

    total_obs = len(consensus_data)

    if (wr_2plus is not None and wr_2plus >= H4_MIN_WIN_RATE and
            multiplier is not None and multiplier >= H4_MIN_MULTIPLIER):
        decision = "PROCEED"
        reason = (f"2+ consensus win rate {wr_2plus:.1%} >= {H4_MIN_WIN_RATE:.0%}, "
                  f"multiplier {multiplier:.2f}x >= {H4_MIN_MULTIPLIER}x")
    else:
        decision = "SKIP"
        reason = (f"2+ consensus win rate "
                  f"{'N/A' if wr_2plus is None else f'{wr_2plus:.1%}'} "
                  f"(need {H4_MIN_WIN_RATE:.0%}), "
                  f"multiplier "
                  f"{'N/A' if multiplier is None else f'{multiplier:.2f}x'} "
                  f"(need {H4_MIN_MULTIPLIER}x)")

    result = {
        "hypothesis": "H4: Multi-Trader Consensus",
        "question": "When multiple smart traders agree on direction, is the signal stronger?",
        "n_observations": total_obs,
        "bucket_results": {k: v for k, v in bucket_results.items()},
        "wr_1_smart": wr_1,
        "wr_2plus_smart": wr_2plus,
        "consensus_multiplier": multiplier,
        "decision": decision,
        "reason": reason,
    }

    print(f"  Total observations: {total_obs}", flush=True)
    for bname in ["1", "2-4", "5+"]:
        br = bucket_results[bname]
        wr_str = f"{br['win_rate']:.1%}" if br['win_rate'] is not None else "N/A"
        print(f"    {bname:5s} smart traders: n={br['n']:5d}, win_rate={wr_str}", flush=True)
    print(f"  Multiplier (2+ vs 1): "
          f"{'N/A' if multiplier is None else f'{multiplier:.2f}x'}", flush=True)
    print(f"  Decision: {decision}", flush=True)

    return result


# ============================================================================
# H5: Flow Direction Persistence
# ============================================================================


def run_h5_flow_persistence(session, trader_lookup: dict) -> dict:
    """Test whether early flow predicts late flow direction.

    For each outcome_id with >= MIN_TRADES_FOR_FLOW trades:
    1. Split into quartiles by time
    2. Compare Q1 vs Q4 net direction
    3. Check smart-Q1 → retail-Q4 cascade
    """
    from sqlalchemy import text

    print("\n" + "=" * 60, flush=True)
    print("H5: Flow Direction Persistence", flush=True)
    print("=" * 60, flush=True)

    # Find outcome_ids with enough trades
    print("  Finding outcome_ids with >= {MIN_TRADES_FOR_FLOW} trades...", flush=True)
    session.execute(text("SET LOCAL statement_timeout = '60s'"))

    outcome_counts = session.execute(text(f"""
        SELECT outcome_id, COUNT(*) as n
        FROM wallet_trades
        GROUP BY outcome_id
        HAVING COUNT(*) >= :min_trades
        ORDER BY n DESC
    """), {"min_trades": MIN_TRADES_FOR_FLOW}).fetchall()

    print(f"  Found {len(outcome_counts)} outcome_ids with >= {MIN_TRADES_FOR_FLOW} trades", flush=True)

    # Process in batches of 50 outcome_ids to reduce round-trips
    BATCH_SIZE = 50
    session.execute(text("SET LOCAL statement_timeout = '30s'"))

    agreements = 0
    disagreements = 0
    cascade_agree = 0
    cascade_disagree = 0
    cascade_na = 0
    price_direction_agree = 0
    price_direction_disagree = 0
    price_direction_na = 0
    processed = 0
    skipped = 0
    scan_start = _time.monotonic()

    all_oids = [oc.outcome_id for oc in outcome_counts]

    for batch_start in range(0, len(all_oids), BATCH_SIZE):
        batch_oids = all_oids[batch_start:batch_start + BATCH_SIZE]

        try:
            placeholders = ", ".join(f":oid_{i}" for i in range(len(batch_oids)))
            params = {f"oid_{i}": oid for i, oid in enumerate(batch_oids)}
            all_rows = session.execute(text(f"""
                SELECT outcome_id, trader_address, side, size_usd, price, timestamp
                FROM wallet_trades
                WHERE outcome_id IN ({placeholders})
                ORDER BY outcome_id, timestamp
            """), params).fetchall()
        except Exception:
            skipped += len(batch_oids)
            session.rollback()
            session.execute(text("SET LOCAL statement_timeout = '30s'"))
            continue

        # Group rows by outcome_id
        from itertools import groupby
        rows_by_oid = {}
        for oid, grp in groupby(all_rows, key=lambda r: r.outcome_id):
            rows_by_oid[oid] = list(grp)

        for oid in batch_oids:
            rows = rows_by_oid.get(oid, [])

            if len(rows) < MIN_TRADES_FOR_FLOW:
                continue

            # Split into quartiles
            n = len(rows)
            q_size = n // 4
            if q_size < 1:
                continue

            q1 = rows[:q_size]
            q4 = rows[-q_size:]

            # Net direction per quartile (by volume)
            def net_direction(trades):
                buy = sum(float(t.size_usd) for t in trades
                          if t.side and t.side.lower() == "buy" and t.size_usd)
                sell = sum(float(t.size_usd) for t in trades
                           if t.side and t.side.lower() == "sell" and t.size_usd)
                return "buy" if buy >= sell else "sell"

            q1_dir = net_direction(q1)
            q4_dir = net_direction(q4)

            if q1_dir == q4_dir:
                agreements += 1
            else:
                disagreements += 1

            # Smart-Q1 → retail-Q4 cascade
            smart_q1_buy = sum(float(t.size_usd) for t in q1
                               if t.side and t.side.lower() == "buy" and t.size_usd
                               and is_smart_trader(trader_lookup.get(t.trader_address)))
            smart_q1_sell = sum(float(t.size_usd) for t in q1
                                if t.side and t.side.lower() == "sell" and t.size_usd
                                and is_smart_trader(trader_lookup.get(t.trader_address)))
            retail_q4_buy = sum(float(t.size_usd) for t in q4
                                if t.side and t.side.lower() == "buy" and t.size_usd
                                and not is_smart_trader(trader_lookup.get(t.trader_address)))
            retail_q4_sell = sum(float(t.size_usd) for t in q4
                                 if t.side and t.side.lower() == "sell" and t.size_usd
                                 and not is_smart_trader(trader_lookup.get(t.trader_address)))

            if smart_q1_buy + smart_q1_sell > 0 and retail_q4_buy + retail_q4_sell > 0:
                smart_q1_dir = "buy" if smart_q1_buy >= smart_q1_sell else "sell"
                retail_q4_dir = "buy" if retail_q4_buy >= retail_q4_sell else "sell"
                if smart_q1_dir == retail_q4_dir:
                    cascade_agree += 1
                else:
                    cascade_disagree += 1
            else:
                cascade_na += 1

            # Price direction alignment
            first_price = float(q1[0].price) if q1[0].price else None
            last_price = float(q4[-1].price) if q4[-1].price else None
            if first_price and last_price and first_price > 0:
                price_moved = "buy" if last_price > first_price else "sell"
                if q1_dir == price_moved:
                    price_direction_agree += 1
                else:
                    price_direction_disagree += 1
            else:
                price_direction_na += 1

            processed += 1
            if processed % 500 == 0:
                elapsed = _time.monotonic() - scan_start
                total_oids = len(outcome_counts)
                eta = (total_oids - processed) / (processed / elapsed) if processed > 0 else 0
                print(f"  Progress: {processed}/{total_oids} "
                      f"({processed/total_oids*100:.0f}%) | "
                      f"agree={agreements} disagree={disagreements} | "
                      f"skipped={skipped} | "
                      f"ETA={eta:.0f}s", flush=True)

    # Reset timeout
    session.execute(text("SET LOCAL statement_timeout = '30s'"))

    total = agreements + disagreements
    agreement_rate = agreements / total if total > 0 else 0.0

    cascade_total = cascade_agree + cascade_disagree
    cascade_rate = cascade_agree / cascade_total if cascade_total > 0 else 0.0

    price_total = price_direction_agree + price_direction_disagree
    price_alignment = price_direction_agree / price_total if price_total > 0 else 0.0

    if agreement_rate >= H5_MIN_AGREEMENT and cascade_rate >= H5_MIN_CASCADE:
        decision = "PROCEED"
        reason = (f"Q1-Q4 agreement {agreement_rate:.1%} >= {H5_MIN_AGREEMENT:.0%}, "
                  f"cascade rate {cascade_rate:.1%} >= {H5_MIN_CASCADE:.0%}")
    else:
        decision = "SKIP"
        reason = (f"Q1-Q4 agreement {agreement_rate:.1%} (need {H5_MIN_AGREEMENT:.0%}), "
                  f"cascade rate {cascade_rate:.1%} (need {H5_MIN_CASCADE:.0%})")

    result = {
        "hypothesis": "H5: Flow Direction Persistence",
        "question": "Does early flow predict later flow direction?",
        "n_outcomes_processed": processed,
        "n_skipped": skipped,
        "q1_q4_agreement": agreements,
        "q1_q4_disagreement": disagreements,
        "q1_q4_agreement_rate": agreement_rate,
        "smart_q1_retail_q4_cascade_agree": cascade_agree,
        "smart_q1_retail_q4_cascade_disagree": cascade_disagree,
        "smart_q1_retail_q4_cascade_na": cascade_na,
        "cascade_rate": cascade_rate,
        "price_direction_align": price_direction_agree,
        "price_direction_misalign": price_direction_disagree,
        "price_direction_na": price_direction_na,
        "price_alignment_rate": price_alignment,
        "decision": decision,
        "reason": reason,
    }

    print(f"\n  Processed: {processed} outcomes, skipped={skipped}", flush=True)
    print(f"  Q1-Q4 agreement: {agreement_rate:.1%} ({agreements}/{total})", flush=True)
    print(f"  Smart→Retail cascade: {cascade_rate:.1%} ({cascade_agree}/{cascade_total})", flush=True)
    print(f"  Price alignment: {price_alignment:.1%} ({price_direction_agree}/{price_total})", flush=True)
    print(f"  Decision: {decision}", flush=True)

    return result


# ============================================================================
# Main Study
# ============================================================================


def run_study(output_path: Optional[str] = None) -> dict:
    """Run the full game-theoretic flow asymmetry study."""

    study_start = _time.monotonic()

    parameters = {
        "suspicion_buckets": [(b[0], b[1], b[2]) for b in SUSPICION_BUCKETS],
        "size_buckets": [(b[0], b[1], str(b[2])) for b in SIZE_BUCKETS],
        "min_trades_for_flow": MIN_TRADES_FOR_FLOW,
        "smart_win_rate_threshold": SMART_WIN_RATE_THRESHOLD,
        "smart_tiers": list(SMART_TIERS),
        "decision_gates": {
            "h1": {"min_win_rate": H1_MIN_WIN_RATE, "min_sample": H1_MIN_SAMPLE},
            "h2": {"min_win_rate": H2_MIN_WIN_RATE, "min_time_advantage": H2_MIN_TIME_ADVANTAGE_HOURS,
                    "min_sample": H2_MIN_SAMPLE},
            "h3": {"min_win_rate": H3_MIN_WIN_RATE},
            "h4": {"min_win_rate": H4_MIN_WIN_RATE, "min_multiplier": H4_MIN_MULTIPLIER},
            "h5": {"min_agreement": H5_MIN_AGREEMENT, "min_cascade": H5_MIN_CASCADE},
        },
    }

    print("\n" + "=" * 70, flush=True)
    print("GAME-THEORETIC FLOW ASYMMETRY STUDY", flush=True)
    print("=" * 70, flush=True)
    print(f"Started: {datetime.now(timezone.utc).isoformat()}", flush=True)

    with get_session() as session:
        # ---- Phase A: Build Lookups ----
        print("\n--- Phase A: Building Lookups ---", flush=True)
        lookup_start = _time.monotonic()

        resolution_lookup = build_resolution_lookup(session)
        trader_lookup = build_trader_lookup(session)

        lookup_elapsed = _time.monotonic() - lookup_start
        print(f"  Lookups built in {lookup_elapsed:.1f}s", flush=True)

        # ---- Phase B: H1 — Fresh Wallet Validation ----
        h1_start = _time.monotonic()
        h1_result = run_h1_fresh_wallet(session, resolution_lookup)
        h1_elapsed = _time.monotonic() - h1_start
        print(f"  H1 completed in {h1_elapsed:.1f}s", flush=True)

        # ---- Phase C: H2-H4 — Per-Market Analysis ----
        h234_start = _time.monotonic()
        h2_result, h3_result, h4_result = run_h2_h3_h4(session, resolution_lookup, trader_lookup)
        h234_elapsed = _time.monotonic() - h234_start
        print(f"  H2-H4 completed in {h234_elapsed:.1f}s", flush=True)

        # ---- Phase D: H5 — Flow Persistence ----
        h5_start = _time.monotonic()
        h5_result = run_h5_flow_persistence(session, trader_lookup)
        h5_elapsed = _time.monotonic() - h5_start
        print(f"  H5 completed in {h5_elapsed:.1f}s", flush=True)

    total_elapsed = _time.monotonic() - study_start

    # Build final result
    result = {
        "run_timestamp": datetime.now(timezone.utc).isoformat(),
        "parameters": parameters,
        "timing": {
            "lookups_seconds": round(lookup_elapsed, 1),
            "h1_seconds": round(h1_elapsed, 1),
            "h2_h3_h4_seconds": round(h234_elapsed, 1),
            "h5_seconds": round(h5_elapsed, 1),
            "total_seconds": round(total_elapsed, 1),
        },
        "hypotheses": {
            "h1_fresh_wallet": h1_result,
            "h2_smart_timing": h2_result,
            "h3_size_info": h3_result,
            "h4_consensus": h4_result,
            "h5_flow_persistence": h5_result,
        },
        "summary": {
            "decisions": {
                "h1": h1_result.get("decision", "SKIP"),
                "h2": h2_result.get("decision", "SKIP"),
                "h3": h3_result.get("decision", "SKIP"),
                "h4": h4_result.get("decision", "SKIP"),
                "h5": h5_result.get("decision", "SKIP"),
            },
        },
    }

    # Print overall summary
    print("\n" + "=" * 70, flush=True)
    print("STUDY RESULTS SUMMARY", flush=True)
    print("=" * 70, flush=True)
    for hname, decision in result["summary"]["decisions"].items():
        hyp = result["hypotheses"][f"{hname}_{'fresh_wallet' if hname == 'h1' else 'smart_timing' if hname == 'h2' else 'size_info' if hname == 'h3' else 'consensus' if hname == 'h4' else 'flow_persistence'}"]
        print(f"  {hname.upper()}: {decision:8s} | {hyp.get('hypothesis', hname)}", flush=True)
    print(f"\n  Total runtime: {total_elapsed:.0f}s", flush=True)
    print("=" * 70 + "\n", flush=True)

    # Save output
    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "w") as f:
            json.dump(result, f, indent=2, default=str)
        logger.info("study_results_saved", path=str(output_file))
        print(f"Results saved to: {output_file}", flush=True)

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Game-Theoretic Flow Asymmetry Study — validates signal accuracy and tests flow hypotheses"
    )
    parser.add_argument(
        "--output", "-o",
        default="reports/analysis/game_theory_flow_study.json",
        help="Output path for JSON report (default: reports/analysis/game_theory_flow_study.json)",
    )
    args = parser.parse_args()
    run_study(output_path=args.output)


if __name__ == "__main__":
    main()
