"""Shared test setup: import from the project root, keep real user data untouched."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def temp_data(tmp_path, monkeypatch):
    """Point memory, history and reminders at a temp folder for every test."""
    from modules import memory, reminder
    monkeypatch.setattr(memory, "MEMORY_FILE", tmp_path / "memory.json")
    monkeypatch.setattr(memory, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(reminder, "REMINDERS_FILE", tmp_path / "reminders.json")
    monkeypatch.setattr(reminder, "_reminders", [])
    yield tmp_path


@pytest.fixture(autouse=True)
def clear_pending(monkeypatch):
    from modules import intent_router
    monkeypatch.setattr(intent_router, "_met", False)       # every test meets Guts for the first time
    intent_router._pending.clear()
    intent_router._followups.clear()
    yield
    intent_router._pending.clear()
    intent_router._followups.clear()


@pytest.fixture(autouse=True)
def offline_search(monkeypatch):
    from modules import web_search
    monkeypatch.setattr(web_search, "_HAS_DDG", False)
    monkeypatch.setattr(web_search, "_HAS_WIKI", False)
