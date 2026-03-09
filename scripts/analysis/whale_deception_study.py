#!/usr/bin/env python3
"""
Whale Deception Pattern Study — Phase 1 Gate

Validates whether whale-follower trap patterns exist in our data before
building infrastructure. Queries whale_derived_trades for rapid reversals,
then cross-references wallet_trades to detect followers caught in those
reversals.

A "trap" is:
  1. Whale opens a position (appears in whale_derived_trades)
  2. Other traders buy the same outcome during the whale's hold period
  3. Whale exits quickly (<24h) with minimal gain (<5%)
  4. Followers are left holding a position the whale just dumped

Decision gate: If <3 whales show the pattern with >3 trap events each, SKIP.

Usage:
    python scripts/analysis/whale_deception_study.py
    python scripts/analysis/whale_deception_study.py --output reports/analysis/whale_deception_study.json
    python scripts/analysis/whale_deception_study.py --reversal-hours 48 --min-trades 3
"""

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from decimal import Decimal  # noqa: F401 — used in downstream callers
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parents[2]))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)

# ============================================================================
# Constants
# ============================================================================

# A "reversal" = trade closed within this many hours with gain below threshold
REVERSAL_MAX_HOLD_HOURS = 24.0
REVERSAL_MAX_GAIN_PCT = 5.0  # return_pct scale (4.8 = 4.8%)

# A "trap" = reversal where >= this many followers entered during hold period
MIN_FOLLOWERS_FOR_TRAP = 2

# Minimum closed trades for a whale to be scored
MIN_TRADES_FOR_SCORING = 5

# Follower matching: trades that enter same direction within whale's hold window
# Only consider buy-side followers (whale buys outcome, followers also buy)
FOLLOWER_SIDE = "buy"


# ============================================================================
# Data Classes
# ============================================================================


@dataclass
class ReversalEvent:
    """A single whale reversal (quick exit with minimal gain)."""

    whale_address: str
    market_id: str
    outcome_id: str
    market_title: Optional[str]
    entry_timestamp: datetime
    exit_timestamp: datetime
    duration_hours: float
    return_pct: float
    realized_pnl: float
    entry_value_usd: float
    # Follower analysis (populated later)
    follower_count: int = 0
    follower_total_usd: float = 0.0
    avg_follower_delay_minutes: float = 0.0
    is_trap: bool = False


@dataclass
class WhaleDeceptionSummary:
    """Per-whale deception analysis."""

    whale_address: str
    total_closed_trades: int = 0
    reversal_count: int = 0
    reversal_rate: float = 0.0
    trap_count: int = 0
    trap_rate: float = 0.0
    avg_hold_reversal_hours: float = 0.0
    avg_hold_normal_hours: float = 0.0
    avg_follower_count_per_trap: float = 0.0
    avg_follower_usd_per_trap: float = 0.0
    total_extraction_estimate_usd: float = 0.0
    reversals: list = field(default_factory=list)


@dataclass
class StudyResult:
    """Full study output."""

    run_timestamp: str
    parameters: dict
    total_whales_analyzed: int = 0
    whales_with_reversals: int = 0
    whales_with_traps: int = 0
    total_reversals: int = 0
    total_traps: int = 0
    proceed_decision: str = "SKIP"  # "PROCEED" or "SKIP"
    proceed_reason: str = ""
    whale_summaries: list = field(default_factory=list)


# ============================================================================
# Analysis Logic
# ============================================================================


