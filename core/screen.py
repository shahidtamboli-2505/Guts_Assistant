"""
Guts's eyes: what is on the screen, as a short numbered list.

Windows UI Automation (the API screen readers use) gives the name, type, value and position
of every button, link and text field in a window, in web pages too. That beats a screenshot:
~50 ms instead of seconds, exact click positions, a few hundred tokens, and only the window
Guts is working in is read.

    WINDOW: YouTube (chrome)
    [3] edit "Search" focused
    [4] button "Search"

A picture is only taken for apps that expose nothing (see picture()).
"""
from __future__ import annotations
import base64
import ctypes
import ctypes.wintypes
import io
import re
import threading
from dataclasses import dataclass, field

try:
    # before pyautogui loads: real pixels on every monitor, or clicks land in the wrong place
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass

try:
    import comtypes
    import comtypes.client
    import psutil
    import win32con
    import win32gui
    import win32process
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as UIA
    HAS_UIA = True
except Exception:
    HAS_UIA = False

MAX_NODES = 4000
MAX_ELEMENTS = 160
MAX_TEXTS = 70
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera"}
OWN_TITLE = re.compile(r"^GUTS(\s+-\s+.*)?$")               # our own web UI

ROLES = {50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "edit", 50005: "link",
         50007: "item", 50011: "menu item", 50013: "radio", 50015: "slider", 50016: "spinner",
         50019: "tab", 50020: "text", 50024: "tree item", 50029: "row", 50030: "document",
         50031: "button"}
TYPABLE = {"edit", "document", "dropdown", "spinner"}

_local = threading.local()


@dataclass
class Element:
    id: int
    role: str
    name: str
    rect: tuple[int, int, int, int]
    value: str = ""
    enabled: bool = True
    password: bool = False
    focused: bool = False
    ref: object = None

    @property
    def center(self) -> tuple[int, int]:
        l, t, r, b = self.rect
        return (l + r) // 2, (t + b) // 2

    def label(self) -> str:
        out = f'{self.role} "{self.name}"' if self.name else self.role
        if self.password:
            out += " (password field)"
        elif self.value and self.value != self.name:
            out += f' value="{self.value}"'
        if self.focused:
            out += " focused"
        return out if self.enabled else out + " disabled"


@dataclass
class Snapshot:
    hwnd: int = 0
    title: str = ""
    app: str = ""
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)
    elements: list[Element] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    labels: list[Element] = field(default_factory=list)  # local geometry, not included in model prompts

    @property
    def is_browser(self) -> bool:
        return self.app in BROWSERS

    @property
    def has_page(self) -> bool:
        return any(e.role == "document" for e in self.elements)

    @property
    def url(self) -> str:
        bar = next((e for e in self.elements if is_address_bar(e)), None) if self.is_browser else None
        return bar.value if bar else ""

    def get(self, element_id) -> Element | None:
        return next((e for e in self.elements if e.id == element_id), None)

    def at(self, x: int, y: int) -> Element | None:
        """The smallest element under a point."""
        hits = [e for e in self.elements if e.rect[0] <= x < e.rect[2] and e.rect[1] <= y < e.rect[3]]
        return min(hits, key=lambda e: (e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]), default=None)

    def signature(self) -> tuple:
        """Changes when the screen changes; used to wait until a page has settled."""
        return self.hwnd, self.title, len(self.elements), len(self.texts), \
            tuple((e.role, e.name, e.value) for e in self.elements[:80])

    def same_layout(self, other: "Snapshot") -> bool:
        """The same buttons and fields, so numbers from one screen still fit the other."""
        def shape(s):
            return s.hwnd, s.title, [(e.role, e.name) for e in s.elements]
        return shape(self) == shape(other)

    def render(self) -> str:
        lines = [f"WINDOW: {self.title or '(none)'} ({self.app or '?'})"]
        lines += [f"[{e.id}] {e.label()}" for e in self.elements] or ["(no buttons or fields visible)"]
        if self.texts:
            lines += ["TEXT ON SCREEN:", *self.texts]
        return "\n".join(lines)


def is_address_bar(e: Element) -> bool:
    return e.role == "edit" and bool(re.search(r"address and search|address bar|search or enter address", e.name, re.I))


# ---------------- windows ----------------
def app_of(hwnd: int) -> str:
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return re.sub(r"\.exe$", "", psutil.Process(pid).name().lower())
    except Exception:
        return ""


