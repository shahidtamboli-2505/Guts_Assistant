import webbrowser
from core.voice import speak

def search_in_browser(query: str):
    q = (query or "").strip()
    if not q:
        speak("What should I search?")
        return
    webbrowser.open(f"https://www.google.com/search?q={q}")
    speak(f"Searching {q}.")
