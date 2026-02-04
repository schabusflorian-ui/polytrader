#!/usr/bin/env python3
"""
Railway Deployment Script for Polytrader

This script automates deployment to Railway using the Railway CLI.
It creates all necessary services and configures environment variables.

Prerequisites:
    1. Install Railway CLI: brew install railway
    2. Login to Railway: railway login
    3. Link to project: railway link (or this script will create a new project)

Usage:
    # Deploy all services
    python scripts/railway/deploy.py --deploy-all
    
    # Deploy specific services
    python scripts/railway/deploy.py --services api trading collection
    
    # Check deployment status
    python scripts/railway/deploy.py --status
    
    # View logs
    python scripts/railway/deploy.py --logs trading
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

# Service definitions
SERVICES = {
    "api": {
        "name": "polytrader-api",
        "procfile_entry": "api",
        "description": "FastAPI backend with health checks",
        "priority": 1,  # Deploy order
        "required": True,
    },
    "trading": {
        "name": "polytrader-trading",
        "procfile_entry": "trading", 
        "description": "Trading loop - signals, execution, risk",
        "priority": 2,
        "required": True,
    },
    "collection": {
        "name": "polytrader-collection",
        "procfile_entry": "collection",
        "description": "Data collection - OHLCV, orderbook, markets",
        "priority": 3,
        "required": True,
    },
    "factors": {
        "name": "polytrader-factors",
        "procfile_entry": "factors",
        "description": "Factor calculation service",
        "priority": 4,
        "required": False,
    },
    "intelligence": {
        "name": "polytrader-intelligence",
        "procfile_entry": "intelligence",
        "description": "Market intelligence service",
        "priority": 5,
        "required": False,
    },
    "whales": {
        "name": "polytrader-whales",
        "procfile_entry": "whales",
        "description": "Whale tracking service",
        "priority": 6,
        "required": False,
    },
}

# Environment variables for all services
COMMON_ENV_VARS = {
    "PYTHONPATH": "/app/src",
    "PAPER_TRADING": "true",
    "ENABLE_LIVE_TRADING": "false",
    "LOG_LEVEL": "INFO",
}


def run_command(cmd: list[str], capture_output: bool = True) -> tuple[int, str, str]:
    """Run a command and return exit code, stdout, stderr."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=capture_output,
            text=True,
            timeout=300,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Command timed out"
    except Exception as e:
        return 1, "", str(e)


def check_railway_cli() -> bool:
    """Check if Railway CLI is installed and logged in."""
    code, stdout, stderr = run_command(["railway", "--version"])
    if code != 0:
        print("❌ Railway CLI not installed. Install with: brew install railway")
        return False
    
    print(f"✓ Railway CLI: {stdout.strip()}")
    
    # Check if logged in
    code, stdout, stderr = run_command(["railway", "whoami"])
    if code != 0:
        print("❌ Not logged into Railway. Run: railway login")
        return False
    
    print(f"✓ Logged in as: {stdout.strip()}")
    return True


def check_project_linked() -> bool:
    """Check if project is linked to Railway."""
    code, stdout, stderr = run_command(["railway", "status"])
    if code != 0 or "No project linked" in stdout or "No project linked" in stderr:
        return False
    return True


def create_project(project_name: str = "polytrader") -> bool:
    """Create a new Railway project."""
    print(f"\n📦 Creating Railway project: {project_name}")
    code, stdout, stderr = run_command(["railway", "init", "--name", project_name])
    if code != 0:
        print(f"❌ Failed to create project: {stderr}")
        return False
    print(f"✓ Project created: {project_name}")
    return True


def add_postgres() -> bool:
    """Add PostgreSQL addon to the project."""
    print("\n🐘 Adding PostgreSQL addon...")
    code, stdout, stderr = run_command(["railway", "add", "--plugin", "postgresql"])
    if code != 0:
        if "already exists" in stderr.lower():
            print("✓ PostgreSQL already exists")
            return True
        print(f"❌ Failed to add PostgreSQL: {stderr}")
        return False
    print("✓ PostgreSQL addon added")
    return True


def get_postgres_url() -> Optional[str]:
    """Get the PostgreSQL connection URL."""
    code, stdout, stderr = run_command(["railway", "variables", "--json"])
    if code != 0:
        return None
    
    try:
        variables = json.loads(stdout)
        return variables.get("DATABASE_URL")
    except json.JSONDecodeError:
        return None


def deploy_service(service_key: str, service_config: dict) -> bool:
    """Deploy a single service."""
    name = service_config["name"]
    procfile_entry = service_config["procfile_entry"]
    
    print(f"\n🚀 Deploying {name}...")
    
    # Create service
    code, stdout, stderr = run_command([
        "railway", "service", "create", name
    ])
    if code != 0 and "already exists" not in stderr.lower():
        print(f"   Note: {stderr.strip() if stderr else 'Service may already exist'}")
    
    # Set environment variables
    print(f"   Setting environment variables...")
    for key, value in COMMON_ENV_VARS.items():
        run_command(["railway", "variables", "--set", f"{key}={value}", "--service", name])
    
    # Link DATABASE_URL from PostgreSQL
    run_command([
        "railway", "variables", "--set", 
        "DATABASE_URL=${{Postgres.DATABASE_URL}}", 
        "--service", name
    ])
    
    # Deploy with Procfile entry
    print(f"   Deploying with Procfile entry: {procfile_entry}")
    code, stdout, stderr = run_command([
        "railway", "up", 
        "--service", name,
        "--detach"
    ])
    
    if code != 0:
        print(f"❌ Deployment failed: {stderr}")
        return False
    
    print(f"✓ {name} deployed successfully")
    return True


