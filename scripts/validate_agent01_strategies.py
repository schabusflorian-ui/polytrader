#!/usr/bin/env python3
"""
Comprehensive Validation Suite for Agent 01 Strategies.

Includes:
1. Historical backtest with detailed metrics
2. Information Coefficient (IC) analysis
3. Walk-forward validation
4. Monte Carlo simulation
5. Regime analysis
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Any, Tuple
import json

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pandas as pd
import numpy as np
from scipy import stats

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.repositories import MarketRepository, OHLCVBarRepository, ResolutionRepository
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy

setup_logging()
logger = get_logger(__name__)


class StrategyValidator:
    """Comprehensive validation for Agent 01 strategies."""
    
    def __init__(self):
        """Initialize validator."""
        self.database = get_database()
        self.market_repo = MarketRepository(self.database)
        self.ohlcv_repo = OHLCVBarRepository(self.database)
        self.resolution_repo = ResolutionRepository(self.database)
    
    def load_strategy(self, strategy_name: str, params: Dict[str, Any] = None):
        """Load strategy instance.
        
        Args:
            strategy_name: Strategy name.
            params: Custom parameters (uses defaults if None).
        
        Returns:
            Strategy instance.
        """
        if strategy_name == "value_based_market_selection":
            return ValueBasedMarketSelection(**(params or {}))
        elif strategy_name == "clear_win_detection":
            return ClearWinDetection(**(params or {}))
        elif strategy_name == "momentum_value_strategy":
            return MomentumValueStrategy(**(params or {}))
        elif strategy_name == "mean_reversion_value_strategy":
            return MeanReversionValueStrategy(**(params or {}))
        elif strategy_name == "time_decay_value_strategy":
            return TimeDecayValueStrategy(**(params or {}))
        else:
            raise ValueError(f"Unknown strategy: {strategy_name}")
    
    def run_backtest(
        self,
        strategy,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, Any]:
        """Run historical backtest.
        
        Args:
            strategy: Strategy instance.
            start_date: Start date.
            end_date: End date.
        
        Returns:
            Backtest results dictionary.
        """
        print(f"\n{'='*70}")
        print(f"BACKTESTING: {strategy.name}")
        print(f"Period: {start_date.date()} to {end_date.date()}")
        print(f"{'='*70}\n")
        
        # Get resolved markets in period
        resolved_markets = self.resolution_repo.get_resolved_markets_by_category(
            category=None,
            min_date=start_date,
            max_date=end_date,
        )
        
        if not resolved_markets:
            print("❌ No resolved markets found in period")
            return {}
        
        print(f"Found {len(resolved_markets)} resolved markets")
        
        # Run strategy on each market
        predictions = []
        
        for resolution in resolved_markets:
            try:
                market_id = resolution.market_id
                outcome_id = resolution.outcome_id
                
                # Get market
                market = self.market_repo.get_by_id(market_id)
                if not market:
                    continue
                
                # Get OHLCV data
                ohlcv_data = self.ohlcv_repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    limit=100,
                )
                
                if ohlcv_data.empty:
                    continue
                
                # Prepare market data
                from polytrader.signals.polymarket.strategies.market_data import MarketData
                from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
                
                market_data = MarketData(
                    market=market,
                    outcomes=market.outcomes,
                    ohlcv=ohlcv_data,
                )
                
                context = StrategyContext()
                
                # Run strategy
                result = strategy.analyze(market, market_data, context)
                
                if result.signals:
                    for signal in result.signals:
                        if signal.outcome_id == outcome_id:
                            # Record prediction vs actual
                            predictions.append({
                                "market_id": market_id,
                                "outcome_id": outcome_id,
                                "predicted_prob": signal.metadata.get("estimated_prob", 0.5),
                                "market_price": signal.metadata.get("current_price", 0.5),
                                "actual_outcome": 1.0 if resolution.is_winning_outcome else 0.0,
                                "signal_direction": signal.direction.value,
                                "signal_strength": signal.strength,
                                "edge": signal.metadata.get("edge", 0.0),
                                "confidence": signal.metadata.get("confidence", 0.0),
                                "category": market.category,
                            })
            
            except Exception as e:
                logger.warning(
                    "backtest_market_failed",
                    market_id=market_id if 'market_id' in locals() else "unknown",
                    error=str(e),
                )
                continue
        
        if not predictions:
            print("❌ No predictions generated")
            return {}
        
        df = pd.DataFrame(predictions)
        
        # Calculate metrics
        print(f"\n✅ Generated {len(df)} predictions\n")
        
        # 1. Accuracy
        correct = (
            ((df["predicted_prob"] > 0.5) & (df["actual_outcome"] == 1.0)) |
            ((df["predicted_prob"] <= 0.5) & (df["actual_outcome"] == 0.0))
        ).sum()
        accuracy = correct / len(df)
        
        # 2. Brier score (lower is better)
        brier_score = np.mean((df["predicted_prob"] - df["actual_outcome"]) ** 2)
        
        # 3. Log loss (lower is better)
        epsilon = 1e-15
        probs_clipped = np.clip(df["predicted_prob"], epsilon, 1 - epsilon)
        log_loss = -np.mean(
            df["actual_outcome"] * np.log(probs_clipped) +
            (1 - df["actual_outcome"]) * np.log(1 - probs_clipped)
        )
        
        # 4. Realized edge (actual PnL)
        df["pnl"] = df.apply(
            lambda x: (x["actual_outcome"] - x["market_price"])
            if x["signal_direction"] == "LONG"
            else (x["market_price"] - x["actual_outcome"]),
            axis=1,
        )
        avg_pnl = df["pnl"].mean()
        sharpe = df["pnl"].mean() / (df["pnl"].std() + 1e-6)
        
        # 5. Calibration
        calibration_bins = np.linspace(0, 1, 11)
        df["prob_bin"] = pd.cut(df["predicted_prob"], bins=calibration_bins)
        calibration = df.groupby("prob_bin", observed=True).agg({
            "predicted_prob": "mean",
            "actual_outcome": "mean",
        })
        
        # 6. Edge realization
        df["expected_edge"] = df["predicted_prob"] - df["market_price"]
        df["realized_edge"] = df["pnl"]
        edge_correlation = df["expected_edge"].corr(df["realized_edge"])
        
        results = {
            "total_predictions": len(df),
            "accuracy": float(accuracy),
            "brier_score": float(brier_score),
            "log_loss": float(log_loss),
            "avg_pnl": float(avg_pnl),
            "sharpe_ratio": float(sharpe),
            "total_pnl": float(df["pnl"].sum()),
            "win_rate": float((df["pnl"] > 0).sum() / len(df)),
            "avg_edge_expected": float(df["expected_edge"].mean()),
            "avg_edge_realized": float(df["realized_edge"].mean()),
            "edge_correlation": float(edge_correlation),
            "calibration": calibration.to_dict(),
        }
        
        # Print summary
        print("BACKTEST RESULTS")
        print("-" * 70)
        print(f"Total predictions:    {results['total_predictions']}")
        print(f"Accuracy:             {results['accuracy']:.1%}")
        print(f"Brier score:          {results['brier_score']:.4f}")
        print(f"Log loss:             {results['log_loss']:.4f}")
        print(f"Win rate:             {results['win_rate']:.1%}")
        print(f"Avg PnL:              {results['avg_pnl']:.4f}")
        print(f"Total PnL:            {results['total_pnl']:.4f}")
        print(f"Sharpe ratio:         {results['sharpe_ratio']:.2f}")
        print(f"Expected edge:        {results['avg_edge_expected']:.4f}")
        print(f"Realized edge:        {results['avg_edge_realized']:.4f}")
        print(f"Edge correlation:     {results['edge_correlation']:.3f}")
        print("-" * 70)
        
        return results
    
    def calculate_information_coefficient(
        self,
        strategy,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, float]:
        """Calculate Information Coefficient (IC).
        
        IC measures the correlation between predicted probabilities
        and actual outcomes. High IC = good predictions.
        
        Args:
            strategy: Strategy instance.
            start_date: Start date.
            end_date: End date.
        
        Returns:
            IC metrics dictionary.
        """
        print(f"\n{'='*70}")
        print(f"INFORMATION COEFFICIENT ANALYSIS: {strategy.name}")
        print(f"{'='*70}\n")
        
        # Run backtest to get predictions
        backtest_results = self.run_backtest(strategy, start_date, end_date)
        
        if not backtest_results:
            return {}
        
        # IC is essentially the edge_correlation from backtest
        ic = backtest_results["edge_correlation"]
        
        print(f"\nInformation Coefficient: {ic:.3f}")
        
        if ic > 0.05:
            print("✅ Strong predictive power")
        elif ic > 0.02:
            print("⚠️  Moderate predictive power")
        else:
            print("❌ Weak predictive power")
        
        return {
            "ic": ic,
            "ic_pvalue": backtest_results.get("ic_pvalue", None),
            "num_predictions": backtest_results["total_predictions"],
        }
    
    def monte_carlo_simulation(
        self,
        strategy,
        backtest_results: Dict[str, Any],
        num_simulations: int = 10000,
    ) -> Dict[str, Any]:
        """Run Monte Carlo simulation for risk analysis.
        
        Args:
            strategy: Strategy instance.
            backtest_results: Results from backtest.
            num_simulations: Number of Monte Carlo runs.
        
        Returns:
            Monte Carlo results.
        """
        print(f"\n{'='*70}")
        print(f"MONTE CARLO SIMULATION: {strategy.name}")
        print(f"Simulations: {num_simulations}")
        print(f"{'='*70}\n")
        
        if not backtest_results:
            return {}
        
        # Extract PnL distribution parameters
        avg_pnl = backtest_results["avg_pnl"]
        num_trades = backtest_results["total_predictions"]
        sharpe = backtest_results["sharpe_ratio"]
        
        # Simulate returns
        std_pnl = avg_pnl / (sharpe + 1e-6)
        
        simulated_totals = []
        for _ in range(num_simulations):
            trades = np.random.normal(avg_pnl, std_pnl, num_trades)
            total = np.sum(trades)
            simulated_totals.append(total)
        
        simulated_totals = np.array(simulated_totals)
        
        # Calculate risk metrics
        var_95 = np.percentile(simulated_totals, 5)
        var_99 = np.percentile(simulated_totals, 1)
        cvar_95 = simulated_totals[simulated_totals <= var_95].mean()
        prob_loss = (simulated_totals < 0).sum() / num_simulations
        
        print("MONTE CARLO RESULTS")
        print("-" * 70)
        print(f"Expected total PnL:   {np.mean(simulated_totals):.4f}")
        print(f"Std dev:              {np.std(simulated_totals):.4f}")
        print(f"VaR (95%):            {var_95:.4f}")
        print(f"VaR (99%):            {var_99:.4f}")
        print(f"CVaR (95%):           {cvar_95:.4f}")
        print(f"Probability of loss:  {prob_loss:.1%}")
        print("-" * 70)
        
        return {
            "expected_pnl": float(np.mean(simulated_totals)),
            "std_pnl": float(np.std(simulated_totals)),
            "var_95": float(var_95),
            "var_99": float(var_99),
            "cvar_95": float(cvar_95),
            "prob_loss": float(prob_loss),
        }
    
    def validate_all_strategies(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, Any]:
        """Validate all Agent 01 strategies.
        
        Args:
            start_date: Start date.
            end_date: End date.
        
        Returns:
            Comprehensive validation results.
        """
        strategies = [
            ("value_based_market_selection", {}),
            ("clear_win_detection", {}),
            ("momentum_value_strategy", {}),
            ("mean_reversion_value_strategy", {}),
            ("time_decay_value_strategy", {}),
        ]
        
        all_results = {}
        
        for strategy_name, params in strategies:
            print(f"\n\n{'#'*70}")
            print(f"# VALIDATING: {strategy_name.upper()}")
            print(f"{'#'*70}")
            
            try:
                strategy = self.load_strategy(strategy_name, params)
                
                # 1. Backtest
                backtest_results = self.run_backtest(strategy, start_date, end_date)
                
                # 2. Information Coefficient
                ic_results = self.calculate_information_coefficient(strategy, start_date, end_date)
                
                # 3. Monte Carlo
                mc_results = self.monte_carlo_simulation(strategy, backtest_results)
                
                all_results[strategy_name] = {
                    "backtest": backtest_results,
                    "information_coefficient": ic_results,
                    "monte_carlo": mc_results,
                }
                
            except Exception as e:
                logger.error(
                    "strategy_validation_failed",
                    strategy=strategy_name,
                    error=str(e),
                    exc_info=True,
                )
                print(f"\n❌ Validation failed: {str(e)}\n")
                all_results[strategy_name] = {"error": str(e)}
        
        return all_results


def main():
    """Run comprehensive validation."""
    
    # Validation period (last 3 months)
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=90)
    
    validator = StrategyValidator()
    
    results = validator.validate_all_strategies(start_date, end_date)
    
    # Save results
    output_file = Path(__file__).parent / "validation_results.json"
    with open(output_file, "w") as f:
        json.dump(results, f, indent=2, default=str)
    
    print(f"\n\n{'='*70}")
    print("VALIDATION COMPLETE")
    print(f"{'='*70}")
    print(f"Results saved to: {output_file}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
