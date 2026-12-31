"""
Guts: console / voice-only mode (no web UI).
Run: python guts_console.py

With the wake-word model installed, just say "wake up Guts" and talk.
Without it, Guts falls back to push-to-talk: it listens for one command at a time.
Say or type 'text mode' / 'voice mode' to switch (fallback mode only).
"""
import time

from core.speech_turn import Capture
from core import cursor
from core import voice, wake
from core.listen import get_input
from core.llm import backend_name
from modules.intent_router import route
from modules import reminder
from config import GUTS_WAKE, GUTS_WAKE_PHRASES


def _handle(cmd: str, session: str, spoken: bool) -> dict:
    result = route(cmd, session=session, spoken=spoken)
    if result.get("reply"):
        voice.speak(result["reply"], force=True)
    if result.get("confirm"):
        print("  (say yes or no)")
    for f in result.get("files", []) + result.get("images", []):
        print(f"  File: {f}")
    return result


def _fire_reminders():
    for task in reminder.check_reminders():
        voice.speak(f"Reminder: {task}", force=True)


def show_draft(draft):
    if draft["text"]:
        print("Draft:", draft["text"])
        print("Local transcript. Say start over and retry." if draft.get("local")
              else "Keep talking or say Guts, go ahead.")


def run_wake_mode():
    listener = wake.WakeListener(on_command=lambda text: _handle(text, "voice", True))
    listener.capture = Capture(show_draft)
    listener.start()
    print(f"Say '{GUTS_WAKE_PHRASES[0]}' and talk. Ctrl+C to quit.")
    while listener.is_alive():
        _fire_reminders()
        time.sleep(2)
    print("[wake] Listener stopped, switching to push-to-talk.")
    run_turn_mode()


def run_turn_mode():
    mode = "voice"
    capture = Capture(show_draft)
    while True:
        _fire_reminders()
        cmd = get_input(mode)
        if not cmd:
            continue
        low = cmd.lower().strip()
        if low in ("text", "text mode"):
            capture.reset()
            mode = "text"; voice.speak("Text mode on.", force=True); continue
        if low in ("voice", "voice mode"):
            mode = "voice"; voice.speak("Voice mode on.", force=True); continue
        if mode == "voice":
            event, cmd = capture.accept(cmd)
            if event == "stop":
                break
            if event != "commit":
                continue
        result = _handle(cmd, "console", mode == "voice")
        capture.review = bool(result.get("confirm"))
        if result.get("action") == "exit":
            break


def main():
    print(f"Brain: {backend_name()}")
    voice.speak("Assalam walaikum, sir. Guts is online.", force=True)
    reminder.init_reminders()
    try:
        status = wake.status() if GUTS_WAKE else "disabled"
        if status == "ready":
            run_wake_mode()
        else:
            print(f"[wake] Wake word off ({status}). Push-to-talk mode.")
            run_turn_mode()
    except KeyboardInterrupt:
        voice.speak("Guts offline.", force=True)
        voice.wait_idle(10)


if __name__ == "__main__":
    cursor.enable()
    main()
