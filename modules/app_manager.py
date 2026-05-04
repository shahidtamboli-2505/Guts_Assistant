import subprocess
from core.voice import speak

# Common process names (extend anytime)
PROCESS_MAP = {
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "edge": ["msedge.exe"],
    "youtube": ["chrome.exe", "msedge.exe"],  # youtube tab lives in browser
    "spotify": ["spotify.exe"],
    "whatsapp": ["WhatsApp.exe", "WhatsApp.exe"],  # varies
    "discord": ["Discord.exe"],
    "telegram": ["Telegram.exe"],
    "vscode": ["Code.exe"],
    "vs code": ["Code.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["CalculatorApp.exe", "calc.exe"],  # varies
}

def _taskkill(proc: str) -> bool:
    try:
        # /T = kill child processes, /F = force
        subprocess.run(["taskkill", "/IM", proc, "/T", "/F"], capture_output=True, text=True)
        return True
    except Exception:
        return False

def close_app(name: str):
    name = (name or "").strip().lower()
    if not name:
        speak("Tell me which app to close.")
        return

    # if user says "close this app"
    if name in ("this", "this app", "current app"):
        speak("Tell me the app name, like close chrome or close spotify.")
        return

    procs = PROCESS_MAP.get(name)
    if not procs:
        speak("I don't know that app process yet. Tell me the exact app name.")
        return

    ok_any = False
    for p in procs:
        ok_any = _taskkill(p) or ok_any

    if ok_any:
        speak(f"Closed {name}.")
    else:
        speak(f"I couldn't close {name}.")
