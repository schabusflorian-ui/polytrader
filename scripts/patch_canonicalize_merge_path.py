#!/usr/bin/env python3
"""Patch market_repository: add merge path when new_id already exists in _canonicalize_market_id_to_numeric."""

PATH = "src/polytrader/data/storage/repositories/market_repository.py"

# Block to insert after "new_id = market.id" and before "now = datetime.now(timezone.utc)"
MERGE_PATH = '''
        # If numeric row already exists (e.g. same slug discovered with numeric id), merge: repoint children and delete hex row
        existing = self.get(new_id)
        if existing is not None:
            for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
                try:
                    with self.session.begin_nested():
                        self.session.execute(
                            text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :old"),
                            {"new_id": new_id, "old": old_id},
                        )
                except ProgrammingError as e:
                    err = str(e).lower()
                    if "does not exist" in err or "undefinedtable" in err or "relation" in err:
                        logger.debug(
                            "canonicalize_merge_skip_table_missing",
                            table=table_name,
                            error=err[:200],
                        )
                    else:
                        raise
            self.session.execute(text("DELETE FROM markets WHERE id = :old"), {"old": old_id})
            self._add_alias(new_id, old_id, "condition_id")
            self.session.flush()
            logger.info(
                "market_id_canonicalized_to_numeric_merge",
                slug=market.slug,
                old_id=old_id,
                new_id=new_id,
            )
            return self.get(new_id)
'''

def main():
    with open(PATH) as f:
        content = f.read()

    # Insert merge path after "new_id = market.id" and the next line (now = ...)
    old = """        old_id = db_market.id
        new_id = market.id
        now = datetime.now(timezone.utc)"""

    new = """        old_id = db_market.id
        new_id = market.id
        # If numeric row already exists (e.g. same slug discovered with numeric id), merge: repoint children and delete hex row
        existing = self.get(new_id)
        if existing is not None:
            for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
                try:
                    with self.session.begin_nested():
                        self.session.execute(
                            text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :old"),
                            {"new_id": new_id, "old": old_id},
                        )
                except ProgrammingError as e:
                    err = str(e).lower()
                    if "does not exist" in err or "undefinedtable" in err or "relation" in err:
                        logger.debug(
                            "canonicalize_merge_skip_table_missing",
                            table=table_name,
                            error=err[:200],
                        )
                    else:
                        raise
            self.session.execute(text("DELETE FROM markets WHERE id = :old"), {"old": old_id})
            self._add_alias(new_id, old_id, "condition_id")
            self.session.flush()
            logger.info(
                "market_id_canonicalized_to_numeric_merge",
                slug=market.slug,
                old_id=old_id,
                new_id=new_id,
            )
            return self.get(new_id)
        now = datetime.now(timezone.utc)"""

    if "canonicalized_to_numeric_merge" in content:
        print("Already patched (merge path present)")
        return
    if new not in content and old in content:
        content = content.replace(old, new, 1)
        with open(PATH, "w") as f:
            f.write(content)
        print("Patched: merge path when new_id already exists added to _canonicalize_market_id_to_numeric")
    else:
        print("Pattern not found or already applied")
        if old not in content:
            print("Old block not found")

if __name__ == "__main__":
    main()
