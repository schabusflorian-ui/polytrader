#!/usr/bin/env python3
"""
Test runner script for Kelly engine tests.

Provides a Python-based test runner with better error handling and
cross-platform compatibility.

Usage:
    python scripts/run_kelly_tests.py [options]

Options:
    --unit          Run only unit tests (default)
    --integration   Run only integration tests
    --all           Run all tests (unit + integration + backtest)
    --coverage      Run with coverage reporting
    --verbose       Verbose output
    --quick         Quick test run (stop on first failure)
    --list          List all test files
    --help          Show this help message
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def get_project_root():
    """Get project root directory."""
    script_dir = Path(__file__).parent
    return script_dir.parent


def check_dependencies():
    """Check if required dependencies are installed."""
    required = ["numpy", "scipy", "pydantic_settings", "pytest"]
    missing = []
    
    for package in required:
        try:
            __import__(package.replace("-", "_"))
        except ImportError:
            missing.append(package)
    
    if missing:
        print(f"❌ Missing dependencies: {', '.join(missing)}")
        print("Install with: pip install -e '.[dev]'")
        return False
    
    print("✓ All dependencies found")
    return True


def set_pythonpath(project_root):
    """Set PYTHONPATH environment variable."""
    src_path = project_root / "src"
    current_path = os.environ.get("PYTHONPATH", "")
    
    if str(src_path) not in current_path:
        if current_path:
            os.environ["PYTHONPATH"] = f"{src_path}:{current_path}"
        else:
            os.environ["PYTHONPATH"] = str(src_path)
    
    print(f"✓ PYTHONPATH set to: {os.environ['PYTHONPATH']}")


def list_test_files(project_root):
    """List all Kelly test files."""
    test_dirs = [
        project_root / "tests" / "unit",
        project_root / "tests" / "integration",
        project_root / "tests" / "backtest",
    ]
    
    test_files = []
    for test_dir in test_dirs:
        if test_dir.exists():
            files = sorted(test_dir.glob("test_kelly_*.py"))
            test_files.extend(files)
    
    print("\nKelly Test Files:")
    print("=" * 60)
    for test_file in test_files:
        rel_path = test_file.relative_to(project_root)
        print(f"  {rel_path}")
    
    print(f"\nTotal: {len(test_files)} test files")
    return test_files


def build_pytest_command(args, project_root):
    """Build pytest command based on arguments."""
    cmd = ["pytest"]
    
    # Add test paths
    if args.test_type == "unit":
        test_paths = list((project_root / "tests" / "unit").glob("test_kelly_*.py"))
        cmd.extend([str(p) for p in test_paths])
    elif args.test_type == "integration":
        test_paths = list((project_root / "tests" / "integration").glob("test_kelly_*.py"))
        cmd.extend([str(p) for p in test_paths])
    elif args.test_type == "all":
        test_paths = []
        for test_dir in ["unit", "integration", "backtest"]:
            test_dir_path = project_root / "tests" / test_dir
            if test_dir_path.exists():
                test_paths.extend(test_dir_path.glob("test_kelly_*.py"))
        cmd.extend([str(p) for p in test_paths])
    
    # Add options
    if args.verbose:
        cmd.append("-v")
    else:
        cmd.extend(["-v", "--tb=short"])
    
    if args.quick:
        cmd.append("-x")
    
    if args.coverage:
        cmd.extend([
            "--cov=src/polytrader/risk/polymarket/kelly",
            "--cov-report=html",
            "--cov-report=term-missing",
        ])
    
    return cmd


def main():
    """Main test runner."""
    parser = argparse.ArgumentParser(
        description="Kelly Engine Test Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/run_kelly_tests.py --unit
  python scripts/run_kelly_tests.py --all --coverage
  python scripts/run_kelly_tests.py --integration --verbose
  python scripts/run_kelly_tests.py --list
        """
    )
    
    parser.add_argument(
        "--unit",
        action="store_const",
        dest="test_type",
        const="unit",
        default="unit",
        help="Run only unit tests (default)"
    )
    parser.add_argument(
        "--integration",
        action="store_const",
        dest="test_type",
        const="integration",
        help="Run only integration tests"
    )
    parser.add_argument(
        "--all",
        action="store_const",
        dest="test_type",
        const="all",
        help="Run all tests (unit + integration + backtest)"
    )
    parser.add_argument(
        "--coverage",
        action="store_true",
        help="Run with coverage reporting"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Verbose output"
    )
    parser.add_argument(
        "--quick", "-x",
        action="store_true",
        help="Quick test run (stop on first failure)"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List all test files"
    )
    
    args = parser.parse_args()
    
    project_root = get_project_root()
    os.chdir(project_root)
    
    print("=" * 60)
    print("Kelly Engine Test Runner")
    print("=" * 60)
    print()
    
    # Check virtual environment
    if not os.environ.get("VIRTUAL_ENV"):
        print("⚠️  Warning: Not in a virtual environment")
        print("   Consider activating a venv for isolated testing")
        print()
    
    # Set PYTHONPATH
    set_pythonpath(project_root)
    print()
    
    # List test files if requested
    if args.list:
        list_test_files(project_root)
        return 0
    
    # Check dependencies
    print("Checking dependencies...")
    if not check_dependencies():
        return 1
    print()
    
    # Build and run pytest command
    test_type_name = args.test_type.capitalize()
    print(f"Running {test_type_name} tests...")
    print()
    
    cmd = build_pytest_command(args, project_root)
    
    # Use python3 -m pytest instead of just pytest
    if cmd[0] == "pytest":
        cmd[0] = sys.executable
        cmd.insert(1, "-m")
        cmd.insert(2, "pytest")
    
    print("Command:")
    print(f"  {' '.join(cmd)}")
    print()
    print("=" * 60)
    print()
    
    # Run tests
    try:
        result = subprocess.run(cmd, check=False)
        
        print()
        print("=" * 60)
        if result.returncode == 0:
            print("✓ All tests passed!")
            if args.coverage:
                print()
                print("Coverage report generated:")
                print("  HTML: htmlcov/index.html")
                print("  Open with: open htmlcov/index.html")
        else:
            print("✗ Some tests failed")
        print("=" * 60)
        
        return result.returncode
        
    except KeyboardInterrupt:
        print("\n\nTest run interrupted by user")
        return 130
    except Exception as e:
        print(f"\n\nError running tests: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