def find_reversals(session, min_trades: int, max_hold_hours: float, max_gain_pct: float) -> tuple[dict, dict]:
    """Find all reversals grouped by whale address.

    Derives closed trades directly from position snapshots because the
    whale_derived_trades table has a bug: the API stops returning positions
    when a whale exits (no shares=0 snapshot), so trades are never marked
    'closed'. Instead, we detect closure by finding positions whose last
    snapshot is >2h old (no longer reported by API).

    Processes whale-by-whale to avoid timeouts on the Railway DB proxy
    (statement_timeout=300s). Uses idx_whale_snapshots_trader index for
    fast per-whale lookups.

    A reversal is a closed trade with:
    - duration_hours <= max_hold_hours
    - return_pct <= max_gain_pct (absolute value — includes small losses too)

    Returns:
        Tuple of (reversals_by_whale dict, whale_trade_counts dict)
    """
    from sqlalchemy import text

    # Step 1: Get distinct whale addresses (fast — uses index)
    logger.info("fetching_distinct_whales")
    whale_addrs = [
        row[0] for row in session.execute(
            text("SELECT DISTINCT whale_address FROM whale_position_snapshots")
        ).fetchall()
    ]
    logger.info("distinct_whales_found", count=len(whale_addrs))

    if not whale_addrs:
        return {}, {}

    # Step 2: For each whale, aggregate their positions to find closed trades.
    # Per-whale queries are fast because idx_whale_snapshots_trader covers
    # (whale_address, snapshot_timestamp DESC).
    whale_trade_counts: dict[str, int] = {}
    reversal_candidates: list[dict] = []

    per_whale_query = text("""
        SELECT market_id, outcome_id,
               MIN(snapshot_timestamp) AS entry_timestamp,
               MAX(snapshot_timestamp) AS exit_timestamp,
               EXTRACT(EPOCH FROM (MAX(snapshot_timestamp) - MIN(snapshot_timestamp)))
                   / 3600.0 AS duration_hours,
               COUNT(*) AS snap_count
        FROM whale_position_snapshots
        WHERE whale_address = :addr
        GROUP BY market_id, outcome_id
        HAVING COUNT(*) >= 2
           AND MAX(snapshot_timestamp) < NOW() - INTERVAL '2 hours'
    """)

    # Set per-statement timeout to 5s so heavy whales don't block the scan
    session.execute(text("SET LOCAL statement_timeout = '5s'"))

    skipped = 0
    import time as _time
    scan_start = _time.monotonic()

    for i, addr in enumerate(whale_addrs):
        try:
            rows = session.execute(per_whale_query, {"addr": addr}).fetchall()
        except Exception:
            # Query timed out for this whale — skip and continue
            skipped += 1
            session.rollback()
            session.execute(text("SET LOCAL statement_timeout = '5s'"))
            continue

        if not rows:
            continue

        whale_trade_counts[addr] = len(rows)

        # Only look at short-lived positions as reversal candidates
        for r in rows:
            dur = float(r.duration_hours) if r.duration_hours else 0
            if dur <= max_hold_hours:
                reversal_candidates.append({
                    "whale_address": addr,
                    "market_id": r.market_id,
                    "outcome_id": r.outcome_id,
                    "entry_timestamp": r.entry_timestamp,
                    "exit_timestamp": r.exit_timestamp,
                    "duration_hours": dur,
                })

        if (i + 1) % 200 == 0:
            elapsed = _time.monotonic() - scan_start
            rate = (i + 1) / elapsed if elapsed > 0 else 0
            eta = (len(whale_addrs) - i - 1) / rate if rate > 0 else 0
            print(
                f"  Scan progress: {i+1}/{len(whale_addrs)} whales "
                f"({(i+1)/len(whale_addrs)*100:.0f}%) | "
                f"closed={sum(whale_trade_counts.values())} | "
                f"candidates={len(reversal_candidates)} | "
                f"skipped={skipped} | "
                f"ETA={eta:.0f}s",
                flush=True,
            )

    logger.info(
        "whale_scan_complete",
        whales_with_closed=len(whale_trade_counts),
        total_closed=sum(whale_trade_counts.values()),
        reversal_candidates=len(reversal_candidates),
        skipped_timeouts=skipped,
    )

    # Reset statement timeout for subsequent queries
    session.execute(text("SET LOCAL statement_timeout = '30s'"))

    if not reversal_candidates:
        return {}, whale_trade_counts

    # Step 3: For reversal candidates, fetch entry/exit values to compute return_pct
    logger.info("fetching_entry_exit_values", count=len(reversal_candidates))
    trade_rows: list[dict] = []
    for j, cand in enumerate(reversal_candidates):
        entry_exit = session.execute(text("""
            SELECT e.position_value_usd AS entry_value, e.market_title,
                   x.position_value_usd AS exit_value
            FROM (SELECT position_value_usd, market_title
                  FROM whale_position_snapshots
                  WHERE whale_address = :addr AND market_id = :mid AND outcome_id = :oid
                  ORDER BY snapshot_timestamp ASC LIMIT 1) e,
                 (SELECT position_value_usd
                  FROM whale_position_snapshots
                  WHERE whale_address = :addr AND market_id = :mid AND outcome_id = :oid
                  ORDER BY snapshot_timestamp DESC LIMIT 1) x
        """), {"addr": cand["whale_address"], "mid": cand["market_id"], "oid": cand["outcome_id"]}).fetchone()

        if not entry_exit:
            continue
        ev = float(entry_exit.entry_value) if entry_exit.entry_value else 0
        xv = float(entry_exit.exit_value) if entry_exit.exit_value else 0
        ret = ((xv - ev) / ev * 100.0) if ev > 0 else 0

        cand["market_title"] = entry_exit.market_title
        cand["return_pct"] = ret
        cand["realized_pnl"] = xv - ev
        cand["entry_value_usd"] = ev
        trade_rows.append(cand)

        if (j + 1) % 200 == 0:
            print(f"  Value fetch: {j+1}/{len(reversal_candidates)}", flush=True)

    logger.info("reversal_values_fetched", count=len(trade_rows))

    if not trade_rows:
        return {}, whale_trade_counts

    # Step 4: Filter to whales with enough total closed trades
    qualifying_whales = {
        addr for addr, cnt in whale_trade_counts.items() if cnt >= min_trades
    }

    logger.info(
        "whales_with_sufficient_trades",
        count=len(qualifying_whales),
        min_trades=min_trades,
        total_whales=len(whale_trade_counts),
    )

    if not qualifying_whales:
        return {}, whale_trade_counts

    # Step 5: Classify reversals (already filtered to <max_hold_hours in Step 2)
    reversals_by_whale: dict[str, list[ReversalEvent]] = defaultdict(list)

    for row in trade_rows:
        if row["whale_address"] not in qualifying_whales:
            continue

        if abs(row["return_pct"]) <= max_gain_pct:
            event = ReversalEvent(
                whale_address=row["whale_address"],
                market_id=row["market_id"],
                outcome_id=row["outcome_id"],
                market_title=row["market_title"],
                entry_timestamp=row["entry_timestamp"],
                exit_timestamp=row["exit_timestamp"],
                duration_hours=row["duration_hours"],
                return_pct=row["return_pct"],
                realized_pnl=row["realized_pnl"],
                entry_value_usd=row["entry_value_usd"],
            )
            reversals_by_whale[row["whale_address"]].append(event)

    filtered_counts = {
        addr: cnt for addr, cnt in whale_trade_counts.items()
        if addr in qualifying_whales
    }

    return reversals_by_whale, filtered_counts