def _cloaked(hwnd: int) -> bool:
    """Suspended store apps report as visible although nobody can see them."""
    v = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


def is_own(title: str) -> bool:
    return bool(OWN_TITLE.match((title or "").strip()))


def windows() -> list[tuple[int, str]]:
    """Visible windows, front to back, without Guts's own."""
    out: list[tuple[int, str]] = []

    def visit(h, _):
        title = win32gui.GetWindowText(h).strip()
        if title and win32gui.IsWindowVisible(h) and not _cloaked(h) and not is_own(title) \
                and title != "Program Manager":
            out.append((h, title))
        return True
    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        pass
    return out


def front() -> int:
    """The window the user is working in; when Guts's own page is in front, the one behind it."""
    h = win32gui.GetForegroundWindow()
    title = win32gui.GetWindowText(h) if h else ""
    if h and title and not is_own(title) and title != "Program Manager":
        return h
    return next((w for w, _ in windows() if not win32gui.IsIconic(w)), 0)


def bring_to_front(hwnd: int) -> bool:
    if not hwnd or not win32gui.IsWindow(hwnd):
        return False
    if win32gui.GetForegroundWindow() == hwnd:
        return True
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        # a key press gives this process the right to change the front window
        ctypes.windll.user32.keybd_event(0x10, 0, 0, 0)
        ctypes.windll.user32.keybd_event(0x10, 0, 2, 0)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    for _ in range(10):
        if win32gui.GetForegroundWindow() == hwnd:
            return True
        ctypes.windll.kernel32.Sleep(40)
    return False


# ---------------- reading a window ----------------
def _automation():
    if not getattr(_local, "uia", None):
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                           interface=UIA.IUIAutomation)
        req = uia.CreateCacheRequest()
        for p in (UIA.UIA_NamePropertyId, UIA.UIA_ControlTypePropertyId, UIA.UIA_BoundingRectanglePropertyId,
                  UIA.UIA_IsEnabledPropertyId, UIA.UIA_IsPasswordPropertyId, UIA.UIA_ValueValuePropertyId,
                  UIA.UIA_HasKeyboardFocusPropertyId, UIA.UIA_HelpTextPropertyId):
            req.AddProperty(p)
        _local.uia, _local.req = uia, req
        _local.visible = uia.CreatePropertyCondition(UIA.UIA_IsOffscreenPropertyId, False)
    return _local.uia, _local.req, _local.visible


