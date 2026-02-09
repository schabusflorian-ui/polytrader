#!/usr/bin/env python3
"""
Database Snapshot - Verify Data Collection Health
Run via: railway run -s data-collection python scripts/railway/database_snapshot.py
"""
import os
import sys
from datetime import datetime, timedelta

try:
    import psycopg2
except ImportError:
    print("ERROR: psycopg2 not installed")
    sys.exit(1)


def run_snapshot():
    print("=" * 80)
    print("  POLYTRADER DATABASE SNAPSHOT")
    print("=" * 80)
    print()

    # Get database URL
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL not set")
        return 1

    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)

    try:
        conn = psycopg2.connect(database_url)
        cur = conn.cursor()

        # =================================================================
        # 1. MARKET DISCOVERY
        # =================================================================
        print("📊 MARKET DISCOVERY")
        print("-" * 80)

        cur.execute("SELECT COUNT(*) FROM markets")
        market_count = cur.fetchone()[0]
        print(f"  Total markets: {market_count:,}")

        cur.execute("""
            SELECT COUNT(*) FROM markets
            WHERE updated_at > NOW() - INTERVAL '1 hour'
        """)
        recent_markets = cur.fetchone()[0]
        print(f"  Updated in last hour: {recent_markets:,}")

        cur.execute("""
            SELECT market_id, question, volume_24h
            FROM markets
            WHERE volume_24h IS NOT NULL
            ORDER BY volume_24h DESC
            LIMIT 5
        """)
        top_markets = cur.fetchall()
        print(f"\n  Top 5 markets by 24h volume:")
        for market_id, question, volume in top_markets:
            question_short = question[:60] + "..." if len(question) > 60 else question
            print(f"    {market_id}: {question_short}")
            print(f"              Volume: ${volume:,.2f}")
        print()

        # =================================================================
        # 2. OHLCV DATA COLLECTION
        # =================================================================
        print("📈 OHLCV DATA (Price Bars)")
        print("-" * 80)

        cur.execute("SELECT COUNT(*) FROM ohlcv_bars")
        total_bars = cur.fetchone()[0]
        print(f"  Total OHLCV bars: {total_bars:,}")

        cur.execute("""
            SELECT COUNT(*) FROM ohlcv_bars
            WHERE timestamp > NOW() - INTERVAL '1 hour'
        """)
        recent_bars = cur.fetchone()[0]
        print(f"  Collected in last hour: {recent_bars:,}")

        cur.execute("""
            SELECT COUNT(*) FROM ohlcv_bars
            WHERE timestamp > NOW() - INTERVAL '15 minutes'
        """)
        very_recent_bars = cur.fetchone()[0]
        print(f"  Collected in last 15 min: {very_recent_bars:,}")

        cur.execute("""
            SELECT
                market_id,
                COUNT(*) as bar_count,
                MAX(timestamp) as latest_bar,
                MIN(timestamp) as earliest_bar
            FROM ohlcv_bars
            GROUP BY market_id
            ORDER BY bar_count DESC
            LIMIT 5
        """)
        top_ohlcv = cur.fetchall()
        print(f"\n  Top 5 markets by OHLCV data:")
        for market_id, count, latest, earliest in top_ohlcv:
            print(f"    Market {market_id}: {count:,} bars")
            print(f"              Latest: {latest}, Earliest: {earliest}")

        cur.execute("""
            SELECT timestamp, market_id, open, high, low, close, volume
            FROM ohlcv_bars
            ORDER BY timestamp DESC
            LIMIT 3
        """)
        latest_bars = cur.fetchall()
        print(f"\n  Latest 3 OHLCV bars:")
        for ts, mid, o, h, l, c, v in latest_bars:
            print(f"    {ts} | Market {mid}")
            print(f"              O:{o:.4f} H:{h:.4f} L:{l:.4f} C:{c:.4f} V:{v:.2f}")
        print()

        # =================================================================
        # 3. ORDERBOOK SNAPSHOTS
        # =================================================================
        print("📖 ORDERBOOK SNAPSHOTS")
        print("-" * 80)

        cur.execute("SELECT COUNT(*) FROM orderbook_snapshots")
        total_snapshots = cur.fetchone()[0]
        print(f"  Total snapshots: {total_snapshots:,}")

        cur.execute("""
            SELECT COUNT(*) FROM orderbook_snapshots
            WHERE timestamp > NOW() - INTERVAL '1 hour'
        """)
        recent_snapshots = cur.fetchone()[0]
        print(f"  Collected in last hour: {recent_snapshots:,}")

        cur.execute("""
            SELECT COUNT(*) FROM orderbook_snapshots
            WHERE timestamp > NOW() - INTERVAL '15 minutes'
        """)
        very_recent_snapshots = cur.fetchone()[0]
        print(f"  Collected in last 15 min: {very_recent_snapshots:,}")

        cur.execute("""
            SELECT
                market_id,
                COUNT(*) as snapshot_count,
                MAX(timestamp) as latest_snapshot
            FROM orderbook_snapshots
            GROUP BY market_id
            ORDER BY snapshot_count DESC
            LIMIT 5
        """)
        top_orderbooks = cur.fetchall()
        print(f"\n  Top 5 markets by orderbook snapshots:")
        for market_id, count, latest in top_orderbooks:
            print(f"    Market {market_id}: {count:,} snapshots (latest: {latest})")
        print()

        # =================================================================
        # 4. DATA FRESHNESS
        # =================================================================
        print("⏰ DATA FRESHNESS")
        print("-" * 80)

        cur.execute("""
            SELECT
                MAX(timestamp) as latest_ohlcv
            FROM ohlcv_bars
        """)
        latest_ohlcv = cur.fetchone()[0]
        if latest_ohlcv:
            age = datetime.now(latest_ohlcv.tzinfo) - latest_ohlcv
            print(f"  Latest OHLCV: {latest_ohlcv} ({age.seconds // 60} minutes ago)")
        else:
            print(f"  Latest OHLCV: None")

        cur.execute("""
            SELECT
                MAX(timestamp) as latest_orderbook
            FROM orderbook_snapshots
        """)
        latest_orderbook = cur.fetchone()[0]
        if latest_orderbook:
            age = datetime.now(latest_orderbook.tzinfo) - latest_orderbook
            print(f"  Latest orderbook: {latest_orderbook} ({age.seconds // 60} minutes ago)")
        else:
            print(f"  Latest orderbook: None")

        cur.execute("""
            SELECT
                MAX(updated_at) as latest_market_update
            FROM markets
        """)
        latest_market = cur.fetchone()[0]
        if latest_market:
            age = datetime.now(latest_market.tzinfo) - latest_market
            print(f"  Latest market update: {latest_market} ({age.seconds // 60} minutes ago)")
        else:
            print(f"  Latest market update: None")
        print()

        # =================================================================
        # 5. AGENT DEPLOYMENT STATUS
        # =================================================================
        print("🤖 AGENT DEPLOYMENT")
        print("-" * 80)

        try:
            cur.execute("""
                SELECT
                    agent_name,
                    lifecycle_stage,
                    deployment_mode,
                    array_length(active_strategy_names, 1) as strategy_count,
                    allocated_capital
                FROM agent_deployment_state
                ORDER BY agent_name
            """)
            agents = cur.fetchall()

            if agents:
                print(f"  Total agents deployed: {len(agents)}")
                print()
                total_capital = sum(a[4] for a in agents)
                total_strategies = sum(a[3] for a in agents)

                for agent_name, stage, mode, strategies, capital in agents:
                    print(f"    {agent_name}: {stage}/{mode}, {strategies} strategies, ${capital:,.0f}")

                print()
                print(f"  Total capital allocated: ${total_capital:,.0f}")
                print(f"  Total strategies: {total_strategies}")
            else:
                print(f"  No agents deployed")
        except Exception as e:
            print(f"  Could not query agents: {e}")
        print()

        # =================================================================
        # 6. COLLECTION HEALTH SUMMARY
        # =================================================================
        print("✅ HEALTH SUMMARY")
        print("-" * 80)

        health_status = []

        # Check markets
        if market_count > 0:
            health_status.append(("Market Discovery", "✅ HEALTHY", f"{market_count:,} markets"))
        else:
            health_status.append(("Market Discovery", "❌ NO DATA", "0 markets"))

        # Check OHLCV
        if very_recent_bars > 0:
            health_status.append(("OHLCV Collection", "✅ ACTIVE", f"{very_recent_bars:,} bars (15 min)"))
        elif recent_bars > 0:
            health_status.append(("OHLCV Collection", "⚠️  SLOW", f"{recent_bars:,} bars (1 hour)"))
        else:
            health_status.append(("OHLCV Collection", "❌ STALLED", "No recent data"))

        # Check orderbooks
        if very_recent_snapshots > 0:
            health_status.append(("Orderbook Collection", "✅ ACTIVE", f"{very_recent_snapshots:,} snapshots (15 min)"))
        elif recent_snapshots > 0:
            health_status.append(("Orderbook Collection", "⚠️  SLOW", f"{recent_snapshots:,} snapshots (1 hour)"))
        else:
            health_status.append(("Orderbook Collection", "❌ STALLED", "No recent data"))

        # Check agents
        if len(agents) == 11:
            health_status.append(("Agent Deployment", "✅ COMPLETE", "11/11 agents"))
        elif len(agents) > 0:
            health_status.append(("Agent Deployment", "⚠️  PARTIAL", f"{len(agents)}/11 agents"))
        else:
            health_status.append(("Agent Deployment", "❌ NONE", "0 agents"))

        for component, status, detail in health_status:
            print(f"  {component:25} {status:15} {detail}")

        print()
        print("=" * 80)

        cur.close()
        conn.close()

        return 0

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(run_snapshot())
