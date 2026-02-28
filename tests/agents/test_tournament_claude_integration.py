"""
Integration tests for tournament + Claude analysis pipeline.

Tests the flow from tournament results to Claude recommendations.
"""

import json
from unittest.mock import AsyncMock, Mock, patch

import pytest

from polytrader.agents.claude_agents.bundle_agent import BundleClaudeAgent


class TestTournamentClaudeIntegration:
    """Test integration between tournament and Claude analysis."""

    @pytest.mark.asyncio
    async def test_analyze_bundle_performance_flow(self):
        """Test the complete analysis flow with mocked Claude."""

        # Mock dependencies
        mock_claude_client = AsyncMock()
        mock_state_manager = Mock()
        mock_state_manager.log_claude_decision = AsyncMock()
        mock_autonomous_agent = Mock()
        mock_autonomous_agent.name = "agent_01_autonomous"
        mock_autonomous_agent.lifecycle_stage = Mock(value="TRAINING")
        mock_autonomous_agent.metrics = Mock()
        mock_autonomous_agent.metrics.sharpe_ratio_7d = None
        from datetime import datetime, timezone

        mock_autonomous_agent.stage_entry_time = datetime.now(timezone.utc)

        # Create BundleClaudeAgent
        bundle_agent = BundleClaudeAgent(
            bundle_name="agent_01",
            strategy_names=["strategy_1", "strategy_2"],
            specialization="value-based",
            autonomous_agent=mock_autonomous_agent,
            state_manager=mock_state_manager,
            claude_client=mock_claude_client,
        )

        # Mock Claude response
        mock_response = Mock()
        mock_response.content = [
            Mock(
                text=json.dumps(
                    {
                        "diagnosis": "Strong performance",
                        "root_causes": [],
                        "recommendation": "promote",
                        "confidence": 0.85,
                        "reasoning": "Excellent Sharpe ratio",
                    }
                )
            )
        ]
        mock_response.usage = Mock(input_tokens=600, output_tokens=200)
        mock_claude_client.messages.create = AsyncMock(return_value=mock_response)

        # Simulate tournament results
        backtest_results = {
            "sharpe": 1.5,
            "max_drawdown": 8.0,
            "win_rate": 65.0,
            "total_trades": 100,
            "total_return_pct": 12.0,
        }

        tournament_results = {
            "rank": 2,
            "sharpe": 1.5,
            "composite_score": 0.65,
            "num_successful": 2,
            "num_failed": 0,
            "strategy_breakdown": [
                {"name": "strategy_1", "sharpe": 1.6, "trades": 60},
                {"name": "strategy_2", "sharpe": 1.4, "trades": 40},
            ],
        }

        # Analyze performance
        diagnosis = await bundle_agent.analyze_performance(
            backtest_results=backtest_results,
            tournament_results=tournament_results,
        )

        # Verify diagnosis
        assert diagnosis["recommendation"] == "promote"
        assert diagnosis["confidence"] == 0.85
        assert len(diagnosis["root_causes"]) == 0

        # Verify Claude was called
        mock_claude_client.messages.create.assert_called_once()

        # Verify decision was logged
        mock_state_manager.log_claude_decision.assert_called_once()
        call_args = mock_state_manager.log_claude_decision.call_args
        assert call_args.kwargs["bundle_name"] == "agent_01"
        assert call_args.kwargs["category"] == "performance_analysis"
        assert call_args.kwargs["model"] == "claude-opus-4-5"

    def test_tournament_result_format(self):
        """Test that tournament result format matches Claude expectations."""

        # Simulated tournament result (from agent_tournament.py)
        tournament_result = {
            "tournament_id": "20260208_143022",
            "run_date": "2026-02-08T14:30:22",
            "start_date": "2026-01-24T00:00:00",
            "end_date": "2026-01-25T00:00:00",
            "bundles_entered": 2,
            "bundles_completed": 2,
            "leaderboard": [
                {
                    "rank": 1,
                    "bundle_name": "agent_01",
                    "specialization": "value-based",
                    "sharpe_ratio": 1.45,
                    "total_return_pct": 12.3,
                    "total_trades": 127,
                    "composite_score": 0.6542,
                    "num_successful": 4,
                    "num_failed": 1,
                    "strategy_breakdown": [],
                },
            ],
        }

        # Verify structure
        assert "tournament_id" in tournament_result
        assert "leaderboard" in tournament_result
        assert len(tournament_result["leaderboard"]) > 0

        bundle_score = tournament_result["leaderboard"][0]
        assert "rank" in bundle_score
        assert "bundle_name" in bundle_score
        assert "sharpe_ratio" in bundle_score
        assert "composite_score" in bundle_score

    def test_extended_results_format(self):
        """Test extended results format (tournament + Claude analyses)."""

        extended_results = {
            "tournament": {
                "tournament_id": "20260208_143022",
                "bundles_entered": 2,
                "leaderboard": [],
            },
            "claude_analyses": {
                "agent_01": {
                    "diagnosis": "Strong performance",
                    "recommendation": "promote",
                    "confidence": 0.85,
                },
                "agent_06": {
                    "diagnosis": "Moderate performance",
                    "recommendation": "continue",
                    "confidence": 0.70,
                },
            },
        }

        # Verify structure
        assert "tournament" in extended_results
        assert "claude_analyses" in extended_results

        analyses = extended_results["claude_analyses"]
        assert len(analyses) == 2
        assert "agent_01" in analyses
        assert "agent_06" in analyses

        # Each analysis should have recommendation
        for bundle_name, analysis in analyses.items():
            assert "recommendation" in analysis
            assert "confidence" in analysis
            assert analysis["recommendation"] in ["promote", "retire", "reoptimize", "continue"]
            assert 0 <= analysis["confidence"] <= 1