def analyze_followers_for_reversals(
    session, reversals: list[ReversalEvent]
) -> None:
    """For each reversal, count followers who entered during the whale's hold period.

    Modifies reversal events in place with follower data.
    """
    from sqlalchemy import text

    # NOTE: Join on outcome_id only. whale_position_snapshots stores market_id
    # as hex (0xabc...) while wallet_trades stores it as decimal (12345...).
    # outcome_id is decimal in both tables and has 9,623 overlapping values.
    follower_query = text("""
        SELECT
            COUNT(DISTINCT trader_address) as follower_count,
            COALESCE(SUM(size_usd), 0) as total_usd,
            COALESCE(
                AVG(EXTRACT(EPOCH FROM (timestamp - :entry_ts)) / 60.0),
                0
            ) as avg_delay_minutes
        FROM wallet_trades
        WHERE outcome_id = :outcome_id
          AND side = :side
          AND timestamp > :entry_ts
          AND timestamp < :exit_ts
          AND trader_address != :whale_address
    """)

    analyzed = 0
    for reversal in reversals:
        if reversal.exit_timestamp is None:
            continue

        result = session.execute(follower_query, {
            "outcome_id": reversal.outcome_id,
            "side": FOLLOWER_SIDE,
            "entry_ts": reversal.entry_timestamp,
            "exit_ts": reversal.exit_timestamp,
            "whale_address": reversal.whale_address,
        }).fetchone()

        if result:
            reversal.follower_count = int(result.follower_count)
            reversal.follower_total_usd = float(result.total_usd)
            reversal.avg_follower_delay_minutes = float(result.avg_delay_minutes)
            reversal.is_trap = reversal.follower_count >= MIN_FOLLOWERS_FOR_TRAP

        analyzed += 1
        if analyzed % 100 == 0:
            print(f"  Follower analysis: {analyzed}/{len(reversals)}", flush=True)

    logger.info("follower_analysis_complete", total_analyzed=analyzed)


