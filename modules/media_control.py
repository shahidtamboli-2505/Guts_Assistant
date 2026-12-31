try:
    import pyautogui
    _HAS = True
except Exception:
    _HAS = False

def pause_play() -> str:
    if not _HAS: return "pyautogui missing."
    pyautogui.press("playpause"); return "Done, sir."

def next_track() -> str:
    if not _HAS: return "pyautogui missing."
    pyautogui.press("nexttrack"); return "Next track, sir."

def prev_track() -> str:
    if not _HAS: return "pyautogui missing."
    pyautogui.press("prevtrack"); return "Previous track, sir."
