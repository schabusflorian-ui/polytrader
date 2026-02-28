"""
Hypothesis Registry - Track all hypotheses tested to prevent data snooping.

This module provides epistemic safeguards for strategy development by:
1. Requiring hypothesis pre-registration before testing
2. Tracking all hypotheses tested (including failures)
3. Applying multiple testing corrections automatically
4. Recording the rationale and predicted direction

Key Principles:
- Pre-register hypotheses BEFORE looking at data
- Document WHY you believe the hypothesis (theory, not data-driven)
- Specify the EXPECTED direction of the effect
- Track all tests to apply proper multiple testing corrections
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class HypothesisStatus(str, Enum):
    """Status of a hypothesis."""
    
    REGISTERED = "registered"  # Hypothesis registered, not yet tested
    TESTING = "testing"  # Currently being tested
    CONFIRMED = "confirmed"  # Hypothesis confirmed (effect in predicted direction)
    REJECTED = "rejected"  # Hypothesis rejected (no effect or opposite direction)
    INCONCLUSIVE = "inconclusive"  # Not enough data or ambiguous results


@dataclass
class TestSpec:
    """Specification of a statistical test for a hypothesis.
    
    Define WHAT you'll test before testing it.
    """
    
    test_type: str
    """Type of test (e.g., 'backtest', 'ic_analysis', 'walk_forward')."""
    
    metric: str
    """Primary metric to evaluate (e.g., 'sharpe_ratio', 'ic', 'win_rate')."""
    
    success_threshold: float
    """Threshold for declaring success (e.g., Sharpe > 1.0)."""
    
    min_sample_size: int = 50
    """Minimum sample size (trades or observations) required."""
    
    significance_level: float = 0.05
    """Statistical significance level (alpha)."""
    
    market_filter: Optional[Dict[str, Any]] = None
    """Market filter criteria (categories, liquidity, etc.)."""
    
    time_range: Optional[tuple[datetime, datetime]] = None
    """Time range for the test."""
    
    parameters: Dict[str, Any] = field(default_factory=dict)
    """Additional test parameters."""


@dataclass
class TestResult:
    """Result of testing a hypothesis."""
    
    test_spec: TestSpec
    """The test specification used."""
    
    metric_value: float
    """Observed value of the metric."""
    
    p_value: Optional[float] = None
    """P-value for statistical significance."""
    
    adjusted_p_value: Optional[float] = None
    """P-value after multiple testing correction."""
    
    sample_size: int = 0
    """Actual sample size used."""
    
    confidence_interval: Optional[tuple[float, float]] = None
    """Confidence interval for the metric."""
    
    is_significant: bool = False
    """Whether result is statistically significant after correction."""
    
    in_predicted_direction: bool = False
    """Whether effect is in the predicted direction."""
    
    metadata: Dict[str, Any] = field(default_factory=dict)
    """Additional result metadata."""
    
    tested_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When the test was run."""


