"""
Guts Pro: Flask + SocketIO backend.
Serves the UI, routes commands, pushes reminders.
Listens on 127.0.0.1 only, because Guts can control this PC.
"""
import os
import socket
import subprocess
import threading
import time
import webbrowser

from flask import Flask, render_template, request, jsonify, send_from_directory, abort
from flask_socketio import SocketIO, emit

from config import (FLASK_SECRET_KEY, FLASK_HOST, FLASK_PORT, FLASK_DEBUG,
                    USER_NAME, OUTPUTS_DIR, DEFAULT_CITY, GUTS_WAKE, GUTS_WAKE_PHRASES,
                    GUTS_STT_LANG)
from core import cursor
from core.speech_turn import Capture
from core import events, operator, voice, wake, turn, listen
from core.llm import backend_name, available
from modules import installed_apps, reminder, memory
from modules.intent_router import route, resolve_confirm, call_tool, discard_pending

ALLOWED_ORIGINS = [f"http://127.0.0.1:{FLASK_PORT}", f"http://localhost:{FLASK_PORT}"]
QUICK_TOOLS = {"get_time_date", "get_news", "get_weather", "screenshot", "lock_pc",
               "volume", "media", "open_app", "open_website", "list_reminders",
               "tell_joke", "power", "cancel_shutdown", "get_location"}

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["SECRET_KEY"] = FLASK_SECRET_KEY
socketio = SocketIO(app, cors_allowed_origins=ALLOWED_ORIGINS, async_mode="threading")


# ---------------- helpers ----------------
def _outputs(limit=30):
    files = [p for p in OUTPUTS_DIR.iterdir() if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "kind": p.suffix.lower().lstrip("."),
             "ts": int(p.stat().st_mtime)} for p in files[:limit]]


def _names(paths):
    return [os.path.basename(p) for p in paths or []]


def _payload(result: dict) -> dict:
    """Never send absolute paths to the browser, only file names."""
    out = dict(result)
    out["files"] = _names(result.get("files"))
    out["images"] = _names(result.get("images"))
    return out


def _state():
    return {
        "reminders": reminder.list_reminders(),
        "outputs": _outputs(),
        "work_summary": memory.work_summary(),
        "memory": [{"key": k, "value": v.get("value", "")} for k, v in memory.all_memory().items()],
        "voice": voice.enabled,
        "voice_preset": voice.preset,
        "neural_voice": voice._HAS_EDGE and voice.GUTS_TTS != "offline",
        "audio_active": voice.is_busy(tail=0),
        "audio_available": voice.available(),
        "llm": backend_name(),
        "online": available(),
        "wake": _wake_info(),
        "desktop_mic": listen._HAS_SD and listen._HAS_SR,
        "wake_enabled": GUTS_WAKE,
    }


# ---------------- wake word ("wake up Guts") ----------------
_listener: "wake.WakeListener | None" = None
_wake_problem = ""
_mic_lock = threading.RLock()
_owner = None


def _wake_info() -> dict:
    return {"state": _listener.state if _listener else "off",
            "mode": ("conversation" if _listener.continuous else "wake") if _listener else "off",
            "phrase": GUTS_WAKE_PHRASES[0] if GUTS_WAKE_PHRASES else "",
            "problem": _wake_problem}


_STATE_ACTIONS = ("set_reminder", "cancel_reminders", "remember_fact", "forget_fact", "clear")


def _live(send, speech: voice.SpeechStream, flag=None):
    """Show and speak the LLM's words while it is still writing them."""
    def on_text(piece):
        if flag and flag.is_set():
            return
        send("delta", {"text": piece})
        speech.feed(piece)
    return on_text


def _on_event(kind: str, data: dict):
    """What the screen operator is doing, for the live view."""
    socketio.emit(kind, data)


events.subscribe(_on_event)


def _voice_command(text, listener, sid):
    with turn.running(sid) as flag:
        if listener is not _listener or listener._stop_evt.is_set():
            return {}
        send = lambda kind, data: socketio.emit(kind, data, to=sid)
        send("heard", {"text": text})
        speech = voice.SpeechStream(force=True)
        try:
            result = route(text, session=sid, spoken=True, on_text=_live(send, speech, flag))
        except Exception:
            send("reply", {"reply": "I couldn't finish that command."})
            raise
        if flag.is_set():
            discard_pending(sid)
            send("reply", {"action": "stopped"})
            return {}
        if result.get("action") != "noop":
            speech.finish(result.get("reply", ""))
        send("reply", _payload(result))
        send("state", _state())
        return result


