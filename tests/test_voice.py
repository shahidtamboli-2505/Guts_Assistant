"""Voice pieces that can be tested without a mic or speakers."""
import array

import pytest

from core import listen, voice, wake
from modules import intent_router as R
from core import tools as T


# ---------------- speaking ----------------
def test_clean_keeps_hindi_vowel_signs():
    text = "नमस्ते भाई, क्रोम खोल दिया।"
    assert voice._clean(text) == text


def test_clean_drops_markdown_and_links():
    assert voice._clean("**Done!** see https://x.com 🎉") == "Done! see"


def test_voice_follows_the_script():
    assert voice.pick_voice("क्रोम खोल दिया") == voice.GUTS_VOICE_HI
    assert voice.pick_voice("Chrome khol diya") == voice.GUTS_VOICE_EN


# ---------------- wake word ----------------
@pytest.mark.parametrize("heard, woke", [
    ("wake up guts", True),
    ("hey guts", True),
    ("[unk] wake up guts", True),
    ("guts", False),
    ("wake up", False),
    ("the guts of it", False),
])
def test_matches_wake(heard, woke):
    assert wake.matches_wake(heard, ["wake up guts", "hey guts"]) is woke


def _vosk(text, confs):
    return {"text": text, "result": [{"word": w, "conf": c} for w, c in zip(text.split(), confs)]}


def test_wake_needs_the_whole_phrase_with_confidence():
    phrases = ["wake up guts"]
    assert wake.wake_confidence(_vosk("wake up guts", [1, 1, 0.9]), phrases) == 0.9
    assert wake.wake_confidence(_vosk("[unk] wake up guts", [1, 1, 1, 0.4]), phrases) == 0.4
    assert wake.wake_confidence(_vosk("wake up", [1, 1]), phrases) == 0.0
    assert wake.wake_confidence({"text": ""}, phrases) == 0.0


@pytest.mark.parametrize("text", ["bas", "So jao.", "बस करो", "thank you"])
def test_sleep_words(text):
    assert wake.is_sleep_command(text)


# ---------------- recording ----------------
class FakeMic:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def read(self, timeout=1.0):
        return self.chunks.pop(0) if self.chunks else None

    def flush(self):
        pass


