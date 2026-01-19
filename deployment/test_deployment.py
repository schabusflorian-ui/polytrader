#!/usr/bin/env python3
"""
Test Deployment Script.

Quick test to verify deployment can initialize without errors.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

print("="*70)
print("TESTING DEPLOYMENT INITIALIZATION")
print("="*70)
print()

# Test 1: Import deployment module
print("1. Testing imports...")
try:
    # Add deployment directory to path
    sys.path.insert(0, str(Path(__file__).parent))
    from deploy import DeploymentOrchestrator
    print("   ✅ Deployment module imported")
except Exception as e:
    print(f"   ❌ Import failed: {e}")
    sys.exit(1)

# Test 2: Check config exists
print("\n2. Checking configuration...")
try:
    import os
    if os.path.exists("deployment/config.yaml"):
        print("   ✅ Config file found")
    else:
        print("   ❌ Config file not found")
        sys.exit(1)
except Exception as e:
    print(f"   ❌ Config check failed: {e}")
    sys.exit(1)

# Test 3: Initialize orchestrator
print("\n3. Initializing orchestrator...")
try:
    orchestrator = DeploymentOrchestrator(config_path="deployment/config.yaml")
    print("   ✅ Orchestrator initialized")
    
    if orchestrator.database:
        print("   ✅ Database connected")
    else:
        print("   ⚠️  Database not available (will use demo mode)")
        
except Exception as e:
    print(f"   ❌ Initialization failed: {e}")
    print(f"      Error type: {type(e).__name__}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

# Test 4: Check planners
print("\n4. Checking planners...")
try:
    import asyncio
    asyncio.run(orchestrator.initialize())
    
    if orchestrator.baseline_planner:
        print("   ✅ Baseline planner initialized")
    else:
        print("   ⚠️  Baseline planner not available")
    
    if orchestrator.hrp_planner:
        print("   ✅ HRP planner initialized")
    else:
        print("   ⚠️  HRP planner not available")
    
    if orchestrator.shadow_runner:
        print("   ✅ Shadow mode runner initialized")
    else:
        print("   ⚠️  Shadow mode runner not available")
        
except Exception as e:
    print(f"   ❌ Planner initialization failed: {e}")
    print(f"      Error type: {type(e).__name__}")
    import traceback
    traceback.print_exc()
    # Don't exit - this is expected if database not available

print("\n" + "="*70)
print("DEPLOYMENT TEST SUMMARY")
print("="*70)

if orchestrator.shadow_runner:
    print("\n✅ READY FOR DEPLOYMENT")
    print("\nRun deployment with:")
    print("  python3 deployment/deploy.py --phase full")
else:
    print("\n⚠️  DEMO MODE ONLY")
    print("\nDatabase not available. You can:")
    print("  1. Run demo: python3 deployment/demo_deployment.py")
    print("  2. Set up database and try again")
    print("\nThe demo shows exactly how deployment works.")

print("="*70)
print()
