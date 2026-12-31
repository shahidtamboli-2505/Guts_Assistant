from datetime import datetime
import pytz

_TZ = pytz.timezone("Asia/Kolkata")

def get_time() -> str:
    return datetime.now(_TZ).strftime("%I:%M %p")

def get_date() -> str:
    return datetime.now(_TZ).strftime("%A, %d %B %Y")

def get_full() -> str:
    return datetime.now(_TZ).strftime("%A, %d %B %Y — %I:%M %p")
