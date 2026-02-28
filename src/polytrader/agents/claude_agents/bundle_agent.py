"""
Bundle Claude Agent - ONE Claude AI agent per strategy bundle.

Manages tournament preparation, performance analysis, and self-governance
for a bundle of strategies (e.g., agent_01: Value Hunter).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from anthropic import AsyncAnthropic

from polytrader.agents.autonomous_agent import AutonomousAgent
from polytrader.agents.state_manager import AgentStateManager
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class BundleClaudeAgent:
    """ONE Claude AI agent per strategy bundle.

    Manages tournament preparation, performance analysis, and self-governance
    for a bundle of strategies (e.g., agent_01: Value Hunter).
    """

    def __init__(
        self,
        bundle_name: str,
        strategy_names: list[str],
        specialization: str,
        autonomous_agent: AutonomousAgent,
        state_manager: AgentStateManager,
        claude_client: AsyncAnthropic,
    ):
        """Initialize bundle Claude agent.

        Args:
            bundle_name: Bundle identifier (e.g., "agent_01", "agent_06").
            strategy_names: List of strategy names in this bundle.
            specialization: Bundle specialization (e.g., "value-based", "sentiment").
            autonomous_agent: Associated autonomous agent instance.
            state_manager: Agent state manager for database persistence.
            claude_client: Anthropic API client.
        """
        self.bundle_name = bundle_name
        self.strategy_names = strategy_names
        self.specialization = specialization
        self.autonomous_agent = autonomous_agent
        self.state_manager = state_manager
        self.claude = claude_client
        self.logger = get_logger(f"claude.{bundle_name}")

    # === TOURNAMENT PREPARATION ===

    async def prepare_for_tournament(
        self,
        current_regime: str,
        recent_performance: dict[str, Any],
    ) -> dict[str, Any]:
        """Decide strategy mix and parameters for next tournament.

        Args:
            current_regime: Current market regime.
            recent_performance: Recent tournament performance data.

        Returns:
            Dictionary with:
                - strategies_to_run: List of strategy names to include
                - parameters: Dict of strategy_name -> parameter overrides
                - expected_sharpe: Expected Sharpe ratio
                - rationale: Explanation of decisions
        """
        # Build context for Claude
        context = {
            "bundle_name": self.bundle_name,
            "specialization": self.specialization,
            "available_strategies": self.strategy_names,
            "current_regime": current_regime,
            "last_tournament_rank": recent_performance.get("rank"),
            "recent_sharpe": float(recent_performance.get("sharpe", 0)),
            "strategy_performance_breakdown": recent_performance.get("by_strategy", {}),
        }

        # Ask Claude to decide
        try:
            response = await self.claude.messages.create(
                model="claude-opus-4-5",  # Use powerful model for complex decisions
                max_tokens=4096,
                system=self._get_tournament_prep_prompt(),
                messages=[
                    {
                        "role": "user",
                        "content": f"""Prepare {self.bundle_name} for next tournament.

Context:
{json.dumps(context, indent=2)}

Decide:
1. Which strategies to include (some may underperform in current regime)
2. Parameter tuning for each strategy
3. Expected performance improvement

Output JSON:
{{
  "strategies_to_run": ["strategy_1", "strategy_2"],
  "parameters": {{"strategy_1": {{"param": value}}, "strategy_2": {{"param": value}}}},
  "expected_sharpe": 1.2,
  "rationale": "explanation"
}}
""",
                    }
                ],
            )

            # Parse response
            decision = self._parse_json_response(response.content[0].text)

            # Log decision to database
            await self._log_decision(
                category="tournament_preparation",
                decision=decision,
                input_context=context,
                model="claude-opus-4-5",
                raw_response=response.content[0].text,
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
            )

            self.logger.info(
                "tournament_prep_complete",
                bundle=self.bundle_name,
                strategies=decision.get("strategies_to_run", []),
                expected_sharpe=decision.get("expected_sharpe"),
            )

            return decision

        except Exception as e:
            self.logger.error(
                "tournament_prep_failed",
                bundle=self.bundle_name,
                error=str(e),
                exc_info=True,
            )
            # Return safe defaults
            return {
                "strategies_to_run": self.strategy_names,
                "parameters": {},
                "expected_sharpe": 0.0,
                "rationale": f"Error during preparation: {e}",
            }

    # === PERFORMANCE ANALYSIS ===

    async def analyze_performance(
        self,
        backtest_results: dict[str, Any],
        tournament_results: dict[str, Any],
    ) -> dict[str, Any]:
        """Diagnose performance and recommend actions.

        Args:
            backtest_results: Results from backtest validation.
            tournament_results: Results from tournament competition.

        Returns:
            Dictionary with:
                - diagnosis: Detailed explanation
                - root_causes: List of identified issues
                - recommendation: promote|retire|reoptimize|continue
                - confidence: 0.0-1.0 confidence score
                - reasoning: Step-by-step analysis
        """
        # Calculate divergence
        divergence_pct = self._calculate_divergence(
            backtest_results, tournament_results
        )

        # Build context
        context = {
            "bundle_name": self.bundle_name,
            "backtest_sharpe": float(backtest_results.get("sharpe", 0)),
            "backtest_drawdown": float(backtest_results.get("max_drawdown", 0)),
            "tournament_rank": tournament_results.get("rank"),
            "live_sharpe": (
                float(self.autonomous_agent.metrics.sharpe_ratio_7d)
                if self.autonomous_agent.metrics.sharpe_ratio_7d
                else None
            ),
            "divergence_pct": float(divergence_pct),
            "regime_performance": tournament_results.get("regime_breakdown", {}),
        }

        try:
            response = await self.claude.messages.create(
                model="claude-opus-4-5",
                max_tokens=4096,
                system=self._get_performance_analysis_prompt(),
                messages=[
                    {
                        "role": "user",
                        "content": f"""Analyze {self.bundle_name} performance.

