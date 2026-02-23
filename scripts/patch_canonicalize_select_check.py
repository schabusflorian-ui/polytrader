#!/usr/bin/env python3
"""Patch: use direct SELECT to check if new_id exists so merge path is taken when row exists (bypass ORM cache)."""

PATH = "src/polytrader/data/storage/repositories/market_repository.py"

OLD = """        # If numeric row already exists (e.g. same slug discovered with numeric id), merge: repoint children and delete hex row
        existing = self.get(new_id)
        if existing is not None:"""

NEW = """        # If numeric row already exists (e.g. same slug discovered with numeric id), merge: repoint children and delete hex row.
        # Use direct SELECT to bypass session identity map so we see rows from same or other transactions.
        existing_row = self.session.execute(
            text("SELECT 1 FROM markets WHERE id = :id"),
            {"id": new_id},
        ).scalar()
        if existing_row is not None:"""

def main():
    with open(PATH) as f:
        content = f.read()
    if "SELECT 1 FROM markets WHERE id = :id" in content and "existing_row" in content:
        print("Already patched")
        return
    if OLD not in content:
        print("Pattern not found")
        return
    content = content.replace(OLD, NEW, 1)
    with open(PATH, "w") as f:
        f.write(content)
    print("Patched: canonicalize uses direct SELECT for existing new_id check")

if __name__ == "__main__":
    main()