def _squash(text, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def read(hwnd: int) -> Snapshot:
    """Everything visible and usable in one window."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        return Snapshot()
    snap = Snapshot(hwnd, _squash(win32gui.GetWindowText(hwnd), 120), app_of(hwnd), win32gui.GetWindowRect(hwnd))
    uia, req, visible = _automation()
    try:
        found = uia.ElementFromHandle(hwnd).FindAllBuildCache(UIA.TreeScope_Descendants, visible, req)
    except Exception as e:
        print(f"[screen] cannot read {snap.app}: {str(e)[:80]}")
        return snap
    L, T, R, B = snap.rect
    names: set[str] = set()
    texts: list[str] = []
    for i in range(min(found.Length, MAX_NODES)):
        try:
            el = found.GetElement(i)
            role = ROLES.get(el.CachedControlType)
            if not role:
                continue
            r = el.CachedBoundingRectangle
            rect = (max(r.left, L), max(r.top, T), min(r.right, R), min(r.bottom, B))
            if rect[2] - rect[0] < 3 or rect[3] - rect[1] < 3:
                continue
            name = _squash(el.CachedName, 90) or _squash(el.CachedHelpText, 60)
            if role == "text":
                if name:
                    texts.append(_squash(el.CachedName, 220))
                    snap.labels.append(Element(-i - 1, "text", name, rect, ref=el))
                continue
            # A long chat list can push the composer past the generic UIA limit.
            essential = role == "edit" or (role == "button" and name.lower() in {"send", "send message"})
            if (not name and role not in TYPABLE) or (len(snap.elements) >= MAX_ELEMENTS and
                                                      (not essential or len(snap.elements) >= MAX_ELEMENTS + 24)):
                continue
            secret = bool(el.CachedIsPassword)
            value = "" if secret else _squash(el.GetCachedPropertyValue(UIA.UIA_ValueValuePropertyId), 100)
            snap.elements.append(Element(len(snap.elements) + 1, role, name, rect,
                                         "" if role == "link" else value, bool(el.CachedIsEnabled),
                                         secret, bool(el.CachedHasKeyboardFocus), el))
            names.add(name)
        except Exception:
            continue                                     # the page changed while we were reading
    seen: set[str] = set()
    for t in texts:                                      # a button's label is not news
        if t not in names and t not in seen and len(seen) < MAX_TEXTS:
            seen.add(t)
            snap.texts.append(t)
    return snap


def where_now(e: Element) -> tuple[int, int] | None:
    """
    Current centre of an element, or None if it is gone or has become something else.
    Pages move: clicking the old position could hit a different button.
    """
    if e.ref is None:
        return e.center
    try:
        name = _squash(e.ref.CurrentName, 90)
        if name and e.name and name != e.name and e.role not in TYPABLE:
            return None
        r = e.ref.CurrentBoundingRectangle
        if r.right - r.left < 2 or r.bottom - r.top < 2:
            return None
        shift = (r.left - e.rect[0], r.top - e.rect[1])
        if max(map(abs, shift)) < 4:
            return e.center                              # unchanged: keep the visible part's centre
        return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    except Exception:
        return None


def on_top(x: int, y: int) -> Element | None:
    """What a click at this point would really hit, asked from Windows right now."""
    try:
        uia, _, _ = _automation()
        hit = uia.ElementFromPoint(ctypes.wintypes.POINT(x, y))
        r = hit.CurrentBoundingRectangle
        return Element(0, ROLES.get(hit.CurrentControlType, "area"), _squash(hit.CurrentName, 90),
                       (r.left, r.top, r.right, r.bottom), ref=hit)
    except Exception:
        return None


def _is_inside(inner, outer, levels: int = 12) -> bool:
    uia, _, _ = _automation()
    node = inner
    for _ in range(levels):
        if not node:
            return False
        if uia.CompareElements(node, outer):
            return True
        node = uia.RawViewWalker.GetParentElement(node)
    return False


def take_focus(e: Element) -> bool:
    """
    Is the cursor in this field? If a click did not put it there, ask Windows to. Typing
    without this check can go nowhere, or into another field.
    """
    if e.ref is None:
        return True
    try:
        uia, _, _ = _automation()
        for attempt in range(8):
            if _is_inside(uia.GetFocusedElement(), e.ref):
                return True
            if attempt == 3:
                e.ref.SetFocus()
            ctypes.windll.kernel32.Sleep(40)
    except Exception:
        pass
    return False


def hit_test(e: Element, x: int, y: int) -> tuple[str, Element | None]:
    """
    Would a click at this point reach `e`?
    ("ok", None), ("covered", what is on top) for a popup or banner, or ("missed", None) when
    only the page behind it answers: a see-through overlay, or a gap in a two-line link.
    Without this check a click meant for a search box can land on a popup's "Subscribe".
    """
    hit = on_top(x, y)
    if not hit or e.ref is None:
        return "ok", None
    try:
        if _is_inside(hit.ref, e.ref) or (hit.name and hit.name == e.name):
            return "ok", None
        if _is_inside(e.ref, hit.ref):
            return "missed", None
    except Exception:
        return "ok", None
    return "covered", hit


def activate(e: Element) -> bool:
    """Press exactly this element through Windows, without the mouse."""
    for pattern, interface, method in (
            (UIA.UIA_InvokePatternId, UIA.IUIAutomationInvokePattern, "Invoke"),
            (UIA.UIA_SelectionItemPatternId, UIA.IUIAutomationSelectionItemPattern, "Select"),
            (UIA.UIA_TogglePatternId, UIA.IUIAutomationTogglePattern, "Toggle")):
        try:
            p = e.ref.GetCurrentPattern(pattern)
            if p:
                getattr(p.QueryInterface(interface), method)()
                return True
        except Exception:
            continue
    return False


def picture(snap: Snapshot, width: int = 1100) -> str | None:
    """The window as a small JPEG data URL, for apps with no readable buttons."""
    if any(e.password for e in snap.elements):
        return None                                      # never photograph a login form
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab(bbox=snap.rect, all_screens=True).convert("RGB")
        if img.width > width:
            img = img.resize((width, round(img.height * width / img.width)))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        print(f"[screen] no picture: {e}")
        return None