def build_whale_summaries(
    reversals_by_whale: dict[str, list[ReversalEvent]],
    whale_trade_counts: dict[str, int],
) -> list[WhaleDeceptionSummary]:
    """Build per-whale deception summaries from reversal events."""
    summaries = []

    for whale_addr, reversals in reversals_by_whale.items():
        total_closed = whale_trade_counts.get(whale_addr, 0)
        traps = [r for r in reversals if r.is_trap]

        # Calculate average hold times
        reversal_holds = [r.duration_hours for r in reversals]
        avg_hold_reversal = sum(reversal_holds) / len(reversal_holds) if reversal_holds else 0

        trap_follower_counts = [r.follower_count for r in traps]
        trap_follower_usds = [r.follower_total_usd for r in traps]

        summary = WhaleDeceptionSummary(
            whale_address=whale_addr,
            total_closed_trades=total_closed,
            reversal_count=len(reversals),
            reversal_rate=len(reversals) / total_closed if total_closed > 0 else 0,
            trap_count=len(traps),
            trap_rate=len(traps) / total_closed if total_closed > 0 else 0,
            avg_hold_reversal_hours=avg_hold_reversal,
            avg_follower_count_per_trap=(
                sum(trap_follower_counts) / len(trap_follower_counts)
                if trap_follower_counts else 0
            ),
            avg_follower_usd_per_trap=(
                sum(trap_follower_usds) / len(trap_follower_usds)
                if trap_follower_usds else 0
            ),
            total_extraction_estimate_usd=sum(trap_follower_usds),
            reversals=[asdict(r) for r in reversals],
        )
        summaries.append(summary)

    # Sort by trap count descending
    summaries.sort(key=lambda s: s.trap_count, reverse=True)
    return summaries


def make_decision(summaries: list[WhaleDeceptionSummary]) -> tuple[str, str]:
    """Decide PROCEED or SKIP based on study results.

    Criteria: >= 3 whales with >= 3 trap events each → PROCEED.
    """
    qualifying_whales = [s for s in summaries if s.trap_count >= 3]

    if len(qualifying_whales) >= 3:
        return (
            "PROCEED",
            f"{len(qualifying_whales)} whales found with 3+ trap events. "
            f"Pattern is prevalent enough to build detection infrastructure.",
        )
    elif len(qualifying_whales) >= 1:
        return (
            "MARGINAL",
            f"Only {len(qualifying_whales)} whale(s) with 3+ traps (need 3). "
            f"Pattern exists but may not justify full infrastructure. "
            f"Consider relaxing thresholds or expanding data collection window.",
        )
    else:
        return (
            "SKIP",
            "No whales found with 3+ trap events. Pattern either doesn't exist "
            "in current data or wallet_trades coverage is insufficient. "
            "Consider expanding data collection before retrying.",
        )


# ============================================================================
# Main
# ============================================================================


