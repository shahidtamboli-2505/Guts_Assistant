"""Windows control: lock, sleep, shutdown, screenshot."""
import datetime
import subprocess

try:
    import pyautogui
    _HAS_PAG = True
except Exception:
    _HAS_PAG = False

from config import OUTPUTS_DIR


def lock_screen() -> str:
    subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
    return "Locked the PC, sir."


def shutdown(delay_sec: int = 30) -> str:
    subprocess.Popen(["shutdown", "/s", "/t", str(int(delay_sec))])
    return f"Shutting down in {delay_sec} seconds, sir. Say 'cancel shutdown' to stop it."


def restart(delay_sec: int = 30) -> str:
    subprocess.Popen(["shutdown", "/r", "/t", str(int(delay_sec))])
    return f"Restarting in {delay_sec} seconds, sir. Say 'cancel shutdown' to stop it."


def cancel_shutdown() -> str:
    subprocess.Popen(["shutdown", "/a"])
    return "Cancelled the shutdown, sir."


def sleep_pc() -> str:
    subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    return "Going to sleep, sir."


def screenshot() -> str:
    """Returns the saved file path."""
    if not _HAS_PAG:
        raise RuntimeError("pyautogui missing")
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = OUTPUTS_DIR / f"screenshot_{ts}.png"
    pyautogui.screenshot().save(path)
    return str(path)
