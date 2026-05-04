from core.voice import speak
from core.listen import get_input

import modules.calculator as calculator
import modules.time_date as time_date
import modules.weather as weather
import modules.location as location
import modules.news as news
import modules.reminder as reminder
import modules.search as search
import modules.entertainment as entertainment
import modules.ai_chat as ai_chat

import modules.windows_control as windows_control
import modules.volume_control as volume_control

import modules.app_manager as app_manager
import modules.media_control as media_control
import modules.web_search as web_search

try:
    import modules.brightness_control as brightness_control
    BRIGHTNESS_AVAILABLE = True
except Exception:
    BRIGHTNESS_AVAILABLE = False

import json, os, re

history_file = "command_history.json"

def load_history():
    if os.path.exists(history_file):
        try:
            with open(history_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def log_command(command):
    history.append(command)
    with open(history_file, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

history = load_history()
mode = "voice"

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())

def _has_any(cmd: str, kws) -> bool:
    return any(k in cmd for k in kws)

def _extract_after(cmd: str, key: str) -> str:
    cmd = _norm(cmd)
    if key not in cmd:
        return ""
    return cmd.split(key, 1)[1].strip()

def _extract_city(cmd: str) -> str:
    cmd = _norm(cmd)
    if " in " in cmd:
        return cmd.split(" in ", 1)[1].strip()
    return ""

def _extract_song(cmd: str) -> str:
    cmd = _norm(cmd)
    if "play" not in cmd:
        return ""
    song = cmd.split("play", 1)[1].strip()
    return song.replace("song", "").strip()

EXIT_KWS = ("exit", "stop app", "quit", "bye", "goodbye", "shutdown")

def main():
    global mode
    speak("Hello Shahid! I'm Guts. I'm active now. Tell me a command.")
    reminder.init_reminders()

    try:
        while True:
            reminder.check_reminders()
            command = _norm(get_input(mode=mode))
            if not command:
                continue

            # Exit
            if _has_any(command, EXIT_KWS):
                speak("Goodbye!")
                log_command(command)
                break

            # Mode switch
            if command in ("text", "text mode"):
                mode = "text"
                speak("Text mode on.")
                log_command(command)
                continue
            if command in ("voice", "voice mode"):
                mode = "voice"
                speak("Voice mode on.")
                log_command(command)
                continue

            # Time / Date
            if _has_any(command, ("time", "timing", "clock")):
                speak(f"The time is {time_date.get_time()}")
                log_command(command)
                continue
            if "date" in command:
                speak(f"Today's date is {time_date.get_date()}")
                log_command(command)
                continue

            # Weather
            if _has_any(command, ("weather", "temperature", "temp", "mausam")):
                city = _extract_city(command)
                if not city:
                    speak("Which city?")
                    city = _norm(get_input(mode))
                if city:
                    speak(weather.get_weather(city))
                else:
                    speak("City not received.")
                log_command(command)
                continue

            # News
            if "news" in command or "headlines" in command:
                news.get_news()
                log_command(command)
                continue

            # Location
            if "location" in command or "where am i" in command:
                speak(location.get_location())
                log_command(command)
                continue

            # Reminder intent (also handles user saying just "reminder")
            if "remind" in command or command == "reminder":
                if "remind me" in command:
                    speak("What should I remind you about?")
                    task = get_input(mode)
                else:
                    speak("What should I remind you about?")
                    task = get_input(mode)

                speak("In how many minutes?")
                try:
                    minutes = int(_norm(get_input(mode)))
                    reminder.set_reminder(task, minutes * 60)
                except Exception:
                    speak("Please provide a valid number.")
                log_command(command)
                continue

            # Calculator intent (even if user says "calculator" only)
            if "calculate" in command or "calculation" in command or "calc" in command or command == "calculator":
                calculator.handle_calculation(mode)
                log_command(command)
                continue

            # If expression like "2 + 5" directly -> calculator
            if re.search(r"\d+\s*[\+\-\*\/]\s*\d+", command):
                calculator.calculate_from_text(command)
                log_command(command)
                continue

            # Joke
            if "joke" in command:
                speak(entertainment.tell_joke())
                log_command(command)
                continue

            # Volume
            if _has_any(command, ("volume up", "increase volume", "louder")):
                volume_control.volume_up()
                log_command(command)
                continue
            if _has_any(command, ("volume down", "decrease volume", "lower volume", "softer")):
                volume_control.volume_down()
                log_command(command)
                continue
            if "mute" in command or "unmute" in command:
                volume_control.volume_mute()
                log_command(command)
                continue

            # Brightness
            if "brightness" in command:
                if not BRIGHTNESS_AVAILABLE:
                    speak("Brightness module missing.")
                    log_command(command)
                    continue
                nums = re.findall(r"\d+", command)
                if "up" in command or "increase" in command:
                    brightness_control.brightness_up()
                elif "down" in command or "decrease" in command:
                    brightness_control.brightness_down()
                elif nums:
                    brightness_control.set_brightness(int(nums[0]))
                else:
                    speak("Say brightness 50, brightness up, or brightness down.")
                log_command(command)
                continue

            # Media controls
            if "pause" in command or "resume" in command or "play pause" in command:
                media_control.pause_play()
                log_command(command)
                continue
            if "next" in command or "skip" in command:
                media_control.next_track()
                log_command(command)
                continue
            if "previous" in command or "back song" in command:
                media_control.prev_track()
                log_command(command)
                continue

            # Close apps
            if command.startswith("close "):
                name = _extract_after(command, "close")
                app_manager.close_app(name)
                log_command(command)
                continue

            # Open apps/websites
            if command.startswith("open ") or command.startswith("start ") or command.startswith("launch "):
                target = command.split(" ", 1)[1].strip()
                windows_control.open_anything(target)
                log_command(command)
                continue

            # Open + search (e.g., "open chrome and search youtube")
            if "search" in command and ("open chrome" in command or "open browser" in command):
                # try to extract after "search"
                q = _extract_after(command, "search")
                windows_control.open_anything("chrome")
                web_search.search_in_browser(q)
                log_command(command)
                continue

            # Play song
            if command.startswith("play") or ("open youtube" in command and "play" in command):
                song = _extract_song(command)
                if not song:
                    speak("Which song?")
                    song = _norm(get_input(mode))
                if song:
                    entertainment.play_song(f"play {song} song")
                else:
                    speak("Song name not received.")
                log_command(command)
                continue

            # Chat mode
            if "chat" in command or "talk" in command:
                speak("Chat mode on. Say stop to exit.")
                while True:
                    user = _norm(get_input(mode))
                    if user in ("stop", "exit", "quit"):
                        speak("Chat ended.")
                        break
                    if user:
                        speak(ai_chat.respond(user))
                log_command(command)
                continue

            # Fallback search
            speak("Searching...")
            search.detailed_search(command)
            log_command(command)

    except KeyboardInterrupt:
        speak("Stopped. Goodbye!")

if __name__ == "__main__":
    main()