def run_study(
    output_path: Optional[str] = None,
    max_hold_hours: float = REVERSAL_MAX_HOLD_HOURS,
    max_gain_pct: float = REVERSAL_MAX_GAIN_PCT,
    min_trades: int = MIN_TRADES_FOR_SCORING,
) -> StudyResult:
    """Run the full deception pattern study."""

    parameters = {
        "reversal_max_hold_hours": max_hold_hours,
        "reversal_max_gain_pct": max_gain_pct,
        "min_followers_for_trap": MIN_FOLLOWERS_FOR_TRAP,
        "min_trades_for_scoring": min_trades,
        "follower_side": FOLLOWER_SIDE,
    }

    logger.info("whale_deception_study_starting", parameters=parameters)

    db = get_database()

    # Suppress SQLAlchemy echo for bulk queries
    if hasattr(db, '_sync_engine') and db._sync_engine is not None:
        db._sync_engine.echo = False

    with db.session() as session:
        # Step 1: Find reversals
        logger.info("step_1_finding_reversals")
        reversals_by_whale, whale_trade_counts = find_reversals(
            session, min_trades, max_hold_hours, max_gain_pct
        )

        total_reversals = sum(len(v) for v in reversals_by_whale.values())
        logger.info(
            "reversals_found",
            whales_with_reversals=len(reversals_by_whale),
            total_reversals=total_reversals,
        )

        # Step 2: Analyze followers for each reversal
        logger.info("step_2_analyzing_followers")
        all_reversals = [r for revs in reversals_by_whale.values() for r in revs]
        analyze_followers_for_reversals(session, all_reversals)

        total_traps = sum(1 for r in all_reversals if r.is_trap)
        logger.info(
            "traps_identified",
            total_traps=total_traps,
            trap_rate=total_traps / total_reversals if total_reversals > 0 else 0,
        )

        # Step 3: Build summaries
        logger.info("step_3_building_summaries")
        summaries = build_whale_summaries(reversals_by_whale, whale_trade_counts)

        # Step 4: Decision
        decision, reason = make_decision(summaries)

    # Build result
    result = StudyResult(
        run_timestamp=datetime.now(timezone.utc).isoformat(),
        parameters=parameters,
        total_whales_analyzed=len(whale_trade_counts) if whale_trade_counts else 0,
        whales_with_reversals=len(reversals_by_whale),
        whales_with_traps=sum(1 for s in summaries if s.trap_count > 0),
        total_reversals=total_reversals,
        total_traps=total_traps,
        proceed_decision=decision,
        proceed_reason=reason,
        whale_summaries=[asdict(s) for s in summaries],
    )

    # Print summary
    print("\n" + "=" * 70)
    print("WHALE DECEPTION PATTERN STUDY — RESULTS")
    print("=" * 70)
    print(f"Whales analyzed:       {result.total_whales_analyzed}")
    print(f"Whales with reversals: {result.whales_with_reversals}")
    print(f"Whales with traps:     {result.whales_with_traps}")
    print(f"Total reversals:       {result.total_reversals}")
    print(f"Total traps:           {result.total_traps}")
    print(f"\nDecision: {result.proceed_decision}")
    print(f"Reason:   {result.proceed_reason}")

    if summaries:
        print("\n--- Top Suspects ---")
        for s in summaries[:10]:
            print(
                f"  {s.whale_address[:12]}... | "
                f"trades={s.total_closed_trades} | "
                f"reversals={s.reversal_count} ({s.reversal_rate:.0%}) | "
                f"traps={s.trap_count} | "
                f"avg_followers={s.avg_follower_count_per_trap:.1f} | "
                f"est_extraction=${s.total_extraction_estimate_usd:,.0f}"
            )
    print("=" * 70 + "\n")

    # Save output
    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, "w") as f:
            json.dump(asdict(result), f, indent=2, default=str)
        logger.info("study_results_saved", path=str(output_file))
        print(f"Results saved to: {output_file}")

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Whale Deception Pattern Study — validates trap pattern in data"
    )
    parser.add_argument(
        "--output", "-o",
        default="reports/analysis/whale_deception_study.json",
        help="Output path for JSON report (default: reports/analysis/whale_deception_study.json)",
    )
    parser.add_argument(
        "--reversal-hours",
        type=float,
        default=REVERSAL_MAX_HOLD_HOURS,
        help=f"Max hold hours to classify as reversal (default: {REVERSAL_MAX_HOLD_HOURS})",
    )
    parser.add_argument(
        "--max-gain-pct",
        type=float,
        default=REVERSAL_MAX_GAIN_PCT,
        help=f"Max gain %% to classify as reversal (default: {REVERSAL_MAX_GAIN_PCT})",
    )
    parser.add_argument(
        "--min-trades",
        type=int,
        default=MIN_TRADES_FOR_SCORING,
        help=f"Min closed trades per whale (default: {MIN_TRADES_FOR_SCORING})",
    )
    args = parser.parse_args()

    run_study(
        output_path=args.output,
        max_hold_hours=args.reversal_hours,
        max_gain_pct=args.max_gain_pct,
        min_trades=args.min_trades,
    )


if __name__ == "__main__":
    main()