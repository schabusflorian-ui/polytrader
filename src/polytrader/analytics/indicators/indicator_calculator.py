"""
Technical indicator calculator and storage service.

Pre-calculates and stores technical indicators for efficient backtesting.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

import pandas as pd
import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


class IndicatorCalculator:
    """Calculate and store technical indicators."""
    
    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize calculator.
        
        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
    
    def calculate_all_indicators(
        self,
        ohlcv_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """Calculate all technical indicators for an OHLCV DataFrame.
        
        Args:
            ohlcv_df: DataFrame with columns: open, high, low, close, volume
                      and a datetime index.
                      
        Returns:
            DataFrame with all indicator columns added.
        """
        df = ohlcv_df.copy()
        
        # Ensure we have enough data
        if len(df) < 200:
            logger.warning("insufficient_data_for_indicators", rows=len(df))
        
        # Price columns
        close = df['close']
        high = df['high']
        low = df['low']
        volume = df['volume'] if 'volume' in df.columns else pd.Series(0, index=df.index)
        
        # =====================================================================
        # MOMENTUM INDICATORS
        # =====================================================================
        
        # RSI (Relative Strength Index)
        df['rsi_14'] = self._calculate_rsi(close, 14)
        df['rsi_7'] = self._calculate_rsi(close, 7)
        
        # MACD
        ema_12 = close.ewm(span=12, adjust=False).mean()
        ema_26 = close.ewm(span=26, adjust=False).mean()
        df['macd'] = ema_12 - ema_26
        df['macd_signal'] = df['macd'].ewm(span=9, adjust=False).mean()
        df['macd_histogram'] = df['macd'] - df['macd_signal']
        
        # Stochastic
        stoch_k, stoch_d = self._calculate_stochastic(high, low, close, 14, 3)
        df['stoch_k'] = stoch_k
        df['stoch_d'] = stoch_d
        
        # =====================================================================
        # TREND INDICATORS
        # =====================================================================
        
        # Simple Moving Averages
        df['sma_20'] = close.rolling(window=20, min_periods=1).mean()
        df['sma_50'] = close.rolling(window=50, min_periods=1).mean()
        df['sma_200'] = close.rolling(window=200, min_periods=1).mean()
        
        # Exponential Moving Averages
        df['ema_12'] = ema_12
        df['ema_26'] = ema_26
        df['ema_50'] = close.ewm(span=50, adjust=False).mean()
        
        # ADX (Average Directional Index)
        adx, plus_di, minus_di = self._calculate_adx(high, low, close, 14)
        df['adx_14'] = adx
        df['plus_di'] = plus_di
        df['minus_di'] = minus_di
        
        # =====================================================================
        # VOLATILITY INDICATORS
        # =====================================================================
        
        # Bollinger Bands
        bb_middle = close.rolling(window=20, min_periods=1).mean()
        bb_std = close.rolling(window=20, min_periods=1).std()
        df['bollinger_middle'] = bb_middle
        df['bollinger_upper'] = bb_middle + (bb_std * 2)
        df['bollinger_lower'] = bb_middle - (bb_std * 2)
        df['bollinger_width'] = (df['bollinger_upper'] - df['bollinger_lower']) / bb_middle
        
        # ATR (Average True Range)
        df['atr_14'] = self._calculate_atr(high, low, close, 14)
        df['atr_7'] = self._calculate_atr(high, low, close, 7)
        
        # Realized Volatility
        returns = close.pct_change()
        df['volatility_20'] = returns.rolling(window=20, min_periods=1).std() * np.sqrt(252)
        
        # =====================================================================
        # VOLUME INDICATORS
        # =====================================================================
        
        # On-Balance Volume (OBV)
        df['obv'] = self._calculate_obv(close, volume)
        
        # Volume SMA
        df['volume_sma_20'] = volume.rolling(window=20, min_periods=1).mean()
        df['volume_ratio'] = volume / df['volume_sma_20'].replace(0, np.nan)
        
        # VWAP (simplified daily)
        typical_price = (high + low + close) / 3
        df['vwap'] = (typical_price * volume).cumsum() / volume.cumsum().replace(0, np.nan)
        
        # =====================================================================
        # PRICE ACTION
        # =====================================================================
        
        df['price_change_pct'] = close.pct_change()
        df['high_low_range'] = (high - low) / close
        df['close_position'] = (close - low) / (high - low).replace(0, np.nan)
        
        return df
    
    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calculate RSI."""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period, min_periods=1).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period, min_periods=1).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    def _calculate_stochastic(
        self,
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        k_period: int = 14,
        d_period: int = 3,
    ) -> tuple[pd.Series, pd.Series]:
        """Calculate Stochastic %K and %D."""
        lowest_low = low.rolling(window=k_period, min_periods=1).min()
        highest_high = high.rolling(window=k_period, min_periods=1).max()
        
        stoch_k = 100 * (close - lowest_low) / (highest_high - lowest_low).replace(0, np.nan)
        stoch_d = stoch_k.rolling(window=d_period, min_periods=1).mean()
        
        return stoch_k, stoch_d
    
    def _calculate_adx(
        self,
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        period: int = 14,
    ) -> tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate ADX, +DI, and -DI."""
        # True Range
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(window=period, min_periods=1).mean()
        
        # Directional Movement
        plus_dm = high.diff()
        minus_dm = -low.diff()
        
        plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
        minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)
        
        # Smoothed DM
        plus_dm_smooth = plus_dm.rolling(window=period, min_periods=1).mean()
        minus_dm_smooth = minus_dm.rolling(window=period, min_periods=1).mean()
        
        # DI
        plus_di = 100 * plus_dm_smooth / atr.replace(0, np.nan)
        minus_di = 100 * minus_dm_smooth / atr.replace(0, np.nan)
        
        # DX and ADX
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
        adx = dx.rolling(window=period, min_periods=1).mean()
        
        return adx, plus_di, minus_di
    
    def _calculate_atr(
        self,
        high: pd.Series,
        low: pd.Series,
        close: pd.Series,
        period: int = 14,
    ) -> pd.Series:
        """Calculate Average True Range."""
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=period, min_periods=1).mean()
    
    def _calculate_obv(self, close: pd.Series, volume: pd.Series) -> pd.Series:
        """Calculate On-Balance Volume."""
        direction = np.sign(close.diff())
        obv = (direction * volume).cumsum()
        return obv
    
    def store_indicators(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: str,
        indicators_df: pd.DataFrame,
    ) -> int:
        """Store calculated indicators to database.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Timeframe string (e.g., '1h').
            indicators_df: DataFrame with indicator columns and datetime index.
            
        Returns:
            Number of rows inserted.
        """
        from sqlalchemy import text
        
        if indicators_df.empty:
            return 0
        
        # Map column names to database columns
        column_mapping = {
            'rsi_14': 'rsi_14',
            'rsi_7': 'rsi_7',
            'macd': 'macd',
            'macd_signal': 'macd_signal',
            'macd_histogram': 'macd_histogram',
            'stoch_k': 'stoch_k',
            'stoch_d': 'stoch_d',
            'sma_20': 'sma_20',
            'sma_50': 'sma_50',
            'sma_200': 'sma_200',
            'ema_12': 'ema_12',
            'ema_26': 'ema_26',
            'ema_50': 'ema_50',
            'adx_14': 'adx_14',
            'plus_di': 'plus_di',
            'minus_di': 'minus_di',
            'bollinger_upper': 'bollinger_upper',
            'bollinger_middle': 'bollinger_middle',
            'bollinger_lower': 'bollinger_lower',
            'bollinger_width': 'bollinger_width',
            'atr_14': 'atr_14',
            'atr_7': 'atr_7',
            'volatility_20': 'volatility_20',
            'obv': 'obv',
            'volume_sma_20': 'volume_sma_20',
            'volume_ratio': 'volume_ratio',
            'vwap': 'vwap',
            'price_change_pct': 'price_change_pct',
            'high_low_range': 'high_low_range',
            'close_position': 'close_position',
        }
        
        # Prepare data for insertion
        rows = []
        for timestamp, row in indicators_df.iterrows():
            indicator_row = {
                'market_id': market_id,
                'outcome_id': outcome_id,
                'timeframe': timeframe,
                'timestamp': timestamp,
            }
            
            for df_col, db_col in column_mapping.items():
                if df_col in row.index:
                    value = row[df_col]
                    # Convert to float, handling NaN
                    if pd.notna(value):
                        indicator_row[db_col] = float(value)
                    else:
                        indicator_row[db_col] = None
            
            rows.append(indicator_row)
        
        if not rows:
            return 0
        
        with self.database.session() as session:
            # Use PostgreSQL upsert
            from sqlalchemy.dialects.postgresql import insert
            from polytrader.data.storage.models import Base
            
            # Build the INSERT statement dynamically based on available columns
            columns = list(rows[0].keys())
            
            # Raw SQL for upsert
            placeholders = ', '.join([f":{col}" for col in columns])
            columns_str = ', '.join(columns)
            
            update_cols = [c for c in columns if c not in ('market_id', 'outcome_id', 'timeframe', 'timestamp')]
            update_str = ', '.join([f"{c} = EXCLUDED.{c}" for c in update_cols])
            
            sql = f"""
                INSERT INTO indicator_values ({columns_str})
                VALUES ({placeholders})
                ON CONFLICT (market_id, outcome_id, timeframe, timestamp)
                DO UPDATE SET {update_str}
            """
            
            for row in rows:
                session.execute(text(sql), row)
            
            session.commit()
        
        logger.info(
            "indicators_stored",
            market_id=market_id[:16],
            outcome_id=outcome_id[:16],
            timeframe=timeframe,
            rows=len(rows),
        )
        
        return len(rows)
    
    def calculate_and_store_for_market(
        self,
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
        bars: list[OHLCVBar],
    ) -> int:
        """Calculate indicators from OHLCV bars and store them.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Timeframe.
            bars: List of OHLCV bars.
            
        Returns:
            Number of indicator rows stored.
        """
        if not bars:
            return 0
        
        # Convert bars to DataFrame
        data = []
        for bar in bars:
            data.append({
                'timestamp': bar.timestamp,
                'open': float(bar.open),
                'high': float(bar.high),
                'low': float(bar.low),
                'close': float(bar.close),
                'volume': float(bar.volume),
            })
        
        df = pd.DataFrame(data)
        df = df.set_index('timestamp').sort_index()
        
        # Calculate all indicators
        indicators_df = self.calculate_all_indicators(df)
        
        # Store to database
        return self.store_indicators(
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=timeframe.value,
            indicators_df=indicators_df,
        )
