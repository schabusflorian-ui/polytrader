#!/usr/bin/env python3
"""
Continuous Optimization Pipeline.

Runs strategy tournaments on a schedule, tracks results over time,
and maintains a persistent leaderboard for evolutionary strategy selection.

Key features:
- SQLite database for persistent results storage
- Rolling leaderboard with historical tracking
- Simple cron-compatible runner
- Evolutionary strategy ranking

Usage:
    # Run single tournament and update leaderboard
    python scripts/backtest/continuous_optimizer.py run
    
    # View current leaderboard
    python scripts/backtest/continuous_optimizer.py leaderboard
    
    # View strategy history
    python scripts/backtest/continuous_optimizer.py history --strategy time_decay_strategy
    
    # Export evolution report
    python scripts/backtest/continuous_optimizer.py report
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# Database path
DB_PATH = Path.home() / ".polytrader" / "backtest_results.db"


def init_database():
    """Initialize SQLite database for results tracking."""
    os.makedirs(DB_PATH.parent, exist_ok=True)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Tournament results table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tournament_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id TEXT UNIQUE NOT NULL,
            run_date TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            initial_capital REAL NOT NULL,
            strategies_entered INTEGER NOT NULL,
            strategies_completed INTEGER NOT NULL,
            run_time_seconds REAL NOT NULL
        )
    """)
    
    # Individual strategy scores
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS strategy_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id TEXT NOT NULL,
            strategy_name TEXT NOT NULL,
            sharpe_ratio REAL NOT NULL,
            total_return_pct REAL NOT NULL,
            max_drawdown_pct REAL NOT NULL,
            win_rate REAL NOT NULL,
            total_trades INTEGER NOT NULL,
            profit_factor REAL NOT NULL,
            sortino_ratio REAL NOT NULL,
            composite_score REAL NOT NULL,
            rank INTEGER NOT NULL,
            run_time_seconds REAL NOT NULL,
            error TEXT,
            FOREIGN KEY (tournament_id) REFERENCES tournament_runs(tournament_id)
        )
    """)
    
    # Aggregated leaderboard (rolling performance)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leaderboard (
            strategy_name TEXT PRIMARY KEY,
            tournaments_entered INTEGER DEFAULT 0,
            tournaments_won INTEGER DEFAULT 0,
            tournaments_top3 INTEGER DEFAULT 0,
            avg_composite_score REAL DEFAULT 0,
            avg_sharpe REAL DEFAULT 0,
            avg_return_pct REAL DEFAULT 0,
            best_sharpe REAL DEFAULT 0,
            worst_sharpe REAL DEFAULT 0,
            consistency_score REAL DEFAULT 0,
            last_updated TEXT,
            elo_rating REAL DEFAULT 1500
        )
    """)
    
    # Create indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_scores_tournament ON strategy_scores(tournament_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_scores_strategy ON strategy_scores(strategy_name)")
    
    conn.commit()
    conn.close()
    
    logger.info("database_initialized", path=str(DB_PATH))


