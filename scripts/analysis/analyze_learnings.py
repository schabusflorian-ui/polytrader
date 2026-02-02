#!/usr/bin/env python3
"""
Learnings Analyzer for Value Hunter Strategies.

Analyzes collected data from:
- Signal monitoring (signals_detected.jsonl)
- Paper trading (paper_trades.jsonl)

Generates insights for strategy improvement:
- Signal quality metrics
- Win rate by market conditions
- Strategy performance comparison
- Parameter optimization suggestions

Usage:
    python3 scripts/analyze_learnings.py --signals signals_detected.jsonl --trades paper_trades.jsonl
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)


class LearningsAnalyzer:
    """Analyze learnings from signal monitoring and paper trading."""
    
    def __init__(self, signals_file: str, trades_file: str):
        """Initialize analyzer.
        
        Args:
            signals_file: Path to signals JSONL file
            trades_file: Path to trades JSONL file
        """
        self.signals_file = Path(signals_file)
        self.trades_file = Path(trades_file)
        
        self.signals = []
        self.trades = []
    
    def load_data(self) -> None:
        """Load signals and trades data."""
        # Load signals
        if self.signals_file.exists():
            with open(self.signals_file) as f:
                for line in f:
                    try:
                        self.signals.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        
        # Load trades
        if self.trades_file.exists():
            with open(self.trades_file) as f:
                for line in f:
                    try:
                        self.trades.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    
    def analyze_signal_generation(self) -> dict:
        """Analyze signal generation patterns."""
        if not self.signals:
            return {"status": "no_data", "message": "No signals collected yet"}
        
        total_scans = len(self.signals)
        scans_with_signals = sum(1 for s in self.signals if any(
            r["signals"] > 0 for r in s["strategies"].values()
        ))
        
        # Strategy breakdown
        strategy_signals = defaultdict(int)
        for signal in self.signals:
            for strategy_name, result in signal["strategies"].items():
                strategy_signals[strategy_name] += result["signals"]
        
        # Category analysis
        category_signals = defaultdict(int)
        for signal in self.signals:
            if any(r["signals"] > 0 for r in signal["strategies"].values()):
                category_signals[signal["category"]] += 1
        
        # Volume analysis
        volume_buckets = {"low": 0, "medium": 0, "high": 0}
        for signal in self.signals:
            if any(r["signals"] > 0 for r in signal["strategies"].values()):
                volume = signal["volume_24h"]
                if volume < 1000:
                    volume_buckets["low"] += 1
                elif volume < 10000:
                    volume_buckets["medium"] += 1
                else:
                    volume_buckets["high"] += 1
        
        return {
            "total_scans": total_scans,
            "scans_with_signals": scans_with_signals,
            "signal_rate": scans_with_signals / total_scans if total_scans > 0 else 0,
            "strategy_signals": dict(strategy_signals),
            "category_signals": dict(category_signals),
            "volume_distribution": volume_buckets,
        }
    
    def analyze_trade_performance(self) -> dict:
        """Analyze paper trading performance."""
        if not self.trades:
            return {"status": "no_data", "message": "No trades executed yet"}
        
        closed_trades = [t for t in self.trades if t["status"] == "closed"]
        
        if not closed_trades:
            return {
                "status": "no_closed_trades",
                "total_trades": len(self.trades),
                "open_trades": len([t for t in self.trades if t["status"] == "open"]),
            }
        
        # Basic metrics
        winning_trades = [t for t in closed_trades if t["pnl"] > 0]
        losing_trades = [t for t in closed_trades if t["pnl"] <= 0]
        
        total_pnl = sum(t["pnl"] for t in closed_trades)
        avg_win = sum(t["pnl"] for t in winning_trades) / len(winning_trades) if winning_trades else 0
        avg_loss = sum(t["pnl"] for t in losing_trades) / len(losing_trades) if losing_trades else 0
        
        # Strategy performance
        strategy_performance = defaultdict(lambda: {"wins": 0, "losses": 0, "pnl": 0})
        for trade in closed_trades:
            strategy = trade["strategy"]
            if trade["pnl"] > 0:
                strategy_performance[strategy]["wins"] += 1
            else:
                strategy_performance[strategy]["losses"] += 1
            strategy_performance[strategy]["pnl"] += trade["pnl"]
        
        # Direction analysis
        long_trades = [t for t in closed_trades if t["direction"] == "LONG"]
        short_trades = [t for t in closed_trades if t["direction"] == "SHORT"]
        
        return {
            "total_trades": len(closed_trades),
            "winning_trades": len(winning_trades),
            "losing_trades": len(losing_trades),
            "win_rate": len(winning_trades) / len(closed_trades) if closed_trades else 0,
            "total_pnl": total_pnl,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "profit_factor": abs(avg_win / avg_loss) if avg_loss != 0 else float('inf'),
            "strategy_performance": dict(strategy_performance),
            "long_trades": len(long_trades),
            "short_trades": len(short_trades),
            "long_win_rate": len([t for t in long_trades if t["pnl"] > 0]) / len(long_trades) if long_trades else 0,
            "short_win_rate": len([t for t in short_trades if t["pnl"] > 0]) / len(short_trades) if short_trades else 0,
        }
    
    def generate_insights(self, signal_analysis: dict, trade_analysis: dict) -> list[str]:
        """Generate actionable insights.
        
        Args:
            signal_analysis: Signal generation analysis
            trade_analysis: Trade performance analysis
            
        Returns:
            List of insight strings
        """
        insights = []
        
        # Signal generation insights
        if signal_analysis.get("signal_rate"):
            rate = signal_analysis["signal_rate"] * 100
            if rate < 5:
                insights.append(f"⚠️  Low signal rate ({rate:.1f}%). Consider relaxing strategy parameters.")
            elif rate > 20:
                insights.append(f"⚠️  High signal rate ({rate:.1f}%). Strategies may be too aggressive.")
            else:
                insights.append(f"✅ Good signal rate ({rate:.1f}%). Strategies are selective.")
        
        # Strategy comparison
        if "strategy_signals" in signal_analysis:
            strategy_signals = signal_analysis["strategy_signals"]
            if strategy_signals:
                best_strategy = max(strategy_signals, key=strategy_signals.get)
                insights.append(f"📊 Most active strategy: {best_strategy} ({strategy_signals[best_strategy]} signals)")
        
        # Trading performance insights
        if trade_analysis.get("win_rate") is not None:
            win_rate = trade_analysis["win_rate"] * 100
            if win_rate < 40:
                insights.append(f"⚠️  Low win rate ({win_rate:.1f}%). Review entry criteria.")
            elif win_rate > 60:
                insights.append(f"✅ Strong win rate ({win_rate:.1f}%). Strategies are working well.")
            else:
                insights.append(f"📊 Moderate win rate ({win_rate:.1f}%). Room for improvement.")
        
        # Profit factor
        if trade_analysis.get("profit_factor"):
            pf = trade_analysis["profit_factor"]
            if pf < 1:
                insights.append(f"❌ Profit factor < 1 ({pf:.2f}). Losing money on average.")
            elif pf > 1.5:
                insights.append(f"✅ Strong profit factor ({pf:.2f}). Good risk/reward.")
            else:
                insights.append(f"📊 Profit factor {pf:.2f}. Marginally profitable.")
        
        # Direction bias
        if trade_analysis.get("long_win_rate") is not None and trade_analysis.get("short_win_rate") is not None:
            long_wr = trade_analysis["long_win_rate"] * 100
            short_wr = trade_analysis["short_win_rate"] * 100
            
            if abs(long_wr - short_wr) > 20:
                if long_wr > short_wr:
                    insights.append(f"📊 LONG bias detected ({long_wr:.1f}% vs {short_wr:.1f}%). Consider focusing on LONG positions.")
                else:
                    insights.append(f"📊 SHORT bias detected ({short_wr:.1f}% vs {long_wr:.1f}%). Consider focusing on SHORT positions.")
        
        return insights
    
    def generate_recommendations(self, signal_analysis: dict, trade_analysis: dict) -> list[str]:
        """Generate parameter optimization recommendations.
        
        Args:
            signal_analysis: Signal generation analysis
            trade_analysis: Trade performance analysis
            
        Returns:
            List of recommendation strings
        """
        recommendations = []
        
        # Based on signal rate
        if signal_analysis.get("signal_rate"):
            rate = signal_analysis["signal_rate"]
            
            if rate < 0.05:  # < 5%
                recommendations.append("Consider reducing margin_of_safety to 0.15 (from 0.20)")
                recommendations.append("Consider reducing min_edge_threshold to 0.03 (from 0.05)")
            elif rate > 0.20:  # > 20%
                recommendations.append("Consider increasing margin_of_safety to 0.25 (from 0.20)")
                recommendations.append("Consider increasing min_edge_threshold to 0.07 (from 0.05)")
        
        # Based on win rate
        if trade_analysis.get("win_rate") is not None:
            win_rate = trade_analysis["win_rate"]
            
            if win_rate < 0.40:
                recommendations.append("Win rate low. Consider increasing min_confidence to 0.75 (from 0.70)")
                recommendations.append("Review markets where trades lost and exclude similar conditions")
            elif win_rate > 0.65:
                recommendations.append("Win rate high. Could potentially be more aggressive with parameters")
        
        # Based on strategy performance
        if "strategy_performance" in trade_analysis:
            for strategy, perf in trade_analysis["strategy_performance"].items():
                total = perf["wins"] + perf["losses"]
                if total >= 5:  # Only recommend if sufficient data
                    win_rate = perf["wins"] / total
                    if win_rate < 0.35:
                        recommendations.append(f"⚠️  {strategy} underperforming ({win_rate*100:.1f}% win rate). Consider disabling.")
                    elif perf["pnl"] < 0:
                        recommendations.append(f"⚠️  {strategy} losing money. Review and tune parameters.")
        
        return recommendations
    
    def generate_report(self) -> None:
        """Generate comprehensive learnings report."""
        print("\n" + "=" * 70)
        print("VALUE HUNTER - LEARNINGS ANALYSIS")
        print("=" * 70)
        print(f"\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Load data
        self.load_data()
        
        print(f"\nData Loaded:")
        print(f"  Signals: {len(self.signals)} scans")
        print(f"  Trades: {len(self.trades)} trades")
        
        # Analyze
        signal_analysis = self.analyze_signal_generation()
        trade_analysis = self.analyze_trade_performance()
        
        # Print signal analysis
        print("\n" + "-" * 70)
        print("SIGNAL GENERATION ANALYSIS")
        print("-" * 70)
        
        if signal_analysis.get("total_scans"):
            print(f"Total Scans: {signal_analysis['total_scans']}")
            print(f"Scans with Signals: {signal_analysis['scans_with_signals']}")
            print(f"Signal Rate: {signal_analysis['signal_rate']*100:.1f}%")
            
            print(f"\nSignals by Strategy:")
            for strategy, count in signal_analysis["strategy_signals"].items():
                print(f"  {strategy}: {count}")
            
            print(f"\nSignals by Category:")
            for category, count in sorted(signal_analysis["category_signals"].items(), key=lambda x: x[1], reverse=True)[:5]:
                print(f"  {category}: {count}")
            
            print(f"\nVolume Distribution:")
            for bucket, count in signal_analysis["volume_distribution"].items():
                print(f"  {bucket}: {count}")
        else:
            print("⚠️  No signal data available yet")
        
        # Print trade analysis
        print("\n" + "-" * 70)
        print("TRADE PERFORMANCE ANALYSIS")
        print("-" * 70)
        
        if trade_analysis.get("total_trades"):
            print(f"Total Trades: {trade_analysis['total_trades']}")
            print(f"Winning Trades: {trade_analysis['winning_trades']}")
            print(f"Losing Trades: {trade_analysis['losing_trades']}")
            print(f"Win Rate: {trade_analysis['win_rate']*100:.1f}%")
            print(f"\nP&L Metrics:")
            print(f"  Total PnL: ${trade_analysis['total_pnl']:.2f}")
            print(f"  Avg Win: ${trade_analysis['avg_win']:.2f}")
            print(f"  Avg Loss: ${trade_analysis['avg_loss']:.2f}")
            print(f"  Profit Factor: {trade_analysis['profit_factor']:.2f}")
            
            print(f"\nStrategy Performance:")
            for strategy, perf in trade_analysis["strategy_performance"].items():
                total = perf["wins"] + perf["losses"]
                win_rate = perf["wins"] / total if total > 0 else 0
                print(f"  {strategy}:")
                print(f"    Trades: {total}, Win Rate: {win_rate*100:.1f}%, PnL: ${perf['pnl']:.2f}")
            
            print(f"\nDirection Analysis:")
            print(f"  LONG: {trade_analysis['long_trades']} trades, {trade_analysis['long_win_rate']*100:.1f}% win rate")
            print(f"  SHORT: {trade_analysis['short_trades']} trades, {trade_analysis['short_win_rate']*100:.1f}% win rate")
        else:
            print("⚠️  No closed trades yet")
        
        # Generate insights
        insights = self.generate_insights(signal_analysis, trade_analysis)
        
        if insights:
            print("\n" + "-" * 70)
            print("KEY INSIGHTS")
            print("-" * 70)
            for insight in insights:
                print(f"\n{insight}")
        
        # Generate recommendations
        recommendations = self.generate_recommendations(signal_analysis, trade_analysis)
        
        if recommendations:
            print("\n" + "-" * 70)
            print("RECOMMENDATIONS")
            print("-" * 70)
            for i, rec in enumerate(recommendations, 1):
                print(f"\n{i}. {rec}")
        
        print("\n" + "=" * 70)
        print("NEXT STEPS")
        print("=" * 70)
        
        if not self.signals:
            print("\n1. Start signal monitoring:")
            print("   python3 scripts/monitor_signals_continuous.py --interval 300")
        
        if not self.trades:
            print("\n2. Start paper trading:")
            print("   python3 scripts/paper_trading_simulator.py --capital 10000")
        
        if self.signals and len(self.signals) < 100:
            print(f"\n3. Collect more data (currently {len(self.signals)} scans)")
            print("   Let monitoring run for 24+ hours to gather sufficient data")
        
        if trade_analysis.get("total_trades") and trade_analysis["total_trades"] < 20:
            print(f"\n4. Execute more trades (currently {trade_analysis['total_trades']} trades)")
            print("   Need 20+ trades for statistical significance")
        
        if recommendations:
            print("\n5. Implement recommended parameter changes")
            print("   Test changes in paper trading before live deployment")
        
        print("\n" + "=" * 70 + "\n")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Analyze learnings from monitoring and trading")
    parser.add_argument(
        "--signals",
        type=str,
        default="signals_detected.jsonl",
        help="Signals file path",
    )
    parser.add_argument(
        "--trades",
        type=str,
        default="paper_trades.jsonl",
        help="Trades file path",
    )
    
    args = parser.parse_args()
    
    analyzer = LearningsAnalyzer(
        signals_file=args.signals,
        trades_file=args.trades,
    )
    
    analyzer.generate_report()


if __name__ == "__main__":
    main()
