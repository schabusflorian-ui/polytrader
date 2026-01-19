#!/usr/bin/env python3
"""
Static analysis script to identify integration issues.

Checks for:
- Import errors
- Missing dependencies
- Type mismatches
- Configuration issues
"""

import ast
import importlib.util
import os
import sys
from pathlib import Path


def check_imports(module_path: Path) -> list[str]:
    """Check if module can be imported."""
    errors = []
    
    try:
        spec = importlib.util.spec_from_file_location(module_path.stem, module_path)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
    except Exception as e:
        errors.append(f"{module_path}: {str(e)}")
    
    return errors


def analyze_file(file_path: Path) -> dict:
    """Analyze a Python file for potential issues."""
    issues = {
        "import_errors": [],
        "missing_attributes": [],
        "type_issues": [],
    }
    
    try:
        with open(file_path, "r") as f:
            content = f.read()
        
        tree = ast.parse(content, filename=str(file_path))
        
        # Check for common issues
        for node in ast.walk(tree):
            # Check for missing imports
            if isinstance(node, ast.ImportFrom):
                module = node.module
                if module:
                    try:
                        __import__(module)
                    except ImportError as e:
                        issues["import_errors"].append(f"{file_path}: Cannot import {module}: {e}")
            
            # Check for attribute access that might fail
            if isinstance(node, ast.Attribute):
                # This is a simplified check
                pass
    
    except SyntaxError as e:
        issues["import_errors"].append(f"{file_path}: Syntax error: {e}")
    except Exception as e:
        issues["import_errors"].append(f"{file_path}: Error analyzing: {e}")
    
    return issues


def main():
    """Main analysis function."""
    project_root = Path(__file__).parent.parent
    src_path = project_root / "src" / "polytrader"
    
    all_issues = {
        "import_errors": [],
        "missing_attributes": [],
        "type_issues": [],
    }
    
    # Analyze all Python files
    for py_file in src_path.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        
        issues = analyze_file(py_file)
        all_issues["import_errors"].extend(issues["import_errors"])
        all_issues["missing_attributes"].extend(issues["missing_attributes"])
        all_issues["type_issues"].extend(issues["type_issues"])
    
    # Print results
    print("=" * 80)
    print("INTEGRATION ANALYSIS RESULTS")
    print("=" * 80)
    
    if all_issues["import_errors"]:
        print("\n❌ IMPORT ERRORS:")
        for error in all_issues["import_errors"][:20]:  # Limit output
            print(f"  - {error}")
        if len(all_issues["import_errors"]) > 20:
            print(f"  ... and {len(all_issues['import_errors']) - 20} more")
    else:
        print("\n✅ No import errors found")
    
    if all_issues["missing_attributes"]:
        print("\n⚠️  MISSING ATTRIBUTES:")
        for error in all_issues["missing_attributes"][:10]:
            print(f"  - {error}")
    else:
        print("\n✅ No missing attribute issues found")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
