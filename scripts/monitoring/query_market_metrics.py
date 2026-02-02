#!/usr/bin/env python3
"""
Query market metrics and find opportunities.

Quick command-line tool for exploring calculated metrics.

Usage:
    # Find undervalued markets
    python scripts/query_market_metrics.py undervalued
    
    # Get Kelly recommendations
    python scripts/query_market_metrics.py kelly
    
    # Find high momentum markets
    python scripts/query_market_metrics.py momentum
    
    # View dashboard for specific market
    python scripts/query_market_metrics.py dashboard --market-id 0x...
"""

import argparse
import sys

sys.path.insert(0, "src")

from polytrader.data.metrics.analyzer import MetricsAnalyzer


def cmd_undervalued(args):
    """Find undervalued markets."""
    analyzer = MetricsAnalyzer()
    
    opportunities = analyzer.get_undervalued_markets(
        min_value_ratio=args.min_value_ratio,
        min_liquidity=args.min_liquidity,
        min_edge=args.min_edge,
        limit=args.limit,
    )
    
    if not opportunities:
        print("No undervalued markets found matching criteria.")
        return
    
    print("\n" + "=" * 80)
    print("UNDERVALUED MARKETS (Like Low P/E Stocks)")
    print("=" * 80)
    
    for i, opp in enumerate(opportunities, 1):
        undervalued_pct = (opp['value_ratio'] - 1) * 100
        
        print(f"\n{i}. {opp['question'][:70]}")
        print(f"   Category: {opp['category']}")
        print(f"   Value Ratio: {opp['value_ratio']:.2f} (undervalued by {undervalued_pct:.1f}%)")
        print(f"   Edge: {opp['edge'] * 100:.1f}%")
        print(f"   Kelly Bet: {opp['kelly_fraction'] * 100:.1f}% of bankroll")
        print(f"   Liquidity: {opp['liquidity_score']:.0f}/100")
        print(f"   Mispricing Score: {opp['mispricing_score']:.0f}/100")
        print(f"   Implied Prob: {opp['implied_probability']:.1%} → True Prob: {opp['true_probability_estimate']:.1%}")
    
    print("\n" + "=" * 80)
    print(f"Found {len(opportunities)} opportunities")
    print("=" * 80)


def cmd_kelly(args):
    """Get Kelly criterion recommendations."""
    analyzer = MetricsAnalyzer()
    
    recommendations = analyzer.get_kelly_recommendations(
        max_kelly=args.max_kelly,
        min_edge=args.min_edge,
        min_liquidity=args.min_liquidity,
        limit=args.limit,
    )
    
    if not recommendations:
        print("No Kelly recommendations found matching criteria.")
        return
    
    print("\n" + "=" * 80)
    print("KELLY CRITERION RECOMMENDATIONS")
    print("=" * 80)
    print("Optimal position sizes for maximum long-term growth")
    print()
    
    for i, rec in enumerate(recommendations, 1):
        print(f"\n{i}. {rec['question'][:70]}")
        print(f"   Category: {rec['category']}")
        print(f"   💰 BET SIZE: {rec['kelly_percentage']:.1f}% of bankroll")
        print(f"   Edge: {rec['edge'] * 100:.1f}%")
        print(f"   Value Ratio: {rec['value_ratio']:.2f}")
        print(f"   Liquidity: {rec['liquidity_score']:.0f}/100")
        print(f"   Implied: {rec['implied_probability']:.1%} → True: {rec['true_probability_estimate']:.1%}")
    
    print("\n" + "=" * 80)
    print(f"Total recommended allocation: {sum(r['kelly_percentage'] for r in recommendations):.1f}%")
    print("Note: Use fractional Kelly (0.25x) for safety")
    print("=" * 80)


def cmd_momentum(args):
    """Find high momentum markets."""
    analyzer = MetricsAnalyzer()
    
    markets = analyzer.get_high_momentum_markets(
        min_momentum=args.min_momentum,
        min_liquidity=args.min_liquidity,
        limit=args.limit,
    )
    
    if not markets:
        print("No high momentum markets found matching criteria.")
        return
    
    print("\n" + "=" * 80)
    print("HIGH MOMENTUM MARKETS (Trend Following)")
    print("=" * 80)
    
    for i, market in enumerate(markets, 1):
        print(f"\n{i}. {market['question'][:70]}")
        print(f"   Category: {market['category']}")
        print(f"   Momentum: {market['momentum_score']:.0f}/100")
        print(f"   Price Velocity: {market['price_velocity']:.4f}")
        print(f"   Volatility (30d): {market['volatility_30d'] * 100:.1f}%")
        print(f"   Liquidity: {market['liquidity_score']:.0f}/100")
        if market['sharpe_ratio']:
            print(f"   Sharpe Ratio: {market['sharpe_ratio']:.2f}")
    
    print("\n" + "=" * 80)
    print(f"Found {len(markets)} momentum opportunities")
    print("=" * 80)