Data:
{json.dumps(context, indent=2)}

Diagnose:
1. Root causes of performance (overfitting? regime mismatch? parameter drift?)
2. Whether to promote, retire, or continue
3. Confidence in recommendation

Output JSON:
{{
  "diagnosis": "detailed explanation",
  "root_causes": ["cause1", "cause2"],
  "recommendation": "promote|retire|reoptimize|continue",
  "confidence": 0.85,
  "reasoning": "step-by-step analysis"
}}
""",
                    }
                ],
            )

            # Parse response
            diagnosis = self._parse_json_response(response.content[0].text)

            # Log decision
            await self._log_decision(
                category="performance_analysis",
                decision=diagnosis,
                input_context=context,
                model="claude-opus-4-5",
                raw_response=response.content[0].text,
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
            )

            self.logger.info(
                "performance_analysis_complete",
                bundle=self.bundle_name,
                recommendation=diagnosis.get("recommendation"),
                confidence=diagnosis.get("confidence"),
            )

            return diagnosis

        except Exception as e:
            self.logger.error(
                "performance_analysis_failed",
                bundle=self.bundle_name,
                error=str(e),
                exc_info=True,
            )
            return {
                "diagnosis": f"Analysis failed: {e}",
                "root_causes": ["analysis_error"],
                "recommendation": "continue",
                "confidence": 0.0,
                "reasoning": "Unable to analyze due to error",
            }

    # === SELF-GOVERNANCE ===

    async def check_promotion_readiness(self) -> dict[str, Any]:
        """Check if agent should request promotion to next stage.

        Returns:
            Dictionary with:
                - request_promotion: True/False
                - target_stage: PAPER|CANARY|LIVE
                - reasoning: Explanation
                - confidence: 0.0-1.0
        """
        current_stage = self.autonomous_agent.lifecycle_stage
        metrics = self.autonomous_agent.metrics

        # Calculate days in current stage
        days_in_stage = (
            datetime.now(timezone.utc) - self.autonomous_agent.stage_entry_time
        ).days

        # Build context
        context = {
            "current_stage": current_stage.value,
            "days_in_stage": days_in_stage,
            "total_trades": metrics.total_trades,
            "sharpe_7d": (
                float(metrics.sharpe_ratio_7d) if metrics.sharpe_ratio_7d else None
            ),
            "current_drawdown": float(metrics.current_drawdown_pct),
            "consecutive_losses": metrics.consecutive_losses,
        }

        try:
            response = await self.claude.messages.create(
                model="claude-3-5-sonnet",  # Use faster model for governance
                max_tokens=2048,
                system=self._get_governance_prompt(),
                messages=[
                    {
                        "role": "user",
                        "content": f"""Check promotion readiness for {self.bundle_name}.

Current Status:
{json.dumps(context, indent=2)}

Governance Rules:
- TRAINING → PAPER: Need 30+ trades, 7+ days
- PAPER → CANARY: Need Sharpe ≥ 0.8, drawdown < 15%
- CANARY → LIVE: Need 30 days sustained performance

Should we request promotion?

Output JSON:
{{
  "request_promotion": true,
  "target_stage": "PAPER",
  "reasoning": "explanation",
  "confidence": 0.85
}}
""",
                    }
                ],
            )

            # Parse response
            decision = self._parse_json_response(response.content[0].text)

            # Log decision
            await self._log_decision(
                category="promotion_check",
                decision=decision,
                input_context=context,
                model="claude-3-5-sonnet",
                raw_response=response.content[0].text,
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
            )

            self.logger.info(
                "promotion_check_complete",
                bundle=self.bundle_name,
                request_promotion=decision.get("request_promotion", False),
                target_stage=decision.get("target_stage"),
            )

            return decision

        except Exception as e:
            self.logger.error(
                "promotion_check_failed",
                bundle=self.bundle_name,
                error=str(e),
                exc_info=True,
            )
            return {
                "request_promotion": False,
                "target_stage": current_stage.value,
                "reasoning": f"Check failed: {e}",
                "confidence": 0.0,
            }

    # === HELPER METHODS ===

    def _get_tournament_prep_prompt(self) -> str:
        """Get system prompt for tournament preparation."""
        return f"""You are the AI decision-maker for {self.bundle_name}, a quantitative trading agent bundle.

