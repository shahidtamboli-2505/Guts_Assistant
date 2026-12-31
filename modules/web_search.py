"""Web search: DuckDuckGo results for the LLM, browser search for the user."""
import urllib.parse
import webbrowser

try:
    from ddgs import DDGS
    _HAS_DDG = True
except Exception:
    try:
        import warnings
        warnings.filterwarnings("ignore", module="duckduckgo_search")
        from duckduckgo_search import DDGS
        _HAS_DDG = True
    except Exception:
        _HAS_DDG = False

try:
    import wikipedia
    _HAS_WIKI = True
except Exception:
    _HAS_WIKI = False


def quick_search(query: str, limit: int = 5) -> list[dict]:
    results = []
    if _HAS_DDG:
        try:
            with DDGS(timeout=6) as ddgs:
                for r in ddgs.text(query, max_results=limit):
                    results.append({"title": r.get("title", ""),
                                    "snippet": r.get("body", ""),
                                    "url": r.get("href", "")})
        except Exception as e:
            print(f"[search] DuckDuckGo error: {e}")
    if not results and _HAS_WIKI:
        try:
            page = wikipedia.page(query, auto_suggest=True)
            results.append({"title": page.title, "snippet": page.summary[:900], "url": page.url})
        except Exception:
            pass
    return results


def search_in_browser(query: str, on: str = "google") -> str:
    if not query:
        return "What should I search for, sir?"
    q = urllib.parse.quote_plus(query)
    if on == "youtube":
        webbrowser.open("https://www.youtube.com/results?search_query=" + q)
        return f"Searching YouTube for {query}, sir."
    webbrowser.open("https://www.google.com/search?q=" + q)
    return f"Searching Google for {query}, sir."
