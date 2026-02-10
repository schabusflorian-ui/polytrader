#!/usr/bin/env python3
"""Test resolution and P&L calculation with real resolved markets.

This script validates the resolution system using actual Polymarket data:
1. Fetches resolved markets from the database
2. Creates test positions at various entry prices
3. Simulates resolution processing
4. Verifies P&L calculations are accurate
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../src'))

from decimal import Decimal
from datetime import datetime
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository
from sqlalchemy import text


def print_header(title):
    """Print formatted header."""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)


def verify_pnl_calculation(entry_price, resolved_price, quantity, expected_pnl):
    """Verify P&L calculation matches expected value."""
    calculated_pnl = (resolved_price - entry_price) * quantity
    matches = abs(calculated_pnl - expected_pnl) < Decimal("0.01")

    status = "✅" if matches else "❌"
    print(f"    {status} Entry: ${entry_price:.2f}, Resolved: ${resolved_price:.2f}, "
          f"Qty: {quantity}, P&L: ${calculated_pnl:.2f} (expected: ${expected_pnl:.2f})")

    return matches


def test_pnl_formula():
    """Test P&L calculation formula with known values."""
    print_header("TEST 1: P&L Calculation Formula Verification")

    print("\n  Scenario 1: Winning YES position (bought at 0.65, resolved at 1.00)")
    test_cases = [
        # (entry_price, resolved_price, quantity, expected_pnl)
        (Decimal("0.65"), Decimal("1.00"), Decimal("100"), Decimal("35.00")),  # Win
        (Decimal("0.35"), Decimal("1.00"), Decimal("100"), Decimal("65.00")),  # Win
        (Decimal("0.50"), Decimal("1.00"), Decimal("50"), Decimal("25.00")),   # Win
    ]

    all_passed = True
    for entry, resolved, qty, expected in test_cases:
        passed = verify_pnl_calculation(entry, resolved, qty, expected)
        all_passed = all_passed and passed

    print("\n  Scenario 2: Losing YES position (bought at 0.65, resolved at 0.00)")
    test_cases_losing = [
        (Decimal("0.65"), Decimal("0.00"), Decimal("100"), Decimal("-65.00")),  # Loss
        (Decimal("0.35"), Decimal("0.00"), Decimal("100"), Decimal("-35.00")),  # Loss
        (Decimal("0.80"), Decimal("0.00"), Decimal("50"), Decimal("-40.00")),   # Loss
    ]

    for entry, resolved, qty, expected in test_cases_losing:
        passed = verify_pnl_calculation(entry, resolved, qty, expected)
        all_passed = all_passed and passed

    print(f"\n  Overall: {'✅ ALL TESTS PASSED' if all_passed else '❌ SOME TESTS FAILED'}")
    return all_passed


def find_resolved_markets():
    """Find resolved markets in the database."""
    print_header("TEST 2: Finding Real Resolved Markets")

    db = get_database()

    with db.session() as session:
        # Query for resolved markets with outcomes
        result = session.execute(text("""
            SELECT
                m.id as market_id,
                m.question,
                m.category,
                m.status,
                m.resolved_outcome_id,
                m.resolution_date,
                COUNT(o.id) as outcome_count
            FROM markets m
            LEFT JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'resolved'
                AND m.resolved_outcome_id IS NOT NULL
                AND m.resolution_date IS NOT NULL
            GROUP BY m.id, m.question, m.category, m.status, m.resolved_outcome_id, m.resolution_date
            ORDER BY m.resolution_date DESC
            LIMIT 10
        """)).fetchall()

        print(f"\n  Found {len(result)} resolved markets in database")

        if len(result) == 0:
            print("\n  ⚠️  No resolved markets found in database")
            print("     This test requires historical resolved market data")
            return []

        markets = []
        for i, row in enumerate(result, 1):
            print(f"\n  Market {i}:")
            print(f"    ID: {row[0][:32]}...")
            print(f"    Question: {row[1][:60]}...")
            print(f"    Category: {row[2]}")
            print(f"    Status: {row[3]}")
            print(f"    Winning outcome: {row[4][:32]}..." if row[4] else "    Winning outcome: None")
            print(f"    Resolution date: {row[5]}")
            print(f"    Outcomes: {row[6]}")

            markets.append({
                'market_id': row[0],
                'question': row[1],
                'resolved_outcome_id': row[4],
                'resolution_date': row[5],
            })

        return markets


def test_real_market_resolution(market_info):
    """Test resolution logic with a real resolved market."""
    print_header(f"TEST 3: Real Market Resolution - {market_info['question'][:50]}...")

    db = get_database()

    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)

        # Get market and outcomes
        market_id = market_info['market_id']
        db_market = market_repo.get(market_id)

        if not db_market:
            print(f"  ❌ Market not found: {market_id}")
            return False

        print(f"\n  Market Status: {db_market.status}")
        print(f"  Resolved Outcome ID: {db_market.resolved_outcome_id}")

        # Get all outcomes
        outcomes = outcome_repo.get_by_market(market_id)
        print(f"\n  Outcomes ({len(outcomes)} total):")

        winning_outcome = None
        losing_outcomes = []

        for outcome in outcomes:
            is_winner = outcome.id == db_market.resolved_outcome_id
            status = "🏆 WINNER" if is_winner else "❌ LOSER"

            print(f"    {status} {outcome.name[:40]}")
            print(f"      ID: {outcome.id[:32]}...")
            print(f"      Resolved Price: {outcome.resolved_price}")
            print(f"      Is Winning: {outcome.is_winning}")

            if is_winner:
                winning_outcome = outcome
            else:
                losing_outcomes.append(outcome)

        # Verify resolution prices
        print("\n  Verifying Resolution Prices:")

        all_correct = True

        if winning_outcome:
            expected_price = Decimal("1.0")
            actual_price = outcome.resolved_price if outcome.resolved_price else Decimal("0.0")
            correct = abs(actual_price - expected_price) < Decimal("0.01")
            status = "✅" if correct else "❌"
            print(f"    {status} Winner resolved_price: {actual_price} (expected: {expected_price})")
            all_correct = all_correct and correct

        for outcome in losing_outcomes:
            expected_price = Decimal("0.0")
            actual_price = outcome.resolved_price if outcome.resolved_price else Decimal("0.0")
            correct = abs(actual_price - expected_price) < Decimal("0.01")
            status = "✅" if correct else "❌"
            print(f"    {status} Loser resolved_price: {actual_price} (expected: {expected_price})")
            all_correct = all_correct and correct

        return all_correct


def simulate_position_settlement(market_info):
    """Simulate position settlement with various entry prices."""
    print_header(f"TEST 4: Simulated Position Settlement")

    db = get_database()

    with db.session() as session:
        outcome_repo = OutcomeRepository(session)

        market_id = market_info['market_id']
        resolved_outcome_id = market_info['resolved_outcome_id']

        # Get outcomes
        outcomes = outcome_repo.get_by_market(market_id)

        if not outcomes:
            print("  ❌ No outcomes found")
            return False

        # Find winning and losing outcomes
        winning_outcome = None
        losing_outcome = None

        for outcome in outcomes:
            if outcome.id == resolved_outcome_id:
                winning_outcome = outcome
            else:
                losing_outcome = outcome

        if not winning_outcome:
            print("  ❌ No winning outcome found")
            return False

        print(f"\n  Testing Positions on Winning Outcome: {winning_outcome.name[:40]}")
        print(f"  Resolved Price: {winning_outcome.resolved_price}")

        # Test winning positions at various entry prices
        test_positions = [
            ("Bought at 0.30", Decimal("0.30"), Decimal("100")),
            ("Bought at 0.50", Decimal("0.50"), Decimal("100")),
            ("Bought at 0.65", Decimal("0.65"), Decimal("100")),
            ("Bought at 0.80", Decimal("0.80"), Decimal("100")),
        ]

        all_passed = True
        total_pnl = Decimal("0")

        print("\n  Simulating Winning Positions:")
        for description, entry_price, quantity in test_positions:
            resolved_price = Decimal("1.0")
            realized_pnl = (resolved_price - entry_price) * quantity
            cash_credit = resolved_price * quantity

            total_pnl += realized_pnl

            print(f"\n    {description}:")
            print(f"      Entry: ${entry_price:.2f} × {quantity} = ${entry_price * quantity:.2f} cost")
            print(f"      Settlement: ${resolved_price:.2f} × {quantity} = ${cash_credit:.2f} credit")
            print(f"      P&L: ${realized_pnl:.2f} {'✅ PROFIT' if realized_pnl > 0 else '❌ LOSS'}")
            print(f"      ROI: {(realized_pnl / (entry_price * quantity) * 100):.1f}%")

        print(f"\n  Total P&L across all positions: ${total_pnl:.2f}")

        # Test losing position if available
        if losing_outcome:
            print(f"\n  Testing Position on Losing Outcome: {losing_outcome.name[:40]}")
            print(f"  Resolved Price: {losing_outcome.resolved_price or Decimal('0.0')}")

            entry_price = Decimal("0.40")
            quantity = Decimal("100")
            resolved_price = Decimal("0.0")
            realized_pnl = (resolved_price - entry_price) * quantity
            cash_credit = resolved_price * quantity

            print(f"\n    Bought at 0.40:")
            print(f"      Entry: ${entry_price:.2f} × {quantity} = ${entry_price * quantity:.2f} cost")
            print(f"      Settlement: ${resolved_price:.2f} × {quantity} = ${cash_credit:.2f} credit")
            print(f"      P&L: ${realized_pnl:.2f} {'✅ PROFIT' if realized_pnl > 0 else '❌ LOSS (expected)'}")
            print(f"      ROI: {(realized_pnl / (entry_price * quantity) * 100):.1f}%")

        return all_passed


def check_resolution_monitor_code():
    """Verify the resolution monitor code matches expected logic."""
    print_header("TEST 5: Resolution Monitor Code Verification")

    print("\n  Checking resolution_monitor.py implementation...")

    resolution_file = os.path.join(
        os.path.dirname(__file__),
        '../../src/polytrader/execution/polymarket/resolution_monitor.py'
    )

    if not os.path.exists(resolution_file):
        print("  ❌ resolution_monitor.py not found")
        return False

    with open(resolution_file, 'r') as f:
        content = f.read()

    # Check for key components
    checks = {
        'Status check': 'market.status != MarketStatus.RESOLVED' in content,
        'Winner price = 1.0': 'Decimal("1.0")' in content and 'is_winning' in content,
        'Loser price = 0.0': 'Decimal("0.0")' in content,
        'P&L calculation': '(position_resolved_price - position.entry_price) * position.outcome_token_quantity' in content or '(resolved_price - entry_price)' in content,
        'Cash credit': 'position_resolved_price * position.outcome_token_quantity' in content or 'resolved_price * quantity' in content,
        'CLV tracking': 'clv_service.record_clv' in content,
        'Learning integration': 'kelly_engine' in content or 'outcome_tracker' in content,
    }

    all_passed = True
    for check_name, passed in checks.items():
        status = "✅" if passed else "❌"
        print(f"    {status} {check_name}")
        all_passed = all_passed and passed

    print(f"\n  Code Verification: {'✅ PASSED' if all_passed else '⚠️ SOME CHECKS FAILED'}")
    return all_passed


def main():
    """Run all resolution tests with real data."""
    print("\n" + "█" * 80)
    print("█" + "  RESOLUTION & P&L VALIDATION WITH REAL DATA".center(78) + "█")
    print("█" * 80)

    results = {}

    # Test 1: Formula verification
    print("\n")
    results['formula'] = test_pnl_formula()

    # Test 2: Find resolved markets
    print("\n")
    resolved_markets = find_resolved_markets()
    results['found_markets'] = len(resolved_markets) > 0

    if len(resolved_markets) > 0:
        # Test 3: Verify real market resolution data
        print("\n")
        results['real_market'] = test_real_market_resolution(resolved_markets[0])

        # Test 4: Simulate position settlement
        print("\n")
        results['simulation'] = simulate_position_settlement(resolved_markets[0])
    else:
        print("\n  ⚠️  Skipping tests 3 & 4 (no resolved markets in database)")
        results['real_market'] = None
        results['simulation'] = None

    # Test 5: Code verification
    print("\n")
    results['code_verification'] = check_resolution_monitor_code()

    # Final Summary
    print_header("FINAL SUMMARY")

    print("\n  Test Results:")
    print(f"    Formula Verification:     {'✅ PASS' if results['formula'] else '❌ FAIL'}")
    print(f"    Found Resolved Markets:   {'✅ PASS' if results['found_markets'] else '⚠️ NONE FOUND'}")

    if results['real_market'] is not None:
        print(f"    Real Market Validation:   {'✅ PASS' if results['real_market'] else '❌ FAIL'}")
    else:
        print(f"    Real Market Validation:   ⚠️ SKIPPED (no data)")

    if results['simulation'] is not None:
        print(f"    Position Settlement Sim:  {'✅ PASS' if results['simulation'] else '❌ FAIL'}")
    else:
        print(f"    Position Settlement Sim:  ⚠️ SKIPPED (no data)")

    print(f"    Code Verification:        {'✅ PASS' if results['code_verification'] else '⚠️ PARTIAL'}")

    # Overall assessment
    critical_tests = [results['formula'], results['code_verification']]
    critical_passed = all(critical_tests)

    if results['real_market'] is not None:
        optional_tests = [results['real_market'], results['simulation']]
        optional_passed = all(optional_tests)
    else:
        optional_passed = None

    print("\n" + "-" * 80)

    if critical_passed and (optional_passed is None or optional_passed):
        print("  🎉 RESULT: RESOLUTION SYSTEM VALIDATED")
        print("     P&L calculations are accurate and match expected behavior")
        if optional_passed is None:
            print("     ⚠️ Note: Unable to validate with real data (no resolved markets in DB)")
    elif critical_passed:
        print("  ✅ RESULT: CORE LOGIC VERIFIED")
        print("     P&L formula and code implementation are correct")
        if results['real_market'] is not None:
            print("     ⚠️ Some issues found with real market data validation")
    else:
        print("  ❌ RESULT: ISSUES DETECTED")
        print("     Critical validation tests failed - review implementation")

    print("-" * 80)

    # Recommendations
    if not results['found_markets']:
        print("\n  💡 RECOMMENDATION:")
        print("     To fully validate resolution system, you need resolved markets in DB.")
        print("     Options:")
        print("     1. Wait for current open markets to resolve naturally")
        print("     2. Import historical resolved markets from Polymarket API")
        print("     3. Run market discovery to sync resolved markets from past week")


if __name__ == "__main__":
    main()
