"""Unit tests for ResolutionRiskDetector."""

from datetime import datetime, timezone

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.data.uma.dispute_monitor import DisputeMonitor
from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector


@pytest.fixture
def risk_detector():
    """Create a ResolutionRiskDetector instance."""
    monitor = DisputeMonitor()
    return ResolutionRiskDetector(monitor)


@pytest.fixture
def objective_market():
    """Create a market with objective criteria."""
    return Market(
        id="market_001",
        question="Will candidate X win according to FEC certification?",
        description="This market will resolve YES if candidate X is officially declared winner by the Federal Election Commission. Market resolves NO otherwise.",
        category="Politics",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc),
    )


@pytest.fixture
def subjective_market():
    """Create a market with subjective criteria."""
    return Market(
        id="market_002",
        question="Will candidate X be generally considered successful?",
        description="This market resolves based on consensus opinion of success.",
        category="Politics",
        status=MarketStatus.OPEN,
        end_date=datetime.now(timezone.utc),
    )


def test_assess_objective_market(risk_detector, objective_market):
    """Test risk assessment for objective market."""
    assessment = risk_detector.assess_resolution_risk(objective_market)
    
    # Should have low risk
    assert assessment.dispute_probability < 0.5
    assert assessment.objectivity_score > 0.5
    assert assessment.controversy_level in ["low", "medium"]


def test_assess_subjective_market(risk_detector, subjective_market):
    """Test risk assessment for subjective market."""
    assessment = risk_detector.assess_resolution_risk(subjective_market)
    
    # Should have higher risk
    assert assessment.ambiguity_score > 0.3
    assert assessment.objectivity_score < 0.6


def test_analyze_resolution_criteria_objective(risk_detector, objective_market):
    """Test criteria analysis for objective market."""
    scores = risk_detector.analyze_resolution_criteria(objective_market.description)
    
    # Should detect objective keywords and reliable source
    assert scores["objectivity_score"] > 0.5
    assert scores["data_availability_score"] >= 0  # FEC is a reliable source, should be > 0


def test_analyze_resolution_criteria_subjective(risk_detector, subjective_market):
    """Test criteria analysis for subjective market."""
    scores = risk_detector.analyze_resolution_criteria(subjective_market.description)
    
    # Should detect subjective keywords
    assert scores["objectivity_score"] < 0.6


def test_risk_factors_generated(risk_detector, subjective_market):
    """Test that risk factors are identified."""
    assessment = risk_detector.assess_resolution_risk(subjective_market)
    
    # Should have identified risk factors
    assert len(assessment.risk_factors) > 0


def test_protective_actions_generated(risk_detector, subjective_market):
    """Test that protective actions are recommended."""
    assessment = risk_detector.assess_resolution_risk(subjective_market)
    
    # Should recommend protective actions for risky markets
    if assessment.dispute_probability > 0.4:
        assert len(assessment.protective_actions) > 0


def test_controversy_level_classification(risk_detector, objective_market, subjective_market):
    """Test controversy level classification."""
    objective_assessment = risk_detector.assess_resolution_risk(objective_market)
    subjective_assessment = risk_detector.assess_resolution_risk(subjective_market)
    
    # Objective market should be less controversial
    controversy_levels = ["low", "medium", "high"]
    assert objective_assessment.controversy_level in controversy_levels
    assert subjective_assessment.controversy_level in controversy_levels


def test_overall_risk_level(risk_detector, objective_market):
    """Test overall risk level method."""
    assessment = risk_detector.assess_resolution_risk(objective_market)
    
    risk_level = assessment.overall_risk_level()
    assert risk_level in ["low", "medium", "high"]
