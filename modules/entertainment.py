import pyjokes
try:
    import pywhatkit as pwk
    _HAS_PWK = True
except Exception:
    _HAS_PWK = False

def tell_joke() -> str:
    try:
        return pyjokes.get_joke()
    except Exception:
        return "My joke generator just failed, sir."

def play_song(song: str) -> str:
    if not _HAS_PWK:
        return "pywhatkit is not installed, sir."
    try:
        pwk.playonyt(song)
        return f"Playing {song} on YouTube, sir."
    except Exception as e:
        return f"I couldn't play that, sir: {e}"
