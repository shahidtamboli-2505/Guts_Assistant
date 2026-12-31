import time

from modules import memory, reminder


def test_remember_and_forget():
    memory.remember("Project Deadline", "20 Dec")
    assert memory.all_memory()["project deadline"]["value"] == "20 Dec"
    assert "project deadline: 20 Dec" in memory.facts_for_prompt()
    memory.forget("project deadline")
    assert memory.all_memory() == {}


def test_errors_never_go_back_to_the_llm():
    memory.push_message("user", "hi")
    memory.push_message("assistant", "LLM error (gemini): busy")
    assert memory.recent_messages() == [{"role": "user", "content": "hi"}]


def test_history_starts_with_a_user_turn():
    memory.push_message("assistant", "pehle se bola hua")
    memory.push_message("user", "hello")
    assert memory.recent_messages()[0]["role"] == "user"


def test_reminder_fires_once_when_due(monkeypatch):
    monkeypatch.setattr(reminder, "_HAS_PLYER", False)
    reminder.set_reminder("paani piyo", 1)
    assert reminder.check_reminders() == []
    reminder._reminders[0][1] = time.time() - 1      # make it due
    assert reminder.check_reminders() == ["paani piyo"]
    assert reminder.check_reminders() == []


def test_reminders_survive_a_restart():
    reminder.set_reminder("call mom", 600)
    reminder._reminders.clear()
    reminder.init_reminders()
    assert [r["task"] for r in reminder.list_reminders()] == ["call mom"]
