"""Test bankroll manager API signature.

Validates that calculate_bankroll_metrics() has the correct signature.
"""
import inspect
from polytrader.risk.polymarket.kelly.bankroll_manager import BankrollManager


def test_calculate_bankroll_metrics_signature():
    """Verify calculate_bankroll_metrics requires 2 parameters."""

    # Get the method signature
    sig = inspect.signature(BankrollManager.calculate_bankroll_metrics)

    # Get parameters (excluding 'self')
    params = [p for name, p in sig.parameters.items() if name != 'self']

    # Should have exactly 2 parameters: current_equity, total_kelly_fraction
    assert len(params) == 2, \
        f"Expected 2 parameters, got {len(params)}: {[p.name for p in params]}"

    # Check parameter names
    param_names = [p.name for p in params]
    assert param_names[0] == 'current_equity', f"First param should be 'current_equity', got '{param_names[0]}'"
    assert param_names[1] == 'total_kelly_fraction', f"Second param should be 'total_kelly_fraction', got '{param_names[1]}'"

    print("✅ PASS: calculate_bankroll_metrics signature correct")
    print(f"   Parameters: {param_names}")
    print(f"   Full signature: {sig}")


def test_kelly_engine_calls_bankroll_correctly():
    """Verify Kelly engine code calls bankroll_manager with 2 arguments."""
    import ast
    import os

    # Read the Kelly engine source file
    engine_file = "src/polytrader/risk/polymarket/kelly/engine.py"
    if not os.path.exists(engine_file):
        print(f"⚠️  SKIP: File not found: {engine_file}")
        return

    with open(engine_file, 'r') as f:
        source = f.read()

    # Parse the source code
    tree = ast.parse(source)

    # Find all calls to calculate_bankroll_metrics
    calls_found = []

    class CallVisitor(ast.NodeVisitor):
        def visit_Call(self, node):
            # Check if this is a call to calculate_bankroll_metrics
            if isinstance(node.func, ast.Attribute):
                if node.func.attr == 'calculate_bankroll_metrics':
                    # Count arguments (excluding kwargs)
                    arg_count = len(node.args)
                    line_no = node.lineno
                    calls_found.append((line_no, arg_count))
            self.generic_visit(node)

    visitor = CallVisitor()
    visitor.visit(tree)

    if not calls_found:
        print("⚠️  WARNING: No calls to calculate_bankroll_metrics found")
        return

    print(f"Found {len(calls_found)} call(s) to calculate_bankroll_metrics:")

    all_correct = True
    for line_no, arg_count in calls_found:
        # Should have 2 arguments (current_equity, total_kelly_fraction)
        status = "✅" if arg_count == 2 else "❌"
        print(f"  {status} Line {line_no}: {arg_count} argument(s)")

        if arg_count != 2:
            all_correct = False
            print(f"      ERROR: Expected 2 arguments, got {arg_count}")

    assert all_correct, "Not all calls have correct argument count"
    print("\n✅ PASS: All calls to calculate_bankroll_metrics use 2 arguments")


if __name__ == "__main__":
    test_calculate_bankroll_metrics_signature()
    test_kelly_engine_calls_bankroll_correctly()
