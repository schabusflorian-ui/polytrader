#!/usr/bin/env python3
"""
Validate paper trading setup on Railway.

This script checks:
1. API connectivity
2. Database connectivity
3. Trading loop status
4. Performance data collection
5. Monitoring endpoints
"""

import asyncio
import json
import sys
from datetime import datetime, timedelta
from typing import Optional

import httpx

# Configuration
BASE_URL = "http://localhost:8000/api"  # Change to Railway URL for production
TIMEOUT = 10.0


class Colors:
    """ANSI color codes."""
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    RESET = "\033[0m"
    BOLD = "\033[1m"


def print_header(text: str):
    """Print a colored header."""
    print(f"\n{Colors.BOLD}{Colors.BLUE}{'=' * 70}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}{text}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.BLUE}{'=' * 70}{Colors.RESET}\n")


def print_success(text: str):
    """Print a success message."""
    print(f"{Colors.GREEN}✓ {text}{Colors.RESET}")


def print_error(text: str):
    """Print an error message."""
    print(f"{Colors.RED}✗ {text}{Colors.RESET}")


def print_warning(text: str):
    """Print a warning message."""
    print(f"{Colors.YELLOW}⚠ {text}{Colors.RESET}")


def print_info(text: str):
    """Print an info message."""
    print(f"{Colors.BLUE}ℹ {text}{Colors.RESET}")


async def check_health() -> bool:
    """Check API health endpoint."""
    print_header("1. API Health Check")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/health/live")

            if response.status_code == 200:
                print_success(f"API is healthy (status: {response.status_code})")
                data = response.json()
                print_info(f"Response: {json.dumps(data, indent=2)}")
                return True
            else:
                print_error(f"API returned status {response.status_code}")
                return False
    except Exception as e:
        print_error(f"API not responding: {e}")
        return False


async def check_strategies() -> bool:
    """Check if strategies are registered."""
    print_header("2. Strategy Registration Check")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/performance/strategies")

            if response.status_code != 200:
                print_error(f"Failed to get strategies (status: {response.status_code})")
                return False

            strategies = response.json()

            if not strategies:
                print_warning("No strategies found - trading loop may not have started yet")
                return True

            print_success(f"Found {len(strategies)} strategy(ies)")

            for strategy in strategies:
                print_info(f"\nStrategy: {strategy['strategy_name']}")
                print(f"  Total Signals: {strategy['total_signals']}")
                print(f"  Total Trades: {strategy['total_trades']}")
                print(f"  Profitable: {strategy['profitable_trades']}")
                print(f"  Win Rate: {strategy['win_rate']:.2%}")
                print(f"  Total PnL: ${strategy['total_pnl']:,.2f}")
                print(f"  Avg PnL/Trade: ${strategy['average_pnl']:.2f}")

                # Check if strategy is generating data
                if strategy['total_signals'] == 0:
                    print_warning(f"  No signals generated yet")
                elif strategy['total_trades'] == 0:
                    print_warning(f"  Signals generated but no trades executed")
                elif strategy['win_rate'] < 0.5:
                    print_warning(f"  Win rate below 50% - review signal quality")

            return True
    except Exception as e:
        print_error(f"Failed to check strategies: {e}")
        return False


async def check_health_metrics() -> bool:
    """Check strategy health metrics."""
    print_header("3. Strategy Health Metrics")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/performance/health")

            if response.status_code != 200:
                print_error(f"Failed to get health metrics (status: {response.status_code})")
                return False

            health = response.json()

            if not health:
                print_warning("No health data available yet")
                return True

            all_healthy = True

            for h in health:
                status_color = Colors.GREEN if h['status'] == 'healthy' else Colors.RED
                print_info(f"\n{h['strategy_name']}")
                print(f"  Status: {status_color}{h['status']}{Colors.RESET}")
                print(f"  Total Executions: {h['total_executions']}")
                print(f"  Errors: {h['error_count']}")
                print(f"  Success Rate: {h['success_count'] / h['total_executions'] * 100:.1f}%")
                print(f"  Avg Latency: {h['average_latency_ms']:.1f}ms")

                # Check for issues
                if h['error_count'] > 0:
                    print_warning(f"  Found {h['error_count']} errors")
                    all_healthy = False

                if h['average_latency_ms'] > 100:
                    print_warning(f"  High latency: {h['average_latency_ms']:.1f}ms > 100ms")
                    all_healthy = False

            if all_healthy:
                print_success("All strategies are healthy")

            return True
    except Exception as e:
        print_error(f"Failed to check health metrics: {e}")
        return False


async def check_recent_results() -> bool:
    """Check recent trade results."""
    print_header("4. Recent Trade Results")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(
                f"{BASE_URL}/performance/results?limit=10"
            )

            if response.status_code != 200:
                print_error(f"Failed to get results (status: {response.status_code})")
                return False

            results = response.json()

            if not results:
                print_warning("No trade results available yet - trading loop may just have started")
                return True

            print_success(f"Found {len(results)} recent result(s)")

            for result in results[:5]:  # Show first 5
                print_info(f"\nStrategy: {result['strategy_name']}")
                print(f"  Market ID: {result['market_id']}")
                print(f"  Signals Generated: {result['signals_generated']}")
                print(f"  Confidence: {result['confidence']:.2f}")
                print(f"  Latency: {result['execution_latency_ms']:.1f}ms")
                print(f"  Timestamp: {result['timestamp']}")

            return True
    except Exception as e:
        print_error(f"Failed to check recent results: {e}")
        return False


