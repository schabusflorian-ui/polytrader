#!/usr/bin/env python3
"""
Railway-Optimized Strategy Research Pipeline.

Runs strategy research with memory constraints suitable for Railway's 8GB limit.
Uses chunked processing, periodic GC, and checkpointing.

Configuration via environment variables:
    RESEARCH_STRATEGIES: Comma-separated strategy names, agent tag (e.g., "agent08"),
                         or "all" for all strategies. Default: all
    RESEARCH_START_DATE: Start date (YYYY-MM-DD). Default: 2023-01-01
    RESEARCH_END_DATE: End date (YYYY-MM-DD). Default: 2025-12-31
    RESEARCH_OOS_START: OOS start date (overrides ratio). Optional.
    RESEARCH_CAPITAL: Initial capital. Default: 10000
    RESEARCH_MAX_STRATEGIES_PER_BATCH: Max strategies per batch. Default: 5
    RESEARCH_CHECKPOINT_INTERVAL_MIN: Checkpoint interval in minutes. Default: 30
    RESEARCH_OUTPUT_DIR: Output directory. Default: /app/reports/research

Example Railway deployment:
    railway variables set RESEARCH_STRATEGIES=agent08
    railway up --service research
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import gc
import json
import os
import psutil
import signal
import time
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.backtest.research_runner import (
    ResearchConfig,
    StrategyResearchResult,
    StrategyResearchRunner,
    export_research_config,
    export_research_summary,
)
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry

setup_logging()
logger = get_logger(__name__)


# =============================================================================
# Strategies Excluded from Backtesting
# =============================================================================

# These strategies require live-collected data that doesn't exist in historical datasets
# (e.g., whale alerts, insider signals). They cannot be meaningfully backtested.
STRATEGIES_EXCLUDED_FROM_BACKTEST = frozenset({
    "insider_signal",        # Requires live insider_trading_signals table
    "whale_following",       # Requires live whale alerts from Polymarket
    # whale_following_enhanced: removed — NOW() fix (commit 24289d5) enables backtest
    "triangular_arbitrage",  # Requires analyze_cluster() not supported by backtest engine
})


# =============================================================================
# Configuration from Environment
# =============================================================================


class RailwayConfig:
    """Configuration loaded from environment variables."""

    def __init__(self):
        self.strategies_spec = os.environ.get("RESEARCH_STRATEGIES", "all")
        self.start_date = os.environ.get("RESEARCH_START_DATE", "2023-01-01")
        self.end_date = os.environ.get("RESEARCH_END_DATE", "2025-12-31")
        self.oos_start_date = os.environ.get("RESEARCH_OOS_START")
        self.capital = float(os.environ.get("RESEARCH_CAPITAL", "10000"))
        self.max_strategies_per_batch = int(
            os.environ.get("RESEARCH_MAX_STRATEGIES_PER_BATCH", "5")
        )
        self.checkpoint_interval_min = int(
            os.environ.get("RESEARCH_CHECKPOINT_INTERVAL_MIN", "30")
        )
        self.output_dir = Path(
            os.environ.get("RESEARCH_OUTPUT_DIR", "/app/reports/research")
        )

        # Lean mode: skip expensive category/regime analysis (saves ~60% runtime)
        self.skip_categories = os.environ.get("RESEARCH_SKIP_CATEGORIES", "false").lower() == "true"
        self.skip_regimes = os.environ.get("RESEARCH_SKIP_REGIMES", "false").lower() == "true"

        # Max markets per backtest chunk (lower = faster, less coverage)
        self.max_markets = int(os.environ.get("RESEARCH_MAX_MARKETS", "200"))

        # Memory thresholds (for 8GB Railway instance)
        self.memory_warning_mb = 6000  # Warn at 6GB
        self.memory_critical_mb = 7000  # Force GC at 7GB
        self.gc_interval_strategies = 3  # GC every N strategies

    def log_config(self):
        """Log configuration at WARNING level for Railway visibility."""
        logger.warning(
            "railway_research_config",
            strategies_spec=self.strategies_spec,
            start_date=self.start_date,
            end_date=self.end_date,
            capital=self.capital,
            max_markets=self.max_markets,
            skip_categories=self.skip_categories,
            skip_regimes=self.skip_regimes,
            output_dir=str(self.output_dir),
        )


# =============================================================================
# Memory Management
# =============================================================================


def get_memory_usage_mb() -> float:
    """Get current process memory usage in MB."""
    process = psutil.Process()
    return process.memory_info().rss / (1024 * 1024)


def check_memory(config: RailwayConfig) -> bool:
    """Check memory usage and trigger GC if needed.

    Returns:
        True if memory is OK, False if critically high.
    """
    mem_mb = get_memory_usage_mb()

    if mem_mb > config.memory_critical_mb:
        logger.warning(
            "memory_critical",
            memory_mb=round(mem_mb, 1),
            threshold_mb=config.memory_critical_mb,
        )
        gc.collect()
        time.sleep(1)
        mem_mb = get_memory_usage_mb()
        logger.info("memory_after_gc", memory_mb=round(mem_mb, 1))
        return mem_mb < config.memory_critical_mb

    elif mem_mb > config.memory_warning_mb:
        logger.warning(
            "memory_warning",
            memory_mb=round(mem_mb, 1),
            threshold_mb=config.memory_warning_mb,
        )
        gc.collect()

    return True


# =============================================================================
# Database Schema Verification
# =============================================================================


def ensure_affinity_table_exists(db) -> None:
    """Ensure strategy_market_affinity table exists.

    This is a safety check because the migration tracking can get out of sync
    with the actual schema state. We use CREATE TABLE IF NOT EXISTS to make
    this idempotent.
    """
    from sqlalchemy import text

    create_sql = """
    CREATE TABLE IF NOT EXISTS strategy_market_affinity (
        id SERIAL PRIMARY KEY,
        strategy_name VARCHAR(255) NOT NULL,
        category VARCHAR(255) NOT NULL,
        regime VARCHAR(100) NOT NULL,
        sharpe_ratio FLOAT DEFAULT 0.0,
        win_rate FLOAT DEFAULT 0.0,
        avg_pnl FLOAT DEFAULT 0.0,
        total_trades INTEGER DEFAULT 0,
        profit_factor FLOAT DEFAULT 0.0,
        max_drawdown_pct FLOAT DEFAULT 0.0,
        avg_edge FLOAT DEFAULT 0.0,
        sample_size INTEGER DEFAULT 0,
        confidence_score FLOAT DEFAULT 0.0,
        recent_sharpe FLOAT DEFAULT 0.0,
        baseline_sharpe FLOAT DEFAULT 0.0,
        edge_decay_rate FLOAT DEFAULT 0.0,
        last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_strategy_category_regime UNIQUE (strategy_name, category, regime)
    )
    """

    indexes_sql = [
        "CREATE INDEX IF NOT EXISTS idx_affinity_strategy ON strategy_market_affinity (strategy_name)",
        "CREATE INDEX IF NOT EXISTS idx_affinity_category ON strategy_market_affinity (category)",
        "CREATE INDEX IF NOT EXISTS idx_affinity_sharpe ON strategy_market_affinity (sharpe_ratio)",
        "CREATE INDEX IF NOT EXISTS idx_affinity_decay ON strategy_market_affinity (edge_decay_rate)",
        "CREATE INDEX IF NOT EXISTS idx_affinity_strategy_sharpe ON strategy_market_affinity (strategy_name, sharpe_ratio DESC)",
    ]

    try:
        with db.session() as session:
            # Create table
            session.execute(text(create_sql))
            session.commit()

            # Create indexes
            for idx_sql in indexes_sql:
                try:
                    session.execute(text(idx_sql))
                    session.commit()
                except Exception:
                    session.rollback()  # Index might exist

            logger.info("affinity_table_ensured", status="ok")
    except Exception as e:
        logger.warning("affinity_table_create_failed", error=str(e))


# =============================================================================
# Checkpointing (Database-backed for persistence across restarts)
# =============================================================================


class Checkpoint:
    """Manages research progress checkpointing via database.

    Uses PostgreSQL for checkpoint storage, ensuring progress survives
    container restarts, redeploys, and crashes.
    """

    # Unique run identifier to distinguish different research runs
    RUN_ID = os.environ.get("RESEARCH_RUN_ID", "default")

    def __init__(self, db, checkpoint_path: Path = None):
        """Initialize checkpoint with database connection.

        Args:
            db: Database instance for checkpoint storage.
            checkpoint_path: Legacy path (unused, kept for compatibility).
        """
        self.db = db
        self.completed_strategies: set[str] = set()
        self.results: list[dict] = []
        self._ensure_table()
        self._load()

    def _ensure_table(self):
        """Ensure checkpoint table exists."""
        from sqlalchemy import text

        create_sql = """
        CREATE TABLE IF NOT EXISTS research_checkpoint (
            id SERIAL PRIMARY KEY,
            run_id VARCHAR(255) NOT NULL,
            strategy_name VARCHAR(255) NOT NULL,
            result_json JSONB,
            completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_checkpoint_run_strategy UNIQUE (run_id, strategy_name)
        )
        """
        try:
            with self.db.session() as session:
                session.execute(text(create_sql))
                session.commit()
        except Exception as e:
            logger.warning("checkpoint_table_create_failed", error=str(e))

    def _load(self):
        """Load checkpoint from database.

        Partial checkpoints (strategy_name ending in '__partial') are loaded
        for informational purposes but do NOT mark the strategy as completed,
        so it will be re-run on restart.
        """
        from sqlalchemy import text

        try:
            with self.db.session() as session:
                result = session.execute(
                    text("""
                        SELECT strategy_name, result_json
                        FROM research_checkpoint
                        WHERE run_id = :run_id
                    """),
                    {"run_id": self.RUN_ID}
                )
                rows = result.fetchall()

                partial_count = 0
                for row in rows:
                    name = row[0]
                    if name.endswith("__partial"):
                        # Partial checkpoint — don't mark as completed
                        partial_count += 1
                        if row[1]:
                            data = row[1] if isinstance(row[1], dict) else json.loads(row[1])
                            print(
                                f"[CHECKPOINT] Found partial results for "
                                f"{name.replace('__partial', '')}: {data}",
                                flush=True,
                            )
                    else:
                        self.completed_strategies.add(name)
                        if row[1]:
                            self.results.append(row[1])

                if self.completed_strategies or partial_count:
                    logger.info(
                        "checkpoint_loaded_from_db",
                        run_id=self.RUN_ID,
                        completed_count=len(self.completed_strategies),
                        partial_count=partial_count,
                    )
        except Exception as e:
            logger.warning("checkpoint_load_failed", error=str(e))

    def save(self, force: bool = False):
        """No-op for database checkpoint (saved immediately on mark_completed)."""
        pass

    def mark_completed(self, strategy_name: str, result_summary: dict):
        """Mark a strategy as completed and persist to database."""
        from sqlalchemy import text

        self.completed_strategies.add(strategy_name)
        self.results.append(result_summary)

        try:
            with self.db.session() as session:
                session.execute(
                    text("""
                        INSERT INTO research_checkpoint (run_id, strategy_name, result_json)
                        VALUES (:run_id, :strategy_name, :result_json)
                        ON CONFLICT (run_id, strategy_name)
                        DO UPDATE SET result_json = :result_json, completed_at = NOW()
                    """),
                    {
                        "run_id": self.RUN_ID,
                        "strategy_name": strategy_name,
                        "result_json": json.dumps(result_summary),
                    }
                )
                session.commit()
                logger.info(
                    "checkpoint_saved_to_db",
                    strategy_name=strategy_name,
                    completed_count=len(self.completed_strategies),
                )
        except Exception as e:
            logger.error("checkpoint_save_failed", error=str(e))

    def is_completed(self, strategy_name: str) -> bool:
        """Check if strategy research is already completed."""
        return strategy_name in self.completed_strategies

    @classmethod
    def clear_run(cls, db, run_id: str = None):
        """Clear checkpoint for a specific run (useful for fresh starts)."""
        from sqlalchemy import text

        run_id = run_id or cls.RUN_ID
        try:
            with db.session() as session:
                session.execute(
                    text("DELETE FROM research_checkpoint WHERE run_id = :run_id"),
                    {"run_id": run_id}
                )
                session.commit()
                logger.info("checkpoint_cleared", run_id=run_id)
        except Exception as e:
            logger.error("checkpoint_clear_failed", error=str(e))


# =============================================================================
# Strategy Resolution
# =============================================================================


def resolve_strategies(spec: str) -> list[str]:
    """Resolve strategy specification to list of strategy names.

    Args:
        spec: "all", agent tag (e.g., "agent08"), or comma-separated names.

    Returns:
        List of strategy names (excluding those that can't be backtested).
    """
    registry = get_default_registry()
    all_strategies = registry.get_all_strategies()

    if spec.lower() == "all":
        strategies = [meta.name for meta in all_strategies]
    elif spec.startswith("agent"):
        # Check if it's an agent tag
        strategies = [
            meta.name
            for meta in all_strategies
            if spec in (meta.tags or [])
        ]
        if not strategies:
            # Treat as comma-separated list if no agent tag match
            strategies = [s.strip() for s in spec.split(",") if s.strip()]
    else:
        # Treat as comma-separated list
        strategies = [s.strip() for s in spec.split(",") if s.strip()]

    # Filter out strategies that can't be backtested (require live data)
    excluded = [s for s in strategies if s in STRATEGIES_EXCLUDED_FROM_BACKTEST]
    if excluded:
        logger.info(
            "excluding_strategies_without_backtest_data",
            excluded=excluded,
            reason="These strategies require live-collected data not available in historical datasets",
        )

    return [s for s in strategies if s not in STRATEGIES_EXCLUDED_FROM_BACKTEST]


# =============================================================================
# Main Research Loop
# =============================================================================


def run_railway_research(config: RailwayConfig) -> list[StrategyResearchResult]:
    """Run research with Railway-specific optimizations."""
    config.log_config()

    # Initialize
    db = get_database()
    config.output_dir.mkdir(parents=True, exist_ok=True)

    # Ensure affinity table exists (migrations tracking can get out of sync)
    ensure_affinity_table_exists(db)

    # Resolve strategies
    strategy_names = resolve_strategies(config.strategies_spec)
    logger.warning(
        "strategies_resolved",
        count=len(strategy_names),
        names=strategy_names[:5],  # Log first 5 for visibility
        max_markets=config.max_markets,
        skip_categories=config.skip_categories,
        skip_regimes=config.skip_regimes,
    )

    if not strategy_names:
        logger.error("no_strategies_found", spec=config.strategies_spec)
        return []

    print(f"[RESEARCH] Strategies resolved: {strategy_names}", flush=True)

    # Initialize checkpoint (database-backed for persistence across restarts)
    checkpoint = Checkpoint(db)
    print(f"[RESEARCH] Checkpoint loaded: {len(checkpoint.completed_strategies)} completed", flush=True)

    # Filter out already completed strategies
    remaining = [s for s in strategy_names if not checkpoint.is_completed(s)]
    print(f"[RESEARCH] Remaining: {len(remaining)} of {len(strategy_names)} — {remaining}", flush=True)
    logger.info(
        "checkpoint_status",
        total=len(strategy_names),
        completed=len(checkpoint.completed_strategies),
        remaining=len(remaining),
    )

    if not remaining:
        print("[RESEARCH] All strategies already completed (checkpoint). Clear checkpoint to re-run.", flush=True)
        return []

    # Parse dates
    start_date = datetime.strptime(config.start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end_date = datetime.strptime(config.end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    initial_capital = Decimal(str(config.capital))
    print(f"[RESEARCH] Period: {start_date.date()} to {end_date.date()}, capital=${initial_capital}", flush=True)

    # Research configuration (memory-optimized)
    research_config = ResearchConfig(
        train_ratio=0.60,
        purge_ratio=0.05,
        validation_ratio=0.15,
        oos_ratio=0.20,
        outer_folds=3,
        inner_folds=2,
        purge_days=7,
        wf_train_days=90,
        wf_test_days=30,
        wf_step_days=30,
        gc_interval_markets=100,
        max_markets_per_chunk=config.max_markets,
    )

    runner = StrategyResearchRunner(database=db, config=research_config)

    results: list[StrategyResearchResult] = []
    start_time = time.time()

    print(f"\n{'=' * 80}")
    print("RAILWAY STRATEGY RESEARCH PIPELINE")
    print(f"{'=' * 80}")
    print(f"\nPeriod: {start_date.date()} to {end_date.date()}")
    print(f"Strategies: {len(remaining)} remaining of {len(strategy_names)} total")
    print(f"Capital: ${initial_capital:,}")
    print(f"Output: {config.output_dir}")
    print(f"Memory Limit: {config.memory_critical_mb}MB")

    for i, strategy_name in enumerate(remaining, 1):
        logger.warning(
            "strategy_research_starting",
            strategy=strategy_name,
            progress=f"{i}/{len(remaining)}",
            memory_mb=round(get_memory_usage_mb(), 1),
        )
        print(f"\n[{i}/{len(remaining)}] Researching: {strategy_name}")
        print("-" * 60)

        # Memory check before each strategy
        if not check_memory(config):
            logger.error(
                "memory_exceeded",
                strategy=strategy_name,
                memory_mb=round(get_memory_usage_mb(), 1),
            )
            print(f"  SKIPPED: Memory limit exceeded")
            continue

        # Progress callback for intermediate checkpointing.
        # Saves core results (CV + WF + OOS) before category/regime analysis
        # so that a crash during those expensive phases doesn't lose all work.
        def _on_progress(phase: str, partial: dict):
            print(f"  [PHASE] {phase} complete: {partial}", flush=True)
            if phase == "core_complete":
                checkpoint.mark_completed(
                    f"{strategy_name}__partial",
                    {"name": strategy_name, "phase": "core", **partial},
                )
                print(f"  [CHECKPOINT] Core results saved", flush=True)

        try:
            result = runner.run_strategy_research(
                strategy_name=strategy_name,
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                categories_to_analyze=[] if config.skip_categories else None,
                regimes_to_analyze=[] if config.skip_regimes else None,
                progress_callback=_on_progress,
            )

            results.append(result)

            # Print summary
            status = "PASSED" if result.passed_validation else "FAILED"
            print(f"\n  Status: {status}")
            print(f"  OOS Sharpe: {result.oos_sharpe:.3f}")
            print(f"  Overfitting: {result.overfitting_score:.3f}")
            print(f"  Confidence: {result.confidence_level}")

            # Export config
            config_path = export_research_config(
                result, config.output_dir / "strategy_configs"
            )
            print(f"  Config: {config_path}")

            logger.warning(
                "strategy_research_completed",
                strategy=strategy_name,
                oos_sharpe=result.oos_sharpe,
                passed=result.passed_validation,
                total_trades=result.oos_total_trades,
                elapsed_min=round((time.time() - start_time) / 60, 1),
            )

            # Update checkpoint
            checkpoint.mark_completed(
                strategy_name,
                {
                    "name": strategy_name,
                    "oos_sharpe": result.oos_sharpe,
                    "passed": result.passed_validation,
                    "oos_total_trades": result.oos_total_trades,
                    "oos_win_rate": result.oos_win_rate,
                    "cv_sharpe": result.cv_sharpe,
                    "overfitting_score": result.overfitting_score,
                    "confidence_level": result.confidence_level,
                },
            )

        except Exception as e:
            logger.warning(
                "strategy_research_failed",
                strategy=strategy_name,
                error=str(e),
                elapsed_min=round((time.time() - start_time) / 60, 1),
            )
            print(f"\n  ERROR: {e}")

            # Still mark as completed to avoid infinite retry
            checkpoint.mark_completed(
                strategy_name,
                {
                    "name": strategy_name,
                    "error": str(e),
                    "passed": False,
                },
            )

        # Periodic GC
        if i % config.gc_interval_strategies == 0:
            gc.collect()
            mem_mb = get_memory_usage_mb()
            print(f"\n  Memory: {mem_mb:.0f}MB")

        # Checkpoint save
        checkpoint.save()

    # Final save
    checkpoint.save(force=True)

    # Export summary
    summary_path = config.output_dir / "research_summary.json"
    export_research_summary(results, summary_path)

    # Print final summary
    elapsed = time.time() - start_time
    print(f"\n{'=' * 80}")
    print("RESEARCH COMPLETE")
    print(f"{'=' * 80}")

    passed = [r for r in results if r.passed_validation]
    deployable = [r for r in results if r.is_deployable]

    print(f"\nTotal Researched: {len(results)}")
    print(f"Passed Validation: {len(passed)}")
    print(f"Deployable: {len(deployable)}")
    print(f"Elapsed Time: {elapsed / 60:.1f} minutes")
    print(f"Final Memory: {get_memory_usage_mb():.0f}MB")

    if deployable:
        print(f"\nDEPLOYABLE STRATEGIES:")
        for r in sorted(deployable, key=lambda x: x.oos_sharpe, reverse=True)[:10]:
            print(f"  {r.strategy_name:<40} Sharpe: {r.oos_sharpe:.3f}")

    print(f"\nSummary: {summary_path}")
    print(f"{'=' * 80}\n")

    return results


# =============================================================================
# Signal Handlers
# =============================================================================


def handle_shutdown(signum, frame):
    """Handle graceful shutdown."""
    logger.info("shutdown_signal_received", signal=signum)
    print("\nShutdown signal received. Saving checkpoint...")
    # Checkpoint is saved periodically, so just exit
    sys.exit(0)


# =============================================================================
# Entry Point
# =============================================================================


def main():
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGTERM, handle_shutdown)
    signal.signal(signal.SIGINT, handle_shutdown)

    config = RailwayConfig()

    logger.info(
        "railway_research_started",
        memory_mb=round(get_memory_usage_mb(), 1),
    )

    try:
        run_railway_research(config)
    except Exception as e:
        logger.error("railway_research_failed", error=str(e))
        raise


if __name__ == "__main__":
    main()