def _mic_state(listener, state):
    global _listener, _owner, _wake_problem
    with _mic_lock:
        if listener is not _listener:
            return
        cursor.indicator.activity("mic", {"listening": "Listen", "collecting": "Listen", "transcribing": "Hear",
                                         "thinking": "Think"}.get(state, ""))
        if state in ("off", "error"):
            discard_pending(_owner)
            _listener = _owner = None
            if state == "error":
                _wake_problem = "Check the desktop microphone and transcription connection."
        socketio.emit("voice_state", _wake_info())


@socketio.on("start_voice")
def start_voice(data):
    global _listener, _owner, _wake_problem
    sid = request.sid
    if not isinstance(data, dict) or data.get("mode") not in ("wake", "conversation"):
        return
    manual = data["mode"] == "conversation"
    with _mic_lock:
        if _listener:
            emit("voice_state", _wake_info())
            return
        if not manual and (not GUTS_WAKE or not GUTS_WAKE_PHRASES or wake.status() != "ready"):
            emit("voice_state", {"state": "off", "mode": "off",
                                 "problem": "Wake word unavailable. Check the model and microphone."})
            return
        _wake_problem = ""
        listener = wake.WakeListener(
            on_command=lambda text: _voice_command(text, listener, sid),
            on_state=lambda state: _mic_state(listener, state))
        listener.capture = Capture(lambda preview: socketio.emit("voice_preview", preview, to=sid),
                                   manual=data.get("manualFinish") is True)
        listener.continuous = manual
        _listener, _owner = listener, sid
        listener._set_state("starting")
        try:
            listener.start()
        except RuntimeError:
            listener._set_state("error")


@socketio.on("voice_draft")
def voice_draft(data):
    with _mic_lock:
        if not isinstance(data, dict) or request.sid != _owner or not _listener or not _listener.capture:
            return False
        return _listener.capture.request(data.get("id"), data.get("choice"))


def _stop_mic(sid=None):
    global _listener, _owner
    with _mic_lock:
        if _listener and (sid is None or sid == _owner):
            cursor.indicator.activity("mic", "")
            _listener.stop()
            discard_pending(_owner)
            _listener = _owner = None
            socketio.emit("voice_state", _wake_info())
            return True
    return False


@socketio.on("disconnect")
def disconnected(reason=None):
    turn.stop(request.sid)
    discard_pending(request.sid)
    if _stop_mic(request.sid):
        operator.cancel()
        voice.interrupt()


def _reply(result: dict, speech: voice.SpeechStream | None = None):
    if result.get("reply") and result.get("action") not in ("noop",):
        speech.finish(result["reply"]) if speech else voice.speak(result["reply"])
    emit("reply", _payload(result))
    if result.get("files") or result.get("images") or result.get("action") in (*_STATE_ACTIONS, "research", "operate_computer"):
        emit("state", _state())


# ---------------- reminder ticker ----------------
def _reminder_ticker():
    reminder.init_reminders()
    while True:
        for task in reminder.check_reminders():
            voice.speak(f"Reminder: {task}", force=True)
            socketio.emit("reminder_fired", {"task": task})
            socketio.emit("state", _state())
        time.sleep(3)


# ---------------- routes ----------------
@app.route("/")
def index():
    return render_template("index.html", user_name=USER_NAME, llm_backend=backend_name(),
                           default_city=DEFAULT_CITY, stt_lang=GUTS_STT_LANG)


@app.route("/outputs/<path:fname>")
def download_output(fname):
    if "/" in fname or "\\" in fname:
        abort(404)
    return send_from_directory(OUTPUTS_DIR, fname, as_attachment=request.args.get("dl") == "1")


def _same_origin() -> bool:
    origin = request.headers.get("Origin")
    return origin is None or origin in ALLOWED_ORIGINS


@app.route("/api/command", methods=["POST"])
def api_command():
    if not _same_origin():
        abort(403)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(415)
    cmd = (data.get("text") or "").strip()
    with turn.running("api"):
        result = route(cmd, session="api") if cmd else {"reply": "", "action": "noop"}
    return jsonify(_payload(result))


@app.route("/api/state")
def api_state():
    return jsonify(_state())


