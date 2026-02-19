#!/usr/bin/env python3
"""
Trading Loop 12-Hour Diagnostic Report

Provides a quantitative overview of all trading loop components
for the last 12 hours. Designed for Railway PostgreSQL.

Usage:
    # With DATABASE_URL set
    DATABASE_URL=... python scripts/diagnostics/trading_loop_12h_report.py

    # On Railway
    railway run -s trading-loop python scripts/diagnostics/trading_loop_12h_report.py
"""

import os
import sys
from datetime import datetime, timezone


def get_connection():
    """Get PostgreSQL connection using DATABASE_URL."""
    try:
        import psycopg2
    except ImportError:
        print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
        sys.exit(1)

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("ERROR: DATABASE_URL environment variable not set")
        sys.exit(1)

    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    try:
        conn = psycopg2.connect(database_url)
        # Enable autocommit to avoid transaction abort issues
        conn.autocommit = True
        return conn
    except Exception as e:
        print(f"ERROR: Could not connect to database: {e}")
        sys.exit(1)


def safe_query(cur, sql, default=None, debug=False):
    """Execute query safely, returning default on error."""
    try:
        cur.execute(sql)
        return cur.fetchall()
    except Exception as e:
        if debug:
            print(f"    [DEBUG] Query failed: {e}")
            print(f"    [DEBUG] SQL: {sql[:100]}...")
        return default


def safe_query_one(cur, sql, default=None, debug=False):
    """Execute query safely, returning single value or default."""
    try:
        cur.execute(sql)
        row = cur.fetchone()
        return row[0] if row else default
    except Exception as e:
        if debug:
            print(f"    [DEBUG] Query failed: {e}")
            print(f"    [DEBUG] SQL: {sql[:100]}...")
        return default


def format_number(n, decimals=0):
    """Format number with commas."""
    if n is None:
        return "N/A"
    if decimals > 0:
        return f"{n:,.{decimals}f}"
    return f"{int(n):,}"


def format_currency(n):
    """Format as currency."""
    if n is None:
        return "N/A"
    return f"${n:,.2f}"


def format_age(timestamp):
    """Format timestamp age in human-readable form."""
    if timestamp is None:
        return "N/A"
    now = datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        # Assume UTC if naive
        from datetime import timezone as tz
        timestamp = timestamp.replace(tzinfo=tz.utc)
    age = now - timestamp
    minutes = age.total_seconds() / 60
    if minutes < 60:
        return f"{int(minutes)} minutes ago"
    hours = minutes / 60
    if hours < 24:
        return f"{hours:.1f} hours ago"
    days = hours / 24
    return f"{days:.1f} days ago"