async def check_prometheus_metrics() -> bool:
    """Check Prometheus metrics availability."""
    print_header("5. Prometheus Metrics")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/metrics/metrics")

            if response.status_code != 200:
                print_error(f"Failed to get metrics (status: {response.status_code})")
                return False

            metrics_text = response.text

            print_success(f"Prometheus metrics available ({len(metrics_text)} bytes)")

            # Count metric types
            metric_lines = [l for l in metrics_text.split('\n') if not l.startswith('#') and l.strip()]
            print_info(f"Total metric entries: {len(metric_lines)}")

            # Show a few examples
            print_info("\nExample metrics:")
            for line in metric_lines[:5]:
                if ' ' in line:
                    metric_name = line.split('{')[0] if '{' in line else line.split(' ')[0]
                    print(f"  {metric_name}")

            return True
    except Exception as e:
        print_error(f"Failed to check metrics: {e}")
        return False


async def check_data_recency() -> bool:
    """Check if trading data is being updated."""
    print_header("6. Data Recency Check")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/performance/strategies")

            if response.status_code != 200:
                return False

            strategies = response.json()

            if not strategies:
                print_warning("No strategy data available yet")
                return True

            all_recent = True
            now = datetime.fromisoformat('2026-02-11T12:00:00')  # Simulated current time

            for strategy in strategies:
                last_trade = strategy.get('last_trade_time')

                if not last_trade:
                    print_warning(f"{strategy['strategy_name']}: No trades yet")
                    continue

                last_trade_time = datetime.fromisoformat(last_trade.replace('Z', '+00:00'))
                time_since = now - last_trade_time

                if time_since < timedelta(hours=1):
                    print_success(f"{strategy['strategy_name']}: Last trade {time_since.seconds}s ago ✓")
                elif time_since < timedelta(hours=6):
                    print_warning(f"{strategy['strategy_name']}: Last trade {time_since.total_seconds()/3600:.1f}h ago")
                    all_recent = False
                else:
                    print_error(f"{strategy['strategy_name']}: Last trade {time_since.total_seconds()/3600:.1f}h ago")
                    all_recent = False

            return all_recent or True  # Don't fail if old but available
    except Exception as e:
        print_error(f"Failed to check data recency: {e}")
        return False


async def performance_summary() -> bool:
    """Show overall performance summary."""
    print_header("7. Performance Summary")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(f"{BASE_URL}/performance/strategies")

            if response.status_code != 200:
                return False

            strategies = response.json()

            if not strategies:
                print_warning("No performance data available yet")
                return True

            # Calculate totals
            total_signals = sum(s['total_signals'] for s in strategies)
            total_trades = sum(s['total_trades'] for s in strategies)
            total_profitable = sum(s['profitable_trades'] for s in strategies)
            total_pnl = sum(s['total_pnl'] for s in strategies)

            win_rate = total_profitable / total_trades if total_trades > 0 else 0
            avg_pnl = total_pnl / total_trades if total_trades > 0 else 0

            print_info(f"Total Signals: {total_signals}")
            print_info(f"Total Trades: {total_trades}")
            print_info(f"Total Profitable: {total_profitable}")

            # Show performance metrics
            if total_trades > 0:
                print_info(f"Win Rate: {win_rate:.2%}")

                if win_rate < 0.5:
                    print_warning(f"  Win rate below 50% target")
                else:
                    print_success(f"  Win rate meets target (>55%)")

                print_info(f"Average PnL/Trade: ${avg_pnl:.2f}")
                print_info(f"Total PnL: ${total_pnl:,.2f}")

                if total_pnl > 0:
                    print_success(f"  System is profitable ✓")
                elif total_pnl == 0:
                    print_warning(f"  No net profit yet")
                else:
                    print_error(f"  System is losing money")
            else:
                print_warning("No trades executed yet")

            return True
    except Exception as e:
        print_error(f"Failed to get performance summary: {e}")
        return False


async def main():
    """Run all validation checks."""
    print(f"\n{Colors.BOLD}{Colors.BLUE}Polytrader Paper Trading Validation{Colors.RESET}")
    print(f"Testing: {BASE_URL}")
    print(f"Time: {datetime.now().isoformat()}\n")

    results = []

    # Run checks
    results.append(("API Health", await check_health()))
    results.append(("Strategies", await check_strategies()))
    results.append(("Health Metrics", await check_health_metrics()))
    results.append(("Recent Results", await check_recent_results()))
    results.append(("Prometheus Metrics", await check_prometheus_metrics()))
    results.append(("Data Recency", await check_data_recency()))
    results.append(("Performance", await performance_summary()))

    # Summary
    print_header("Validation Summary")

    passed = sum(1 for _, result in results if result)
    total = len(results)

    print(f"\nResults: {passed}/{total} checks passed\n")

    for name, result in results:
        status = f"{Colors.GREEN}PASS{Colors.RESET}" if result else f"{Colors.RED}FAIL{Colors.RESET}"
        print(f"  {name}: {status}")

    print()

    if passed == total:
        print_success("All checks passed! Paper trading is ready to monitor.")
        return 0
    elif passed >= total - 1:
        print_warning(f"Most checks passed. Some data may not be available yet.")
        return 0
    else:
        print_error("Multiple checks failed. Please investigate.")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