def _chunk(level):
    return array.array("h", [level, -level] * (listen.CHUNK // 2)).tobytes()


def test_record_utterance_cuts_at_silence():
    quiet, loud = _chunk(50), _chunk(5000)
    mic = FakeMic([quiet] * 5 + [loud] * 10 + [quiet] * 12 + [loud] * 5)
    pcm = listen.record_utterance(mic, listen.NoiseFloor(), silence_seconds=0.9)
    seconds = len(pcm) / (listen.RATE * 2)
    assert 1.0 <= seconds <= 2.5        # the speech plus a little padding, not the later noise


def test_record_utterance_gives_up_on_silence():
    mic = FakeMic([_chunk(50)] * 80)
    assert listen.record_utterance(mic, listen.NoiseFloor(), start_timeout=3) == b""


def test_tiny_clip_is_not_sent_for_transcription():
    assert listen.transcribe(_chunk(5000)) == ""


# ---------------- conversation after waking ----------------
@pytest.fixture
def convo(monkeypatch):
    said, commands = [], []
    monkeypatch.setattr(wake.voice, "speak", lambda t, force=False: said.append(t))
    monkeypatch.setattr(wake.voice, "wait_idle", lambda timeout=60: None)

    def run(utterances, first=""):
        it = iter(utterances)
        next_text = [None]

        def rec(*a, **k):
            next_text[0] = next(it, None)
            return b"audio" if next_text[0] is not None else b""
        monkeypatch.setattr(wake, "record_utterance", rec)
        monkeypatch.setattr(wake, "transcribe", lambda pcm: next_text[0])
        listener = wake.WakeListener(on_command=lambda t: commands.append(t) or {"action": "chat"})
        listener._conversation(FakeMic([]), listen.NoiseFloor(), first)
        return said, commands
    return run


def test_first_wake_gets_the_introduction(convo):
    said, commands = convo(["open chrome"])
    assert said[0] == R.INTRO and commands == ["open chrome"]


def test_command_in_the_same_breath_runs_at_once(convo):
    said, commands = convo(["now search python"], first="open chrome")
    assert R.INTRO not in said and R.ACK not in said                       # no "Yes sir?" in the way
    assert commands == ["open chrome", "now search python"]


def test_follow_up_without_wake_word(convo):
    said, commands = convo(["chrome kholo", "youtube pe gaana chalao"])
    assert commands == ["chrome kholo", "youtube pe gaana chalao"]


def test_sleep_word_ends_the_conversation(convo):
    said, commands = convo(["volume up", "that's all sir", "this should not run"])
    assert commands == ["volume up"] and said[-1] == wake.GOING_QUIET


def test_not_understood_once_asks_again(convo):
    said, commands = convo(["", "time kya hai"])
    assert commands == ["time kya hai"] and wake.NOT_HEARD in said


def test_noise_during_follow_up_is_ignored_quietly(convo):
    said, commands = convo(["volume up", "", "next song"])
    assert commands == ["volume up", "next song"] and wake.NOT_HEARD not in said


def test_saying_the_wake_phrase_again_mid_chat(convo):
    said, commands = convo(["wake up guts open notepad"])
    assert commands == ["open notepad"]


@pytest.mark.parametrize("heard, command", [
    ("Wake up Guts, open Chrome", "open Chrome"),
    ("wake up guys open chrome", "open chrome"),
    ("hey wake up gats play believer", "play believer"),
    ("wake up guts", ""),
    ("open chrome", "open chrome"),
])
def test_strip_wake(heard, command):
    assert wake.strip_wake(heard) == command


def test_speech_after_wake_phrase():
    assert wake.speech_after_wake(_vosk("wake up guts [unk]", [1, 1, 1, 1]), ["wake up guts"])
    assert not wake.speech_after_wake(_vosk("[unk] wake up guts", [1, 1, 1, 1]), ["wake up guts"])


# ---------------- Hindi confirmations ----------------
def test_hindi_haan_and_nahi(monkeypatch):
    ran = []
    monkeypatch.setattr(T, "run", lambda n, a=None: ran.append(n) or T.Result("ok"))
    R.call_tool("voice", "power", {"action": "restart"})
    assert R.route("हां।", session="voice")["reply"] == "ok"
    R.call_tool("voice", "power", {"action": "restart"})
    assert R.route("नहीं", session="voice")["action"] == "cancelled"
    assert ran == ["power"]


# ---------------- salaam ----------------
@pytest.mark.parametrize("said", [
    "Assalam walaikum", "assalamualaikum", "Assalamu alaikum", "as-salamu alaykum",
    "Salaam", "salam guts", "Assalam o alaikum bhai",
    "अस्सलाम वालेकुम", "अस्सलामु अलैकुम", "सलाम", "असलम वालेकुम", "السلام علیکم",
])
def test_salaam_gets_walaikum_assalam(said):
    reply = R.route(said, session="s1")
    assert reply["action"] == "greet"
    assert reply["reply"] == "Walaikum assalam, sir! How can I help?"


@pytest.mark.parametrize("said", ["salaam bhai chrome kholo", "aslam ko message bhejo", "salad recipe"])
def test_salaam_inside_a_bigger_request_goes_to_the_llm(said):
    assert R.salaam_reply(R._norm(said)) is None


def test_system_prompt_rules():
    from personal_context import build_system_prompt
    prompt = build_system_prompt()
    assert "Never say \"Namaste\"" in prompt
    assert "'sir'" in prompt and "Never call the user 'bhai'" in prompt
    assert "Always reply in clean, natural English" in prompt


def test_only_the_wake_phrase_mid_chat_gets_yes_sir(convo):
    said, commands = convo(["volume up", "wake up guts", "next song"])
    assert commands == ["volume up", "next song"] and said == [R.INTRO, R.ACK]


# ---------------- speaking: cache and no double voice ----------------
@pytest.fixture
def tts(tmp_path, monkeypatch):
    played, sapi = [], []
    monkeypatch.setattr(voice, "_HAS_EDGE", True)
    monkeypatch.setattr(voice, "_CACHE_DIR", tmp_path / "tts_cache")
    monkeypatch.setattr(voice, "_play_mp3", lambda p: played.append(p))
    monkeypatch.setattr(voice, "_say_sapi", lambda t: sapi.append(t))

    def synth(text, path):
        with open(path, "wb") as f:
            f.write(b"mp3")
        return True
    monkeypatch.setattr(voice, "_synthesize", synth)
    return played, sapi, tmp_path / "tts_cache"


def test_short_reply_is_cached_next_to_its_final_place(tts):
    played, sapi, cache = tts
    assert voice._say_edge("Opening Chrome, sir.")
    files = list(cache.glob("*.mp3"))
    assert len(files) == 1 and not files[0].name.startswith("guts_tts_")
    assert voice._say_edge("Opening Chrome, sir.")          # second time: straight from cache
    assert played[-1] == str(files[0]) and sapi == []


def test_cache_failure_never_speaks_twice(tts, monkeypatch):
    played, sapi, cache = tts
    def broken(a, b):
        raise OSError(17, "The system cannot move the file to a different disk drive")
    monkeypatch.setattr(voice.os, "replace", broken)
    assert voice._say_edge("Volume up, sir.") is True       # spoken once, no offline repeat
    assert len(played) == 1 and sapi == []
    assert list(cache.glob("*")) == []                       # temp file cleaned up


def test_failed_synthesis_falls_back_without_leftovers(tts, monkeypatch):
    played, sapi, cache = tts
    monkeypatch.setattr(voice, "_synthesize", lambda t, p: (_ for _ in ()).throw(RuntimeError("offline")))
    assert voice._say_edge("Hello sir.") is False and played == []
    assert list(cache.glob("*")) == []
