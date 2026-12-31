"""Volume control via Windows media keys (works without pycaw)."""
try:
    import pyautogui
    _HAS = True
except Exception:
    _HAS = False

def volume_up(steps: int = 5) -> str:
    if not _HAS: return "pyautogui missing."
    for _ in range(steps):
        pyautogui.press("volumeup")
    return "Volume up, sir."

def volume_down(steps: int = 5) -> str:
    if not _HAS: return "pyautogui missing."
    for _ in range(steps):
        pyautogui.press("volumedown")
    return "Volume down, sir."

def volume_mute() -> str:
    if not _HAS: return "pyautogui missing."
    pyautogui.press("volumemute")
    return "Mute toggled, sir."
