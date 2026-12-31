import geocoder

def get_location() -> str:
    try:
        g = geocoder.ip("me")
        if g.ok:
            city = g.city or "unknown"
            state = g.state or ""
            country = g.country or ""
            return f"{city}, {state}, {country}".strip(", ")
        return "I couldn't find the location, sir."
    except Exception as e:
        return f"Location error: {e}"
