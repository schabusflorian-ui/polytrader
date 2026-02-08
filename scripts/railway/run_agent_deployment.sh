#!/bin/bash
# Deploy agents to Railway database using Railway CLI
# This script runs the deployment within Railway's network

set -e

echo "================================================================"
echo "  Deploying All 11 Agents to Railway Database"
echo "================================================================"

# Run deployment script using railway run (executes in Railway environment)
railway run -s data-collection python3 scripts/railway/deploy_agents_to_railway.py

echo ""
echo "================================================================"
echo "✅ Agent deployment complete!"
echo "================================================================"
