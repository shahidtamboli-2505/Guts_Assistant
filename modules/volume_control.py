import pyautogui
from core.voice import speak

def volume_up(steps: int = 8):
    steps = max(1, int(steps))
    for _ in range(steps):
        pyautogui.press("volumeup")
    speak("Volume increased.")

def volume_down(steps: int = 8):
    steps = max(1, int(steps))
    for _ in range(steps):
        pyautogui.press("volumedown")
    speak("Volume decreased.")

def volume_mute():
    pyautogui.press("volumemute")
    speak("Mute toggled.")
