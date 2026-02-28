"""
Learning Manager for Agent 01.

Manages recording and retrieval of learnings from YAML files and changelog.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class LearningManager:
    """Manages learning files for Agent 01."""

    def __init__(self, base_path: Optional[Path] = None):
        """Initialize learning manager.
        
        Args:
            base_path: Base path for learnings directory. Defaults to docs/learnings/agent_01/
        """
        if base_path is None:
            # Default to project root relative path
            project_root = Path(__file__).parent.parent.parent.parent.parent
            base_path = project_root / "docs" / "learnings" / "agent_01"
        
        self.base_path = Path(base_path)
        self.knowledge_base_path = self.base_path.parent / "KNOWLEDGE_BASE.yaml"
        
        # Ensure directories exist
        self.base_path.mkdir(parents=True, exist_ok=True)
        (self.base_path / "backtest_results").mkdir(exist_ok=True)
        
        # File paths
        self.strategy_learnings_path = self.base_path / "strategy_learnings.yaml"
        self.edge_discoveries_path = self.base_path / "edge_discoveries.yaml"
        self.failed_hypotheses_path = self.base_path / "failed_hypotheses.yaml"
        self.parameter_insights_path = self.base_path / "parameter_insights.yaml"
        self.regime_learnings_path = self.base_path / "regime_learnings.yaml"
        self.changelog_path = self.base_path / "changelog.md"
    
    def load_learnings(self) -> dict[str, Any]:
        """Load all learning files.
        
        Returns:
            Dictionary with all learnings loaded.
        """
        learnings = {
            "strategy_learnings": self._load_yaml(self.strategy_learnings_path, "strategy_learnings"),
            "edge_discoveries": self._load_yaml(self.edge_discoveries_path, "edge_discoveries"),
            "failed_hypotheses": self._load_yaml(self.failed_hypotheses_path, "failed_hypotheses"),
            "parameter_insights": self._load_yaml(self.parameter_insights_path, "parameter_insights"),
            "regime_learnings": self._load_yaml(self.regime_learnings_path, "regime_learnings"),
        }
        
        logger.debug("learnings_loaded", files=len(learnings))
        return learnings
    
    def _load_yaml(self, path: Path, key: str) -> list[dict[str, Any]]:
        """Load a YAML file, returning the list under the key.
        
        Args:
            path: Path to YAML file.
            key: Key to extract from YAML.
            
        Returns:
            List of entries (empty list if file doesn't exist or key not found).
        """
        if not path.exists():
            return []
        
        try:
            with open(path, "r") as f:
                data = yaml.safe_load(f) or {}
                return data.get(key, [])
        except Exception as e:
            logger.warning("failed_to_load_yaml", path=str(path), error=str(e))
            return []
    
    def _save_yaml(self, path: Path, key: str, data: list[dict[str, Any]]) -> None:
        """Save data to a YAML file.
        
        Args:
            path: Path to YAML file.
            key: Key to use in YAML structure.
            data: List of entries to save.
        """
        try:
            # Load existing data if file exists
            existing = {}
            if path.exists():
                with open(path, "r") as f:
                    existing = yaml.safe_load(f) or {}
            
            # Update with new data
            existing[key] = data
            
            # Write back
            with open(path, "w") as f:
                yaml.dump(existing, f, default_flow_style=False, sort_keys=False)
            
            logger.debug("yaml_saved", path=str(path), entries=len(data))
        except Exception as e:
            logger.error("failed_to_save_yaml", path=str(path), error=str(e))
            raise
    
    def record_strategy_learning(
        self,
        strategy: str,
        finding: str,
        evidence: dict[str, Any],
        confidence: str = "medium",
        action_taken: Optional[str] = None,
    ) -> None:
        """Record a strategy learning.
        
        Args:
            strategy: Strategy name.
            finding: Description of finding.
            evidence: Evidence dictionary (metrics, sample_size, etc.).
            confidence: Confidence level ("high", "medium", "low").
            action_taken: Optional action taken based on this learning.
        """
        learnings = self._load_yaml(self.strategy_learnings_path, "strategy_learnings")
        
        entry = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "strategy": strategy,
            "finding": finding,
            "evidence": evidence,
            "confidence": confidence,
        }
        
        if action_taken:
            entry["action_taken"] = action_taken
        
        learnings.append(entry)
        self._save_yaml(self.strategy_learnings_path, "strategy_learnings", learnings)
        
        logger.info("strategy_learning_recorded", strategy=strategy, finding=finding[:50])
    
    def record_edge_discovery(
        self,
        discovery: str,
        edge_type: str,
        exploitability: str,
        evidence: dict[str, Any],
        recommended_action: str,
        implemented: bool = False,
    ) -> None:
        """Record an edge discovery.
        
        Args:
            discovery: Description of the edge.
            edge_type: Type of edge ("temporal_pattern", "information_flow", "mispricing", "behavioral").
            exploitability: Exploitability level ("high", "medium", "low").
            evidence: Evidence dictionary.
            recommended_action: Recommended action.
            implemented: Whether this has been implemented.
        """
        discoveries = self._load_yaml(self.edge_discoveries_path, "edge_discoveries")
        
        entry = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "discovery": discovery,
            "edge_type": edge_type,
            "exploitability": exploitability,
            "evidence": evidence,
            "recommended_action": recommended_action,
            "implemented": implemented,
        }
        
        discoveries.append(entry)
        self._save_yaml(self.edge_discoveries_path, "edge_discoveries", discoveries)
        
        logger.info("edge_discovery_recorded", discovery=discovery[:50], edge_type=edge_type)
    
    def record_failed_hypothesis(
        self,
        hypothesis: str,
        result: str,
        evidence: dict[str, Any],
        lesson: str,
        time_spent_hours: Optional[float] = None,
    ) -> None:
        """Record a failed hypothesis (what didn't work).
        
        Args:
            hypothesis: The hypothesis that was tested.
            result: What the result was.
            evidence: Evidence dictionary.
            lesson: Lesson learned.
            time_spent_hours: Optional time spent testing.
        """
        hypotheses = self._load_yaml(self.failed_hypotheses_path, "failed_hypotheses")
        
        entry = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "hypothesis": hypothesis,
            "result": result,
            "evidence": evidence,
            "lesson": lesson,
        }
        
        if time_spent_hours is not None:
            entry["time_spent_hours"] = time_spent_hours
        
        hypotheses.append(entry)
        self._save_yaml(self.failed_hypotheses_path, "failed_hypotheses", hypotheses)
        
        logger.info("failed_hypothesis_recorded", hypothesis=hypothesis[:50])
    
    def record_parameter_insight(
        self,
        strategy: str,
        parameter: str,
        insight: str,
        evidence: dict[str, Any],
        recommendation: Optional[str] = None,
    ) -> None:
        """Record a parameter optimization insight.
        
        Args:
            strategy: Strategy name.
            parameter: Parameter name.
            insight: Insight description.
            evidence: Evidence dictionary.
            recommendation: Optional recommendation.
        """
        insights = self._load_yaml(self.parameter_insights_path, "parameter_insights")
        
        entry = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "strategy": strategy,
            "parameter": parameter,
            "insight": insight,
            "evidence": evidence,
        }
        
        if recommendation:
            entry["recommendation"] = recommendation
        
        insights.append(entry)
        self._save_yaml(self.parameter_insights_path, "parameter_insights", insights)
        
        logger.info("parameter_insight_recorded", strategy=strategy, parameter=parameter)
    
    def record_regime_learning(
        self,
        regime: str,
        finding: str,
        affected_strategies: list[str],
        evidence: dict[str, Any],
        recommended_action: str,
    ) -> None:
        """Record a regime-specific learning.
        
        Args:
            regime: Regime name ("calm", "volatile", "crisis").
            finding: Finding description.
            affected_strategies: List of affected strategies.
            evidence: Evidence dictionary.
            recommended_action: Recommended action.
        """
        learnings = self._load_yaml(self.regime_learnings_path, "regime_learnings")
        
        entry = {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "regime": regime,
            "finding": finding,
            "affected_strategies": affected_strategies,
            "evidence": evidence,
            "recommended_action": recommended_action,
        }
        
        learnings.append(entry)
        self._save_yaml(self.regime_learnings_path, "regime_learnings", learnings)
        
        logger.info("regime_learning_recorded", regime=regime, finding=finding[:50])
    
    def update_changelog(
        self,
        session_date: str,
        objectives: list[str],
        backtests_run: list[str],
        key_findings: list[str],
        parameter_changes: Optional[list[str]] = None,
        new_discoveries: Optional[list[str]] = None,
        failed_experiments: Optional[list[str]] = None,
        next_steps: Optional[list[str]] = None,
    ) -> None:
        """Update the changelog with session summary.
        
        Args:
            session_date: Session date (YYYY-MM-DD).
            objectives: Session objectives.
            backtests_run: List of backtests executed.
            key_findings: List of key findings.
            parameter_changes: Optional list of parameter changes.
            new_discoveries: Optional list of new discoveries.
            failed_experiments: Optional list of failed experiments.
            next_steps: Optional list of next steps.
        """
        changelog_entry = f"""
## {session_date}

### Session Objectives
"""
        for obj in objectives:
            changelog_entry += f"- {obj}\n"
        
        changelog_entry += "\n### Backtests Run\n"
        for bt in backtests_run:
            changelog_entry += f"- {bt}\n"
        
        changelog_entry += "\n### Key Findings\n"
        for i, finding in enumerate(key_findings, 1):
            changelog_entry += f"{i}. {finding}\n"
        
        if parameter_changes:
            changelog_entry += "\n### Parameter Changes\n"
            for change in parameter_changes:
                changelog_entry += f"- {change}\n"
        
        if new_discoveries:
            changelog_entry += "\n### New Edge Discoveries\n"
            for discovery in new_discoveries:
                changelog_entry += f"- {discovery}\n"
        
        if failed_experiments:
            changelog_entry += "\n### Failed Experiments\n"
            for exp in failed_experiments:
                changelog_entry += f"- {exp}\n"
        
        if next_steps:
            changelog_entry += "\n### Next Steps\n"
            for step in next_steps:
                changelog_entry += f"- {step}\n"
        
        changelog_entry += "\n---\n\n"
        
        # Append to changelog
        with open(self.changelog_path, "a") as f:
            f.write(changelog_entry)
        
        logger.info("changelog_updated", date=session_date)
    
    def update_knowledge_base(
        self,
        proven_edges: Optional[list[dict[str, Any]]] = None,
        recommended_parameters: Optional[dict[str, dict[str, Any]]] = None,
        category_insights: Optional[dict[str, Any]] = None,
        regime_insights: Optional[dict[str, Any]] = None,
        current_performance: Optional[dict[str, Any]] = None,
        open_questions: Optional[list[str]] = None,
    ) -> None:
        """Update the central knowledge base with proven insights.
        
        Only updates with high-confidence, replicated findings.
        
        Args:
            proven_edges: List of proven edges.
            recommended_parameters: Recommended parameters by strategy.
            category_insights: Category-specific insights.
            regime_insights: Regime-specific insights.
            current_performance: Current performance metrics.
            open_questions: List of open questions.
        """
        if not self.knowledge_base_path.exists():
            logger.warning("knowledge_base_not_found", path=str(self.knowledge_base_path))
            return
        
        try:
            # Load existing knowledge base
            with open(self.knowledge_base_path, "r") as f:
                kb = yaml.safe_load(f) or {}
            
            # Get agent_01_value section or create it
            agent_01 = kb.get("agent_01_value", {})
            
            # Update proven edges
            if proven_edges:
                existing_edges = agent_01.get("proven_edges", [])
                existing_edges.extend(proven_edges)
                agent_01["proven_edges"] = existing_edges
            
            # Update recommended parameters
            if recommended_parameters:
                existing_params = agent_01.get("recommended_parameters", {})
                existing_params.update(recommended_parameters)
                agent_01["recommended_parameters"] = existing_params
            
            # Update category insights
            if category_insights:
                agent_01["category_insights"] = category_insights
            
            # Update regime insights
            if regime_insights:
                agent_01["regime_insights"] = regime_insights
            
            # Update current performance
            if current_performance:
                agent_01["current_performance"] = current_performance
            
            # Update open questions
            if open_questions:
                existing_questions = agent_01.get("open_questions", [])
                existing_questions.extend(open_questions)
                agent_01["open_questions"] = existing_questions
            
            # Update last_updated
            agent_01["last_updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            
            # Save back
            kb["agent_01_value"] = agent_01
            
            with open(self.knowledge_base_path, "w") as f:
                yaml.dump(kb, f, default_flow_style=False, sort_keys=False)
            
            logger.info("knowledge_base_updated")
        except Exception as e:
            logger.error("failed_to_update_knowledge_base", error=str(e))
            raise