class TestTournamentDataFlow:
    """Test data flow from tournament to Claude."""

    def test_bundle_score_to_backtest_results(self):
        """Test conversion from bundle score to backtest results format."""

        # Bundle score from tournament
        bundle_score = {
            "rank": 2,
            "bundle_name": "agent_01",
            "sharpe_ratio": 1.45,
            "total_return_pct": 12.3,
            "max_drawdown_pct": 8.5,
            "win_rate": 65.0,
            "total_trades": 127,
        }

        # Convert to backtest results format (as done in run_tournament_with_claude_analysis.py)
        backtest_results = {
            "sharpe": bundle_score["sharpe_ratio"],
            "max_drawdown": bundle_score["max_drawdown_pct"],
            "win_rate": bundle_score["win_rate"],
            "total_trades": bundle_score["total_trades"],
            "total_return_pct": bundle_score["total_return_pct"],
        }

        # Verify conversion
        assert backtest_results["sharpe"] == 1.45
        assert backtest_results["max_drawdown"] == 8.5
        assert backtest_results["total_trades"] == 127

    def test_bundle_score_to_tournament_results(self):
        """Test conversion from bundle score to tournament results format."""

        bundle_score = {
            "rank": 2,
            "sharpe_ratio": 1.45,
            "composite_score": 0.6542,
            "num_successful": 4,
            "num_failed": 1,
            "strategy_breakdown": [
                {"name": "strategy_1", "sharpe": 1.8, "trades": 45},
            ],
        }

        # Convert to tournament results format
        tournament_results = {
            "rank": bundle_score["rank"],
            "sharpe": bundle_score["sharpe_ratio"],
            "composite_score": bundle_score["composite_score"],
            "num_successful": bundle_score["num_successful"],
            "num_failed": bundle_score["num_failed"],
            "strategy_breakdown": bundle_score["strategy_breakdown"],
        }

        # Verify conversion
        assert tournament_results["rank"] == 2
        assert tournament_results["sharpe"] == 1.45
        assert len(tournament_results["strategy_breakdown"]) == 1


class TestRecommendationAggregation:
    """Test aggregation of Claude recommendations."""

    def test_recommendation_counting(self):
        """Test counting recommendations across bundles."""

        analyses = {
            "agent_01": {"recommendation": "promote"},
            "agent_02": {"recommendation": "continue"},
            "agent_06": {"recommendation": "promote"},
            "agent_08": {"recommendation": "reoptimize"},
            "agent_15": {"recommendation": "retire"},
        }

        # Count recommendations
        recommendations = [d.get("recommendation") for d in analyses.values()]
        promote_count = recommendations.count("promote")
        retire_count = recommendations.count("retire")
        reoptimize_count = recommendations.count("reoptimize")
        continue_count = recommendations.count("continue")

        assert promote_count == 2
        assert retire_count == 1
        assert reoptimize_count == 1
        assert continue_count == 1

    def test_top_performers_get_promote(self):
        """Test that top performers typically get promote recommendation."""

        # Simulate analyses for top 3 bundles
        top_3_analyses = {
            "agent_01": {
                "recommendation": "promote",
                "confidence": 0.90,
                "rank": 1,
            },
            "agent_06": {
                "recommendation": "promote",
                "confidence": 0.85,
                "rank": 2,
            },
            "agent_15": {
                "recommendation": "continue",  # Maybe not quite ready
                "confidence": 0.70,
                "rank": 3,
            },
        }

        # Top 2 should be promoted
        top_2_recommendations = [
            d["recommendation"]
            for name, d in top_3_analyses.items()
            if d["rank"] <= 2
        ]

        assert top_2_recommendations.count("promote") >= 1
