"""
Tests for the Weather Forecast Strategy and supporting modules.

Covers:
- Phase 1: WeatherForecastCollector (bucket probability computation, market parsing)
- Phase 2: EnsembleCombiner (single/multi model combination, agreement, horizon)
- Phase 3: WeatherForecastStrategy (analyze flow, edge calculation, signal direction)
- Phase 4: Market parser (city/date/unit extraction, bucket bounds parsing)
- Phase 5: CalibrationMonitor (Brier score, reliability bins, alerts)
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from polytrader.core.types import SignalDirection
from polytrader.data.alternative.weather_forecast_collector import (
    CITY_STATION_MAP,
    EnsembleForecast,
    MarketBucket,
    NWPModel,
    WeatherForecastCollector,
    WeatherMarketInfo,
    celsius_to_fahrenheit,
    fahrenheit_to_celsius,
    parse_weather_events,
    _detect_unit,
    _extract_city_from_title,
    _extract_date_from_title,
    _parse_bucket_bounds,
)
from polytrader.signals.polymarket.weather.ensemble_combiner import (
    CombinedForecast,
    EnsembleCombiner,
    HORIZON_CONFIDENCE,
    MODEL_WEIGHTS,
)
from polytrader.signals.polymarket.weather.calibration_monitor import (
    WeatherCalibrationMonitor,
    CalibrationReport,
)
from polytrader.signals.polymarket.weather.market_parser import (
    is_weather_market,
    parse_market,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_bucket(
    market_id: str = "mkt_001",
    lower: float = 70.0,
    upper: float = 74.99,
    yes_price: float = 0.30,
) -> MarketBucket:
    return MarketBucket(
        market_id=market_id,
        question=f"between {lower}-{upper}°F",
        lower_bound=lower,
        upper_bound=upper,
        yes_price=yes_price,
    )


def _make_forecast(
    model: NWPModel = NWPModel.GFS,
    members_f: Optional[list[float]] = None,
    station_id: str = "KLGA",
    forecast_date: Optional[date] = None,
) -> EnsembleForecast:
    if members_f is None:
        members_f = [72.0, 73.0, 74.0, 75.0, 76.0]
    if forecast_date is None:
        forecast_date = date(2026, 3, 10)
    mean_f = sum(members_f) / len(members_f)
    std_f = (sum((m - mean_f) ** 2 for m in members_f) / len(members_f)) ** 0.5
    return EnsembleForecast(
        model=model,
        station_id=station_id,
        init_time=datetime(2026, 3, 9, 12, 0, tzinfo=timezone.utc),
        valid_time=datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc),
        forecast_date=forecast_date,
        members_f=members_f,
        mean_f=mean_f,
        std_f=std_f,
        member_count=len(members_f),
    )


def _make_market(
    market_id: str = "0x123",
    question: str = "Will the highest temperature in New York City be between 70-74°F on March 10?",
    category: str = "weather",
) -> MagicMock:
    market = MagicMock()
    market.id = market_id
    market.question = question
    market.category = category
    outcome_yes = MagicMock()
    outcome_yes.id = "outcome_yes_001"
    outcome_yes.name = "Yes"
    outcome_yes.price = 0.30
    outcome_no = MagicMock()
    outcome_no.id = "outcome_no_001"
    outcome_no.name = "No"
    outcome_no.price = 0.70
    market.outcomes = [outcome_yes, outcome_no]
    return market


# ===========================================================================
# Phase 1: Collector Tests
# ===========================================================================

class TestTemperatureConversion:
    def test_celsius_to_fahrenheit(self):
        assert celsius_to_fahrenheit(0.0) == 32.0
        assert celsius_to_fahrenheit(100.0) == 212.0
        assert abs(celsius_to_fahrenheit(20.0) - 68.0) < 0.01

    def test_fahrenheit_to_celsius(self):
        assert fahrenheit_to_celsius(32.0) == 0.0
        assert fahrenheit_to_celsius(212.0) == 100.0
        assert abs(fahrenheit_to_celsius(68.0) - 20.0) < 0.01

    def test_round_trip(self):
        for temp in [0.0, 15.5, 37.0, -10.0, 42.7]:
            assert abs(fahrenheit_to_celsius(celsius_to_fahrenheit(temp)) - temp) < 1e-10


class TestBucketProbabilityComputation:
    def test_all_in_one_bucket(self):
        """All members fall in a single bucket."""
        members = [72.0, 72.5, 73.0, 73.5, 74.0]
        buckets = [
            _make_bucket("b1", 60.0, 69.99),
            _make_bucket("b2", 70.0, 74.99),
            _make_bucket("b3", 75.0, 79.99),
        ]
        probs = WeatherForecastCollector.compute_bucket_probabilities(members, buckets, "F")
        assert probs["b2"] == 1.0
        assert probs["b1"] == 0.0
        assert probs["b3"] == 0.0

    def test_even_distribution(self):
        """Members split evenly across two buckets."""
        members = [72.0, 73.0, 76.0, 77.0]
        buckets = [
            _make_bucket("b1", 70.0, 74.99),
            _make_bucket("b2", 75.0, 79.99),
        ]
        probs = WeatherForecastCollector.compute_bucket_probabilities(members, buckets, "F")
        assert probs["b1"] == 0.5
        assert probs["b2"] == 0.5

    def test_empty_members(self):
        """No members → empty probabilities."""
        probs = WeatherForecastCollector.compute_bucket_probabilities(
            [], [_make_bucket()], "F"
        )
        assert probs == {}

    def test_celsius_buckets(self):
        """Buckets in Celsius, members in Fahrenheit."""
        # 20°C = 68°F, 25°C = 77°F
        members_f = [69.0, 70.0, 75.0, 76.0]  # All between 20°C and 25°C
        buckets = [
            _make_bucket("cold", float('-inf'), 19.99),   # Below 20°C
            _make_bucket("mild", 20.0, 25.99),            # 20-25°C → 68-78.8°F
            _make_bucket("hot", 26.0, float('inf')),      # Above 26°C → >78.8°F
        ]
        probs = WeatherForecastCollector.compute_bucket_probabilities(members_f, buckets, "C")
        assert probs["mild"] == 1.0
        assert probs["cold"] == 0.0
        assert probs["hot"] == 0.0

    def test_normalization(self):
        """Probabilities sum to 1.0."""
        members = [60.0, 65.0, 70.0, 75.0, 80.0, 85.0, 90.0, 95.0, 100.0, 105.0]
        buckets = [
            _make_bucket("b1", float('-inf'), 69.99),
            _make_bucket("b2", 70.0, 79.99),
            _make_bucket("b3", 80.0, 89.99),
            _make_bucket("b4", 90.0, float('inf')),
        ]
        probs = WeatherForecastCollector.compute_bucket_probabilities(members, buckets, "F")
        total = sum(probs.values())
        assert abs(total - 1.0) < 0.001


class TestBucketBoundsParsing:
    def test_or_below(self):
        bounds = _parse_bucket_bounds(
            "Will the highest temperature in NYC be 43°F or below on March 8?", "F"
        )
        assert bounds == (float('-inf'), 43.99)

    def test_or_higher(self):
        bounds = _parse_bucket_bounds(
            "Will the highest temperature in NYC be 54°F or higher on March 8?", "F"
        )
        assert bounds == (54.0, float('inf'))

    def test_between_range(self):
        bounds = _parse_bucket_bounds(
            "Will the highest temperature in NYC be between 44-45°F on March 8?", "F"
        )
        assert bounds == (44.0, 45.99)

    def test_single_degree_celsius(self):
        bounds = _parse_bucket_bounds(
            "Will the highest temperature in Paris be 16°C on March 8?", "C"
        )
        assert bounds == (16.0, 16.99)

    def test_celsius_or_below(self):
        bounds = _parse_bucket_bounds(
            "Will the highest temperature in Paris be 14°C or below on March 8?", "C"
        )
        assert bounds == (float('-inf'), 14.99)

    def test_unparseable_returns_none(self):
        bounds = _parse_bucket_bounds("Will it rain tomorrow?", "F")
        assert bounds is None


class TestCityExtraction:
    def test_standard_format(self):
        city = _extract_city_from_title("Highest temperature in New York City on March 10?")
        assert city == "New York City"

    def test_international_city(self):
        city = _extract_city_from_title("Highest temperature in Paris on March 10?")
        assert city == "Paris"

    def test_no_match(self):
        city = _extract_city_from_title("Will it rain?")
        assert city is None


class TestDateExtraction:
    def test_standard_format(self):
        d = _extract_date_from_title("Highest temperature in NYC on March 10?")
        assert d == date(2026, 3, 10)

    def test_with_year(self):
        d = _extract_date_from_title("Highest temperature in NYC on January 5, 2027?")
        assert d == date(2027, 1, 5)

    def test_no_match(self):
        d = _extract_date_from_title("Random event title")
        assert d is None


class TestUnitDetection:
    def test_fahrenheit(self):
        assert _detect_unit("Will it be 75°F or higher?") == "F"

    def test_celsius(self):
        assert _detect_unit("Will it be 20°C on March 8?") == "C"

    def test_default_fahrenheit(self):
        assert _detect_unit("Will it be warm?") == "F"


class TestParseWeatherEvents:
    def test_parse_valid_event(self):
        events = [{
            "id": "event_123",
            "title": "Highest temperature in Chicago on March 15?",
            "closed": False,
            "markets": [
                {
                    "id": "mkt_001",
                    "question": "Will the highest temperature in Chicago be 40°F or below on March 15?",
                    "outcomePrices": '["0.20", "0.80"]',
                    "volume": 10000,
                    "liquidity": 5000,
                },
                {
                    "id": "mkt_002",
                    "question": "Will the highest temperature in Chicago be between 41-45°F on March 15?",
                    "outcomePrices": '["0.50", "0.50"]',
                    "volume": 8000,
                    "liquidity": 4000,
                },
                {
                    "id": "mkt_003",
                    "question": "Will the highest temperature in Chicago be 46°F or higher on March 15?",
                    "outcomePrices": '["0.30", "0.70"]',
                    "volume": 6000,
                    "liquidity": 3000,
                },
            ],
        }]
        result = parse_weather_events(events)
        assert len(result) == 1
        info = result[0]
        assert info.city == "Chicago"
        assert info.station_id == "KORD"
        assert info.target_date == date(2026, 3, 15)
        assert info.unit == "F"
        assert len(info.buckets) == 3
        # Verify sorted by lower bound
        assert info.buckets[0].lower_bound == float('-inf')
        assert info.buckets[1].lower_bound == 41.0
        assert info.buckets[2].lower_bound == 46.0

    def test_skip_non_temperature_event(self):
        events = [{
            "id": "event_999",
            "title": "Will it rain in Seattle on March 15?",
            "closed": False,
            "markets": [],
        }]
        result = parse_weather_events(events)
        assert len(result) == 0


# ===========================================================================
# Phase 2: Ensemble Combiner Tests
# ===========================================================================

class TestEnsembleCombiner:
    def setup_method(self):
        self.combiner = EnsembleCombiner()
        self.buckets = [
            _make_bucket("cold", float('-inf'), 69.99, 0.20),
            _make_bucket("mild", 70.0, 74.99, 0.50),
            _make_bucket("hot", 75.0, float('inf'), 0.30),
        ]

    def test_single_model_passthrough(self):
        """Single model should pass through with no changes."""
        forecasts = {
            NWPModel.GFS: _make_forecast(
                NWPModel.GFS, [72.0, 73.0, 74.0, 72.5, 73.5],
            ),
        }
        result = self.combiner.combine_forecasts(forecasts, self.buckets, "F")
        assert result is not None
        assert result.models_used == ["gfs"]
        assert result.total_members == 5
        # All in "mild" bucket
        assert result.bucket_probabilities["mild"] == 1.0

    def test_dual_model_combination(self):
        """Two models should be combined with weights."""
        forecasts = {
            NWPModel.GFS: _make_forecast(
                NWPModel.GFS, [72.0, 73.0, 74.0],  # All in mild
            ),
            NWPModel.ECMWF_IFS: _make_forecast(
                NWPModel.ECMWF_IFS, [76.0, 77.0, 78.0],  # All in hot
            ),
        }
        result = self.combiner.combine_forecasts(forecasts, self.buckets, "F")
        assert result is not None
        assert set(result.models_used) == {"gfs", "ecmwf_ifs"}
        # GFS: 3 members * weight 1.0, ECMWF: 3 members * weight 1.2
        # mild = 3.0 / (3.0 + 3.6) = 0.4545...
        # hot = 3.6 / (3.0 + 3.6) = 0.5454...
        assert result.bucket_probabilities["mild"] == pytest.approx(3.0 / 6.6, abs=0.01)
        assert result.bucket_probabilities["hot"] == pytest.approx(3.6 / 6.6, abs=0.01)

    def test_probabilities_sum_to_one(self):
        """Combined probabilities must sum to 1.0."""
        forecasts = {
            NWPModel.GFS: _make_forecast(NWPModel.GFS, [65.0, 72.0, 78.0]),
            NWPModel.ECMWF_IFS: _make_forecast(NWPModel.ECMWF_IFS, [68.0, 73.0, 80.0]),
        }
        result = self.combiner.combine_forecasts(forecasts, self.buckets, "F")
        assert result is not None
        total = sum(result.bucket_probabilities.values())
        assert abs(total - 1.0) < 0.01

    def test_model_agreement_full(self):
        """Both models agree on same top bucket → agreement = 1.0."""
        forecasts = {
            NWPModel.GFS: _make_forecast(NWPModel.GFS, [72.0, 73.0, 74.0]),
            NWPModel.ECMWF_IFS: _make_forecast(NWPModel.ECMWF_IFS, [71.0, 72.5, 73.5]),
        }
        agreement = self.combiner.assess_model_agreement(forecasts, self.buckets, "F")
        assert agreement == 1.0

    def test_model_agreement_disagreement(self):
        """Models disagree on top bucket → agreement < 1.0."""
        forecasts = {
            NWPModel.GFS: _make_forecast(NWPModel.GFS, [72.0, 73.0, 74.0]),
            NWPModel.ECMWF_IFS: _make_forecast(NWPModel.ECMWF_IFS, [76.0, 77.0, 78.0]),
        }
        agreement = self.combiner.assess_model_agreement(forecasts, self.buckets, "F")
        assert agreement == 0.5  # Each model picks different bucket

    def test_single_model_agreement(self):
        """Single model always agrees with itself."""
        forecasts = {NWPModel.GFS: _make_forecast(NWPModel.GFS, [72.0])}
        agreement = self.combiner.assess_model_agreement(forecasts, self.buckets, "F")
        assert agreement == 1.0

    def test_empty_forecasts(self):
        result = self.combiner.combine_forecasts({}, self.buckets, "F")
        assert result is None

    def test_horizon_confidence(self):
        """Shorter horizons should have higher confidence."""
        conf_0h = EnsembleCombiner._get_horizon_confidence(0.0)
        conf_12h = EnsembleCombiner._get_horizon_confidence(12.0)
        conf_48h = EnsembleCombiner._get_horizon_confidence(48.0)
        conf_96h = EnsembleCombiner._get_horizon_confidence(96.0)
        conf_200h = EnsembleCombiner._get_horizon_confidence(200.0)

        assert conf_0h == 1.0
        assert conf_12h == 1.0
        assert conf_48h == 0.9
        assert conf_96h == 0.7
        assert conf_200h == 0.5


# ===========================================================================
# Phase 3: Strategy Tests
# ===========================================================================

class TestWeatherForecastStrategy:
    def setup_method(self):
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        self.strategy = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        self.strategy._database = MagicMock()
        self.strategy._combiner = EnsembleCombiner()
        self.strategy.MIN_EDGE = 0.05
        self.strategy.MAX_MODEL_STALENESS_HOURS = 12.0
        self.strategy.MAX_SIMULTANEOUS_POSITIONS = 20
        self.strategy.MIN_LIQUIDITY_USD = 5000.0

    def test_non_weather_market_skipped(self):
        market = _make_market(question="Will Bitcoin reach $100k?", category="crypto")
        market_data = MagicMock()
        context = MagicMock()

        result = self.strategy.analyze(market, market_data, context)
        assert result.signals == []
        assert "not_weather_market" in str(result.market_conditions)

    def test_name_and_version(self):
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        s = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        assert s.name == "weather_forecast"
        assert s.version == "1.0.0"
        assert s.strategy_type == "value"

    def test_signal_direction_long(self):
        """Model prob > market price → LONG signal."""
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        strategy = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        strategy.MIN_EDGE = 0.05

        market = _make_market()
        market_info = WeatherMarketInfo(
            event_id="ev1",
            event_title="test",
            city="New York City",
            station_id="KLGA",
            target_date=date(2026, 3, 10),
            unit="F",
            buckets=[_make_bucket("0x123", 70.0, 74.99, yes_price=0.30)],
        )
        combined = CombinedForecast(
            station_id="KLGA",
            forecast_date=date(2026, 3, 10),
            models_used=["gfs", "ecmwf_ifs"],
            total_members=82,
            combined_mean_f=72.0,
            combined_std_f=2.5,
            bucket_probabilities={"0x123": 0.50},  # 50% model vs 30% market = +20% edge
            model_agreement=1.0,
            forecast_horizon_hours=12.0,
            horizon_confidence=1.0,
        )

        signal = strategy._compute_signal(market, market_info, combined)
        assert signal is not None
        assert signal.direction == SignalDirection.LONG
        assert signal.strength > 0.0

    def test_signal_direction_short(self):
        """Model prob < market price → SHORT signal."""
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        strategy = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        strategy.MIN_EDGE = 0.05

        market = _make_market()
        market_info = WeatherMarketInfo(
            event_id="ev1",
            event_title="test",
            city="New York City",
            station_id="KLGA",
            target_date=date(2026, 3, 10),
            unit="F",
            buckets=[_make_bucket("0x123", 70.0, 74.99, yes_price=0.70)],
        )
        combined = CombinedForecast(
            station_id="KLGA",
            forecast_date=date(2026, 3, 10),
            models_used=["gfs"],
            total_members=31,
            combined_mean_f=72.0,
            combined_std_f=2.5,
            bucket_probabilities={"0x123": 0.40},  # 40% model vs 70% market = -30% edge
            model_agreement=1.0,
            forecast_horizon_hours=12.0,
            horizon_confidence=1.0,
        )

        signal = strategy._compute_signal(market, market_info, combined)
        assert signal is not None
        assert signal.direction == SignalDirection.SHORT

    def test_edge_below_threshold_no_signal(self):
        """Edge < MIN_EDGE → no signal."""
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        strategy = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        strategy.MIN_EDGE = 0.05

        market = _make_market()
        market_info = WeatherMarketInfo(
            event_id="ev1",
            event_title="test",
            city="New York City",
            station_id="KLGA",
            target_date=date(2026, 3, 10),
            unit="F",
            buckets=[_make_bucket("0x123", 70.0, 74.99, yes_price=0.48)],
        )
        combined = CombinedForecast(
            station_id="KLGA",
            forecast_date=date(2026, 3, 10),
            models_used=["gfs"],
            total_members=31,
            combined_mean_f=72.0,
            combined_std_f=2.5,
            bucket_probabilities={"0x123": 0.50},  # 50% - 48% = 2% edge < 5% threshold
            model_agreement=1.0,
            forecast_horizon_hours=12.0,
            horizon_confidence=1.0,
        )

        signal = strategy._compute_signal(market, market_info, combined)
        assert signal is None

    def test_confidence_bounds(self):
        """Confidence should be in [0.1, 0.95]."""
        from polytrader.signals.polymarket.strategies.weather_forecast_strategy import (
            WeatherForecastStrategy,
        )
        strategy = WeatherForecastStrategy.__new__(WeatherForecastStrategy)
        strategy.MIN_EDGE = 0.05

        market = _make_market()
        market_info = WeatherMarketInfo(
            event_id="ev1",
            event_title="test",
            city="New York City",
            station_id="KLGA",
            target_date=date(2026, 3, 10),
            unit="F",
            buckets=[_make_bucket("0x123", 70.0, 74.99, yes_price=0.10)],
        )
        combined = CombinedForecast(
            station_id="KLGA",
            forecast_date=date(2026, 3, 10),
            models_used=["gfs", "ecmwf_ifs"],
            total_members=82,
            combined_mean_f=72.0,
            combined_std_f=2.5,
            bucket_probabilities={"0x123": 0.80},  # 70% edge → huge confidence
            model_agreement=1.0,
            forecast_horizon_hours=6.0,
            horizon_confidence=1.0,
        )

        signal = strategy._compute_signal(market, market_info, combined)
        assert signal is not None
        assert 0.1 <= signal.strength <= 0.95


# ===========================================================================
# Phase 4: Market Parser Tests
# ===========================================================================

class TestMarketParser:
    def test_is_weather_market_by_category(self):
        market = _make_market(question="Some question", category="weather")
        assert is_weather_market(market) is True

    def test_is_weather_market_by_question(self):
        market = _make_market(
            question="Will the highest temperature in NYC be 75°F or higher on March 10?",
            category="",
        )
        assert is_weather_market(market) is True

    def test_not_weather_market(self):
        market = _make_market(
            question="Will Bitcoin hit 100k?",
            category="crypto",
        )
        assert is_weather_market(market) is False

    def test_parse_market_valid(self):
        market = _make_market(
            market_id="mkt_abc",
            question="Will the highest temperature in Chicago be between 44-45°F on March 15?",
        )
        info = parse_market(market)
        assert info is not None
        assert info.city == "Chicago"
        assert info.station_id == "KORD"
        assert info.target_date == date(2026, 3, 15)
        assert info.unit == "F"
        assert len(info.buckets) == 1
        assert info.buckets[0].lower_bound == 44.0
        assert info.buckets[0].upper_bound == 45.99

    def test_parse_market_celsius(self):
        market = _make_market(
            question="Will the highest temperature in Paris be 16°C on March 10?",
        )
        info = parse_market(market)
        assert info is not None
        assert info.unit == "C"
        assert info.station_id == "LFPG"

    def test_parse_market_non_weather(self):
        market = _make_market(question="Will it rain?", category="other")
        info = parse_market(market)
        assert info is None

    def test_parse_market_unknown_city(self):
        market = _make_market(
            question="Will the highest temperature in Timbuktu be 100°F or higher on March 10?",
        )
        info = parse_market(market)
        assert info is None


# ===========================================================================
# Phase 5: Calibration Monitor Tests
# ===========================================================================

class TestCalibrationMonitor:
    def test_brier_score_perfect(self):
        """Perfect predictions → Brier = 0."""
        predictions = [(1.0, 1.0), (0.0, 0.0), (1.0, 1.0)]
        assert WeatherCalibrationMonitor._compute_brier_score(predictions) == 0.0

    def test_brier_score_worst(self):
        """Worst predictions → Brier = 1."""
        predictions = [(1.0, 0.0), (0.0, 1.0)]
        assert WeatherCalibrationMonitor._compute_brier_score(predictions) == 1.0

    def test_brier_score_coin_flip(self):
        """50/50 predictions → Brier = 0.25."""
        predictions = [(0.5, 1.0), (0.5, 0.0)]
        assert WeatherCalibrationMonitor._compute_brier_score(predictions) == 0.25

    def test_brier_score_empty(self):
        assert WeatherCalibrationMonitor._compute_brier_score([]) == 0.0

    def test_reliability_bins(self):
        """Reliability bins should have correct counts."""
        data = [
            {"model_prob": 0.15, "outcome": 0.0},
            {"model_prob": 0.25, "outcome": 1.0},
            {"model_prob": 0.25, "outcome": 0.0},
            {"model_prob": 0.75, "outcome": 1.0},
            {"model_prob": 0.85, "outcome": 1.0},
        ]
        bins = WeatherCalibrationMonitor._compute_reliability(data)
        assert len(bins) > 0
        total_count = sum(b.count for b in bins)
        assert total_count == 5

    def test_alerts_model_worse_than_market(self):
        monitor = WeatherCalibrationMonitor.__new__(WeatherCalibrationMonitor)
        monitor.MAX_BRIER_DISADVANTAGE_MARKETS = 30
        monitor.MIN_EDGE_THRESHOLD = 0.03
        monitor.MIN_EDGE_LOOKBACK_DAYS = 14
        monitor.MIN_CITY_WIN_RATE = 0.45
        monitor.MIN_CITY_TRADES_FOR_ALERT = 50

        alerts = monitor._check_alerts(
            model_brier=0.30,   # Model worse
            market_brier=0.25,  # Market better
            total_resolved=50,
            avg_edge=0.10,
            city_performance=[],
        )
        assert any("PAUSE_STRATEGY" in a for a in alerts)

    def test_alerts_edge_decay(self):
        monitor = WeatherCalibrationMonitor.__new__(WeatherCalibrationMonitor)
        monitor.MAX_BRIER_DISADVANTAGE_MARKETS = 30
        monitor.MIN_EDGE_THRESHOLD = 0.03
        monitor.MIN_EDGE_LOOKBACK_DAYS = 14
        monitor.MIN_CITY_WIN_RATE = 0.45
        monitor.MIN_CITY_TRADES_FOR_ALERT = 50

        alerts = monitor._check_alerts(
            model_brier=0.20,
            market_brier=0.25,
            total_resolved=30,
            avg_edge=0.02,  # Below 3% threshold
            city_performance=[],
        )
        assert any("REDUCE_SIZES" in a for a in alerts)

    def test_alerts_city_exclusion(self):
        from polytrader.signals.polymarket.weather.calibration_monitor import CityPerformance

        monitor = WeatherCalibrationMonitor.__new__(WeatherCalibrationMonitor)
        monitor.MAX_BRIER_DISADVANTAGE_MARKETS = 30
        monitor.MIN_EDGE_THRESHOLD = 0.03
        monitor.MIN_EDGE_LOOKBACK_DAYS = 14
        monitor.MIN_CITY_WIN_RATE = 0.45
        monitor.MIN_CITY_TRADES_FOR_ALERT = 50

        city_perf = [
            CityPerformance(
                city="Miami",
                station_id="KMIA",
                total_trades=60,
                wins=20,
                losses=40,
                win_rate=0.33,  # Below 45% threshold
                avg_edge=0.05,
                avg_brier=0.30,
            ),
        ]
        alerts = monitor._check_alerts(
            model_brier=0.20,
            market_brier=0.25,
            total_resolved=60,
            avg_edge=0.10,
            city_performance=city_perf,
        )
        assert any("EXCLUDE_CITY" in a and "Miami" in a for a in alerts)

    def test_no_alerts_healthy(self):
        monitor = WeatherCalibrationMonitor.__new__(WeatherCalibrationMonitor)
        monitor.MAX_BRIER_DISADVANTAGE_MARKETS = 30
        monitor.MIN_EDGE_THRESHOLD = 0.03
        monitor.MIN_EDGE_LOOKBACK_DAYS = 14
        monitor.MIN_CITY_WIN_RATE = 0.45
        monitor.MIN_CITY_TRADES_FOR_ALERT = 50

        alerts = monitor._check_alerts(
            model_brier=0.15,   # Model better
            market_brier=0.25,  # Market worse
            total_resolved=50,
            avg_edge=0.10,      # Healthy edge
            city_performance=[],
        )
        assert alerts == []
