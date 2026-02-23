"""One-off patch: add canonicalize logic to market_repository.py. Run from repo root."""
import re

PATH = "src/polytrader/data/storage/repositories/market_repository.py"

TABLES_LIST = '''
    _TABLES_WITH_MARKET_ID_FK: list[tuple[str, str]] = [
        ("outcomes", "market_id"),
        ("orderbook_snapshots", "market_id"),
        ("ohlcv_bars", "market_id"),
        ("orders", "market_id"),
        ("positions", "market_id"),
        ("trades", "market_id"),
        ("signals", "market_id"),
        ("strategy_results", "market_id"),
        ("strategy_executions", "market_id"),
        ("kelly_bet_sizing_history", "market_id"),
        ("market_metrics", "market_id"),
        ("unified_signals", "market_id"),
        ("news_events", "market_id"),
        ("social_sentiment", "market_id"),
        ("cross_platform_prices", "polymarket_market_id"),
        ("market_intelligence", "market_id"),
        ("trading_opportunities", "market_id"),
        ("risk_controls", "market_id"),
        ("trader_market_activity", "market_id"),
        ("market_success_metrics", "market_id"),
        ("market_flow_metrics", "market_id"),
        ("cross_market_correlations", "market_id_1"),
        ("cross_market_correlations", "market_id_2"),
        ("whale_alerts", "market_id"),
        ("bet_clv_tracking", "market_id"),
        ("bet_results", "market_id"),
        ("strategy_predictions", "market_id"),
        ("active_positions", "market_id"),
    ]
'''

CANONICALIZE_METHOD = '''
    def _canonicalize_market_id_to_numeric(
        self, db_market: MarketModel, market: Market
    ) -> MarketModel:
        """Change market row PK from hex (condition_id) to numeric id; update all child FKs."""
        old_id = db_market.id
        new_id = market.id
        temp_id = "_m_" + uuid.uuid4().hex

        self.session.execute(
            text("UPDATE markets SET id = :temp WHERE id = :old"),
            {"temp": temp_id, "old": old_id},
        )
        for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
            self.session.execute(
                text("UPDATE " + table_name + " SET " + column_name + " = :temp WHERE " + column_name + " = :old"),
                {"temp": temp_id, "old": old_id},
            )
        start_date = market.start_date
        end_date = market.end_date
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        resolution_date = market.resolution_date
        if end_date is not None and resolution_date is not None and resolution_date < end_date:
            resolution_date = end_date
        self.session.execute(
            text(
                "UPDATE markets SET id = :new_id, slug = :slug, question = :question, "
                "description = :description, category = :category, status = :status, "
                "market_type = :market_type, start_date = :start_date, end_date = :end_date, "
                "resolution_date = :resolution_date, resolved_outcome_id = :resolved_outcome_id, "
                "volume_total = :volume_total, volume_24h = :volume_24h, liquidity = :liquidity, "
                "condition_id = :condition_id, updated_at = :updated_at WHERE id = :temp"
            ),
            {
                "new_id": new_id,
                "slug": market.slug or "",
                "question": market.question,
                "description": market.description or "",
                "category": market.category or "",
                "status": market.status.value,
                "market_type": market.market_type.value if market.market_type else None,
                "start_date": start_date,
                "end_date": end_date,
                "resolution_date": resolution_date,
                "resolved_outcome_id": market.resolved_outcome_id,
                "volume_total": market.volume_total,
                "volume_24h": market.volume_24h,
                "liquidity": market.liquidity,
                "condition_id": old_id,
                "updated_at": datetime.utcnow(),
                "temp": temp_id,
            },
        )
        for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
            self.session.execute(
                text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :temp"),
                {"new_id": new_id, "temp": temp_id},
            )
        self.session.flush()
        logger.info(
            "market_id_canonicalized_to_numeric",
            slug=market.slug,
            old_id=old_id,
            new_id=new_id,
        )
        result = self.get(new_id)
        return result if result is not None else db_market
'''


def main():
    with open(PATH) as f:
        content = f.read()

    if "_canonicalize_market_id_to_numeric" in content:
        print("Already patched")
        return

    # Insert class attribute and method before "def list_open"
    marker = "        return db_market\n\n    def list_open(self, category: Optional[str] = None"
    if marker not in content:
        print("Marker not found")
        return
    content = content.replace(
        marker,
        "        return db_market\n" + TABLES_LIST + "\n" + CANONICALIZE_METHOD + "\n\n    def list_open(self, category: Optional[str] = None",
        1,
    )
    with open(PATH, "w") as f:
        f.write(content)
    print("Patch applied: _canonicalize_market_id_to_numeric and _TABLES_WITH_MARKET_ID_FK added")


if __name__ == "__main__":
    main()
