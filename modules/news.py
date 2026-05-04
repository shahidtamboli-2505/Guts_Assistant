import requests
import time
from core.voice import speak

def get_news():
    API_KEY = "02ad38fb04d74b74a8148083f1d9847b"
    url = f"https://newsapi.org/v2/top-headlines?country=in&pageSize=5&apiKey={API_KEY}"

    try:
        r = requests.get(url, timeout=8)
        data = r.json()

        if r.status_code != 200:
            speak(f"News error: {data.get('message', 'Unknown error')}")
            return

        articles = data.get("articles", [])
        if not articles:
            speak("No headlines found.")
            return

        speak("Top headlines:")
        for i, a in enumerate(articles, 1):
            title = a.get("title") or "No title"
            speak(f"{i}. {title}")
            time.sleep(0.7)

    except Exception:
        speak("There was an error retrieving the news.")