def get_deployment_status() -> dict:
    """Get status of all services."""
    code, stdout, stderr = run_command(["railway", "status", "--json"])
    if code != 0:
        return {"error": stderr}
    
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        return {"raw": stdout}


def get_service_logs(service_name: str, lines: int = 100) -> str:
    """Get logs for a service."""
    code, stdout, stderr = run_command([
        "railway", "logs", "--service", service_name, "--tail", str(lines)
    ])
    return stdout if code == 0 else stderr


def print_deployment_summary():
    """Print deployment summary and next steps."""
    print("\n" + "=" * 60)
    print("DEPLOYMENT SUMMARY")
    print("=" * 60)
    
    print("\n📋 Services to deploy:")
    for key, config in sorted(SERVICES.items(), key=lambda x: x[1]["priority"]):
        required = "REQUIRED" if config["required"] else "OPTIONAL"
        print(f"   {config['priority']}. {config['name']} ({required})")
        print(f"      {config['description']}")
    
    print("\n🔧 Environment Variables (auto-configured):")
    for key, value in COMMON_ENV_VARS.items():
        print(f"   {key}={value}")
    print("   DATABASE_URL=(from PostgreSQL addon)")
    
    print("\n📝 Frontend Deployment:")
    print("   The frontend requires a separate service:")
    print("   1. Create new service in Railway dashboard")
    print("   2. Set Root Directory to 'frontend'")
    print("   3. Set VITE_API_URL to your API service URL")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Deploy Polytrader to Railway",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--deploy-all",
        action="store_true",
        help="Deploy all services (core + analytics)",
    )
    parser.add_argument(
        "--deploy-core",
        action="store_true", 
        help="Deploy only core services (api, trading, collection)",
    )
    parser.add_argument(
        "--services",
        nargs="+",
        choices=list(SERVICES.keys()),
        help="Deploy specific services",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Check deployment status",
    )
    parser.add_argument(
        "--logs",
        metavar="SERVICE",
        help="View logs for a service",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print deployment summary",
    )
    parser.add_argument(
        "--skip-postgres",
        action="store_true",
        help="Skip PostgreSQL addon creation",
    )
    
    args = parser.parse_args()
    
    # Default to summary if no args
    if not any([args.deploy_all, args.deploy_core, args.services, args.status, args.logs]):
        args.summary = True
    
    if args.summary:
        print_deployment_summary()
        return
    
    if args.logs:
        print(get_service_logs(args.logs))
        return
    
    # Check prerequisites
    if not check_railway_cli():
        sys.exit(1)
    
    if args.status:
        status = get_deployment_status()
        print(json.dumps(status, indent=2))
        return
    
    # Determine which services to deploy
    services_to_deploy = []
    if args.deploy_all:
        services_to_deploy = list(SERVICES.keys())
    elif args.deploy_core:
        services_to_deploy = [k for k, v in SERVICES.items() if v["required"]]
    elif args.services:
        services_to_deploy = args.services
    
    if not services_to_deploy:
        print("No services specified. Use --deploy-all, --deploy-core, or --services")
        sys.exit(1)
    
    # Check/create project
    if not check_project_linked():
        print("\n⚠️  No Railway project linked.")
        response = input("Create a new project? [y/N]: ")
        if response.lower() == 'y':
            if not create_project():
                sys.exit(1)
        else:
            print("Run 'railway link' to link to an existing project")
            sys.exit(1)
    
    # Add PostgreSQL
    if not args.skip_postgres:
        if not add_postgres():
            print("⚠️  PostgreSQL setup failed. You may need to add it manually.")
    
    # Deploy services in priority order
    services_sorted = sorted(
        [(k, SERVICES[k]) for k in services_to_deploy],
        key=lambda x: x[1]["priority"]
    )
    
    print(f"\n🚀 Deploying {len(services_sorted)} services...")
    
    successful = []
    failed = []
    
    for key, config in services_sorted:
        if deploy_service(key, config):
            successful.append(key)
        else:
            failed.append(key)
    
    # Summary
    print("\n" + "=" * 60)
    print("DEPLOYMENT COMPLETE")
    print("=" * 60)
    print(f"✓ Successful: {len(successful)}")
    for s in successful:
        print(f"   - {SERVICES[s]['name']}")
    
    if failed:
        print(f"✗ Failed: {len(failed)}")
        for s in failed:
            print(f"   - {SERVICES[s]['name']}")
    
    print("\n📋 Next Steps:")
    print("   1. Check status: railway status")
    print("   2. View logs: railway logs --service polytrader-api")
    print("   3. Get API URL: railway domain --service polytrader-api")
    print("   4. Deploy frontend separately (see README)")
    print("=" * 60)


if __name__ == "__main__":
    main()
