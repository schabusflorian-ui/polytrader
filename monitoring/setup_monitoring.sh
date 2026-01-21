#!/bin/bash

# Polytrader Monitoring Setup Script
# Quick setup for Prometheus, Grafana, and AlertManager

set -e

echo "🚀 Setting up Polytrader Monitoring Stack..."
echo ""

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo "❌ Docker is not installed. Please install Docker first."
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose is not installed. Please install Docker Compose first."
    exit 1
fi

# Create monitoring directory if it doesn't exist
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

echo "📁 Setting up monitoring directory..."

# Check if required files exist
REQUIRED_FILES=("docker-compose.yml" "prometheus.yml" "prometheus_alerts.yml" "alertmanager.yml" "grafana-datasources.yml")
for file in "${REQUIRED_FILES[@]}"; do
    if [ ! -f "$file" ]; then
        echo "❌ Missing required file: $file"
        exit 1
    fi
done

echo "✅ All required files found"
echo ""

# Prompt for Slack webhook (optional)
echo "📢 AlertManager Configuration"
echo "Enter your Slack webhook URL (or press Enter to skip):"
read -r SLACK_WEBHOOK

if [ -n "$SLACK_WEBHOOK" ]; then
    echo "Configuring Slack webhook..."
    if [[ "$OSTYPE" == "darwin"* ]]; then
        # macOS
        sed -i '' "s|YOUR_SLACK_WEBHOOK_URL|$SLACK_WEBHOOK|g" alertmanager.yml
    else
        # Linux
        sed -i "s|YOUR_SLACK_WEBHOOK_URL|$SLACK_WEBHOOK|g" alertmanager.yml
    fi
    echo "✅ Slack webhook configured"
else
    echo "⏭️  Skipping Slack configuration"
fi

echo ""

# Start Docker Compose
echo "🐳 Starting monitoring stack with Docker Compose..."
docker-compose up -d

echo ""
echo "⏳ Waiting for services to start..."
sleep 10

# Check if services are running
echo ""
echo "🔍 Checking service health..."

if curl -s http://localhost:9090/-/healthy > /dev/null; then
    echo "✅ Prometheus is running on http://localhost:9090"
else
    echo "⚠️  Prometheus may not be ready yet"
fi

if curl -s http://localhost:3000/api/health > /dev/null; then
    echo "✅ Grafana is running on http://localhost:3000"
else
    echo "⚠️  Grafana may not be ready yet"
fi

if curl -s http://localhost:9093/-/healthy > /dev/null; then
    echo "✅ AlertManager is running on http://localhost:9093"
else
    echo "⚠️  AlertManager may not be ready yet"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Monitoring Stack Setup Complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📊 Access Points:"
echo "  • Grafana:      http://localhost:3000 (admin/admin)"
echo "  • Prometheus:   http://localhost:9090"
echo "  • AlertManager: http://localhost:9093"
echo ""
echo "📝 Next Steps:"
echo "  1. Open Grafana at http://localhost:3000"
echo "  2. Login with admin/admin (change password)"
echo "  3. Go to Dashboards → Import"
echo "  4. Upload grafana_dashboard.json"
echo "  5. Configure AlertManager with your notification channels"
echo ""
echo "🛠️  Management Commands:"
echo "  • View logs:    docker-compose logs -f"
echo "  • Stop stack:   docker-compose down"
echo "  • Restart:      docker-compose restart"
echo ""
echo "📚 Documentation: See monitoring/README.md"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
