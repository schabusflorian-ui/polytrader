"""
Load testing for Polytrader using Locust.

This script simulates realistic user behavior and system load
to validate performance under various conditions.
"""

from locust import HttpUser, task, between, events
import random
import json
from datetime import datetime

# Test configuration
MARKETS_TO_TEST = 100
STRATEGIES_TO_TEST = ["value_based_market_selection", "clear_win_detection", "sentiment_mean_reversion_enhanced"]


class PolytraderUser(HttpUser):
    """Simulates a typical Polytrader user/system interaction."""
    
    # Wait between 1-5 seconds between tasks
    wait_time = between(1, 5)
    
    def on_start(self):
        """Called when a user starts."""
        # Cache some data for realistic tests
        self.markets = []
        self.strategies = []
        
        # Get initial data
        with self.client.get("/api/markets?limit=100", catch_response=True) as response:
            if response.status_code == 200:
                try:
                    data = response.json()
                    self.markets = data.get("markets", [])[:MARKETS_TO_TEST]
                    response.success()
                except Exception as e:
                    response.failure(f"Failed to parse markets: {e}")
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(10)
    def health_check(self):
        """Check system health (most common operation)."""
        with self.client.get("/health/", name="/health/", catch_response=True) as response:
            if response.status_code == 200:
                try:
                    data = response.json()
                    if data.get("status") == "healthy":
                        response.success()
                    else:
                        response.failure(f"System unhealthy: {data.get('status')}")
                except Exception as e:
                    response.failure(f"Failed to parse health: {e}")
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(8)
    def get_markets(self):
        """Fetch markets (common operation)."""
        limit = random.choice([10, 50, 100])
        with self.client.get(f"/api/markets?limit={limit}", name="/api/markets", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(6)
    def get_market_detail(self):
        """Get details for a specific market."""
        if not self.markets:
            return
        
        market = random.choice(self.markets)
        market_id = market.get("id") if isinstance(market, dict) else str(market)
        
        with self.client.get(f"/api/markets/{market_id}", name="/api/markets/:id", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            elif response.status_code == 404:
                # Market not found is acceptable
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(5)
    def get_strategies(self):
        """Fetch available strategies."""
        with self.client.get("/api/strategies", name="/api/strategies", catch_response=True) as response:
            if response.status_code == 200:
                try:
                    data = response.json()
                    self.strategies = data.get("strategies", [])
                    response.success()
                except Exception as e:
                    response.failure(f"Failed to parse strategies: {e}")
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(4)
    def get_performance_summary(self):
        """Get performance summary."""
        with self.client.get("/api/performance/summary", name="/api/performance/summary", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(3)
    def get_positions(self):
        """Get current positions."""
        with self.client.get("/api/positions", name="/api/positions", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(3)
    def get_orders(self):
        """Get recent orders."""
        with self.client.get("/api/orders?limit=100", name="/api/orders", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(2)
    def get_agents_status(self):
        """Get agent competition status."""
        with self.client.get("/api/agents/competition/status", name="/api/agents/status", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(2)
    def get_metrics(self):
        """Get Prometheus metrics."""
        with self.client.get("/api/metrics", name="/api/metrics", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(1)
    def get_risk_dashboard(self):
        """Get risk dashboard data."""
        with self.client.get("/api/risk/dashboard", name="/api/risk/dashboard", catch_response=True) as response:
            if response.status_code in [200, 404]:
                # 404 is ok if endpoint doesn't exist yet
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(1)
    def get_analytics(self):
        """Get analytics data."""
        with self.client.get("/api/analytics/overview", name="/api/analytics", catch_response=True) as response:
            if response.status_code in [200, 404]:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")


class HeavyUser(HttpUser):
    """Simulates heavy/power users that make more intensive requests."""
    
    wait_time = between(2, 8)
    weight = 2  # Less common than regular users
    
    @task(5)
    def get_all_markets(self):
        """Fetch large number of markets."""
        with self.client.get("/api/markets?limit=500", name="/api/markets (heavy)", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(3)
    def get_strategy_analytics(self):
        """Fetch detailed strategy analytics."""
        strategy = random.choice(STRATEGIES_TO_TEST)
        with self.client.get(
            f"/api/strategy-analytics/{strategy}/performance",
            name="/api/strategy-analytics/:name/performance",
            catch_response=True
        ) as response:
            if response.status_code in [200, 404]:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")
    
    @task(2)
    def get_market_history(self):
        """Fetch market OHLCV history."""
        # This is a heavier query
        with self.client.get(
            "/api/data/ohlcv?market_id=test&interval=1h&limit=1000",
            name="/api/data/ohlcv (heavy)",
            catch_response=True
        ) as response:
            if response.status_code in [200, 404]:
                response.success()
            else:
                response.failure(f"Got {response.status_code}")


# Event handlers for custom metrics

@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    """Called when the load test starts."""
    print(f"\n{'='*60}")
    print(f"🚀 Load Test Starting")
    print(f"{'='*60}")
    print(f"Target: {environment.host}")
    print(f"Users: {environment.runner.target_user_count if hasattr(environment.runner, 'target_user_count') else 'N/A'}")
    print(f"{'='*60}\n")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    """Called when the load test stops."""
    print(f"\n{'='*60}")
    print(f"🏁 Load Test Complete")
    print(f"{'='*60}")
    
    stats = environment.runner.stats
    
    print(f"\n📊 Summary Statistics:")
    print(f"  Total Requests: {stats.total.num_requests}")
    print(f"  Failed Requests: {stats.total.num_failures}")
    print(f"  Failure Rate: {stats.total.fail_ratio * 100:.2f}%")
    print(f"  Median Response Time: {stats.total.median_response_time}ms")
    print(f"  95th Percentile: {stats.total.get_response_time_percentile(0.95)}ms")
    print(f"  99th Percentile: {stats.total.get_response_time_percentile(0.99)}ms")
    print(f"  Average Response Time: {stats.total.avg_response_time:.2f}ms")
    print(f"  Requests/sec: {stats.total.total_rps:.2f}")
    
    # Check if test passed
    pass_criteria = {
        "failure_rate": stats.total.fail_ratio < 0.01,  # <1% failures
        "p95_latency": stats.total.get_response_time_percentile(0.95) < 500,  # <500ms
        "throughput": stats.total.total_rps > 10,  # >10 req/sec
    }
    
    print(f"\n✅ Pass Criteria:")
    print(f"  Failure Rate <1%: {'✅' if pass_criteria['failure_rate'] else '❌'}")
    print(f"  P95 Latency <500ms: {'✅' if pass_criteria['p95_latency'] else '❌'}")
    print(f"  Throughput >10 req/sec: {'✅' if pass_criteria['throughput'] else '❌'}")
    
    if all(pass_criteria.values()):
        print(f"\n🎉 LOAD TEST PASSED")
    else:
        print(f"\n❌ LOAD TEST FAILED")
    
    print(f"{'='*60}\n")


@events.request.add_listener
def on_request(request_type, name, response_time, response_length, exception, **kwargs):
    """Called for each request."""
    # Alert on slow requests
    if response_time > 1000:  # >1 second
        print(f"⚠️  SLOW REQUEST: {name} took {response_time}ms")
    
    # Alert on errors
    if exception:
        print(f"❌ ERROR: {name} - {exception}")
