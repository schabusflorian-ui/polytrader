"""
Comparison Analyzer - Analyze shadow mode results.

Reads shadow mode comparison data and generates insights.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class ComparisonInsights:
    """Insights from shadow mode comparisons."""
    
    n_comparisons: int
    date_range: tuple[datetime, datetime]
    
    # Size comparison
    avg_size_difference_pct: float
    size_diff_std: float
    hrp_larger_pct: float  # % of time HRP total size > baseline
    
    # Market selection
    avg_market_overlap: float
    avg_hrp_only: float
    avg_baseline_only: float
    
    # HRP metrics
    avg_portfolio_variance: Optional[float]
    avg_max_weight: Optional[float]
    max_category_exposure: dict[str, float]  # Max seen per category
    avg_optimization_duration_ms: Optional[float]
    
    # Quality checks
    category_violations: int  # Count of times category > limit
    optimization_failures: int
    
    # Recommendations
    ready_for_paper_trading: bool
    concerns: list[str]
    recommendations: list[str]


class ComparisonAnalyzer:
    """Analyzes shadow mode comparison results."""
    
    def __init__(self, input_file: str = "deployment/shadow_mode_results.jsonl"):
        """Initialize analyzer.
        
        Args:
            input_file: JSONL file with comparison results.
        """
        self.input_file = input_file
        self.comparisons: list[dict] = []
    
    def load_comparisons(self) -> int:
        """Load comparisons from file.
        
        Returns:
            Number of comparisons loaded.
        """
        self.comparisons = []
        
        try:
            with open(self.input_file, 'r') as f:
                for line in f:
                    if line.strip():
                        self.comparisons.append(json.loads(line))
        except FileNotFoundError:
            print(f"File not found: {self.input_file}")
            return 0
        
        return len(self.comparisons)
    
    def analyze(self, category_limits: Optional[dict[str, float]] = None) -> ComparisonInsights:
        """Analyze all comparisons and generate insights.
        
        Args:
            category_limits: Category exposure limits for violation detection.
        
        Returns:
            Insights from analysis.
        """
        if not self.comparisons:
            self.load_comparisons()
        
        if not self.comparisons:
            raise ValueError("No comparisons to analyze")
        
        if category_limits is None:
            category_limits = {
                'politics': 0.40,
                'crypto': 0.35,
                'sports': 0.30,
            }
        
        n = len(self.comparisons)
        
        # Date range
        timestamps = [datetime.fromisoformat(c['timestamp']) for c in self.comparisons]
        date_range = (min(timestamps), max(timestamps))
        
        # Size differences
        size_diffs = [c['comparison']['size_difference_pct'] for c in self.comparisons]
        avg_size_diff = sum(size_diffs) / n
        size_diff_std = (sum((x - avg_size_diff) ** 2 for x in size_diffs) / n) ** 0.5
        hrp_larger = sum(1 for d in size_diffs if d > 0) / n
        
        # Market selection
        overlaps = [c['comparison']['n_overlap'] for c in self.comparisons]
        hrp_only = [c['comparison']['n_hrp_only'] for c in self.comparisons]
        baseline_only = [c['comparison']['n_baseline_only'] for c in self.comparisons]
        
        avg_overlap = sum(overlaps) / n
        avg_hrp_only = sum(hrp_only) / n
        avg_baseline_only = sum(baseline_only) / n
        
        # HRP metrics
        variances = [c['hrp']['variance'] for c in self.comparisons if c['hrp']['variance']]
        avg_variance = sum(variances) / len(variances) if variances else None
        
        max_weights = [c['hrp']['max_weight'] for c in self.comparisons if c['hrp']['max_weight']]
        avg_max_weight = sum(max_weights) / len(max_weights) if max_weights else None
        
        durations = [c['hrp']['duration_ms'] for c in self.comparisons if c['hrp']['duration_ms']]
        avg_duration = sum(durations) / len(durations) if durations else None
        
        # Category exposure tracking
        max_category_exp = defaultdict(float)
        category_violations = 0
        
        for c in self.comparisons:
            cat_exp = c['hrp'].get('category_exposure', {})
            for cat, exp in cat_exp.items():
                max_category_exp[cat] = max(max_category_exp[cat], exp)
                
                # Check violations
                limit = category_limits.get(cat, 1.0)
                if exp > limit:
                    category_violations += 1
        
        # Optimization failures (missing HRP data)
        optimization_failures = sum(
            1 for c in self.comparisons
            if not c['hrp']['variance'] or c['hrp']['n_orders'] == 0
        )
        
        # Quality assessment
        concerns = []
        recommendations = []
        
        # Check for issues
        if category_violations > 0:
            concerns.append(f"Category violations: {category_violations} times")
            recommendations.append("Review category diversification filter")
        
        if optimization_failures > n * 0.05:
            concerns.append(f"Optimization failures: {optimization_failures}/{n} ({optimization_failures/n:.1%})")
            recommendations.append("Check scipy installation and price history data")
        
        if avg_max_weight and avg_max_weight > 0.30:
            concerns.append(f"High max weight: {avg_max_weight:.1%} avg")
            recommendations.append("Consider lowering max_weight constraint")
        
        if abs(avg_size_diff) > 0.50:
            concerns.append(f"Large size difference: {avg_size_diff:.1%} avg")
            recommendations.append("Review why HRP sizes differ significantly from baseline")
        
        # Positive signals
        if avg_variance and avg_variance < 0.05:
            recommendations.append("✅ Portfolio variance looks good")
        
        if category_violations == 0:
            recommendations.append("✅ No category violations - diversification working")
        
        if optimization_failures == 0:
            recommendations.append("✅ All optimizations successful")
        
        # Ready for paper trading?
        ready = (
            category_violations < 3 and
            optimization_failures < n * 0.05 and
            (avg_max_weight is None or avg_max_weight < 0.35)
        )
        
        if not ready:
            concerns.append("NOT READY for paper trading")
        else:
            recommendations.append("✅ READY for paper trading!")
        
        return ComparisonInsights(
            n_comparisons=n,
            date_range=date_range,
            avg_size_difference_pct=avg_size_diff,
            size_diff_std=size_diff_std,
            hrp_larger_pct=hrp_larger,
            avg_market_overlap=avg_overlap,
            avg_hrp_only=avg_hrp_only,
            avg_baseline_only=avg_baseline_only,
            avg_portfolio_variance=avg_variance,
            avg_max_weight=avg_max_weight,
            max_category_exposure=dict(max_category_exp),
            avg_optimization_duration_ms=avg_duration,
            category_violations=category_violations,
            optimization_failures=optimization_failures,
            ready_for_paper_trading=ready,
            concerns=concerns,
            recommendations=recommendations,
        )
    
    def print_report(self, insights: Optional[ComparisonInsights] = None):
        """Print analysis report.
        
        Args:
            insights: Insights to print (will analyze if not provided).
        """
        if insights is None:
            insights = self.analyze()
        
        print("\n" + "="*70)
        print("SHADOW MODE ANALYSIS REPORT")
        print("="*70)
        
        print(f"\n📊 Dataset")
        print(f"  Comparisons: {insights.n_comparisons}")
        print(f"  Date range:  {insights.date_range[0].date()} to {insights.date_range[1].date()}")
        
        print(f"\n💰 Size Comparison")
        print(f"  Avg difference:     {insights.avg_size_difference_pct:+.1%}")
        print(f"  Std deviation:      {insights.size_diff_std:.1%}")
        print(f"  HRP larger:         {insights.hrp_larger_pct:.0%} of time")
        
        print(f"\n🎯 Market Selection")
        print(f"  Avg overlap:        {insights.avg_market_overlap:.1f} markets")
        print(f"  Avg HRP only:       {insights.avg_hrp_only:.1f} markets")
        print(f"  Avg baseline only:  {insights.avg_baseline_only:.1f} markets")
        
        print(f"\n📈 HRP Metrics")
        if insights.avg_portfolio_variance:
            print(f"  Avg variance:       {insights.avg_portfolio_variance:.4f}")
        if insights.avg_max_weight:
            print(f"  Avg max weight:     {insights.avg_max_weight:.1%}")
        if insights.avg_optimization_duration_ms:
            print(f"  Avg duration:       {insights.avg_optimization_duration_ms:.0f}ms")
        
        print(f"\n🏷️  Category Exposure (Max Seen)")
        for cat, exp in sorted(insights.max_category_exposure.items()):
            print(f"  {cat:15s}  {exp:.1%}")
        
        print(f"\n⚠️  Quality Checks")
        print(f"  Category violations:    {insights.category_violations}")
        print(f"  Optimization failures:  {insights.optimization_failures}")
        
        if insights.concerns:
            print(f"\n🚨 Concerns")
            for concern in insights.concerns:
                print(f"  - {concern}")
        
        if insights.recommendations:
            print(f"\n💡 Recommendations")
            for rec in insights.recommendations:
                print(f"  - {rec}")
        
        print(f"\n{'='*70}")
        if insights.ready_for_paper_trading:
            print("✅ READY TO PROCEED TO PAPER TRADING")
        else:
            print("❌ NOT READY - ADDRESS CONCERNS FIRST")
        print("="*70 + "\n")
    
    def export_charts_data(self, output_file: str = "deployment/charts_data.json"):
        """Export data for visualization.
        
        Args:
            output_file: File to write chart data.
        """
        if not self.comparisons:
            self.load_comparisons()
        
        # Time series data
        timestamps = []
        size_diffs = []
        variances = []
        max_weights = []
        
        for c in self.comparisons:
            timestamps.append(c['timestamp'])
            size_diffs.append(c['comparison']['size_difference_pct'])
            variances.append(c['hrp'].get('variance'))
            max_weights.append(c['hrp'].get('max_weight'))
        
        # Category exposure over time
        category_series = defaultdict(list)
        for c in self.comparisons:
            cat_exp = c['hrp'].get('category_exposure', {})
            for cat in ['politics', 'crypto', 'sports']:
                category_series[cat].append(cat_exp.get(cat, 0.0))
        
        chart_data = {
            'timestamps': timestamps,
            'size_difference_pct': size_diffs,
            'portfolio_variance': variances,
            'max_weight': max_weights,
            'category_exposure': dict(category_series),
        }
        
        with open(output_file, 'w') as f:
            json.dump(chart_data, f, indent=2)
        
        print(f"Chart data exported to: {output_file}")


# CLI
if __name__ == "__main__":
    import sys
    
    analyzer = ComparisonAnalyzer()
    
    n_loaded = analyzer.load_comparisons()
    if n_loaded == 0:
        print("No comparison data found.")
        print("Run shadow mode first: python deployment/shadow_mode.py")
        sys.exit(1)
    
    print(f"Loaded {n_loaded} comparisons")
    
    # Analyze and print report
    insights = analyzer.analyze()
    analyzer.print_report(insights)
    
    # Export for charts
    analyzer.export_charts_data()