def save_tournament_results(tournament_result: dict):
    """Save tournament results to database.
    
    Args:
        tournament_result: Dictionary from TournamentResult.
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Insert tournament run
    cursor.execute("""
        INSERT OR REPLACE INTO tournament_runs 
        (tournament_id, run_date, start_date, end_date, initial_capital, 
         strategies_entered, strategies_completed, run_time_seconds)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        tournament_result["tournament_id"],
        tournament_result["run_date"],
        tournament_result["start_date"],
        tournament_result["end_date"],
        tournament_result["initial_capital"],
        tournament_result["strategies_entered"],
        tournament_result["strategies_completed"],
        tournament_result["total_run_time_seconds"],
    ))
    
    # Insert strategy scores
    for rank, score in enumerate(tournament_result["leaderboard"], 1):
        cursor.execute("""
            INSERT INTO strategy_scores
            (tournament_id, strategy_name, sharpe_ratio, total_return_pct, 
             max_drawdown_pct, win_rate, total_trades, profit_factor,
             sortino_ratio, composite_score, rank, run_time_seconds, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tournament_result["tournament_id"],
            score["strategy_name"],
            score["sharpe_ratio"],
            score["total_return_pct"],
            score["max_drawdown_pct"],
            score["win_rate"],
            score["total_trades"],
            score["profit_factor"],
            score["sortino_ratio"],
            score["composite_score"],
            rank,
            score["run_time_seconds"],
            score.get("error"),
        ))
    
    conn.commit()
    conn.close()
    
    # Update aggregated leaderboard
    update_leaderboard()


def update_leaderboard():
    """Update aggregated leaderboard from historical results."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Get all unique strategies
    cursor.execute("SELECT DISTINCT strategy_name FROM strategy_scores WHERE error IS NULL")
    strategies = [row[0] for row in cursor.fetchall()]
    
    for strategy_name in strategies:
        # Calculate aggregate stats
        cursor.execute("""
            SELECT 
                COUNT(*) as tournaments,
                SUM(CASE WHEN rank = 1 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN rank <= 3 THEN 1 ELSE 0 END) as top3,
                AVG(composite_score) as avg_score,
                AVG(sharpe_ratio) as avg_sharpe,
                AVG(total_return_pct) as avg_return,
                MAX(sharpe_ratio) as best_sharpe,
                MIN(sharpe_ratio) as worst_sharpe
            FROM strategy_scores
            WHERE strategy_name = ? AND error IS NULL
        """, (strategy_name,))
        
        row = cursor.fetchone()
        
        # Calculate consistency (std of composite scores)
        cursor.execute("""
            SELECT composite_score FROM strategy_scores
            WHERE strategy_name = ? AND error IS NULL
            ORDER BY id DESC LIMIT 10
        """, (strategy_name,))
        recent_scores = [r[0] for r in cursor.fetchall()]
        
        if len(recent_scores) >= 2:
            import statistics
            consistency = 1 / (1 + statistics.stdev(recent_scores))  # Higher is more consistent
        else:
            consistency = 0.5
        
        # Simple ELO-like rating based on wins and top3 placements
        elo = 1500 + (row[1] * 50) + (row[2] * 20) + (row[3] * 100)
        
        # Update leaderboard
        cursor.execute("""
            INSERT OR REPLACE INTO leaderboard
            (strategy_name, tournaments_entered, tournaments_won, tournaments_top3,
             avg_composite_score, avg_sharpe, avg_return_pct, best_sharpe, worst_sharpe,
             consistency_score, last_updated, elo_rating)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            strategy_name,
            row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7],
            consistency,
            datetime.now(timezone.utc).isoformat(),
            elo,
        ))
    
    conn.commit()
    conn.close()


def get_leaderboard(top_n: int = 20) -> list[dict]:
    """Get current leaderboard.
    
    Args:
        top_n: Number of top strategies to return.
        
    Returns:
        List of strategy stats ordered by ELO rating.
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT 
            strategy_name, tournaments_entered, tournaments_won, tournaments_top3,
            avg_composite_score, avg_sharpe, avg_return_pct, best_sharpe,
            consistency_score, elo_rating
        FROM leaderboard
        ORDER BY elo_rating DESC
        LIMIT ?
    """, (top_n,))
    
    rows = cursor.fetchall()
    conn.close()
    
    return [
        {
            "strategy_name": row[0],
            "tournaments": row[1],
            "wins": row[2],
            "top3": row[3],
            "avg_score": round(row[4], 3),
            "avg_sharpe": round(row[5], 2),
            "avg_return": round(row[6], 1),
            "best_sharpe": round(row[7], 2),
            "consistency": round(row[8], 2),
            "elo_rating": round(row[9], 0),
        }
        for row in rows
    ]


def get_strategy_history(strategy_name: str, limit: int = 20) -> list[dict]:
    """Get historical performance for a strategy.
    
    Args:
        strategy_name: Strategy to look up.
        limit: Max records to return.
        
    Returns:
        List of historical scores.
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT 
            s.tournament_id, t.run_date, s.rank, s.composite_score,
            s.sharpe_ratio, s.total_return_pct, s.total_trades
        FROM strategy_scores s
        JOIN tournament_runs t ON s.tournament_id = t.tournament_id
        WHERE s.strategy_name = ? AND s.error IS NULL
        ORDER BY t.run_date DESC
        LIMIT ?
    """, (strategy_name, limit))
    
    rows = cursor.fetchall()
    conn.close()
    
    return [
        {
            "tournament_id": row[0],
            "date": row[1],
            "rank": row[2],
            "score": round(row[3], 3),
            "sharpe": round(row[4], 2),
            "return_pct": round(row[5], 1),
            "trades": row[6],
        }
        for row in rows
    ]


def run_continuous_optimization():
    """Run a tournament and update the leaderboard."""
    from scripts.backtest.strategy_tournament import run_tournament
    from dataclasses import asdict
    
    print("\n" + "=" * 80)
    print("🔄 CONTINUOUS OPTIMIZATION PIPELINE")
    print("=" * 80)
    
    # Initialize database
    init_database()
    
    # Run tournament
    result = run_tournament(
        output_path=None,  # We'll store in DB instead
    )
    
    # Save to database
    save_tournament_results(asdict(result))
    
    print("\n✅ Tournament results saved to database")
    
    # Show updated leaderboard
    show_leaderboard()


def show_leaderboard():
    """Display current leaderboard."""
    init_database()
    
    leaderboard = get_leaderboard(top_n=25)
    
    if not leaderboard:
        print("\n📊 No tournament results yet. Run a tournament first.")
        return
    
    print("\n" + "=" * 80)
    print("📊 STRATEGY LEADERBOARD (Evolutionary Rankings)")
    print("=" * 80)
    
    print(f"\n{'Rank':<5} {'Strategy':<30} {'ELO':>6} {'W/T':>7} {'Top3':>5} "
          f"{'AvgSharpe':>10} {'AvgRet':>8} {'Consist':>8}")
    print("-" * 90)
    
    for i, s in enumerate(leaderboard, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "  "
        wt = f"{s['wins']}/{s['tournaments']}"
        print(f"{medal}{i:<3} {s['strategy_name']:<30} {s['elo_rating']:>6.0f} {wt:>7} "
              f"{s['top3']:>5} {s['avg_sharpe']:>+10.2f} {s['avg_return']:>+7.1f}% "
              f"{s['consistency']:>8.2f}")
    
    print("\n" + "=" * 80)
    print("Legend: ELO = Cumulative rating, W/T = Wins/Tournaments, Consist = Performance consistency")
    print("=" * 80)


def show_strategy_history(strategy_name: str):
    """Show performance history for a strategy."""
    init_database()
    
    history = get_strategy_history(strategy_name)
    
    if not history:
        print(f"\n📊 No history found for strategy: {strategy_name}")
        return
    
    print("\n" + "=" * 80)
    print(f"📈 PERFORMANCE HISTORY: {strategy_name}")
    print("=" * 80)
    
    print(f"\n{'Date':<20} {'Rank':>5} {'Score':>8} {'Sharpe':>8} {'Return':>8} {'Trades':>7}")
    print("-" * 60)
    
    for h in history:
        date_str = h['date'][:10] if len(h['date']) >= 10 else h['date']
        print(f"{date_str:<20} {h['rank']:>5} {h['score']:>8.3f} {h['sharpe']:>+8.2f} "
              f"{h['return_pct']:>+7.1f}% {h['trades']:>7}")
    
    # Calculate trend
    if len(history) >= 3:
        recent_avg = sum(h['score'] for h in history[:3]) / 3
        older_avg = sum(h['score'] for h in history[3:6]) / max(len(history[3:6]), 1)
        
        if recent_avg > older_avg * 1.1:
            trend = "📈 IMPROVING"
        elif recent_avg < older_avg * 0.9:
            trend = "📉 DECLINING"
        else:
            trend = "➡️ STABLE"
        
        print(f"\n  Recent trend: {trend}")
    
    print("\n" + "=" * 80)


def generate_evolution_report(output_path: str = "reports/evolution_report.json"):
    """Generate evolution report with strategy rankings and trends."""
    init_database()
    
    leaderboard = get_leaderboard(top_n=50)
    
    # Get top strategies with history
    top_strategies = []
    for s in leaderboard[:10]:
        history = get_strategy_history(s['strategy_name'], limit=10)
        top_strategies.append({
            **s,
            "recent_history": history[:5],
        })
    
    report = {
        "report_date": datetime.now(timezone.utc).isoformat(),
        "total_strategies_tracked": len(leaderboard),
        "top_10_strategies": top_strategies,
        "full_leaderboard": leaderboard,
        "recommendations": [],
    }
    
    # Generate recommendations
    if top_strategies:
        best = top_strategies[0]
        report["recommendations"].append(
            f"DEPLOY: {best['strategy_name']} (ELO: {best['elo_rating']}, "
            f"Avg Sharpe: {best['avg_sharpe']:+.2f})"
        )
        
        # Find improving strategies
        for s in top_strategies[3:10]:
            history = get_strategy_history(s['strategy_name'], limit=6)
            if len(history) >= 4:
                recent = sum(h['score'] for h in history[:2]) / 2
                older = sum(h['score'] for h in history[2:4]) / 2
                if recent > older * 1.2:
                    report["recommendations"].append(
                        f"WATCH: {s['strategy_name']} - improving performance"
                    )
    
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    print(f"\n✅ Evolution report saved to: {output_path}")
    
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Continuous optimization pipeline for strategy evolution",
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # Run command
    run_parser = subparsers.add_parser("run", help="Run tournament and update leaderboard")
    
    # Leaderboard command
    lb_parser = subparsers.add_parser("leaderboard", help="Show current leaderboard")
    
    # History command
    hist_parser = subparsers.add_parser("history", help="Show strategy history")
    hist_parser.add_argument("--strategy", "-s", required=True, help="Strategy name")
    
    # Report command
    report_parser = subparsers.add_parser("report", help="Generate evolution report")
    report_parser.add_argument("--output", "-o", default="reports/evolution_report.json")
    
    args = parser.parse_args()
    
    if args.command == "run":
        run_continuous_optimization()
    elif args.command == "leaderboard":
        show_leaderboard()
    elif args.command == "history":
        show_strategy_history(args.strategy)
    elif args.command == "report":
        generate_evolution_report(args.output)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