# ---------------- socket events ----------------
@socketio.on("connect")
def on_connect():
    emit("ready", {"greeting": f"Assalam walaikum, {USER_NAME}.", **_state()})


@socketio.on("send_command")
def on_command(data):
    cmd = ((data or {}).get("text") or "").strip()
    if not cmd:
        return
    emit("thinking", {})
    speech = voice.SpeechStream()
    sid = request.sid                            # the words arrive on another thread, without a request
    to_me = lambda kind, data: socketio.emit(kind, data, to=sid)  # noqa: E731
    with turn.running(sid) as flag:
        try:
            result = route(cmd, session=sid, on_text=_live(to_me, speech, flag))
        except Exception:
            result = {"action": "error", "reply": "I couldn't finish that request."}
        if flag.is_set():
            discard_pending(sid)
            emit("reply", {"action": "stopped"})
            return
        _reply(result, speech)


@socketio.on("stop")
def on_stop():
    """The Stop button: stop working on the screen and stop talking."""
    turn.stop()
    _stop_mic()
    discard_pending(request.sid)
    operator.cancel()
    voice.interrupt()


@socketio.on("confirm_action")
def on_confirm(data):
    data = data or {}
    if not data.get("id") or not isinstance(data.get("approve"), bool):
        emit("reply", {"reply": "Please answer the current confirmation."})
        return
    with turn.running(request.sid) as flag:
        result = resolve_confirm(request.sid, data["id"], data["approve"])
        if flag.is_set():
            discard_pending(request.sid)
            emit("reply", {"action": "stopped"})
            return
        _reply(result, voice.SpeechStream(force=request.sid == _owner))


@socketio.on("quick_tool")
def on_quick_tool(data):
    data = data or {}
    name = data.get("name")
    if name not in QUICK_TOOLS:
        return
    emit("thinking", {})
    discard_pending(request.sid)
    with turn.running(request.sid) as flag:
        result = call_tool(request.sid, name, data.get("args") or {})
        if flag.is_set():
            discard_pending(request.sid)
            emit("reply", {"action": "stopped"})
            return
        _reply(result)


@socketio.on("rate_answer")
def on_rate_answer(data):
    from modules import journal
    return isinstance(data, dict) and journal.rate(data.get("id"), data.get("reward"))


@socketio.on("voice_preset")
def on_voice_preset(data):
    if isinstance(data, str) and data in voice.PRESETS and not voice.is_busy():
        voice.preset = data
        socketio.emit("voice_choice", {"preset": data})
        return True
    return False


@socketio.on("set_voice")
def on_set_voice(data):
    voice.enabled = bool((data or {}).get("enabled"))
    emit("state", _state())


@socketio.on("forget")
def on_forget(data):
    memory.forget(((data or {}).get("key") or "").strip())
    emit("state", _state())


@socketio.on("clear_chat")
def on_clear_chat():
    discard_pending(request.sid)
    memory.clear_history()
    emit("state", _state())


@socketio.on("get_state")
def on_get_state():
    emit("state", _state())


# ---------------- main ----------------
def _open_ui():
    """Once the server answers, open Guts in its own window (no tabs, no address bar)."""
    from modules import chrome_profiles
    for _ in range(60):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", FLASK_PORT)) == 0:
                break
        time.sleep(0.25)
    url, chrome = f"http://127.0.0.1:{FLASK_PORT}", chrome_profiles._chrome_exe()
    if chrome:
        subprocess.Popen([chrome, f"--app={url}"], close_fds=True)
    else:
        webbrowser.open(url)


if __name__ == "__main__":
    cursor.enable()
    threading.Thread(target=_reminder_ticker, daemon=True).start()
    installed_apps.warm_up()
    print("=" * 60)
    print("  GUTS: Personal AI Assistant")
    print(f"  Brain : {backend_name()}")
    print(f"  Open  : http://127.0.0.1:{FLASK_PORT}")
    print(f"  Wake  : say '{GUTS_WAKE_PHRASES[0]}'" if _listener else f"  Wake  : off ({_wake_problem})")
    print("=" * 60)
    if os.getenv("GUTS_OPEN_UI") == "1":
        threading.Thread(target=_open_ui, daemon=True).start()
    socketio.run(app, host=FLASK_HOST, port=FLASK_PORT, debug=FLASK_DEBUG,
                 use_reloader=False, allow_unsafe_werkzeug=True)