def print_header():
    """Print report header."""
    print()
    print("=" * 80)
    print("  POLYTRADER 12-HOUR TRADING LOOP REPORT")
    print(f"  Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
    print("=" * 80)


def section_market_discovery(cur) -> dict:
    """Section 1: Market Discovery."""
    print()
    print("[1/8] MARKET DISCOVERY")
    print("-" * 80)

    stats = {}

    # New markets discovered in last 12h
    new_markets = safe_query_one(cur, """
        SELECT COUNT(*) FROM markets
        WHERE created_at > NOW() - INTERVAL '12 hours'
    """, 0)
    stats["new_markets"] = new_markets

    # Markets updated in last 12h
    updated_markets = safe_query_one(cur, """
        SELECT COUNT(*) FROM markets
        WHERE updated_at > NOW() - INTERVAL '12 hours'
    """, 0)

    # Total active markets
    active_markets = safe_query_one(cur, """
        SELECT COUNT(*) FROM markets WHERE status = 'open'
    """, 0)
    stats["active_markets"] = active_markets

    # Discovery rate
    rate = new_markets / 12.0 if new_markets else 0
    stats["rate"] = rate

    print(f"  New markets (12h):      {format_number(new_markets)}")
    print(f"  Updated markets (12h):  {format_number(updated_markets)}")
    print(f"  Active markets:         {format_number(active_markets)}")
    print(f"  Discovery rate:         {rate:.1f}/hour")

    # Hourly breakdown
    hourly = safe_query(cur, """
        SELECT DATE_TRUNC('hour', created_at) as hour, COUNT(*) as count
        FROM markets
        WHERE created_at > NOW() - INTERVAL '12 hours'
        GROUP BY 1 ORDER BY 1 DESC
        LIMIT 12
    """, [])

    if hourly:
        print()
        print("  Hourly breakdown:")
        print("    Hour (UTC)            | Markets")
        print("    ----------------------|--------")
        for row in hourly:
            hour_str = row[0].strftime("%Y-%m-%d %H:%M") if row[0] else "Unknown"
            print(f"    {hour_str:21} | {row[1]}")

    return stats


def table_exists(cur, table_name: str) -> bool:
    """Check if a table exists in the database."""
    try:
        cur.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_name = %s
            )
        """, (table_name,))
        result = cur.fetchone()
        return result[0] if result else False
    except Exception:
        return False


def section_factor_generation(cur) -> dict:
    """Section 2: Factor Generation & Recalibration."""
    print()
    print("[2/8] FACTOR GENERATION & RECALIBRATION")
    print("-" * 80)

    stats = {}

    # Check if tables exist before querying
    has_weight_history = table_exists(cur, "factor_weight_history")
    has_recal_events = table_exists(cur, "recalibration_events")

    if not has_weight_history and not has_recal_events:
        print("  (Tables not yet created - run migration 057)")
        stats["weight_changes"] = 0
        stats["recal_events"] = 0
        stats["recal_successful"] = 0
        return stats

    # Factor weight changes
    weight_changes = 0
    if has_weight_history:
        weight_changes = safe_query_one(cur, """
            SELECT COUNT(*) FROM factor_weight_history
            WHERE created_at > NOW() - INTERVAL '12 hours'
        """, 0)
    stats["weight_changes"] = weight_changes

    # Recalibration events
    recal_events = []
    if has_recal_events:
        recal_events = safe_query(cur, """
            SELECT event_type, COUNT(*) as count,
                   SUM(CASE WHEN success THEN 1 ELSE 0 END) as successful
            FROM recalibration_events
            WHERE timestamp > NOW() - INTERVAL '12 hours'
            GROUP BY event_type
            ORDER BY count DESC
        """, [])

    total_recal = sum(r[1] for r in recal_events) if recal_events else 0
    successful_recal = sum(r[2] for r in recal_events) if recal_events else 0
    stats["recal_events"] = total_recal
    stats["recal_successful"] = successful_recal

    print(f"  Factor weight updates:  {format_number(weight_changes)}")
    print(f"  Recalibration events:   {format_number(total_recal)} ({format_number(successful_recal)} successful)")

    if recal_events:
        print()
        print("  By event type:")
        print("    Event Type              | Count | Successful")
        print("    ------------------------|-------|----------")
        for row in recal_events:
            print(f"    {row[0]:23} | {row[1]:5} | {row[2]}")

    # Recent factor changes
    recent_factors = []
    if has_weight_history:
        recent_factors = safe_query(cur, """
            SELECT factor_name, weight, category, reason, created_at
            FROM factor_weight_history
            WHERE created_at > NOW() - INTERVAL '12 hours'
            ORDER BY created_at DESC
            LIMIT 10
        """, [])

    if recent_factors:
        print()
        print("  Recent factor changes:")
        print("    Factor                  | Weight   | Category   | Reason")
        print("    ------------------------|----------|------------|----------------")
        for row in recent_factors:
            factor = (row[0] or "")[:23]
            weight = f"{float(row[1]):.4f}" if row[1] else "N/A"
            category = (row[2] or "global")[:10]
            reason = (row[3] or "")[:15]
            print(f"    {factor:23} | {weight:8} | {category:10} | {reason}")

    return stats


def section_signal_generation(cur) -> dict:
    """Section 3: Signal Generation."""
    print()
    print("[3/8] SIGNAL GENERATION")
    print("-" * 80)

    stats = {}

    # Total signals
    total_signals = safe_query_one(cur, """
        SELECT COUNT(*) FROM signals
        WHERE timestamp > NOW() - INTERVAL '12 hours'
    """, 0)
    stats["total_signals"] = total_signals

    # Unique markets
    unique_markets = safe_query_one(cur, """
        SELECT COUNT(DISTINCT market_id) FROM signals
        WHERE timestamp > NOW() - INTERVAL '12 hours'
    """, 0)
    stats["unique_markets"] = unique_markets

    rate = total_signals / 12.0 if total_signals else 0
    stats["rate"] = rate

    print(f"  Total signals (12h):    {format_number(total_signals)}")
    print(f"  Unique markets:         {format_number(unique_markets)}")
    print(f"  Signal rate:            {rate:.1f}/hour")

    # By source
    by_source = safe_query(cur, """
        SELECT source, COUNT(*) as count, AVG(strength::float) as avg_strength
        FROM signals
        WHERE timestamp > NOW() - INTERVAL '12 hours'
        GROUP BY source
        ORDER BY count DESC
        LIMIT 15
    """, [])

    if by_source:
        print()
        print("  By source:")
        print("    Source                              | Count  | Avg Strength")
        print("    ------------------------------------|--------|-------------")
        for row in by_source:
            source = (row[0] or "unknown")[:38]
            count = row[1]
            strength = f"{row[2]:.3f}" if row[2] else "N/A"
            print(f"    {source:38} | {count:6} | {strength}")

    # Unified signals by quality
    unified = safe_query(cur, """
        SELECT signal_quality, direction, COUNT(*) as count,
               AVG(confidence::float) as avg_confidence,
               AVG(expected_edge::float) as avg_edge
        FROM unified_signals
        WHERE created_at > NOW() - INTERVAL '12 hours'
        GROUP BY signal_quality, direction
        ORDER BY count DESC
    """, [])

    if unified:
        print()
        print("  Unified signals by quality:")
        print("    Quality  | Direction | Count | Avg Conf | Avg Edge")
        print("    ---------|-----------|-------|----------|----------")
        for row in unified:
            quality = (row[0] or "N/A")[:8]
            direction = (row[1] or "N/A")[:9]
            count = row[2]
            conf = f"{row[3]:.3f}" if row[3] else "N/A"
            edge = f"{row[4]:.4f}" if row[4] else "N/A"
            print(f"    {quality:8} | {direction:9} | {count:5} | {conf:8} | {edge}")

    # Hourly rate
    hourly = safe_query(cur, """
        SELECT DATE_TRUNC('hour', timestamp) as hour, COUNT(*) as signals
        FROM signals
        WHERE timestamp > NOW() - INTERVAL '12 hours'
        GROUP BY 1 ORDER BY 1 DESC
        LIMIT 12
    """, [])

    if hourly:
        print()
        print("  Hourly signal generation:")
        print("    Hour (UTC)            | Signals")
        print("    ----------------------|--------")
        for row in hourly:
            hour_str = row[0].strftime("%Y-%m-%d %H:%M") if row[0] else "Unknown"
            print(f"    {hour_str:21} | {row[1]}")

    return stats


def section_trading_activity(cur) -> dict:
    """Section 4: Trading Activity."""
    print()
    print("[4/8] TRADING ACTIVITY")
    print("-" * 80)

    stats = {}

    # Orders by status
    orders_by_status = safe_query(cur, """
        SELECT status, COUNT(*) as count
        FROM orders
        WHERE created_at > NOW() - INTERVAL '12 hours'
        GROUP BY status
        ORDER BY count DESC
    """, [])

    total_orders = sum(r[1] for r in orders_by_status) if orders_by_status else 0
    filled_orders = sum(r[1] for r in orders_by_status if r[0] == "FILLED") if orders_by_status else 0
    rejected_orders = sum(r[1] for r in orders_by_status if r[0] == "REJECTED") if orders_by_status else 0
    fill_rate = (filled_orders / total_orders * 100) if total_orders > 0 else 0

    stats["total_orders"] = total_orders
    stats["filled_orders"] = filled_orders
    stats["fill_rate"] = fill_rate

    print(f"  Orders placed (12h):    {format_number(total_orders)}")
    print(f"  Orders filled:          {format_number(filled_orders)} ({fill_rate:.1f}% fill rate)")
    print(f"  Orders rejected:        {format_number(rejected_orders)}")

    if orders_by_status:
        print()
        print("  By status:")
        print("    Status      | Count")
        print("    ------------|------")
        for row in orders_by_status:
            print(f"    {row[0]:11} | {row[1]}")

    # Orders by agent
    by_agent = safe_query(cur, """
        SELECT COALESCE(strategy_id, 'unknown') as agent, COUNT(*) as orders,
               SUM(CASE WHEN status = 'FILLED' THEN 1 ELSE 0 END) as filled,
               SUM(CASE WHEN status = 'REJECTED' THEN 1 ELSE 0 END) as rejected
        FROM orders
        WHERE created_at > NOW() - INTERVAL '12 hours'
        GROUP BY strategy_id
        ORDER BY orders DESC
    """, [])

    if by_agent:
        print()
        print("  By agent:")
        print("    Agent                   | Orders | Filled | Rejected")
        print("    ------------------------|--------|--------|----------")
        for row in by_agent:
            agent = (row[0] or "unknown")[:23]
            print(f"    {agent:23} | {row[1]:6} | {row[2]:6} | {row[3]}")

    # Trades executed
    trades = safe_query(cur, """
        SELECT COALESCE(strategy_id, 'unknown') as agent, side, COUNT(*) as trades,
               SUM(quantity::float * price::float) as total_value,
               SUM(fee::float) as total_fees
        FROM trades
        WHERE timestamp > NOW() - INTERVAL '12 hours'
        GROUP BY strategy_id, side
        ORDER BY trades DESC
    """, [])

    total_trades = sum(r[2] for r in trades) if trades else 0
    total_value = sum(r[3] or 0 for r in trades) if trades else 0
    total_fees = sum(r[4] or 0 for r in trades) if trades else 0

    stats["total_trades"] = total_trades
    stats["total_value"] = total_value
    stats["total_fees"] = total_fees

    print()
    print(f"  Trades executed (12h):  {format_number(total_trades)}")
    print(f"  Total trade value:      {format_currency(total_value)}")
    print(f"  Total fees:             {format_currency(total_fees)}")

    if trades:
        print()
        print("  Trades by agent/side:")
        print("    Agent                   | Side | Trades | Value")
        print("    ------------------------|------|--------|-------------")
        for row in trades:
            agent = (row[0] or "unknown")[:23]
            side = row[1] or "N/A"
            value = format_currency(row[3]) if row[3] else "N/A"
            print(f"    {agent:23} | {side:4} | {row[2]:6} | {value}")

    return stats


def section_agent_deployment(cur) -> dict:
    """Section 5: Agent Deployment Status."""
    print()
    print("[5/8] AGENT DEPLOYMENT STATUS")
    print("-" * 80)

    stats = {}

    # All deployed agents
    agents = safe_query(cur, """
        SELECT agent_name, lifecycle_stage, deployment_mode,
               live_sharpe_ratio_1d, live_sharpe_ratio_7d,
               current_drawdown_pct, allocated_capital, updated_at
        FROM agent_deployment_state
        ORDER BY agent_name
    """, [])

    active_agents = len(agents) if agents else 0
    stats["active_agents"] = active_agents
    total_capital = sum(float(a[6] or 0) for a in agents) if agents else 0
    stats["total_capital"] = total_capital

    print(f"  Active agents:          {format_number(active_agents)}")
    print(f"  Total capital:          {format_currency(total_capital)}")

    if agents:
        print()
        print("    Agent       | Stage      | Mode   | Sharpe(1d) | Sharpe(7d) | DD%    | Capital")
        print("    ------------|------------|--------|------------|------------|--------|------------")
        for row in agents:
            agent = (row[0] or "")[:11]
            stage = (row[1] or "")[:10]
            mode = (row[2] or "")[:6]
            sharpe_1d = f"{float(row[3]):.2f}" if row[3] else "N/A"
            sharpe_7d = f"{float(row[4]):.2f}" if row[4] else "N/A"
            dd = f"{float(row[5]):.2f}%" if row[5] else "N/A"
            capital = format_currency(row[6]) if row[6] else "N/A"
            print(f"    {agent:11} | {stage:10} | {mode:6} | {sharpe_1d:>10} | {sharpe_7d:>10} | {dd:>6} | {capital:>10}")

    # Performance snapshots in last 12h
    snapshots = safe_query(cur, """
        SELECT agent_name, COUNT(*) as snapshots,
               AVG(sharpe_ratio_1d::float) as avg_sharpe,
               MAX(total_return_pct::float) as max_return,
               MAX(max_drawdown_pct::float) as max_dd
        FROM live_performance_snapshots
        WHERE snapshot_time > NOW() - INTERVAL '12 hours'
        GROUP BY agent_name
        ORDER BY agent_name
    """, [])

    if snapshots:
        print()
        print("  Performance snapshots (12h):")
        print("    Agent       | Snapshots | Avg Sharpe | Max Return | Max DD")
        print("    ------------|-----------|------------|------------|--------")
        for row in snapshots:
            agent = (row[0] or "")[:11]
            n = row[1]
            sharpe = f"{row[2]:.2f}" if row[2] else "N/A"
            ret = f"{row[3]:.2f}%" if row[3] else "N/A"
            dd = f"{row[4]:.2f}%" if row[4] else "N/A"
            print(f"    {agent:11} | {n:9} | {sharpe:>10} | {ret:>10} | {dd:>6}")

    return stats


def section_account_pnl(cur) -> dict:
    """Section 6: Account & PnL."""
    print()
    print("[6/8] ACCOUNT & PnL")
    print("-" * 80)

    stats = {}

    # Account state
    account = safe_query(cur, """
        SELECT account_id, equity, cash, unrealized_pnl, realized_pnl, updated_at
        FROM accounts
        WHERE account_id = 'default'
    """, [])

    if account:
        row = account[0]
        equity = float(row[1]) if row[1] else 0
        cash = float(row[2]) if row[2] else 0
        unrealized = float(row[3]) if row[3] else 0
        realized = float(row[4]) if row[4] else 0
        updated = row[5]

        stats["equity"] = equity
        stats["unrealized_pnl"] = unrealized

        print(f"  Equity:                 {format_currency(equity)}")
        print(f"  Cash:                   {format_currency(cash)}")
        print(f"  Unrealized PnL:         {format_currency(unrealized)}")
        print(f"  Realized PnL (total):   {format_currency(realized)}")
        print(f"  Last updated:           {format_age(updated)}")
    else:
        print("  No account data found")
        stats["equity"] = 0
        stats["unrealized_pnl"] = 0

    # Transaction summary
    txns = safe_query(cur, """
        SELECT transaction_type, COUNT(*) as count, SUM(amount::float) as total
        FROM account_transactions
        WHERE created_at > NOW() - INTERVAL '12 hours'
        GROUP BY transaction_type
        ORDER BY count DESC
    """, [])

    realized_12h = 0
    if txns:
        print()
        print("  Transactions (12h):")
        print("    Type              | Count | Total")
        print("    ------------------|-------|-------------")
        for row in txns:
            txn_type = row[0] or "unknown"
            total = format_currency(row[2]) if row[2] else "N/A"
            print(f"    {txn_type:17} | {row[1]:5} | {total}")
            if row[0] in ("TRADE", "RESOLUTION"):
                realized_12h += row[2] or 0

    stats["realized_pnl_12h"] = realized_12h
    print()
    print(f"  Realized PnL (12h):     {format_currency(realized_12h)}")

    return stats


def section_whale_monitoring(cur) -> dict:
    """Section 7: Whale Monitoring."""
    print()
    print("[7/8] WHALE MONITORING")
    print("-" * 80)

    stats = {}

    # Whale position snapshots
    snapshots = safe_query(cur, """
        SELECT COUNT(*) as snapshots,
               COUNT(DISTINCT whale_address) as unique_whales
        FROM whale_position_snapshots
        WHERE snapshot_timestamp > NOW() - INTERVAL '12 hours'
    """, [[0, 0]])

    if snapshots:
        row = snapshots[0]
        stats["whale_snapshots"] = row[0]
        stats["unique_whales"] = row[1]
        print(f"  Position snapshots:     {format_number(row[0])}")
        print(f"  Unique whales tracked:  {format_number(row[1])}")
    else:
        stats["whale_snapshots"] = 0
        stats["unique_whales"] = 0

    # Whale derived trades
    whale_trades = safe_query(cur, """
        SELECT trade_status, COUNT(*) as count
        FROM whale_derived_trades
        WHERE created_at > NOW() - INTERVAL '12 hours'
           OR updated_at > NOW() - INTERVAL '12 hours'
        GROUP BY trade_status
    """, [])

    if whale_trades:
        print()
        print("  Whale trades (12h):")
        total_whale_trades = sum(r[1] for r in whale_trades)
        open_trades = sum(r[1] for r in whale_trades if r[0] == "open")
        closed_trades = sum(r[1] for r in whale_trades if r[0] == "closed")
        print(f"    Total:    {format_number(total_whale_trades)}")
        print(f"    Open:     {format_number(open_trades)}")
        print(f"    Closed:   {format_number(closed_trades)}")
        stats["whale_trades"] = total_whale_trades
    else:
        stats["whale_trades"] = 0

    # Whale activity tiers
    tiers = safe_query(cur, """
        SELECT current_tier, tracking_status, COUNT(*) as count
        FROM whale_activity_tiers
        GROUP BY current_tier, tracking_status
        ORDER BY current_tier, tracking_status
    """, [])

    if tiers:
        print()
        print("  Whale tiers:")
        print("    Tier | Status   | Count")
        print("    -----|----------|------")
        for row in tiers:
            tier = row[0] or "N/A"
            status = (row[1] or "")[:8]
            print(f"    {tier:4} | {status:8} | {row[2]}")

    return stats


def section_data_collection(cur) -> dict:
    """Section 8: Data Collection Health."""
    print()
    print("[8/8] DATA COLLECTION HEALTH")
    print("-" * 80)

    stats = {}

    # OHLCV bars
    ohlcv = safe_query(cur, """
        SELECT COUNT(*) as bars,
               COUNT(DISTINCT market_id) as markets,
               MAX(timestamp) as latest
        FROM ohlcv_bars
        WHERE timestamp > NOW() - INTERVAL '12 hours'
    """, [[0, 0, None]])

    if ohlcv:
        row = ohlcv[0]
        bars = row[0]
        markets = row[1]
        latest = row[2]
        rate = bars / 12.0 if bars else 0

        stats["ohlcv_bars"] = bars
        stats["ohlcv_rate"] = rate
        stats["ohlcv_markets"] = markets

        print(f"  OHLCV bars (12h):       {format_number(bars)} (+{rate:.0f}/hour)")
        print(f"  Markets with OHLCV:     {format_number(markets)}")
        print(f"  Latest OHLCV:           {format_age(latest)}")
    else:
        stats["ohlcv_bars"] = 0
        stats["ohlcv_rate"] = 0

    # OHLCV hourly breakdown
    hourly_ohlcv = safe_query(cur, """
        SELECT DATE_TRUNC('hour', timestamp) as hour, COUNT(*) as bars
        FROM ohlcv_bars
        WHERE timestamp > NOW() - INTERVAL '12 hours'
        GROUP BY 1 ORDER BY 1 DESC
        LIMIT 12
    """, [])

    if hourly_ohlcv:
        print()
        print("  OHLCV hourly collection:")
        print("    Hour (UTC)            | Bars")
        print("    ----------------------|--------")
        for row in hourly_ohlcv:
            hour_str = row[0].strftime("%Y-%m-%d %H:%M") if row[0] else "Unknown"
            print(f"    {hour_str:21} | {format_number(row[1])}")

    # Orderbook snapshots
    orderbook = safe_query(cur, """
        SELECT COUNT(*) as snapshots, MAX(timestamp) as latest
        FROM orderbook_snapshots
        WHERE timestamp > NOW() - INTERVAL '12 hours'
    """, [[0, None]])

    if orderbook:
        row = orderbook[0]
        stats["orderbook_snapshots"] = row[0]
        print()
        print(f"  Orderbook snapshots:    {format_number(row[0])}")
        print(f"  Latest orderbook:       {format_age(row[1])}")
    else:
        stats["orderbook_snapshots"] = 0

    return stats


def print_summary(all_stats: dict):
    """Print summary dashboard."""
    print()
    print("=" * 80)
    print("  SUMMARY DASHBOARD")
    print("=" * 80)

    market = all_stats.get("market", {})
    factor = all_stats.get("factor", {})
    signal = all_stats.get("signal", {})
    trading = all_stats.get("trading", {})
    agent = all_stats.get("agent", {})
    account = all_stats.get("account", {})
    whale = all_stats.get("whale", {})
    data = all_stats.get("data", {})

    def status_indicator(value, warn_threshold=0, good_threshold=1):
        if value is None:
            return "N/A"
        if value >= good_threshold:
            return "ACTIVE"
        if value > warn_threshold:
            return "LOW"
        return "NONE"

    print()
    print("  Component              | Status  | Key Metric")
    print("  -----------------------|---------|---------------------------")

    # Market Discovery
    new_markets = market.get("new_markets", 0)
    m_status = status_indicator(new_markets)
    print(f"  Market Discovery       | {m_status:7} | {new_markets} new markets")

    # Factor Generation
    recal = factor.get("recal_events", 0)
    f_status = status_indicator(recal, good_threshold=0)
    print(f"  Factor Generation      | {f_status:7} | {recal} recalibrations")

    # Signal Generation
    signals = signal.get("total_signals", 0)
    s_status = status_indicator(signals, warn_threshold=10, good_threshold=50)
    print(f"  Signal Generation      | {s_status:7} | {signals} signals")

    # Trading Activity
    trades = trading.get("total_trades", 0)
    pnl = account.get("realized_pnl_12h", 0)
    t_status = status_indicator(trades)
    print(f"  Trading Activity       | {t_status:7} | {trades} trades, {format_currency(pnl)} PnL")

    # Agent Deployment
    agents = agent.get("active_agents", 0)
    a_status = status_indicator(agents, warn_threshold=5, good_threshold=10)
    print(f"  Agent Deployment       | {a_status:7} | {agents}/11 agents active")

    # Data Collection
    ohlcv_rate = data.get("ohlcv_rate", 0)
    d_status = status_indicator(ohlcv_rate, warn_threshold=100, good_threshold=500)
    print(f"  Data Collection        | {d_status:7} | {ohlcv_rate:.0f} bars/hour")

    print()
    print("=" * 80)


def main():
    """Run the 12-hour trading loop diagnostic."""
    print_header()

    conn = get_connection()
    cur = conn.cursor()

    all_stats = {}

    try:
        all_stats["market"] = section_market_discovery(cur)
        all_stats["factor"] = section_factor_generation(cur)
        all_stats["signal"] = section_signal_generation(cur)
        all_stats["trading"] = section_trading_activity(cur)
        all_stats["agent"] = section_agent_deployment(cur)
        all_stats["account"] = section_account_pnl(cur)
        all_stats["whale"] = section_whale_monitoring(cur)
        all_stats["data"] = section_data_collection(cur)

        print_summary(all_stats)

    except Exception as e:
        print(f"\nERROR during diagnostic: {e}")
        import traceback
        traceback.print_exc()
        return 1

    finally:
        cur.close()
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
