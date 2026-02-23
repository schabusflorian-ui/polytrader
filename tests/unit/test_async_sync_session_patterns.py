"""
Regression tests for M-021: Async/sync session mixing.

Ensures no code uses async with on sync session context managers, which causes:
  TypeError: 'contextmanager' object does not support the asynchronous context manager protocol

Correct: async with db.async_session() or with db.session()
Wrong:   async with db.session() or async with self.database.session()
"""

from pathlib import Path

import pytest


# Forbidden pattern: "async with" followed by something ending in ".session()" (not ".async_session()")
def _line_has_async_with_sync_session(line: str) -> bool:
    stripped = line.strip()
    if "async with" not in stripped:
        return False
    # Must contain .session() but NOT .async_session()
    if ".async_session()" in stripped:
        return False
    if ".session()" in stripped:
        return True
    return False


def _py_files_to_scan() -> list[Path]:
    root = Path(__file__).resolve().parent.parent.parent
    files = []
    for base in ("src/polytrader", "scripts", "examples"):
        base_path = root / base
        if not base_path.is_dir():
            continue
        for path in base_path.rglob("*.py"):
            if "__pycache__" in str(path) or ".venv" in str(path):
                continue
            # Exclude archived/deprecated scripts (M-021 scope: active code + dev scripts)
            if "archive" in path.parts or "deprecated" in path.parts:
                continue
            files.append(path)
    return files


@pytest.mark.unit
def test_no_async_with_sync_session_in_codebase():
    """No file must use 'async with ... .session()' (use .async_session() or sync 'with')."""
    root = Path(__file__).resolve().parent.parent.parent
    violations = []
    for path in _py_files_to_scan():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            if _line_has_async_with_sync_session(line):
                rel = path.relative_to(root)
                violations.append(f"{rel}:{i}: {line.strip()}")
    assert not violations, (
        "Found async with sync .session() (use .async_session() or sync 'with .session()'):\n"
        + "\n".join(violations)
    )


@pytest.mark.unit
def test_no_get_session_on_database():
    """No code must call database.get_session() (method does not exist; use .session() or .async_session())."""
    root = Path(__file__).resolve().parent.parent.parent
    violations = []
    for path in _py_files_to_scan():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            if ".get_session()" in line and "async def get_session" not in line and "def get_session" not in line:
                # Allow local function definitions like "async def get_session():"
                rel = path.relative_to(root)
                violations.append(f"{rel}:{i}: {line.strip()}")
    assert not violations, (
        "Found database.get_session() calls (use .session() or .async_session()):\n"
        + "\n".join(violations)
    )