Your role: Optimize strategy selection and parameters for upcoming tournaments.

Context:
- This bundle specializes in: {self.specialization}
- Available strategies: {', '.join(self.strategy_names)}
- Compete weekly for capital allocation
- Must adapt to changing market regimes

Guidelines:
- Be data-driven and strategic
- Consider regime compatibility (some strategies work better in certain regimes)
- Balance risk and return
- Explain your reasoning clearly
- Output valid JSON only

Be rigorous. Only recommend changes if they're likely to improve performance."""

    def _get_performance_analysis_prompt(self) -> str:
        """Get system prompt for performance analysis."""
        return f"""You are analyzing performance for {self.bundle_name}.

Your role: Diagnose issues and recommend actions (promote/retire/reoptimize).

Key concerns:
- Overfitting (train vs test Sharpe divergence >50%)
- Regime mismatch (performs well in some regimes, terrible in others)
- Parameter instability (optimal parameters change dramatically)
- Data issues (lookahead bias, survivorship bias)

Guidelines:
- Be rigorous in diagnosis
- Identify specific root causes
- Don't recommend promotion unless confident
- Output valid JSON only

Be conservative. Better to wait than deploy a flawed strategy."""

    def _get_governance_prompt(self) -> str:
        """Get system prompt for governance checks."""
        return f"""You are the governance system for {self.bundle_name}.

Your role: Decide when to request lifecycle transitions.

Guidelines:
- Be conservative
- Better to wait longer in each stage than rush and fail
- Verify all criteria are met
- Consider both quantitative metrics and qualitative factors
- Output valid JSON only

Be cautious. Premature promotion can lead to losses."""

    def _parse_json_response(self, text: str) -> dict[str, Any]:
        """Extract and parse JSON from Claude response.

        Args:
            text: Raw response text from Claude.

        Returns:
            Parsed JSON dictionary.
        """
        # Handle ```json code blocks
        if "```json" in text:
            start = text.find("```json") + 7
            end = text.find("```", start)
            text = text[start:end].strip()
        elif "```" in text:
            # Handle plain ``` blocks
            start = text.find("```") + 3
            end = text.find("```", start)
            text = text[start:end].strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            self.logger.error(
                "json_parse_failed",
                bundle=self.bundle_name,
                text=text[:200],
                error=str(e),
            )
            return {}

    def _calculate_divergence(
        self, backtest_results: dict[str, Any], tournament_results: dict[str, Any]
    ) -> Decimal:
        """Calculate divergence between backtest and tournament performance.

        Args:
            backtest_results: Backtest performance metrics.
            tournament_results: Tournament performance metrics.

        Returns:
            Divergence percentage (0-100).
        """
        backtest_sharpe = Decimal(str(backtest_results.get("sharpe", 0)))
        tournament_sharpe = Decimal(str(tournament_results.get("sharpe", 0)))

        if backtest_sharpe == 0:
            return Decimal("100.0")

        divergence = abs(backtest_sharpe - tournament_sharpe) / abs(backtest_sharpe)
        return divergence * Decimal("100")

    async def _log_decision(
        self,
        category: str,
        decision: dict[str, Any],
        input_context: dict[str, Any],
        model: str,
        raw_response: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> None:
        """Log decision to database for audit trail.

        Args:
            category: Decision category.
            decision: Parsed decision dictionary.
            input_context: Input context provided to Claude.
            model: Model used for decision.
            raw_response: Full raw response from Claude.
            prompt_tokens: Number of prompt tokens used.
            completion_tokens: Number of completion tokens generated.
        """
        # Calculate cost (approximate pricing)
        # Opus 4.5: $15/MTok input, $75/MTok output
        # Sonnet 3.5: $3/MTok input, $15/MTok output
        if "opus" in model:
            input_cost_per_token = 15 / 1_000_000
            output_cost_per_token = 75 / 1_000_000
        else:
            input_cost_per_token = 3 / 1_000_000
            output_cost_per_token = 15 / 1_000_000

        total_cost = (
            prompt_tokens * input_cost_per_token
            + completion_tokens * output_cost_per_token
        )

        try:
            await self.state_manager.log_claude_decision(
                bundle_name=self.bundle_name,
                category=category,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                api_cost_usd=Decimal(str(total_cost)),
                input_context=input_context,
                decision=decision,
                raw_response=raw_response,
                confidence=decision.get("confidence"),
                reasoning=decision.get("reasoning") or decision.get("rationale"),
                agent_name=self.autonomous_agent.name,
                strategy_names=self.strategy_names,
            )
        except Exception as e:
            self.logger.error(
                "decision_logging_failed",
                bundle=self.bundle_name,
                category=category,
                error=str(e),
            )