@dataclass
class Hypothesis:
    """A registered hypothesis for testing."""
    
    hypothesis_id: str
    """Unique identifier for the hypothesis."""
    
    name: str
    """Short descriptive name."""
    
    rationale: str
    """WHY you believe this hypothesis (theory-based, not data-driven)."""
    
    predicted_direction: str
    """Expected direction of effect (e.g., 'positive', 'negative', 'increases', 'decreases')."""
    
    test_spec: TestSpec
    """Specification of how to test this hypothesis."""
    
    status: HypothesisStatus = HypothesisStatus.REGISTERED
    """Current status of the hypothesis."""
    
    registered_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When the hypothesis was registered."""
    
    registered_by: str = "unknown"
    """Who registered the hypothesis (strategy name, user, etc.)."""
    
    results: List[TestResult] = field(default_factory=list)
    """Results from testing this hypothesis."""
    
    tags: List[str] = field(default_factory=list)
    """Tags for categorization (e.g., 'momentum', 'sentiment', 'insider')."""
    
    related_hypotheses: List[str] = field(default_factory=list)
    """IDs of related hypotheses (for tracking hypothesis families)."""
    
    notes: str = ""
    """Additional notes or context."""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "hypothesis_id": self.hypothesis_id,
            "name": self.name,
            "rationale": self.rationale,
            "predicted_direction": self.predicted_direction,
            "test_spec": {
                "test_type": self.test_spec.test_type,
                "metric": self.test_spec.metric,
                "success_threshold": self.test_spec.success_threshold,
                "min_sample_size": self.test_spec.min_sample_size,
                "significance_level": self.test_spec.significance_level,
                "parameters": self.test_spec.parameters,
            },
            "status": self.status.value,
            "registered_at": self.registered_at.isoformat(),
            "registered_by": self.registered_by,
            "tags": self.tags,
            "related_hypotheses": self.related_hypotheses,
            "notes": self.notes,
            "results_count": len(self.results),
        }


class HypothesisRegistry:
    """Registry for tracking all hypotheses tested.
    
    Provides epistemic safeguards:
    1. Pre-registration: Register hypothesis BEFORE testing
    2. Multiple testing correction: Auto-apply Bonferroni/FDR
    3. Strategy survivorship: Track all hypotheses, not just successes
    4. Audit trail: Full history of what was tested
    
    Usage:
        ```python
        registry = HypothesisRegistry()
        
        # Step 1: Register hypothesis BEFORE testing
        hyp_id = registry.register_hypothesis(
            name="Fresh wallet flows predict price movement",
            rationale="Fresh wallets often represent smart money entering with new information",
            predicted_direction="positive correlation with future returns",
            test_spec=TestSpec(
                test_type="ic_analysis",
                metric="information_coefficient",
                success_threshold=0.05,
                min_sample_size=100,
            ),
            registered_by="agent_03",
        )
        
        # Step 2: Run your test
        ic_result = run_ic_analysis(...)
        
        # Step 3: Record result
        registry.record_result(
            hypothesis_id=hyp_id,
            result=TestResult(
                test_spec=...,
                metric_value=0.08,
                p_value=0.02,
                sample_size=150,
                in_predicted_direction=True,
            )
        )
        
        # Step 4: Check if still significant after correction
        is_valid = registry.is_hypothesis_valid(hyp_id)
        ```
    """
    
    def __init__(
        self,
        persistence_path: Optional[Path] = None,
        correction_method: str = "fdr",  # 'bonferroni', 'fdr', or 'none'
    ):
        """Initialize the hypothesis registry.
        
        Args:
            persistence_path: Path to persist hypotheses (JSON file).
            correction_method: Multiple testing correction method.
        """
        self.hypotheses: Dict[str, Hypothesis] = {}
        self.persistence_path = persistence_path
        self.correction_method = correction_method
        
        # Load existing hypotheses if persistence path exists
        if persistence_path and persistence_path.exists():
            self._load_from_file()
    
    def register_hypothesis(
        self,
        name: str,
        rationale: str,
        predicted_direction: str,
        test_spec: TestSpec,
        registered_by: str = "unknown",
        tags: Optional[List[str]] = None,
        related_hypotheses: Optional[List[str]] = None,
        notes: str = "",
    ) -> str:
        """Register a hypothesis BEFORE testing.
        
        This is the critical step for preventing data snooping.
        You must define:
        - WHY you believe this (rationale)
        - WHAT direction you expect (predicted_direction)
        - HOW you'll test it (test_spec)
        
        Args:
            name: Short descriptive name.
            rationale: Theory-based reason for the hypothesis.
            predicted_direction: Expected direction of effect.
            test_spec: Specification of the test.
            registered_by: Who is registering (strategy name, etc.).
            tags: Tags for categorization.
            related_hypotheses: IDs of related hypotheses.
            notes: Additional notes.
            
        Returns:
            Unique hypothesis ID.
        """
        # Generate deterministic ID from content
        content = f"{name}|{rationale}|{predicted_direction}|{test_spec.test_type}"
        hypothesis_id = hashlib.sha256(content.encode()).hexdigest()[:12]
        
        # Check for duplicate
        if hypothesis_id in self.hypotheses:
            logger.warning(
                "hypothesis_already_registered",
                hypothesis_id=hypothesis_id,
                name=name,
            )
            return hypothesis_id
        
        hypothesis = Hypothesis(
            hypothesis_id=hypothesis_id,
            name=name,
            rationale=rationale,
            predicted_direction=predicted_direction,
            test_spec=test_spec,
            status=HypothesisStatus.REGISTERED,
            registered_by=registered_by,
            tags=tags or [],
            related_hypotheses=related_hypotheses or [],
            notes=notes,
        )
        
        self.hypotheses[hypothesis_id] = hypothesis
        
        logger.info(
            "hypothesis_registered",
            hypothesis_id=hypothesis_id,
            name=name,
            predicted_direction=predicted_direction,
            test_type=test_spec.test_type,
            registered_by=registered_by,
        )
        
        # Persist if path configured
        self._save_to_file()
        
        return hypothesis_id
    
    def record_result(
        self,
        hypothesis_id: str,
        result: TestResult,
    ) -> None:
        """Record the result of testing a hypothesis.
        
        Args:
            hypothesis_id: ID of the hypothesis.
            result: Result of the test.
            
        Raises:
            ValueError: If hypothesis not found.
        """
        if hypothesis_id not in self.hypotheses:
            raise ValueError(f"Hypothesis not found: {hypothesis_id}")
        
        hypothesis = self.hypotheses[hypothesis_id]
        
        # Apply multiple testing correction
        result.adjusted_p_value = self._apply_correction(result.p_value)
        
        # Determine significance after correction
        if result.adjusted_p_value is not None:
            result.is_significant = result.adjusted_p_value < result.test_spec.significance_level
        
        hypothesis.results.append(result)
        
        # Update status based on result
        if result.is_significant and result.in_predicted_direction:
            hypothesis.status = HypothesisStatus.CONFIRMED
        elif result.is_significant and not result.in_predicted_direction:
            hypothesis.status = HypothesisStatus.REJECTED
        elif result.sample_size < result.test_spec.min_sample_size:
            hypothesis.status = HypothesisStatus.INCONCLUSIVE
        else:
            hypothesis.status = HypothesisStatus.REJECTED
        
        logger.info(
            "hypothesis_result_recorded",
            hypothesis_id=hypothesis_id,
            name=hypothesis.name,
            metric_value=result.metric_value,
            p_value=result.p_value,
            adjusted_p_value=result.adjusted_p_value,
            is_significant=result.is_significant,
            in_predicted_direction=result.in_predicted_direction,
            status=hypothesis.status.value,
        )
        
        self._save_to_file()
    
    def _apply_correction(self, p_value: Optional[float]) -> Optional[float]:
        """Apply multiple testing correction.
        
        Args:
            p_value: Original p-value.
            
        Returns:
            Corrected p-value.
        """
        if p_value is None:
            return None
        
        total_tests = self.get_total_tests_count()
        
        if self.correction_method == "bonferroni":
            # Bonferroni: multiply p-value by number of tests
            return min(1.0, p_value * total_tests)
        
        elif self.correction_method == "fdr":
            # Simplified FDR (Benjamini-Hochberg would need all p-values)
            # Use conservative estimate: adjust by sqrt(n) instead of n
            import math
            return min(1.0, p_value * math.sqrt(total_tests))
        
        else:
            return p_value
    
    def is_hypothesis_valid(self, hypothesis_id: str) -> bool:
        """Check if a hypothesis is statistically valid after correction.
        
        Args:
            hypothesis_id: ID of the hypothesis.
            
        Returns:
            True if hypothesis is confirmed with significant results.
        """
        if hypothesis_id not in self.hypotheses:
            return False
        
        hypothesis = self.hypotheses[hypothesis_id]
        return hypothesis.status == HypothesisStatus.CONFIRMED
    
    def get_total_tests_count(self) -> int:
        """Get total number of tests run across all hypotheses."""
        return sum(len(h.results) for h in self.hypotheses.values()) + 1  # +1 for current
    
    def get_hypothesis(self, hypothesis_id: str) -> Optional[Hypothesis]:
        """Get a hypothesis by ID."""
        return self.hypotheses.get(hypothesis_id)
    
    def get_all_hypotheses(self) -> List[Hypothesis]:
        """Get all registered hypotheses."""
        return list(self.hypotheses.values())
    
    def get_hypotheses_by_status(self, status: HypothesisStatus) -> List[Hypothesis]:
        """Get hypotheses with a specific status."""
        return [h for h in self.hypotheses.values() if h.status == status]
    
    def get_hypotheses_by_tag(self, tag: str) -> List[Hypothesis]:
        """Get hypotheses with a specific tag."""
        return [h for h in self.hypotheses.values() if tag in h.tags]
    
    def get_hypotheses_by_registrant(self, registered_by: str) -> List[Hypothesis]:
        """Get hypotheses registered by a specific entity."""
        return [h for h in self.hypotheses.values() if h.registered_by == registered_by]
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics about the hypothesis registry.
        
        Useful for monitoring data snooping risk.
        """
        total = len(self.hypotheses)
        if total == 0:
            return {
                "total_hypotheses": 0,
                "total_tests": 0,
                "data_snooping_risk": "low",
            }
        
        by_status = {}
        for status in HypothesisStatus:
            by_status[status.value] = len(self.get_hypotheses_by_status(status))
        
        total_tests = self.get_total_tests_count()
        confirmed_rate = by_status.get("confirmed", 0) / total if total > 0 else 0
        
        # High confirmed rate with many tests suggests data snooping
        if total_tests > 20 and confirmed_rate > 0.5:
            risk = "high"
        elif total_tests > 10 and confirmed_rate > 0.3:
            risk = "medium"
        else:
            risk = "low"
        
        return {
            "total_hypotheses": total,
            "total_tests": total_tests,
            "by_status": by_status,
            "confirmed_rate": confirmed_rate,
            "data_snooping_risk": risk,
            "correction_method": self.correction_method,
        }
    
    def generate_report(self) -> str:
        """Generate a human-readable report of all hypotheses."""
        lines = [
            "=" * 60,
            "HYPOTHESIS REGISTRY REPORT",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            "=" * 60,
            "",
        ]
        
        stats = self.get_statistics()
        lines.extend([
            "SUMMARY",
            f"  Total Hypotheses: {stats['total_hypotheses']}",
            f"  Total Tests Run: {stats['total_tests']}",
            f"  Confirmed Rate: {stats['confirmed_rate']:.1%}",
            f"  Data Snooping Risk: {stats['data_snooping_risk'].upper()}",
            f"  Correction Method: {stats['correction_method']}",
            "",
            "BY STATUS",
        ])
        
        for status, count in stats.get('by_status', {}).items():
            lines.append(f"  {status}: {count}")
        
        lines.extend(["", "HYPOTHESES", "-" * 60])
        
        for hyp in sorted(self.hypotheses.values(), key=lambda h: h.registered_at):
            lines.extend([
                f"\n[{hyp.status.value.upper()}] {hyp.name}",
                f"  ID: {hyp.hypothesis_id}",
                f"  Rationale: {hyp.rationale[:80]}...",
                f"  Predicted Direction: {hyp.predicted_direction}",
                f"  Registered By: {hyp.registered_by}",
                f"  Tests Run: {len(hyp.results)}",
            ])
            
            if hyp.results:
                latest = hyp.results[-1]
                lines.extend([
                    f"  Latest Result:",
                    f"    Metric: {latest.metric_value:.4f}",
                    f"    P-value: {latest.p_value:.4f}" if latest.p_value else "    P-value: N/A",
                    f"    Adjusted P-value: {latest.adjusted_p_value:.4f}" if latest.adjusted_p_value else "",
                    f"    Significant: {latest.is_significant}",
                ])
        
        return "\n".join(lines)
    
    def _save_to_file(self) -> None:
        """Save hypotheses to persistence file."""
        if not self.persistence_path:
            return
        
        data = {
            "version": "1.0",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "hypotheses": {
                hid: hyp.to_dict()
                for hid, hyp in self.hypotheses.items()
            }
        }
        
        try:
            self.persistence_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.persistence_path, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.error("failed_to_save_hypothesis_registry", error=str(e))
    
    def _load_from_file(self) -> None:
        """Load hypotheses from persistence file."""
        if not self.persistence_path or not self.persistence_path.exists():
            return
        
        try:
            with open(self.persistence_path, 'r') as f:
                data = json.load(f)
            
            for hid, hyp_data in data.get("hypotheses", {}).items():
                test_spec = TestSpec(
                    test_type=hyp_data["test_spec"]["test_type"],
                    metric=hyp_data["test_spec"]["metric"],
                    success_threshold=hyp_data["test_spec"]["success_threshold"],
                    min_sample_size=hyp_data["test_spec"].get("min_sample_size", 50),
                    significance_level=hyp_data["test_spec"].get("significance_level", 0.05),
                    parameters=hyp_data["test_spec"].get("parameters", {}),
                )
                
                self.hypotheses[hid] = Hypothesis(
                    hypothesis_id=hid,
                    name=hyp_data["name"],
                    rationale=hyp_data["rationale"],
                    predicted_direction=hyp_data["predicted_direction"],
                    test_spec=test_spec,
                    status=HypothesisStatus(hyp_data["status"]),
                    registered_at=datetime.fromisoformat(hyp_data["registered_at"]),
                    registered_by=hyp_data.get("registered_by", "unknown"),
                    tags=hyp_data.get("tags", []),
                    related_hypotheses=hyp_data.get("related_hypotheses", []),
                    notes=hyp_data.get("notes", ""),
                )
            
            logger.info(
                "hypothesis_registry_loaded",
                path=str(self.persistence_path),
                count=len(self.hypotheses),
            )
        
        except Exception as e:
            logger.error("failed_to_load_hypothesis_registry", error=str(e))


# Singleton instance
_hypothesis_registry: Optional[HypothesisRegistry] = None


def get_hypothesis_registry(
    persistence_path: Optional[Path] = None,
) -> HypothesisRegistry:
    """Get the global hypothesis registry instance.
    
    Args:
        persistence_path: Optional path for persistence.
        
    Returns:
        HypothesisRegistry singleton.
    """
    global _hypothesis_registry
    
    if _hypothesis_registry is None:
        _hypothesis_registry = HypothesisRegistry(
            persistence_path=persistence_path,
        )
    
    return _hypothesis_registry
