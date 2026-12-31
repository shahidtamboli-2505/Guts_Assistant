import requests
from config import NEWSAPI_KEY


def get_news(country: str = "in", limit: int = 5, topic: str = "") -> list[str]:
    if not NEWSAPI_KEY:
        return []
    try:
        params = {"pageSize": limit, "apiKey": NEWSAPI_KEY}
        if topic:
            url = "https://newsapi.org/v2/everything"
            params.update(q=topic, sortBy="publishedAt", language="en")
        else:
            url = "https://newsapi.org/v2/top-headlines"
            params.update(country=country)
        data = requests.get(url, params=params, timeout=10).json()
        return [a["title"] for a in data.get("articles", []) if a.get("title")][:limit]
    except Exception as e:
        print(f"[news] error: {e}")
        return []
