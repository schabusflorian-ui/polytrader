#!/usr/bin/env python3
"""
Insider Signal Diagnostic Study

Investigates why fresh wallet alerts show 51% win rate despite detecting
real insiders (Iran case study). Tests five hypotheses for the noise source:

  A1: CTF Exchange contamination — contract addresses generating false alerts
  A2: Trade size stratification — does H3 monotonic pattern hold for alerts?
  A3: Score distribution — is the scoring model discriminating?
  A4: Wallet age interaction — are very fresh wallets more accurate?
  A5: Filtered re-analysis — win rate after removing identified noise

Usage:
    DATABASE_URL="postgresql://..." python scripts/analysis/insider_signal_diagnostic.py
"""

import argparse
import json
import logging
import math
import os
import sys
import time as _time
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

# Suppress SQLAlchemy echo noise
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


# ============================================================================
# DB Session (lean, pool_size=1)
# ============================================================================

@contextmanager
def get_session():
    """Create a lean DB session with pool_size=1 to avoid connection exhaustion."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        from polytrader.data.storage import get_database
        db = get_database()
        if hasattr(db, "_sync_engine") and db._sync_engine is not None:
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
            "options": "-c statement_timeout=300000",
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

# CTF Exchange contract addresses that create false "fresh wallet" alerts (G-052)
CTF_CONTRACTS = [
    "0x4bfb41d5b3570defd03c39a9a4d8de6bd8b8982e",  # Legacy
    "0xc5d563a36ae78145c45a50134d48a1215220f80a",  # Current (NegRisk)
]

# Trade size buckets for stratification
SIZE_BUCKETS = [
    ("$500-$1K", 500, 1000),
    ("$1K-$2K", 1000, 2000),
    ("$2K-$5K", 2000, 5000),
    ("$5K-$10K", 5000, 10000),
    ("$10K+", 10000, float("inf")),
]

# Wallet age buckets (hours)
AGE_BUCKETS = [
    ("very_fresh_<72h", 0, 72),
    ("fresh_72-168h", 72, 168),
    ("recent_168-336h", 168, 336),
]

# Suspicion score histogram bins
SCORE_BINS = [(round(b * 0.05, 2), round((b + 1) * 0.05, 2)) for b in range(20)]


# ============================================================================
# Phase A: Load alert data with resolution
# ============================================================================

def load_alerts_with_resolution(session) -> list[dict]:
    """Load fresh_wallet_alerts joined with market resolution data.

    Returns list of dicts with alert + outcome resolution info.
    """
    logger.info("Loading fresh_wallet_alerts with resolution data...")
    t0 = _time.time()

    query = text("""
        SELECT
            a.id,
            a.trader_address,
            a.market_id AS alert_market_id,
            a.outcome_id AS alert_outcome_id,
            a.alert_type,
            a.trade_size_usd,
            a.trade_side,
            a.wallet_age_hours,
            a.suspicion_score,
            a.confidence,
            a.trade_timestamp,
            a.position_pct_of_liquidity,
            o.is_winning
        FROM fresh_wallet_alerts a
        JOIN outcomes o ON a.outcome_id = o.clob_token_id
        JOIN markets m ON o.market_id = m.id
        WHERE m.status = 'resolved'
          AND a.trade_side IS NOT NULL
          AND a.trade_size_usd IS NOT NULL
          AND a.suspicion_score IS NOT NULL
    """)

    result = session.execute(query)
    rows = result.fetchall()

    alerts = []
    for row in rows:
        is_winning = row.is_winning
        trade_side = (row.trade_side or "").upper().strip()

        # Determine if trade was profitable
        if is_winning is None or trade_side not in ("BUY", "SELL"):
            continue

        # BUY on winning outcome = profitable; SELL on losing = profitable
        profitable = (trade_side == "BUY" and is_winning) or \
                     (trade_side == "SELL" and not is_winning)

        alerts.append({
            "id": row.id,
            "trader_address": (row.trader_address or "").lower(),
            "trade_size_usd": float(row.trade_size_usd or 0),
            "trade_side": trade_side,
            "wallet_age_hours": float(row.wallet_age_hours) if row.wallet_age_hours is not None else None,
            "suspicion_score": float(row.suspicion_score or 0),
            "confidence": float(row.confidence or 0),
            "profitable": profitable,
            "position_pct": float(row.position_pct_of_liquidity) if row.position_pct_of_liquidity else None,
        })

    elapsed = _time.time() - t0
    logger.info(f"Loaded {len(alerts)} evaluable alerts in {elapsed:.1f}s")
    return alerts


def load_total_alert_count(session) -> int:
    """Get total fresh_wallet_alerts count (for context)."""
    result = session.execute(text("SELECT COUNT(*) FROM fresh_wallet_alerts"))
    return result.scalar()


# ============================================================================
# Analysis 1: CTF Exchange Contamination
# ============================================================================

def analyze_ctf_contamination(alerts: list[dict]) -> dict:
    """Check how many alerts come from CTF Exchange contract addresses."""
    logger.info("A1: CTF Exchange contamination check...")

    ctf_set = set(c.lower() for c in CTF_CONTRACTS)

    ctf_alerts = [a for a in alerts if a["trader_address"] in ctf_set]
    non_ctf_alerts = [a for a in alerts if a["trader_address"] not in ctf_set]

    ctf_count = len(ctf_alerts)
    non_ctf_count = len(non_ctf_alerts)
    total = len(alerts)

    ctf_win_rate = (
        sum(1 for a in ctf_alerts if a["profitable"]) / ctf_count
        if ctf_count > 0 else None
    )
    non_ctf_win_rate = (
        sum(1 for a in non_ctf_alerts if a["profitable"]) / non_ctf_count
        if non_ctf_count > 0 else None
    )

    result = {
        "total_alerts": total,
        "ctf_contract_alerts": ctf_count,
        "ctf_pct": round(ctf_count / total * 100, 2) if total > 0 else 0,
        "ctf_win_rate": ctf_win_rate,
        "non_ctf_alerts": non_ctf_count,
        "non_ctf_win_rate": non_ctf_win_rate,
        "ctf_addresses_checked": CTF_CONTRACTS,
    }

    logger.info(
        f"  CTF alerts: {ctf_count}/{total} ({result['ctf_pct']:.1f}%) | "
        f"CTF win rate: {ctf_win_rate} | Non-CTF win rate: {non_ctf_win_rate}"
    )
    return result


# ============================================================================
# Analysis 2: Trade Size Stratification
# ============================================================================

def analyze_trade_size(alerts: list[dict]) -> dict:
    """Stratify win rate by trade size — does H3 monotonic pattern hold?"""
    logger.info("A2: Trade size stratification...")

    buckets = {}
    for label, lo, hi in SIZE_BUCKETS:
        bucket_alerts = [
            a for a in alerts
            if lo <= a["trade_size_usd"] < hi
        ]
        total = len(bucket_alerts)
        correct = sum(1 for a in bucket_alerts if a["profitable"])
        buckets[label] = {
            "range": f"${lo:,}-${hi:,}" if hi != float("inf") else f"${lo:,}+",
            "total": total,
            "correct": correct,
            "win_rate": round(correct / total, 4) if total > 0 else None,
        }
        wr = buckets[label]["win_rate"]
        logger.info(f"  {label}: {total} alerts, win rate = {wr}")

    # Check monotonicity
    rates = [b["win_rate"] for b in buckets.values() if b["win_rate"] is not None and b["total"] >= 10]
    is_monotonic = all(rates[i] <= rates[i + 1] for i in range(len(rates) - 1)) if len(rates) >= 2 else None

    return {
        "buckets": buckets,
        "is_monotonic": is_monotonic,
        "rates_checked": rates,
    }


# ============================================================================
# Analysis 3: Score Distribution & Discrimination
# ============================================================================

def analyze_score_distribution(alerts: list[dict]) -> dict:
    """Compute suspicion_score histogram and per-bin win rates."""
    logger.info("A3: Score distribution & discrimination...")

    bins = {}
    for lo, hi in SCORE_BINS:
        label = f"{lo:.2f}-{hi:.2f}"
        bin_alerts = [a for a in alerts if lo <= a["suspicion_score"] < hi]
        total = len(bin_alerts)
        correct = sum(1 for a in bin_alerts if a["profitable"])
        bins[label] = {
            "total": total,
            "correct": correct,
            "win_rate": round(correct / total, 4) if total > 0 else None,
        }

    # Find score range containing 90% of alerts
    sorted_scores = sorted(a["suspicion_score"] for a in alerts)
    n = len(sorted_scores)
    p5 = sorted_scores[int(n * 0.05)] if n > 20 else None
    p95 = sorted_scores[int(n * 0.95)] if n > 20 else None

    # Best bin (highest win rate with >= 20 samples)
    best_bin = max(
        ((label, b) for label, b in bins.items() if (b["total"] or 0) >= 20),
        key=lambda x: x[1]["win_rate"] or 0,
        default=(None, None),
    )

    # Entropy of score distribution (higher = more spread out)
    total_alerts = len(alerts)
    probs = [b["total"] / total_alerts for b in bins.values() if b["total"] > 0]
    entropy = -sum(p * math.log2(p) for p in probs if p > 0) if probs else 0

    result = {
        "histogram": bins,
        "p5_score": p5,
        "p95_score": p95,
        "score_range_90pct": f"{p5}-{p95}" if p5 is not None else None,
        "best_bin": best_bin[0] if best_bin[0] else None,
        "best_bin_win_rate": best_bin[1]["win_rate"] if best_bin[1] else None,
        "best_bin_sample": best_bin[1]["total"] if best_bin[1] else None,
        "entropy_bits": round(entropy, 3),
    }

    logger.info(
        f"  Score range (5-95%): {result['score_range_90pct']} | "
        f"Best bin: {result['best_bin']} @ {result['best_bin_win_rate']} (n={result['best_bin_sample']}) | "
        f"Entropy: {result['entropy_bits']} bits"
    )
    return result


# ============================================================================
# Analysis 4: Wallet Age Interaction
# ============================================================================

def analyze_wallet_age(alerts: list[dict]) -> dict:
    """Cross-tabulate wallet age with win rate and trade size."""
    logger.info("A4: Wallet age interaction...")

    # Filter to alerts with wallet_age_hours
    aged_alerts = [a for a in alerts if a["wallet_age_hours"] is not None]
    logger.info(f"  {len(aged_alerts)}/{len(alerts)} alerts have wallet_age_hours")

    age_buckets = {}
    for label, lo, hi in AGE_BUCKETS:
        bucket = [a for a in aged_alerts if lo <= a["wallet_age_hours"] < hi]
        total = len(bucket)
        correct = sum(1 for a in bucket if a["profitable"])
        avg_size = sum(a["trade_size_usd"] for a in bucket) / total if total > 0 else 0

        # Sub-stratify by trade size within age bucket
        large_trades = [a for a in bucket if a["trade_size_usd"] >= 5000]
        large_correct = sum(1 for a in large_trades if a["profitable"])

        age_buckets[label] = {
            "total": total,
            "correct": correct,
            "win_rate": round(correct / total, 4) if total > 0 else None,
            "avg_trade_size": round(avg_size, 2),
            "large_trades_5k_plus": len(large_trades),
            "large_win_rate": round(large_correct / len(large_trades), 4) if large_trades else None,
        }
        logger.info(
            f"  {label}: n={total}, win_rate={age_buckets[label]['win_rate']}, "
            f"avg_size=${avg_size:,.0f}, large(>$5K) n={len(large_trades)} "
            f"win_rate={age_buckets[label]['large_win_rate']}"
        )

    return {"buckets": age_buckets, "alerts_with_age": len(aged_alerts)}


# ============================================================================
# Analysis 5: Filtered Re-analysis
# ============================================================================

def analyze_filtered(alerts: list[dict], ctf_result: dict, size_result: dict) -> dict:
    """Apply noise filters and re-compute win rate."""
    logger.info("A5: Filtered re-analysis...")

    ctf_set = set(c.lower() for c in CTF_CONTRACTS)

    # Determine best trade size threshold from A2
    # Use lowest bucket with >58% win rate and >= 20 samples, or default $2K
    best_threshold = 2000
    for label, lo, hi in SIZE_BUCKETS:
        bucket = size_result["buckets"].get(label, {})
        wr = bucket.get("win_rate")
        n = bucket.get("total", 0)
        if wr is not None and wr >= 0.58 and n >= 20:
            best_threshold = lo
            break

    # Apply filters progressively and show impact
    stages = {}

    # Stage 0: Baseline (all alerts)
    total = len(alerts)
    correct = sum(1 for a in alerts if a["profitable"])
    stages["baseline"] = {
        "total": total,
        "correct": correct,
        "win_rate": round(correct / total, 4) if total > 0 else None,
    }

    # Stage 1: Remove CTF contracts
    no_ctf = [a for a in alerts if a["trader_address"] not in ctf_set]
    correct_nc = sum(1 for a in no_ctf if a["profitable"])
    stages["no_ctf"] = {
        "total": len(no_ctf),
        "removed": total - len(no_ctf),
        "correct": correct_nc,
        "win_rate": round(correct_nc / len(no_ctf), 4) if no_ctf else None,
    }

    # Stage 2: Remove CTF + raise trade size to $2K
    no_ctf_2k = [a for a in no_ctf if a["trade_size_usd"] >= 2000]
    correct_2k = sum(1 for a in no_ctf_2k if a["profitable"])
    stages["no_ctf_min_2k"] = {
        "total": len(no_ctf_2k),
        "correct": correct_2k,
        "win_rate": round(correct_2k / len(no_ctf_2k), 4) if no_ctf_2k else None,
    }

    # Stage 3: Remove CTF + raise trade size to $5K
    no_ctf_5k = [a for a in no_ctf if a["trade_size_usd"] >= 5000]
    correct_5k = sum(1 for a in no_ctf_5k if a["profitable"])
    stages["no_ctf_min_5k"] = {
        "total": len(no_ctf_5k),
        "correct": correct_5k,
        "win_rate": round(correct_5k / len(no_ctf_5k), 4) if no_ctf_5k else None,
    }

    # Stage 4: Best filter (no CTF + best threshold + very fresh wallet)
    no_ctf_best = [
        a for a in no_ctf
        if a["trade_size_usd"] >= best_threshold
        and a["wallet_age_hours"] is not None
        and a["wallet_age_hours"] < 72
    ]
    correct_best = sum(1 for a in no_ctf_best if a["profitable"])
    stages["best_filter"] = {
        "filters": f"no_ctf + trade>=${best_threshold} + age<72h",
        "total": len(no_ctf_best),
        "correct": correct_best,
        "win_rate": round(correct_best / len(no_ctf_best), 4) if no_ctf_best else None,
    }

    # Decision gate
    best_stage = max(
        stages.items(),
        key=lambda x: (x[1].get("win_rate") or 0) if (x[1].get("total", 0) >= 30) else 0,
    )
    gate_win_rate = best_stage[1].get("win_rate", 0) or 0
    gate_sample = best_stage[1].get("total", 0)
    decision = "PROCEED" if gate_win_rate >= 0.58 and gate_sample >= 30 else "SKIP"

    result = {
        "stages": stages,
        "best_stage": best_stage[0],
        "best_win_rate": gate_win_rate,
        "best_sample": gate_sample,
        "decision": decision,
        "reason": (
            f"Best filter '{best_stage[0]}': {gate_win_rate:.1%} win rate "
            f"with {gate_sample} samples "
            f"({'meets' if decision == 'PROCEED' else 'fails'} 58% gate)"
        ),
    }

    for name, stage in stages.items():
        wr = stage.get("win_rate")
        n = stage.get("total", 0)
        logger.info(f"  {name}: n={n}, win_rate={wr}")

    logger.info(f"  DECISION: {decision} — {result['reason']}")
    return result


# ============================================================================
# Main
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description="Insider signal diagnostic study")
    parser.add_argument(
        "--output",
        default="reports/analysis/insider_signal_diagnostic.json",
        help="Output JSON path",
    )
    args = parser.parse_args()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    logger.info("=" * 60)
    logger.info("Insider Signal Diagnostic Study")
    logger.info("=" * 60)

    t_start = _time.time()

    with get_session() as session:
        # Load data
        total_alerts = load_total_alert_count(session)
        logger.info(f"Total fresh_wallet_alerts in DB: {total_alerts}")

        alerts = load_alerts_with_resolution(session)
        if not alerts:
            logger.error("No evaluable alerts found. Aborting.")
            return

        logger.info(f"Evaluable alerts (resolved + trade_side): {len(alerts)}")
        logger.info(f"Match rate: {len(alerts) / total_alerts * 100:.1f}%")

    # Run analyses (all in-memory from here)
    a1 = analyze_ctf_contamination(alerts)
    a2 = analyze_trade_size(alerts)
    a3 = analyze_score_distribution(alerts)
    a4 = analyze_wallet_age(alerts)
    a5 = analyze_filtered(alerts, a1, a2)

    elapsed = _time.time() - t_start

    # Compile results
    results = {
        "run_timestamp": datetime.now(timezone.utc).isoformat(),
        "total_alerts_in_db": total_alerts,
        "evaluable_alerts": len(alerts),
        "match_rate_pct": round(len(alerts) / total_alerts * 100, 2) if total_alerts > 0 else 0,
        "baseline_win_rate": round(
            sum(1 for a in alerts if a["profitable"]) / len(alerts), 4
        ),
        "timing": {"total_seconds": round(elapsed, 1)},
        "analyses": {
            "a1_ctf_contamination": a1,
            "a2_trade_size": a2,
            "a3_score_distribution": a3,
            "a4_wallet_age": a4,
            "a5_filtered": a5,
        },
    }

    # Write output
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, default=str)

    logger.info(f"\nResults written to {output_path}")
    logger.info(f"Total time: {elapsed:.1f}s")

    # Print summary
    print("\n" + "=" * 60)
    print("INSIDER SIGNAL DIAGNOSTIC — SUMMARY")
    print("=" * 60)
    print(f"Total alerts: {total_alerts:,}")
    print(f"Evaluable: {len(alerts):,} ({results['match_rate_pct']}%)")
    print(f"Baseline win rate: {results['baseline_win_rate']:.1%}")
    print()
    print(f"A1 CTF contamination: {a1['ctf_contract_alerts']}/{a1['total_alerts']} ({a1['ctf_pct']:.1f}%)")
    print(f"A2 Trade size monotonic: {a2['is_monotonic']}")
    for label, bucket in a2["buckets"].items():
        wr = f"{bucket['win_rate']:.1%}" if bucket["win_rate"] is not None else "N/A"
        print(f"   {label}: n={bucket['total']}, win_rate={wr}")
    print(f"A3 Score entropy: {a3['entropy_bits']} bits, best bin: {a3['best_bin']} @ {a3['best_bin_win_rate']}")
    print(f"A4 Wallet age:")
    for label, bucket in a4["buckets"].items():
        wr = f"{bucket['win_rate']:.1%}" if bucket["win_rate"] is not None else "N/A"
        lwr = f"{bucket['large_win_rate']:.1%}" if bucket["large_win_rate"] is not None else "N/A"
        print(f"   {label}: n={bucket['total']}, win_rate={wr}, large(>$5K)={lwr}")
    print(f"A5 Best filter: {a5['best_stage']} → {a5['best_win_rate']:.1%} (n={a5['best_sample']})")
    print(f"   DECISION: {a5['decision']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
