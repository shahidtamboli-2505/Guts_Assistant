import subprocess
from core.voice import speak

def set_brightness(percent: int):
    try:
        p = max(0, min(100, int(percent)))
        cmd = (
            "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
            f".WmiSetBrightness(1,{p})"
        )
        subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True)
        speak(f"Brightness set to {p} percent.")
    except Exception:
        speak("I couldn't change brightness.")

def brightness_up(step: int = 10):
    set_brightness(70)

def brightness_down(step: int = 10):
    set_brightness(30)
