"""Temporary, non-activating Windows sword beside the physical pointer."""
import ctypes
from pathlib import Path
import threading
import time

from core import events


def position(x, y, bounds):
    left, top, right, bottom = bounds
    return (x + 6 if x + 62 <= right else x - 62,
            max(top, min(y - 89, bottom - 100)))


class Cursor:
    def __init__(self):
        self.clicked_until = 0
        self.thread = None
        self.lock = threading.Lock()
        self.sources = {}
        self.enabled = False
        self.visible = threading.Event()

    def activity(self, source, label):
        with self.lock:
            if label:
                self.sources[source] = label
            else:
                self.sources.pop(source, None)
            if self.enabled and self.sources:
                self.visible.set()
                if not self.thread or not self.thread.is_alive():
                    self.thread = threading.Thread(target=self._show, daemon=True, name="guts-cursor")
                    self.thread.start()
            else:
                self.visible.clear()

    def label(self):
        with self.lock:
            for source in ("audio", "operator", "turn", "mic"):
                if source in self.sources:
                    return self.sources[source]
        return ""

    def flash(self):
        self.clicked_until = time.monotonic() + 0.25

    def _show(self):
        hwnd = None
        try:
            import win32api
            import win32con as C
            import win32gui as gui
            from PIL import Image, ImageWin, ImageDraw

            logo = Image.new("RGB", (40, 75), "white")
            draw = ImageDraw.Draw(logo)
            draw.polygon([(20, 73), (13, 22), (27, 22)], fill="#25354b", outline="#69a9ff")
            draw.rectangle((18, 4, 22, 21), fill="#25354b")
            draw.rectangle((5, 18, 35, 22), fill="#4988dd")
            badge = ImageWin.Dib(logo)
            # WS_EX_NOACTIVATE | layered | transparent | tool window. No mouse hooks,
            # cursor replacement, focus changes or permanent desktop settings.
            style = 0x08000000 | C.WS_EX_LAYERED | C.WS_EX_TRANSPARENT | C.WS_EX_TOOLWINDOW
            hwnd = gui.CreateWindowEx(style, "STATIC", "", C.WS_POPUP, 0, 0, 40, 40,
                                      0, 0, 0, None)
            gui.SetLayeredWindowAttributes(hwnd, 0xFFFFFF, 255, C.LWA_COLORKEY)
            last = None
            while True:
                gui.PumpWaitingMessages()
                if not self.visible.is_set():
                    gui.ShowWindow(hwnd, C.SW_HIDE)
                    last = None
                    while not self.visible.wait(.15):
                        gui.PumpWaitingMessages()
                x, y = gui.GetCursorPos()
                flash = time.monotonic() < self.clicked_until
                label = "Click" if flash else self.label()
                if last != (x, y, label):
                    last = x, y, label
                    monitor = win32api.MonitorFromPoint((x, y), C.MONITOR_DEFAULTTONEAREST)
                    left, top = position(x, y, win32api.GetMonitorInfo(monitor)["Monitor"])
                    gui.SetWindowPos(hwnd, C.HWND_TOPMOST, left, top, 56, 100,
                                     C.SWP_NOACTIVATE | C.SWP_SHOWWINDOW)
                    gui.UpdateWindow(hwnd)
                    dc = gui.GetDC(hwnd)
                    try:
                        dy = 6 if flash else 0
                        for box, color in [((0, 0, 56, 100), 0xFFFFFF),
                                           ((0, 0, 56, 18), 0xABE982 if flash else 0x241B17)]:
                            brush = gui.CreateSolidBrush(color)
                            try:
                                gui.FillRect(dc, box, brush)
                            finally:
                                gui.DeleteObject(brush)
                        gui.SetBkMode(dc, C.TRANSPARENT)
                        gui.SetTextColor(dc, 0x241B17 if flash else 0xFFECC5)
                        gui.DrawText(dc, label, -1, (0, 0, 56, 18),
                                     C.DT_CENTER | C.DT_VCENTER | C.DT_SINGLELINE)
                        badge.draw(dc, (8, 18 + dy, 48, 93 + dy))
                    finally:
                        gui.ReleaseDC(hwnd, dc)
                time.sleep(.016)
        except Exception as exc:
            print(f"[cursor] {exc}")
            events.publish("cursor_error", message="Desktop sword unavailable. Follow the system pointer.")
        finally:
            if hwnd:
                gui.DestroyWindow(hwnd)


def input_stamp():
    """Read the Windows last-input timestamp without installing a keyboard hook."""
    info = (ctypes.c_uint32 * 2)(8, 0)
    if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return info[1]
    return None

indicator = Cursor()


def enable():
    if not indicator.enabled:
        indicator.enabled = True
        events.subscribe(_activity)


def _activity(kind, data):
    if kind == "audio_state":
        indicator.activity("audio", "Speak" if data["active"] else "")
