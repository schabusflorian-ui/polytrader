"""
Master validation script - runs all validation steps.

Executes:
1. Backtest comparison (baseline vs correlation-adjusted)
2. Correlation calibration (learn from data)
3. Threshold tuning (optimize variance threshold)
4. Generate comprehensive validation report
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import argparse
import json
import os

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


async def run_full_validation(
    start_date: str,
    end_date: str,
    bankroll: float,
    output_dir: str = "validation_results",
):
    """Run complete validation suite."""
    
    logger.info(
        "starting_full_validation",
        start_date=start_date,
        end_date=end_date,
        bankroll=bankroll,
    )
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    results = {
        'validation_date': datetime.now(timezone.utc).isoformat(),
        'backtest_period': {
            'start_date': start_date,
            'end_date': end_date,
        },
        'initial_bankroll': bankroll,
        'steps': {},
    }
    
    # Step 1: Backtest comparison
    print("\n" + "="*80)
    print("STEP 1: BACKTEST COMPARISON (Baseline vs Correlation-Adjusted)")
    print("="*80)
    
    try:
        from scripts.backtest_correlation_impact import CorrelationBacktestComparison
        
        start_dt = datetime.fromisoformat(start_date)
        end_dt = datetime.fromisoformat(end_date)
        
        comparison = CorrelationBacktestComparison(
            start_date=start_dt,
            end_date=end_dt,
            initial_bankroll=Decimal(str(bankroll)),
        )
        
        backtest_report = await comparison.run_comparison()
        
        # Save
        backtest_file = os.path.join(output_dir, "backtest_comparison.json")
        with open(backtest_file, 'w') as f:
            json.dump(backtest_report, f, indent=2, default=str)
        
        results['steps']['backtest'] = {
            'status': 'completed',
            'file': backtest_file,
            'summary': {
                'drawdown_reduction': backtest_report['comparison']['drawdown_reduction_pct'],
                'sharpe_improvement': backtest_report['comparison']['sharpe_improvement'],
                'passed': backtest_report['verdict']['pass_fail'],
            }
        }
        
        print(f"\n✅ Backtest comparison complete")
        print(f"   Drawdown reduction: {backtest_report['comparison']['drawdown_reduction_pct']:.1f}%")
        print(f"   Sharpe improvement: {backtest_report['comparison']['sharpe_improvement']:+.2f}")
        
    except Exception as e:
        logger.error("backtest_comparison_failed", error=str(e))
        results['steps']['backtest'] = {
            'status': 'failed',
            'error': str(e),
        }
        print(f"\n❌ Backtest comparison failed: {e}")
    
    # Step 2: Correlation calibration
    print("\n" + "="*80)
    print("STEP 2: CORRELATION CALIBRATION (Learn from Data)")
    print("="*80)
    
    try:
        from scripts.calibrate_correlation_defaults import CorrelationCalibrator
        
        calibrator = CorrelationCalibrator(lookback_days=90)
        calibration_report = await calibrator.run_calibration()
        
        # Save
        calibration_file = os.path.join(output_dir, "correlation_calibration.json")
        with open(calibration_file, 'w') as f:
            json.dump(calibration_report, f, indent=2, default=str)
        
        results['steps']['calibration'] = {
            'status': 'completed',
            'file': calibration_file,
            'summary': {
                'markets_analyzed': calibration_report['num_markets'],
                'correlations_computed': calibration_report['num_correlations_computed'],
                'category_updates': len(calibration_report['recommendations']['category_updates']),
                'keyword_updates': len(calibration_report['recommendations']['keyword_updates']),
                'new_keywords': len(calibration_report['recommendations']['new_keywords']),
            }
        }
        
        print(f"\n✅ Correlation calibration complete")
        print(f"   Markets analyzed: {calibration_report['num_markets']}")
        print(f"   Category updates recommended: {len(calibration_report['recommendations']['category_updates'])}")
        print(f"   New keywords found: {len(calibration_report['recommendations']['new_keywords'])}")
        
    except Exception as e:
        logger.error("correlation_calibration_failed", error=str(e))
        results['steps']['calibration'] = {
            'status': 'failed',
            'error': str(e),
        }
        print(f"\n❌ Correlation calibration failed: {e}")
    
    # Step 3: Threshold tuning
    print("\n" + "="*80)
    print("STEP 3: THRESHOLD TUNING (Optimize Variance Threshold)")
    print("="*80)
    
    try:
        from scripts.tune_variance_threshold import VarianceThresholdTuner
        
        start_dt = datetime.fromisoformat(start_date)
        end_dt = datetime.fromisoformat(end_date)
        
        tuner = VarianceThresholdTuner(
            start_date=start_dt,
            end_date=end_dt,
            initial_bankroll=Decimal(str(bankroll)),
        )
        
        tuning_report = await tuner.run_grid_search()
        
        # Save
        tuning_file = os.path.join(output_dir, "threshold_tuning.json")
        with open(tuning_file, 'w') as f:
            json.dump(tuning_report, f, indent=2, default=str)
        
        results['steps']['tuning'] = {
            'status': 'completed',
            'file': tuning_file,
            'summary': {
                'thresholds_tested': len(tuning_report['thresholds_tested']),
                'recommended_threshold': tuning_report['recommendation']['recommended_threshold'],
                'recommended_kelly': tuning_report['recommendation']['recommended_kelly_fraction'],
            }
        }
        
        print(f"\n✅ Threshold tuning complete")
        print(f"   Thresholds tested: {len(tuning_report['thresholds_tested'])}")
        print(f"   Recommended: {tuning_report['recommendation']['recommended_threshold']:.4f} "
              f"(Kelly {tuning_report['recommendation']['recommended_kelly_fraction']:.2%})")
        
    except Exception as e:
        logger.error("threshold_tuning_failed", error=str(e))
        results['steps']['tuning'] = {
            'status': 'failed',
            'error': str(e),
        }
        print(f"\n❌ Threshold tuning failed: {e}")
    
    # Step 4: Generate summary report
    print("\n" + "="*80)
    print("STEP 4: GENERATE VALIDATION SUMMARY")
    print("="*80)
    
    summary = _generate_validation_summary(results)
    
    # Save master report
    report_file = os.path.join(output_dir, "validation_report.json")
    results['summary'] = summary
    
    with open(report_file, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    
    # Save markdown report
    markdown_file = os.path.join(output_dir, "VALIDATION_REPORT.md")
    _generate_markdown_report(results, markdown_file)
    
    print(f"\n✅ Validation complete!")
    print(f"   Results saved to: {output_dir}/")
    print(f"   Summary report: {report_file}")
    print(f"   Markdown report: {markdown_file}")
    
    # Print final summary
    print("\n" + "="*80)
    print("VALIDATION SUMMARY")
    print("="*80)
    print(f"\n{summary['overall_status']}")
    print(f"\nKey Findings:")
    for finding in summary['key_findings']:
        print(f"  {finding}")
    if summary['concerns']:
        print(f"\nConcerns:")
        for concern in summary['concerns']:
            print(f"  {concern}")
    print(f"\n{summary['recommendation']}")
    print("="*80 + "\n")
    
    return results


def _generate_validation_summary(results: dict) -> dict:
    """Generate validation summary from all steps."""
    
    summary = {
        'overall_status': '',
        'key_findings': [],
        'concerns': [],
        'recommendation': '',
    }
    
    # Check each step
    backtest = results['steps'].get('backtest', {})
    calibration = results['steps'].get('calibration', {})
    tuning = results['steps'].get('tuning', {})
    
    passed_steps = sum(
        1 for step in [backtest, calibration, tuning]
        if step.get('status') == 'completed'
    )
    
    if passed_steps == 3:
        summary['overall_status'] = "✅ VALIDATION PASSED (3/3 steps completed)"
    elif passed_steps == 2:
        summary['overall_status'] = "⚠️ VALIDATION PARTIAL (2/3 steps completed)"
    else:
        summary['overall_status'] = "❌ VALIDATION FAILED (less than 2 steps completed)"
    
    # Backtest findings
    if backtest.get('status') == 'completed':
        drawdown_reduction = backtest['summary']['drawdown_reduction']
        sharpe_improvement = backtest['summary']['sharpe_improvement']
        
        if drawdown_reduction >= 20:
            summary['key_findings'].append(
                f"✅ Drawdown reduced by {drawdown_reduction:.1f}% (exceeds 20% target)"
            )
        else:
            summary['concerns'].append(
                f"⚠️ Drawdown only reduced by {drawdown_reduction:.1f}% (below 20% target)"
            )
        
        if sharpe_improvement > 0:
            summary['key_findings'].append(
                f"✅ Sharpe ratio improved by {sharpe_improvement:+.2f}"
            )
    else:
        summary['concerns'].append("❌ Backtest comparison did not complete")
    
    # Calibration findings
    if calibration.get('status') == 'completed':
        updates = calibration['summary']['category_updates']
        new_keywords = calibration['summary']['new_keywords']
        
        if updates > 0:
            summary['key_findings'].append(
                f"📊 {updates} category correlations need adjustment"
            )
        if new_keywords > 0:
            summary['key_findings'].append(
                f"🔑 {new_keywords} new keyword pairs discovered"
            )
    
    # Tuning findings
    if tuning.get('status') == 'completed':
        recommended_kelly = tuning['summary']['recommended_kelly']
        summary['key_findings'].append(
            f"🎯 Optimal Kelly fraction: {recommended_kelly:.2%}"
        )
    
    # Generate recommendation
    if passed_steps == 3 and drawdown_reduction >= 20:
        summary['recommendation'] = (
            "RECOMMENDATION: Deploy correlation-aware position sizing to production. "
            "Start with 50% of bankroll and scale to 100% after 2 weeks of monitoring."
        )
    elif passed_steps >= 2:
        summary['recommendation'] = (
            "RECOMMENDATION: Deploy with caution. "
            "Paper trade for 1 week before going live with real capital."
        )
    else:
        summary['recommendation'] = (
            "RECOMMENDATION: Do not deploy yet. "
            "Address validation failures before proceeding."
        )
    
    return summary


def _generate_markdown_report(results: dict, output_file: str):
    """Generate markdown validation report."""
    
    summary = results['summary']
    
    with open(output_file, 'w') as f:
        f.write("# Correlation-Aware Position Sizing - Validation Report\n\n")
        f.write(f"**Validation Date**: {results['validation_date']}\n\n")
        f.write(f"**Backtest Period**: {results['backtest_period']['start_date']} to {results['backtest_period']['end_date']}\n\n")
        
        f.write("## Overall Status\n\n")
        f.write(f"{summary['overall_status']}\n\n")
        
        f.write("## Key Findings\n\n")
        for finding in summary['key_findings']:
            f.write(f"- {finding}\n")
        
        if summary['concerns']:
            f.write("\n## Concerns\n\n")
            for concern in summary['concerns']:
                f.write(f"- {concern}\n")
        
        f.write(f"\n## Recommendation\n\n")
        f.write(f"{summary['recommendation']}\n\n")
        
        f.write("## Detailed Results\n\n")
        
        # Backtest
        if 'backtest' in results['steps']:
            f.write("### Backtest Comparison\n\n")
            backtest = results['steps']['backtest']
            if backtest['status'] == 'completed':
                f.write(f"- **Status**: ✅ Completed\n")
                f.write(f"- **Drawdown Reduction**: {backtest['summary']['drawdown_reduction']:.1f}%\n")
                f.write(f"- **Sharpe Improvement**: {backtest['summary']['sharpe_improvement']:+.2f}\n")
                f.write(f"- **Details**: See `{backtest['file']}`\n\n")
            else:
                f.write(f"- **Status**: ❌ Failed\n")
                f.write(f"- **Error**: {backtest.get('error', 'Unknown')}\n\n")
        
        # Calibration
        if 'calibration' in results['steps']:
            f.write("### Correlation Calibration\n\n")
            calibration = results['steps']['calibration']
            if calibration['status'] == 'completed':
                f.write(f"- **Status**: ✅ Completed\n")
                f.write(f"- **Markets Analyzed**: {calibration['summary']['markets_analyzed']}\n")
                f.write(f"- **Category Updates**: {calibration['summary']['category_updates']}\n")
                f.write(f"- **New Keywords**: {calibration['summary']['new_keywords']}\n")
                f.write(f"- **Details**: See `{calibration['file']}`\n\n")
            else:
                f.write(f"- **Status**: ❌ Failed\n")
                f.write(f"- **Error**: {calibration.get('error', 'Unknown')}\n\n")
        
        # Tuning
        if 'tuning' in results['steps']:
            f.write("### Threshold Tuning\n\n")
            tuning = results['steps']['tuning']
            if tuning['status'] == 'completed':
                f.write(f"- **Status**: ✅ Completed\n")
                f.write(f"- **Thresholds Tested**: {tuning['summary']['thresholds_tested']}\n")
                f.write(f"- **Recommended Threshold**: {tuning['summary']['recommended_threshold']:.4f}\n")
                f.write(f"- **Recommended Kelly**: {tuning['summary']['recommended_kelly']:.2%}\n")
                f.write(f"- **Details**: See `{tuning['file']}`\n\n")
            else:
                f.write(f"- **Status**: ❌ Failed\n")
                f.write(f"- **Error**: {tuning.get('error', 'Unknown')}\n\n")


async def main():
    """Run full validation suite."""
    
    parser = argparse.ArgumentParser(
        description='Run complete correlation validation suite'
    )
    parser.add_argument(
        '--start-date',
        type=str,
        default='2023-01-01',
        help='Start date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--end-date',
        type=str,
        default='2024-01-01',
        help='End date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--bankroll',
        type=float,
        default=10000.0,
        help='Initial bankroll'
    )
    parser.add_argument(
        '--output-dir',
        type=str,
        default='validation_results',
        help='Output directory for results'
    )
    
    args = parser.parse_args()
    
    await run_full_validation(
        start_date=args.start_date,
        end_date=args.end_date,
        bankroll=args.bankroll,
        output_dir=args.output_dir,
    )


if __name__ == "__main__":
    asyncio.run(main())
