"""FastAPI web application for PolyTrader dashboard."""

import json
from decimal import Decimal
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

from polytrader import __version__


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="PolyTrader",
        version=__version__,
        description="Prediction Market Trading Platform",
    )

    # Setup templates
    template_dir = Path(__file__).parent / "templates"
    template_dir.mkdir(exist_ok=True)
    templates = Jinja2Templates(directory=str(template_dir))

    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request) -> HTMLResponse:
        """Main dashboard page."""
        return templates.TemplateResponse(
            "dashboard.html",
            {"request": request, "version": __version__},
        )

    @app.get("/api/markets")
    async def get_markets(
        limit: int = 20,
        closed: bool = False,
        active: bool = True,
    ) -> list[dict[str, Any]]:
        """Get markets from Polymarket Gamma API."""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://gamma-api.polymarket.com/markets",
                params={
                    "limit": limit,
                    "closed": str(closed).lower(),
                    "active": str(active).lower(),
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            markets = resp.json()

        # Transform for frontend
        result = []
        for m in markets:
            token_ids = json.loads(m.get("clobTokenIds", "[]"))
            result.append({
                "id": m.get("id"),
                "question": m.get("question", "Unknown"),
                "slug": m.get("slug"),
                "category": m.get("category"),
                "endDate": m.get("endDate"),
                "volume24hr": m.get("volume24hr", 0),
                "volumeTotal": m.get("volumeNum", 0),
                "liquidity": m.get("liquidityNum", 0),
                "spread": m.get("spread", 0),
                "bestBid": m.get("bestBid"),
                "bestAsk": m.get("bestAsk"),
                "lastPrice": m.get("lastTradePrice"),
                "yesTokenId": token_ids[0] if token_ids else None,
                "noTokenId": token_ids[1] if len(token_ids) > 1 else None,
                "outcomes": json.loads(m.get("outcomes", "[]")),
                "outcomePrices": json.loads(m.get("outcomePrices", "[]")),
                "image": m.get("image"),
            })
        return result

    @app.get("/api/orderbook/{token_id}")
    async def get_orderbook(token_id: str) -> dict[str, Any]:
        """Get orderbook for a token from CLOB API."""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://clob.polymarket.com/book",
                params={"token_id": token_id},
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()

    @app.get("/api/price/{token_id}")
    async def get_price(token_id: str, side: str = "buy") -> dict[str, Any]:
        """Get price for a token."""
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://clob.polymarket.com/price",
                params={"token_id": token_id, "side": side},
                timeout=30.0,
            )
            resp.raise_for_status()
            return resp.json()

    @app.get("/api/status")
    async def get_status() -> dict[str, Any]:
        """Get system status."""
        return {
            "version": __version__,
            "status": "running",
            "exchanges": ["polymarket", "paper"],
            "strategies": ["momentum", "mean_reversion"],
        }

    return app


# Create app instance for uvicorn
app = create_app()
