#!/usr/bin/env python3
"""
Insider Trading Data Audit Script.

Audits available data for insider pattern analysis:
1. wallet_trades - Individual trades with wallet addresses
2. trader_profiles - Wallet performance aggregates
3. fresh_wallet_alerts - Suspicious activity alerts
4. insider_trading_signals - Generated trading signals
5. Resolved markets - Markets with known outcomes for retrospective analysis

Usage:
    python scripts/analysis/audit_insider_data.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from sqlalchemy import text
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


def audit_insider_data():
    """Run comprehensive audit of insider-related data."""
    
    db = get_database()
    
    print("\n" + "=" * 70)
    print("INSIDER TRADING DATA AUDIT")
    print(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)
    
    with db.session() as session:
        # =====================================================================
        # 1. MARKETS OVERVIEW
        # =====================================================================
        print("\n" + "-" * 70)
        print("1. MARKETS OVERVIEW")
        print("-" * 70)
        
        result = session.execute(text("""
            SELECT 
                COUNT(*) as total,
                COUNT(*) FILTER (WHERE status = 'open') as open_count,
                COUNT(*) FILTER (WHERE status = 'resolved') as resolved_count,
                COUNT(*) FILTER (WHERE status = 'closed') as closed_count
            FROM markets
        """))
        row = result.fetchone()
        
        print(f"  Total markets:        {row[0]:,}")
        print(f"  Open markets:         {row[1]:,}")
        print(f"  Resolved markets:     {row[2]:,}")
        print(f"  Closed markets:       {row[3]:,}")
        
        resolved_count = row[2] or 0
        
        # =====================================================================
        # 2. TRADER PROFILES
        # =====================================================================
        print("\n" + "-" * 70)
        print("2. TRADER PROFILES")
        print("-" * 70)
        
        result = session.execute(text("""
            SELECT 
                COUNT(*) as total_profiles,
                COUNT(*) FILTER (WHERE win_rate IS NOT NULL) as with_win_rate,
                COUNT(*) FILTER (WHERE win_rate > 0.75) as high_win_rate,
                COUNT(*) FILTER (WHERE win_rate > 0.85) as very_high_win_rate,
                COUNT(*) FILTER (WHERE is_fresh_wallet = TRUE) as fresh_wallets,
                COUNT(*) FILTER (WHERE total_trades >= 10) as sufficient_trades,
                AVG(win_rate) FILTER (WHERE win_rate IS NOT NULL) as avg_win_rate,
                MAX(win_rate) as max_win_rate
            FROM trader_profiles
        """))
        row = result.fetchone()
        
        print(f"  Total profiles:           {row[0]:,}")
        print(f"  With win rate data:       {row[1]:,}")
        print(f"  High win rate (>75%):     {row[2]:,}")
        print(f"  Very high win rate (>85%):{row[3]:,}")
        print(f"  Fresh wallets:            {row[4]:,}")
        print(f"  With 10+ trades:          {row[5]:,}")
        print(f"  Average win rate:         {row[6]:.1%}" if row[6] else "  Average win rate:         N/A")
        print(f"  Max win rate:             {row[7]:.1%}" if row[7] else "  Max win rate:             N/A")
        
        # Check for wallet age data
        result = session.execute(text("""
            SELECT 
                COUNT(*) FILTER (WHERE wallet_age_hours IS NOT NULL) as with_age,
                COUNT(*) FILTER (WHERE first_seen_timestamp IS NOT NULL) as with_first_seen,
                AVG(wallet_age_hours) FILTER (WHERE wallet_age_hours IS NOT NULL) as avg_age_hours
            FROM trader_profiles
        """))
        row = result.fetchone()
        
        print(f"  With wallet age data:     {row[0]:,}")
        print(f"  With first seen timestamp:{row[1]:,}")
        print(f"  Average wallet age:       {row[2]:.1f} hours" if row[2] else "  Average wallet age:       N/A")
        
        # =====================================================================
        # 3. WALLET TRADES TABLE
        # =====================================================================
        print("\n" + "-" * 70)
        print("3. WALLET TRADES (Individual Trade Records)")
        print("-" * 70)
        
        # Check if table exists and has data
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_trades,
                    COUNT(DISTINCT trader_address) as unique_wallets,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(*) FILTER (WHERE is_first_trade = TRUE) as first_trades,
                    COUNT(*) FILTER (WHERE is_large_trade = TRUE) as large_trades,
                    MIN(timestamp) as earliest,
                    MAX(timestamp) as latest,
                    SUM(size_usd) as total_volume
                FROM wallet_trades
            """))
            row = result.fetchone()
            
            print(f"  Total trade records:      {row[0]:,}")
            print(f"  Unique wallets:           {row[1]:,}")
            print(f"  Unique markets:           {row[2]:,}")
            print(f"  First trades flagged:     {row[3]:,}")
            print(f"  Large trades (>$5k):      {row[4]:,}")
            print(f"  Date range:               {row[5]} to {row[6]}" if row[5] else "  Date range:               No data")
            print(f"  Total volume:             ${row[7]:,.2f}" if row[7] else "  Total volume:             $0")
            
            wallet_trades_count = row[0] or 0
            
            if wallet_trades_count > 0:
                # Distribution by size
                result = session.execute(text("""
                    SELECT 
                        COUNT(*) FILTER (WHERE size_usd < 1000) as small,
                        COUNT(*) FILTER (WHERE size_usd >= 1000 AND size_usd < 5000) as medium,
                        COUNT(*) FILTER (WHERE size_usd >= 5000 AND size_usd < 25000) as large,
                        COUNT(*) FILTER (WHERE size_usd >= 25000) as very_large
                    FROM wallet_trades
                """))
                row = result.fetchone()
                print(f"\n  Trade size distribution:")
                print(f"    < $1k:      {row[0]:,}")
                print(f"    $1k-$5k:    {row[1]:,}")
                print(f"    $5k-$25k:   {row[2]:,}")
                print(f"    > $25k:     {row[3]:,}")
        except Exception as e:
            print(f"  ERROR: Could not query wallet_trades: {e}")
            wallet_trades_count = 0
        
        # =====================================================================
        # 4. FRESH WALLET ALERTS
        # =====================================================================
        print("\n" + "-" * 70)
        print("4. FRESH WALLET ALERTS")
        print("-" * 70)
        
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_alerts,
                    COUNT(DISTINCT trader_address) as unique_wallets,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(*) FILTER (WHERE suspicion_score > 0.7) as high_suspicion,
                    COUNT(*) FILTER (WHERE resolved = TRUE) as resolved_alerts,
                    COUNT(*) FILTER (WHERE was_profitable = TRUE) as profitable_alerts,
                    COUNT(*) FILTER (WHERE signal_generated = TRUE) as signal_generated,
                    AVG(suspicion_score) as avg_suspicion,
                    MIN(created_at) as earliest,
                    MAX(created_at) as latest
                FROM fresh_wallet_alerts
            """))
            row = result.fetchone()
            
            print(f"  Total alerts:             {row[0]:,}")
            print(f"  Unique wallets:           {row[1]:,}")
            print(f"  Unique markets:           {row[2]:,}")
            print(f"  High suspicion (>0.7):    {row[3]:,}")
            print(f"  Resolved alerts:          {row[4]:,}")
            print(f"  Profitable alerts:        {row[5]:,}")
            print(f"  Signals generated:        {row[6]:,}")
            print(f"  Avg suspicion score:      {row[7]:.2f}" if row[7] else "  Avg suspicion score:      N/A")
            print(f"  Date range:               {row[8]} to {row[9]}" if row[8] else "  Date range:               No data")
            
            fresh_wallet_alerts_count = row[0] or 0
            
            if fresh_wallet_alerts_count > 0:
                # Alert type distribution
                result = session.execute(text("""
                    SELECT alert_type, COUNT(*) as count
                    FROM fresh_wallet_alerts
                    GROUP BY alert_type
                    ORDER BY count DESC
                """))
                print(f"\n  Alert type distribution:")
                for row in result:
                    print(f"    {row[0]}: {row[1]:,}")
        except Exception as e:
            print(f"  ERROR: Could not query fresh_wallet_alerts: {e}")
            fresh_wallet_alerts_count = 0
        
        # =====================================================================
        # 5. INSIDER TRADING SIGNALS
        # =====================================================================
        print("\n" + "-" * 70)
        print("5. INSIDER TRADING SIGNALS")
        print("-" * 70)
        
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_signals,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(*) FILTER (WHERE status = 'active') as active_signals,
                    COUNT(*) FILTER (WHERE executed = TRUE) as executed_signals,
                    COUNT(*) FILTER (WHERE closed = TRUE) as closed_signals,
                    COUNT(*) FILTER (WHERE was_profitable = TRUE) as profitable_signals,
                    AVG(strength) as avg_strength,
                    AVG(confidence) as avg_confidence,
                    SUM(realized_pnl) FILTER (WHERE realized_pnl IS NOT NULL) as total_pnl,
                    MIN(generated_at) as earliest,
                    MAX(generated_at) as latest
                FROM insider_trading_signals
            """))
            row = result.fetchone()
            
            print(f"  Total signals:            {row[0]:,}")
            print(f"  Unique markets:           {row[1]:,}")
            print(f"  Active signals:           {row[2]:,}")
            print(f"  Executed signals:         {row[3]:,}")
            print(f"  Closed signals:           {row[4]:,}")
            print(f"  Profitable signals:       {row[5]:,}")
            print(f"  Avg strength:             {row[6]:.2f}" if row[6] else "  Avg strength:             N/A")
            print(f"  Avg confidence:           {row[7]:.2f}" if row[7] else "  Avg confidence:           N/A")
            print(f"  Total realized PnL:       ${row[8]:,.2f}" if row[8] else "  Total realized PnL:       $0")
            print(f"  Date range:               {row[9]} to {row[10]}" if row[9] else "  Date range:               No data")
            
            insider_signals_count = row[0] or 0
            closed_signals = row[4] or 0
            profitable_signals = row[5] or 0
            
            if insider_signals_count > 0:
                # Win rate calculation
                if closed_signals > 0:
                    win_rate = profitable_signals / closed_signals
                    print(f"\n  Signal win rate:          {win_rate:.1%} ({profitable_signals}/{closed_signals})")
                
                # Source type distribution
                result = session.execute(text("""
                    SELECT source_type, COUNT(*) as count,
                           AVG(strength) as avg_strength,
                           COUNT(*) FILTER (WHERE was_profitable = TRUE) as profitable
                    FROM insider_trading_signals
                    GROUP BY source_type
                    ORDER BY count DESC
                """))
                print(f"\n  Signal source distribution:")
                for row in result:
                    print(f"    {row[0]}: {row[1]:,} signals, avg strength {row[2]:.2f}, {row[3] or 0} profitable")
        except Exception as e:
            print(f"  ERROR: Could not query insider_trading_signals: {e}")
            insider_signals_count = 0
        
        # =====================================================================
        # 6. INSIDER SCORES (from InsiderDetector)
        # =====================================================================
        print("\n" + "-" * 70)
        print("6. INSIDER SCORES (Pattern Analysis)")
        print("-" * 70)
        
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_scores,
                    COUNT(DISTINCT trader_id) as unique_traders,
                    COUNT(*) FILTER (WHERE flagged_for_review = TRUE) as flagged,
                    COUNT(*) FILTER (WHERE insider_score > 0.7) as high_score,
                    AVG(insider_score) as avg_score,
                    AVG(win_rate) as avg_win_rate,
                    MAX(insider_score) as max_score
                FROM insider_scores
            """))
            row = result.fetchone()
            
            print(f"  Total scores:             {row[0]:,}")
            print(f"  Unique traders:           {row[1]:,}")
            print(f"  Flagged for review:       {row[2]:,}")
            print(f"  High score (>0.7):        {row[3]:,}")
            print(f"  Avg insider score:        {row[4]:.2f}" if row[4] else "  Avg insider score:        N/A")
            print(f"  Avg win rate:             {row[5]:.1%}" if row[5] else "  Avg win rate:             N/A")
            print(f"  Max insider score:        {row[6]:.2f}" if row[6] else "  Max insider score:        N/A")
        except Exception as e:
            print(f"  ERROR: Could not query insider_scores: {e}")
        
        # =====================================================================
        # 7. WALLET CLUSTERS
        # =====================================================================
        print("\n" + "-" * 70)
        print("7. WALLET CLUSTERS (Coordinated Trading)")
        print("-" * 70)
        
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_clusters,
                    SUM(member_count) as total_members,
                    COUNT(*) FILTER (WHERE is_insider_cluster = TRUE) as insider_clusters,
                    AVG(confidence) as avg_confidence,
                    AVG(insider_score) FILTER (WHERE insider_score IS NOT NULL) as avg_insider_score
                FROM wallet_clusters
            """))
            row = result.fetchone()
            
            print(f"  Total clusters:           {row[0]:,}")
            print(f"  Total members:            {row[1]:,}" if row[1] else "  Total members:            0")
            print(f"  Insider clusters:         {row[2]:,}")
            print(f"  Avg confidence:           {row[3]:.2f}" if row[3] else "  Avg confidence:           N/A")
            print(f"  Avg insider score:        {row[4]:.2f}" if row[4] else "  Avg insider score:        N/A")
        except Exception as e:
            print(f"  ERROR: Could not query wallet_clusters: {e}")
        
        # =====================================================================
        # 8. VOLUME ANOMALIES
        # =====================================================================
        print("\n" + "-" * 70)
        print("8. VOLUME ANOMALIES")
        print("-" * 70)
        
        try:
            result = session.execute(text("""
                SELECT 
                    COUNT(*) as total_anomalies,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(*) FILTER (WHERE signal_generated = TRUE) as signals_generated,
                    AVG(volume_multiplier) as avg_multiplier,
                    AVG(anomaly_score) as avg_score
                FROM volume_anomalies
            """))
            row = result.fetchone()
            
            print(f"  Total anomalies:          {row[0]:,}")
            print(f"  Unique markets:           {row[1]:,}")
            print(f"  Signals generated:        {row[2]:,}")
            print(f"  Avg volume multiplier:    {row[3]:.1f}x" if row[3] else "  Avg volume multiplier:    N/A")
            print(f"  Avg anomaly score:        {row[4]:.2f}" if row[4] else "  Avg anomaly score:        N/A")
        except Exception as e:
            print(f"  ERROR: Could not query volume_anomalies: {e}")
        
        # =====================================================================
        # 9. OHLCV COVERAGE FOR RESOLVED MARKETS
        # =====================================================================
        print("\n" + "-" * 70)
        print("9. OHLCV DATA FOR RESOLVED MARKETS")
        print("-" * 70)
        
        result = session.execute(text("""
            SELECT 
                COUNT(DISTINCT m.id) as resolved_with_ohlcv,
                COUNT(*) as total_bars
            FROM markets m
            JOIN ohlcv_bars o ON m.id = o.market_id
            WHERE m.status = 'resolved'
        """))
        row = result.fetchone()
        
        print(f"  Resolved markets with OHLCV: {row[0]:,}")
        print(f"  Total bars for resolved:     {row[1]:,}")
        
        if resolved_count > 0 and row[0]:
            coverage = row[0] / resolved_count * 100
            print(f"  Coverage of resolved:        {coverage:.1f}%")
        
        # =====================================================================
        # SUMMARY & RECOMMENDATIONS
        # =====================================================================
        print("\n" + "=" * 70)
        print("SUMMARY & RECOMMENDATIONS")
        print("=" * 70)
        
        recommendations = []
        
        # Check wallet_trades population
        if wallet_trades_count == 0:
            recommendations.append(
                "CRITICAL: wallet_trades table is empty. Need to backfill from Subgraph "
                "or Data API to enable entry timing analysis."
            )
        elif wallet_trades_count < 10000:
            recommendations.append(
                f"WARNING: wallet_trades has only {wallet_trades_count:,} records. "
                "Consider backfilling more data for robust pattern analysis."
            )
        else:
            print(f"\n  ✓ wallet_trades has {wallet_trades_count:,} trade records")
        
        # Check fresh wallet alerts
        if fresh_wallet_alerts_count == 0:
            recommendations.append(
                "NOTE: No fresh_wallet_alerts found. Run the insider detection pipeline "
                "to generate alerts from wallet_trades data."
            )
        else:
            print(f"  ✓ fresh_wallet_alerts has {fresh_wallet_alerts_count:,} alerts")
        
        # Check insider signals
        if insider_signals_count == 0:
            recommendations.append(
                "NOTE: No insider_trading_signals found. Run FreshWalletSignalConverter "
                "to generate trading signals from alerts."
            )
        else:
            print(f"  ✓ insider_trading_signals has {insider_signals_count:,} signals")
        
        # Check resolved markets for retrospective analysis
        if resolved_count > 0:
            print(f"  ✓ {resolved_count:,} resolved markets available for retrospective analysis")
        else:
            recommendations.append(
                "WARNING: No resolved markets found. Cannot perform retrospective "
                "insider pattern analysis without known outcomes."
            )
        
        # Print recommendations
        if recommendations:
            print("\n  RECOMMENDATIONS:")
            for i, rec in enumerate(recommendations, 1):
                print(f"    {i}. {rec}")
        else:
            print("\n  Data appears sufficient for insider pattern analysis!")
        
        print("\n" + "=" * 70 + "\n")


if __name__ == "__main__":
    audit_insider_data()
