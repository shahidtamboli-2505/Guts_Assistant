import pyautogui
from core.voice import speak

def pause_play():
    pyautogui.press("playpause")
    speak("Toggled play pause.")

def next_track():
    pyautogui.press("nexttrack")
    speak("Next.")

def prev_track():
    pyautogui.press("prevtrack")
    speak("Previous.")

def stop_media():
    # Many keyboards don't have stop; playpause twice works often
    pyautogui.press("playpause")
    speak("Stopped.")
