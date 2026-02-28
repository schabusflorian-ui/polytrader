"""
Statistical analyzer for market data.

Provides statistical analysis tools:
- Correlation analysis (cross-market, category-based, temporal)
- Covariance analysis
- Distribution analysis (returns, volatility)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, OHLCVBarRepository, get_database

logger = get_logger(__name__)


class StatisticalAnalyzer:
    """Provides statistical analysis of market data."""

    def __init__(self, database: Database | None = None) -> None:
        """Initialize analyzer.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def analyze_correlation(
        self,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
        min_bars: int = 20,
    ) -> dict[str, Any]:
        """Analyze cross-market correlations.

        Args:
            timeframe: Timeframe for price data.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required for correlation.

        Returns:
            Correlation analysis results.
        """
        logger.info(
            "analyzing_correlations",
            timeframe=timeframe.value,
            days_back=days_back,
        )

        # Get price data for all markets
        price_data = self._load_price_data(timeframe, days_back, min_bars)

        if len(price_data) < 2:
            logger.warning("insufficient_data_for_correlation")
            return {
                "average_correlation": 0.0,
                "correlation_clusters": [],
                "highly_correlated_pairs": [],
                "total_pairs": 0,
            }

        # Calculate correlation matrix
        correlation_matrix = self._calculate_correlation_matrix(price_data)

        # Analyze correlations
        correlations = self._extract_correlations(correlation_matrix)
        clusters = self._find_correlation_clusters(correlation_matrix, price_data)

        return {
            "average_correlation": round(float(np.nanmean(correlations)), 4),
            "median_correlation": round(float(np.nanmedian(correlations)), 4),
            "correlation_clusters": clusters,
            "highly_correlated_pairs": self._get_highly_correlated_pairs(
                correlation_matrix, price_data, threshold=0.7
            ),
            "total_pairs": len(correlations),
            "matrix_shape": list(correlation_matrix.shape),
        }

    def analyze_covariance(
        self,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
        min_bars: int = 20,
    ) -> dict[str, Any]:
        """Analyze covariance matrix.

        Args:
            timeframe: Timeframe for price data.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required.

        Returns:
            Covariance analysis results.
        """
        logger.info("analyzing_covariance", timeframe=timeframe.value, days_back=days_back)

        price_data = self._load_price_data(timeframe, days_back, min_bars)

        if len(price_data) < 2:
            return {
                "shape": [0, 0],
                "sparsity": 0.0,
                "condition_number": 0.0,
            }

        # Calculate returns
        returns_df = self._calculate_returns(price_data)

        # Calculate covariance matrix
        covariance_matrix = returns_df.cov().values

        # Calculate sparsity (percentage of zeros)
        sparsity = float(np.sum(covariance_matrix == 0) / covariance_matrix.size)

        # Condition number
        try:
            condition_number = float(np.linalg.cond(covariance_matrix))
        except np.linalg.LinAlgError:
            condition_number = float("inf")

        return {
            "shape": list(covariance_matrix.shape),
            "sparsity": round(sparsity, 4),
            "condition_number": round(condition_number, 2) if condition_number != float("inf") else None,
        }

    def analyze_distributions(
        self,
        timeframe: Timeframe = Timeframe.HOUR_1,
        days_back: int = 30,
        min_bars: int = 20,
    ) -> dict[str, Any]:
        """Analyze return and volatility distributions.

        Args:
            timeframe: Timeframe for price data.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required.

        Returns:
            Distribution analysis results.
        """
        logger.info("analyzing_distributions", timeframe=timeframe.value, days_back=days_back)

        price_data = self._load_price_data(timeframe, days_back, min_bars)

        if not price_data:
            return {
                "return_distribution": {},
                "volatility_distribution": {},
            }

        returns_df = self._calculate_returns(price_data)

        # Analyze return distributions
        return_analysis = self._analyze_return_distribution(returns_df)

        # Analyze volatility distributions
        volatility_analysis = self._analyze_volatility_distribution(returns_df)

        return {
            "return_distribution": return_analysis,
            "volatility_distribution": volatility_analysis,
        }

    def _load_price_data(
        self,
        timeframe: Timeframe,
        days_back: int,
        min_bars: int,
    ) -> dict[tuple[str, str], list[float]]:
        """Load price data for all markets.

        Args:
            timeframe: Timeframe for bars.
            days_back: Number of days to look back.
            min_bars: Minimum number of bars required.

        Returns:
            Dictionary mapping (market_id, outcome_id) to list of close prices.
        """
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=days_back)

        price_data: dict[tuple[str, str], list[float]] = {}

        with self.database.session() as session:
            repo = OHLCVBarRepository(session)

            # Get all unique market/outcome pairs
            from polytrader.data.storage.models import OHLCVBarModel

            pairs = (
                session.query(
                    OHLCVBarModel.market_id,
                    OHLCVBarModel.outcome_id,
                )
                .filter(
                    OHLCVBarModel.market_id.isnot(None),
                    OHLCVBarModel.outcome_id.isnot(None),
                    OHLCVBarModel.timeframe == timeframe.value,
                    OHLCVBarModel.timestamp >= start_date,
                    OHLCVBarModel.timestamp <= end_date,
                )
                .distinct()
                .all()
            )

            for market_id, outcome_id in pairs:
                if market_id is None or outcome_id is None:
                    continue

                bars = repo.get_recent(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timeframe=timeframe.value,
                    since=start_date,
                    limit=10000,
                )

                if len(bars) >= min_bars:
                    # Sort by timestamp and extract close prices
                    sorted_bars = sorted(bars, key=lambda b: b.timestamp)
                    prices = [float(bar.close) for bar in sorted_bars]
                    price_data[(market_id, outcome_id)] = prices

        logger.info("price_data_loaded", markets=len(price_data))
        return price_data

    def _calculate_returns(
        self, price_data: dict[tuple[str, str], list[float]]
    ) -> pd.DataFrame:
        """Calculate returns from price data.

        Args:
            price_data: Dictionary of price series.

        Returns:
            DataFrame with returns (columns = market identifiers).
        """
        returns_dict: dict[str, list[float]] = {}

        for (market_id, outcome_id), prices in price_data.items():
            if len(prices) < 2:
                continue

            # Calculate percentage returns
            returns = [
                (prices[i] - prices[i - 1]) / prices[i - 1]
                if prices[i - 1] > 0
                else 0.0
                for i in range(1, len(prices))
            ]

            # Use market_id as identifier (or market_id + outcome_id if needed)
            identifier = f"{market_id}_{outcome_id}"
            returns_dict[identifier] = returns

        # Align series to same length (pad with NaN)
        if not returns_dict:
            return pd.DataFrame()

        max_len = max(len(r) for r in returns_dict.values())
        aligned_returns = {
            k: r + [np.nan] * (max_len - len(r)) for k, r in returns_dict.items()
        }

        return pd.DataFrame(aligned_returns)

    def _calculate_correlation_matrix(
        self, price_data: dict[tuple[str, str], list[float]]
    ) -> np.ndarray:
        """Calculate correlation matrix.

        Args:
            price_data: Dictionary of price series.

        Returns:
            Correlation matrix.
        """
        returns_df = self._calculate_returns(price_data)

        if returns_df.empty:
            return np.array([])

        # Calculate Pearson correlation
        correlation_matrix = returns_df.corr().values

        return correlation_matrix

    def _extract_correlations(self, correlation_matrix: np.ndarray) -> list[float]:
        """Extract unique correlation values (upper triangle).

        Args:
            correlation_matrix: Correlation matrix.

        Returns:
            List of correlation values.
        """
        if correlation_matrix.size == 0:
            return []

        # Get upper triangle (excluding diagonal)
        mask = np.triu(np.ones_like(correlation_matrix, dtype=bool), k=1)
        correlations = correlation_matrix[mask]

        # Filter out NaN values
        return [float(c) for c in correlations if not np.isnan(c)]

    def _find_correlation_clusters(
        self,
        correlation_matrix: np.ndarray,
        price_data: dict[tuple[str, str], list[float]],
        threshold: float = 0.6,
    ) -> list[dict[str, Any]]:
        """Find groups of highly correlated markets.

        Args:
            correlation_matrix: Correlation matrix.
            price_data: Original price data dictionary.
            threshold: Correlation threshold for clustering.

        Returns:
            List of correlation clusters.
        """
        if correlation_matrix.size == 0:
            return []

        identifiers = list(price_data.keys())
        clusters: list[dict[str, Any]] = []

        # Simple clustering: find groups with high average correlation
        visited = set()

        for i, id1 in enumerate(identifiers):
            if i in visited:
                continue

            cluster = [id1]
            correlations_in_cluster = []

            for j, id2 in enumerate(identifiers):
                if i == j or j in visited:
                    continue

                corr = correlation_matrix[i, j]
                if not np.isnan(corr) and corr >= threshold:
                    cluster.append(id2)
                    correlations_in_cluster.append(float(corr))
                    visited.add(j)

            if len(cluster) > 1:
                avg_correlation = (
                    sum(correlations_in_cluster) / len(correlations_in_cluster)
                    if correlations_in_cluster
                    else 0.0
                )
                clusters.append({
                    "markets": [f"{m[0]}_{m[1]}" for m in cluster],
                    "avg_correlation": round(avg_correlation, 4),
                    "size": len(cluster),
                })
                visited.add(i)

        return clusters

    def _get_highly_correlated_pairs(
        self,
        correlation_matrix: np.ndarray,
        price_data: dict[tuple[str, str], list[float]],
        threshold: float = 0.7,
    ) -> list[dict[str, Any]]:
        """Get pairs of highly correlated markets.

        Args:
            correlation_matrix: Correlation matrix.
            price_data: Original price data dictionary.
            threshold: Correlation threshold.

        Returns:
            List of highly correlated pairs.
        """
        if correlation_matrix.size == 0:
            return []

        identifiers = list(price_data.keys())
        pairs = []

        for i in range(len(identifiers)):
            for j in range(i + 1, len(identifiers)):
                corr = correlation_matrix[i, j]
                if not np.isnan(corr) and abs(corr) >= threshold:
                    pairs.append({
                        "market_1": f"{identifiers[i][0]}_{identifiers[i][1]}",
                        "market_2": f"{identifiers[j][0]}_{identifiers[j][1]}",
                        "correlation": round(float(corr), 4),
                    })

        # Sort by absolute correlation
        pairs.sort(key=lambda x: abs(x["correlation"]), reverse=True)

        return pairs[:20]  # Return top 20

    def _analyze_return_distribution(
        self, returns_df: pd.DataFrame
    ) -> dict[str, Any]:
        """Analyze return distribution characteristics.

        Args:
            returns_df: DataFrame with returns.

        Returns:
            Distribution analysis results.
        """
        if returns_df.empty:
            return {}

        # Flatten all returns
        all_returns = returns_df.values.flatten()
        all_returns = all_returns[~np.isnan(all_returns)]

        if len(all_returns) == 0:
            return {}

        # Basic statistics
        mean_return = float(np.mean(all_returns))
        std_return = float(np.std(all_returns))
        skewness = float(stats.skew(all_returns))
        kurtosis = float(stats.kurtosis(all_returns))

        # Normality test (Shapiro-Wilk on sample if not too large)
        sample_size = min(5000, len(all_returns))
        sample = np.random.choice(all_returns, size=sample_size, replace=False)
        shapiro_stat, shapiro_p = stats.shapiro(sample)

        return {
            "mean": round(mean_return, 6),
            "std": round(std_return, 6),
            "skewness": round(skewness, 4),
            "kurtosis": round(kurtosis, 4),
            "normality_test": {
                "shapiro_wilk_stat": round(float(shapiro_stat), 4),
                "shapiro_wilk_p": round(float(shapiro_p), 4),
                "is_normal": shapiro_p > 0.05,
            },
        }

    def _analyze_volatility_distribution(
        self, returns_df: pd.DataFrame
    ) -> dict[str, Any]:
        """Analyze volatility distribution.

        Args:
            returns_df: DataFrame with returns.

        Returns:
            Volatility analysis results.
        """
        if returns_df.empty:
            return {}

        # Calculate rolling volatility (std of returns) for each market
        volatilities = []
        for col in returns_df.columns:
            returns = returns_df[col].dropna()
            if len(returns) > 0:
                vol = float(returns.std())
                volatilities.append(vol)

        if not volatilities:
            return {}

        return {
            "mean_volatility": round(float(np.mean(volatilities)), 6),
            "median_volatility": round(float(np.median(volatilities)), 6),
            "std_volatility": round(float(np.std(volatilities)), 6),
        }
