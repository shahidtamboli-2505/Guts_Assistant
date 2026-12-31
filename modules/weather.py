import requests
from config import OPENWEATHER_API_KEY


def get_weather(city: str) -> str:
    if not OPENWEATHER_API_KEY:
        return "The weather API key is not set, sir (OPENWEATHER_API_KEY in .env)."
    try:
        data = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": city, "appid": OPENWEATHER_API_KEY, "units": "metric"},
            timeout=10,
        ).json()
        if str(data.get("cod")) != "200":
            return f"I couldn't find the weather for {city}, sir."
        m = data["main"]
        desc = data["weather"][0]["description"]
        return (f"It's {round(m['temp'])}°C in {city.title()} right now, {desc}, "
                f"feels like {round(m['feels_like'])}°C, humidity {m['humidity']}%.")
    except Exception as e:
        return f"I couldn't get the weather, sir: {e}"
