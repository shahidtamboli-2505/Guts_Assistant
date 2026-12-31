"""Screen brightness via WMI (Windows only)."""
try:
    import screen_brightness_control as sbc
    _HAS = True
except Exception:
    _HAS = False

def set_brightness(level: int) -> str:
    if not _HAS:
        return "Brightness control needs: pip install screen-brightness-control"
    try:
        level = max(0, min(100, int(level)))
        sbc.set_brightness(level)
        return f"Brightness set to {level} percent, sir."
    except Exception as e:
        return f"Brightness error: {e}"

def brightness_up(step: int = 10) -> str:
    if not _HAS: return "screen-brightness-control missing."
    try:
        cur = sbc.get_brightness(display=0)[0]
        return set_brightness(cur + step)
    except Exception as e:
        return f"Brightness error: {e}"

def brightness_down(step: int = 10) -> str:
    if not _HAS: return "screen-brightness-control missing."
    try:
        cur = sbc.get_brightness(display=0)[0]
        return set_brightness(cur - step)
    except Exception as e:
        return f"Brightness error: {e}"
