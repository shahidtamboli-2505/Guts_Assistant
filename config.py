"""
Guts Pro — Central configuration.
Loads .env and exposes constants.
"""
import json
import logging
import os
import secrets
import sys
from pathlib import Path
from dotenv import load_dotenv

# Hindi text in logs must not crash a Windows console that uses cp1252
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = Path(__file__).parent.resolve()
def read_settings(path):
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError
        return raw
    except (OSError, ValueError):
        logging.warning("Settings unavailable or invalid. Using defaults.")
        return {}


SETTINGS = read_settings(BASE_DIR / "settings.json")
VOICE_SETTINGS = SETTINGS.get("voice")
if not isinstance(VOICE_SETTINGS, dict):
    VOICE_SETTINGS = {}
env_file = SETTINGS.get("env_file")
load_dotenv(BASE_DIR / (env_file if isinstance(env_file, str) and env_file else ".env"))


def _real_key(value: str) -> str:
    """Treat placeholders like 'your_..._here' as missing."""
    value = (value or "").strip()
    if not value or "your_" in value.lower() or len(value) < 10:
        return ""
    return value


# ---- LLM ----
GEMINI_API_KEY = _real_key(os.getenv("GEMINI_API_KEY", ""))
GROQ_API_KEY   = _real_key(os.getenv("GROQ_API_KEY", ""))
OPENAI_API_KEY = _real_key(os.getenv("OPENAI_API_KEY", ""))

GEMINI_MODEL       = os.getenv("GEMINI_MODEL",       "gemini-3.5-flash")        # docs, slides
GEMINI_AGENT_MODEL = os.getenv("GEMINI_AGENT_MODEL", "gemini-3-flash-preview")  # commands, chat (fast)
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "imagen-3.0-generate-001")
GROQ_MODEL         = os.getenv("GROQ_MODEL",         "llama-3.3-70b-versatile")
OPENAI_MODEL       = os.getenv("OPENAI_MODEL",       "gpt-4o-mini")

# ---- External APIs ----
OPENWEATHER_API_KEY = _real_key(os.getenv("OPENWEATHER_API_KEY", ""))
NEWSAPI_KEY = _real_key(os.getenv("NEWSAPI_KEY", ""))

# ---- User ----
USER_NAME = os.getenv("USER_NAME", "User")
USER_FULL_NAME = os.getenv("USER_FULL_NAME", "User")
USER_EMAIL = os.getenv("USER_EMAIL", "")
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "")

# ---- Guts behaviour ----
GUTS_LANGUAGE = os.getenv("GUTS_LANGUAGE", "english").split("#")[0].strip().lower()
GUTS_VOICE_RATE = int(os.getenv("GUTS_VOICE_RATE", "180").split("#")[0].strip())
GUTS_PERSONALITY = os.getenv("GUTS_PERSONALITY", "jarvis").split("#")[0].strip().lower()

def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).split("#")[0].strip().lower() in ("1", "true", "yes", "on")


def _opt(name: str, default: str) -> str:
    return os.getenv(name, default).split("#")[0].strip() or default


# ---- Voice: speaking ----
# GUTS_TTS: edge (natural neural voice, needs internet) | offline (Windows SAPI voice)
GUTS_TTS = _opt("GUTS_TTS", "edge").lower()
GUTS_VOICE_HI = _opt("GUTS_VOICE_HI", "hi-IN-SwaraNeural")     # used for Devanagari text
GUTS_VOICE_EN = _opt("GUTS_VOICE_EN", str(VOICE_SETTINGS.get("english") or "en-GB-RyanNeural"))    # used for English / Roman Hinglish
GUTS_EDGE_RATE = _opt("GUTS_EDGE_RATE", "-4%")

# ---- Voice: listening ----
# Speech-to-text language. en-IN writes English and Hinglish in Roman letters (fast commands);
# hi-IN writes Hindi in Devanagari.
GUTS_STT_LANG = _opt("GUTS_STT_LANG", "en-IN")
GUTS_WAKE = _flag("GUTS_WAKE", "1")
GUTS_WAKE_PHRASES = [p.strip().lower() for p in
                     _opt("GUTS_WAKE_PHRASES", "wake up guts").split(",") if p.strip()]
# how sure the wake detector must be (0-1); lower it if Guts misses you, raise it if it wakes by itself
GUTS_WAKE_CONF = float(_opt("GUTS_WAKE_CONF", "0.7"))
# also wake up when only the name is said ("Guts" ... "Hello sir"); needs a surer match
GUTS_WAKE_NAME = _flag("GUTS_WAKE_NAME", "1")
_mic = os.getenv("MIC_DEVICE", "").split("#")[0].strip()
MIC_DEVICE = int(_mic) if _mic.isdigit() else None

# ---- Operating the screen ----
# Guts reads the names of buttons and fields in the window it works in. When an app has none
# (games, drawings), it may send a picture of that one window to the LLM. 0 = never send pictures.
GUTS_SCREEN_VISION = _flag("GUTS_SCREEN_VISION", "1")
GUTS_OPERATOR_STEPS = int(_opt("GUTS_OPERATOR_STEPS", "25"))
GUTS_OPERATOR_SECONDS = int(_opt("GUTS_OPERATOR_SECONDS", "180"))

# ---- Paths ----
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
MEMORY_FILE = DATA_DIR / "memory.json"
HISTORY_FILE = DATA_DIR / "command_history.json"
REMINDERS_FILE = DATA_DIR / "reminders.json"
PROFILE_FILE = DATA_DIR / "user_profile.json"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_DIR.mkdir(exist_ok=True)
MODELS_DIR = BASE_DIR / "models"
VOSK_MODEL_NAME = "vosk-model-small-en-in-0.4"
VOSK_MODEL_DIR = Path(_opt("VOSK_MODEL_DIR", str(MODELS_DIR / VOSK_MODEL_NAME)))

# ---- Flask ----
# Guts controls this PC, so it only listens on this machine by default.
FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
FLASK_PORT = int(os.getenv("FLASK_PORT", "5000"))
FLASK_DEBUG = os.getenv("FLASK_DEBUG", "0").split("#")[0].strip() == "1"

_secret = os.getenv("FLASK_SECRET_KEY", "")
if not _secret or _secret.startswith("change_this"):
    _secret = secrets.token_hex(32)
FLASK_SECRET_KEY = _secret