def cmd_dashboard(args):
    """Display market dashboard."""
    analyzer = MetricsAnalyzer()
    
    dashboard = analyzer.get_market_dashboard(
        market_id=args.market_id,
        outcome_id=args.outcome_id,
    )
    
    if not dashboard:
        print(f"No dashboard data found for market {args.market_id}")
        return
    
    print("\n" + "=" * 80)
    print("MARKET DASHBOARD")
    print("=" * 80)
    
    print(f"\nQuestion: {dashboard['question']}")
    print(f"Category: {dashboard['category']}")
    print(f"Status: {dashboard['status']}")
    if dashboard['end_date']:
        print(f"End Date: {dashboard['end_date']}")
    
    print(f"\n24h Volume: ${dashboard['volume_24h']:,.0f}" if dashboard['volume_24h'] else "")
    print(f"Liquidity: ${dashboard['liquidity']:,.0f}" if dashboard['liquidity'] else "")
    
    if dashboard.get('metrics_timestamp'):
        print(f"\n--- METRICS (as of {dashboard['metrics_timestamp']}) ---")
        
        print("\n📊 VALUE METRICS:")
        if dashboard.get('value_ratio'):
            undervalued = (dashboard['value_ratio'] - 1) * 100
            print(f"  Value Ratio: {dashboard['value_ratio']:.2f} ({undervalued:+.1f}% vs market)")
        if dashboard.get('edge'):
            print(f"  Edge: {dashboard['edge'] * 100:.1f}%")
        if dashboard.get('mispricing_score'):
            print(f"  Mispricing Score: {dashboard['mispricing_score']:.0f}/100")
        if dashboard.get('implied_probability') and dashboard.get('true_probability_estimate'):
            print(f"  Implied: {dashboard['implied_probability']:.1%} → True: {dashboard['true_probability_estimate']:.1%}")
        
        print("\n💧 LIQUIDITY METRICS:")
        if dashboard.get('liquidity_score'):
            print(f"  Liquidity Score: {dashboard['liquidity_score']:.0f}/100")
        if dashboard.get('spread_bps'):
            print(f"  Spread: {dashboard['spread_bps']:.0f} basis points")
        if dashboard.get('market_impact_1k'):
            print(f"  Impact ($1k trade): {dashboard['market_impact_1k'] * 100:.2f}%")
        
        print("\n📈 VOLATILITY & MOMENTUM:")
        if dashboard.get('volatility_30d'):
            print(f"  30d Volatility: {dashboard['volatility_30d'] * 100:.1f}%")
        if dashboard.get('atr_14'):
            print(f"  ATR (14): {dashboard['atr_14']:.4f}")
        if dashboard.get('momentum_score'):
            print(f"  Momentum: {dashboard['momentum_score']:.0f}/100")
        
        print("\n⚠️ RISK METRICS:")
        if dashboard.get('sharpe_ratio'):
            print(f"  Sharpe Ratio: {dashboard['sharpe_ratio']:.2f}")
        if dashboard.get('sortino_ratio'):
            print(f"  Sortino Ratio: {dashboard['sortino_ratio']:.2f}")
        if dashboard.get('var_95'):
            print(f"  VaR (95%): {dashboard['var_95']:.4f}")
        if dashboard.get('max_drawdown'):
            print(f"  Max Drawdown: {dashboard['max_drawdown'] * 100:.1f}%")
        if dashboard.get('kelly_fraction'):
            print(f"  Kelly Fraction: {dashboard['kelly_fraction'] * 100:.1f}% of bankroll")
        
        print("\n🎯 RESOLUTION METRICS:")
        if dashboard.get('days_to_resolution'):
            print(f"  Days to Resolution: {dashboard['days_to_resolution']}")
        if dashboard.get('resolution_confidence'):
            print(f"  Resolution Confidence: {dashboard['resolution_confidence']:.1%}")
    else:
        print("\n⚠️ No metrics available. Run backfill first:")
        print("   python scripts/backfill_market_metrics.py --market-id", args.market_id)
    
    print("\n" + "=" * 80)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Query market metrics and find opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Command to run')
    
    # Undervalued command
    undervalued_parser = subparsers.add_parser('undervalued', help='Find undervalued markets')
    undervalued_parser.add_argument('--min-value-ratio', type=float, default=1.15, help='Min value ratio (default: 1.15)')
    undervalued_parser.add_argument('--min-liquidity', type=float, default=50.0, help='Min liquidity score (default: 50)')
    undervalued_parser.add_argument('--min-edge', type=float, default=0.05, help='Min edge (default: 0.05)')
    undervalued_parser.add_argument('--limit', type=int, default=10, help='Max results (default: 10)')
    
    # Kelly command
    kelly_parser = subparsers.add_parser('kelly', help='Get Kelly criterion recommendations')
    kelly_parser.add_argument('--max-kelly', type=float, default=0.25, help='Max Kelly fraction (default: 0.25)')
    kelly_parser.add_argument('--min-edge', type=float, default=0.05, help='Min edge (default: 0.05)')
    kelly_parser.add_argument('--min-liquidity', type=float, default=50.0, help='Min liquidity score (default: 50)')
    kelly_parser.add_argument('--limit', type=int, default=10, help='Max results (default: 10)')
    
    # Momentum command
    momentum_parser = subparsers.add_parser('momentum', help='Find high momentum markets')
    momentum_parser.add_argument('--min-momentum', type=float, default=50.0, help='Min momentum score (default: 50)')
    momentum_parser.add_argument('--min-liquidity', type=float, default=50.0, help='Min liquidity score (default: 50)')
    momentum_parser.add_argument('--limit', type=int, default=10, help='Max results (default: 10)')
    
    # Dashboard command
    dashboard_parser = subparsers.add_parser('dashboard', help='View market dashboard')
    dashboard_parser.add_argument('--market-id', required=True, help='Market ID')
    dashboard_parser.add_argument('--outcome-id', help='Outcome ID (optional)')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Route to command handler
    try:
        if args.command == 'undervalued':
            cmd_undervalued(args)
        elif args.command == 'kelly':
            cmd_kelly(args)
        elif args.command == 'momentum':
            cmd_momentum(args)
        elif args.command == 'dashboard':
            cmd_dashboard(args)
        else:
            parser.print_help()
            sys.exit(1)
    
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(130)
    
    except Exception as e:
        print(f"\n✗ Error: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
