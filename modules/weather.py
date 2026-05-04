import requests

def get_weather(city):
    API_KEY = "8a8481b9a33bbb54fd4192c33d0ebe96"
    url = f"https://api.openweathermap.org/data/2.5/weather?q={city}&appid={API_KEY}&units=metric"

    try:
        r = requests.get(url, timeout=5)
        data = r.json()
        if r.status_code == 200 and "main" in data:
            temp = data["main"]["temp"]
            desc = data["weather"][0]["description"]
            return f"The temperature in {city} is {temp}°C with {desc}."
        return f"Error: {data.get('message', 'Unknown error')}"
    except Exception as e:
        return f"Exception occurred: {e}"
