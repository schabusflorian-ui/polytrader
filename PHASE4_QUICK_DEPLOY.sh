#!/bin/bash
# Quick deployment script for Phase 4 idle-in-transaction fixes
# Run this after reviewing the changes

set -e

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🚀 Phase 4: Idle-in-Transaction Fix Deployment"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# 1. Verify we're on main branch
BRANCH=$(git branch --show-current)
if [ "$BRANCH" != "main" ]; then
    echo "❌ Error: Not on main branch (currently on: $BRANCH)"
    exit 1
fi

# 2. Show commit details
echo ""
echo "📝 Commit to deploy:"
git log --oneline -1

# 3. Ask for confirmation
echo ""
read -p "Deploy this commit to production? (yes/no): " -r
if [[ ! $REPLY =~ ^[Yy][Ee][Ss]$ ]]; then
    echo "❌ Deployment cancelled"
    exit 1
fi

# 4. Push to remote
echo ""
echo "📤 Pushing to origin/main..."
git push origin main

echo ""
echo "✅ Pushed successfully!"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "⏳ Wait for Railway to deploy (usually 2-3 minutes)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "Then test the new monitoring endpoint:"
echo ""
echo "  curl https://your-api.railway.app/health/database/connections | jq ."
echo ""
echo "Expected result:"
echo "  {\"status\": \"ok\", \"idle_in_transaction\": {\"count\": 0, ...}}"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📊 Monitor for 48 hours before enabling Phase 2 (batching)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
