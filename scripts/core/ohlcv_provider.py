"""
OHLCV provider: DB-first, with on-demand fetch from Polymarket Data-API.

Used by paper trading to supply OHLCV when the DB has no bars. Fetches trades
from Data-API, builds bars, persists to DB, and returns so strategies see
real price history instead of "no_ohlcv_data".

Usage (from deploy script):
    from scripts.core.ohlcv_provider import load_ohlcv_for_market
    bars, df = load_ohlcv_for_market(market_id, outcome_id, condition_id=..., outcome_id_map=...)
"""

from __future__ import annotations

import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

import pandas as pd
import requests

from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository

DATA_API_BASE = "https://data-api.polymarket.com"
TRADES_ENDPOINT = f"{DATA_API_BASE}/trades"
RATE_LIMIT_DELAY = 0.3
MAX_TRADES_PER_REQUEST = 5000


def _fetch_trades(condition_id: str, limit: int = 5000, offset: int = 0) -> list[dict]:
    """Fetch trades for a market from Polymarket Data-API (public, no auth)."""
    params = {"market": condition_id, "limit": min(limit, 10000), "offset": offset}
    try:
        resp = requests.get(TRADES_ENDPOINT, params=params, timeout=30)
        resp.raise_for_status()
        time.sleep(RATE_LIMIT_DELAY)
        return resp.json()
    except requests.RequestException:
        return []


def _build_bars_from_trades(
    trades: list[dict],
    market_id: str,
    outcome_id_map: dict[str, str],
    timeframe: str = "1h",
) -> list[OHLCVBar]:
    """Build OHLCV bars from Data-API trade list. outcome_id_map: outcome name -> token id."""
    if not trades:
        return []

    df = pd.DataFrame(trades)
    if "timestamp" not in df.columns or "price" not in df.columns:
        return []
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
    df["price"] = df["price"].astype(float)
    df["size"] = df.get("size", 0).astype(float) if "size" in df.columns else 0.0
    if "outcome" not in df.columns:
        return []

    freq = {"1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "1d": "1D"}.get(
        timeframe, "1h"
    )
    tf_enum = {
        "1m": Timeframe.MINUTE_1,
        "5m": Timeframe.MINUTE_5,
        "15m": Timeframe.MINUTE_15,
        "1h": Timeframe.HOUR_1,
        "4h": Timeframe.HOUR_4,
        "1d": Timeframe.DAY_1,
    }.get(timeframe, Timeframe.HOUR_1)

    bars: list[OHLCVBar] = []
    for outcome_name in df["outcome"].unique():
        outcome_id = outcome_id_map.get(outcome_name)
        if not outcome_id:
            continue
        sub = df[df["outcome"] == outcome_name].copy()
        ohlcv = sub.resample(freq, on="timestamp").agg(
            {"price": ["first", "max", "min", "last"], "size": "sum"}
        )
        ohlcv.columns = ["open", "high", "low", "close", "volume"]
        ohlcv = ohlcv.dropna()
        for ts, row in ohlcv.iterrows():
            if row["open"] <= 0 or row["close"] <= 0:
                continue
            try:
                bar = OHLCVBar(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timestamp=ts.to_pydatetime().replace(tzinfo=None),
                    timeframe=tf_enum,
                    open=Decimal(str(row["open"])),
                    high=Decimal(str(row["high"])),
                    low=Decimal(str(row["low"])),
                    close=Decimal(str(row["close"])),
                    volume=Decimal(str(row["volume"])),
                )
                bars.append(bar)
            except Exception:
                pass
    return bars


def load_ohlcv_for_market(
    market_id: str,
    outcome_id: str,
    *,
    condition_id: Optional[str] = None,
    outcome_id_map: Optional[dict[str, str]] = None,
    timeframe: str = "1h",
    limit: int = 100,
    database=None,
    fetch_if_missing: bool = True,
    persist_if_fetched: bool = True,
) -> tuple[list, Optional[pd.DataFrame]]:
    """
    Load OHLCV for (market_id, outcome_id). DB first; if missing and condition_id
    + outcome_id_map provided, fetch from Data-API, build bars, optionally persist.

    Returns:
        (list of bar-like objects for ohlcv_bars, DataFrame for market_data.ohlcv)
    """
    db = database or get_database()
    tf_enum = {
        "1m": Timeframe.MINUTE_1,
        "5m": Timeframe.MINUTE_5,
        "15m": Timeframe.MINUTE_15,
        "1h": Timeframe.HOUR_1,
        "4h": Timeframe.HOUR_4,
        "1d": Timeframe.DAY_1,
    }.get(timeframe, Timeframe.HOUR_1)

    with db.session() as session:
        repo = OHLCVBarRepository(session)
        recent = repo.get_recent(
            market_id=market_id,
            outcome_id=outcome_id,
            timeframe=tf_enum,
            limit=limit,
        )
        if recent:
            rows = []
            ohlcv_bars_list = []
            for b in recent:
                ts = getattr(b, "timestamp", None) or (
                    b.get("timestamp") if isinstance(b, dict) else None
                )
                o = float(getattr(b, "open", 0) or (b.get("open", 0) if isinstance(b, dict) else 0))
                h = float(getattr(b, "high", 0) or (b.get("high", 0) if isinstance(b, dict) else 0))
                lo = float(getattr(b, "low", 0) or (b.get("low", 0) if isinstance(b, dict) else 0))
                c = float(getattr(b, "close", 0) or (b.get("close", 0) if isinstance(b, dict) else 0))
                v = float(getattr(b, "volume", 0) or (b.get("volume", 0) if isinstance(b, dict) else 0))
                if ts is not None:
                    rows.append({"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})
                    bar = type("Bar", (), {"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})()
                    ohlcv_bars_list.append(bar)
            if rows:
                df = pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
                return (ohlcv_bars_list, df)

    if not fetch_if_missing or not condition_id or not outcome_id_map:
        return ([], None)

    all_trades: list[dict] = []
    offset = 0
    while True:
        chunk = _fetch_trades(condition_id, limit=MAX_TRADES_PER_REQUEST, offset=offset)
        if not chunk:
            break
        all_trades.extend(chunk)
        if len(chunk) < MAX_TRADES_PER_REQUEST:
            break
        offset += len(chunk)

    if not all_trades:
        return ([], None)

    built = _build_bars_from_trades(all_trades, market_id, outcome_id_map, timeframe)
    if not built:
        return ([], None)

    if persist_if_fetched:
        try:
            with db.session() as session:
                repo = OHLCVBarRepository(session)
                repo.bulk_create_or_update(built)
        except Exception:
            pass

    rows = []
    ohlcv_bars_list = []
    for b in built:
        ts = b.timestamp
        o, h, lo, c, v = float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume)
        rows.append({"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})
        bar = type("Bar", (), {"timestamp": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})()
        ohlcv_bars_list.append(bar)
    df = pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
    return (ohlcv_bars_list, df)
