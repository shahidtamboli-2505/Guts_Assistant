import json
from types import SimpleNamespace

import pytest

from modules import chrome_profiles as C
from modules import intent_router as R
from modules import memory
from core import tools as T


# ---------------- Chrome profiles ----------------
@pytest.fixture
def chrome(tmp_path, monkeypatch):
    state = {"profile": {
        "profiles_order": ["Default", "Profile 1", "Profile 2", "Profile 3", "Profile 4"],
        "info_cache": {
            "Default":   {"name": "Alex", "gaia_name": "Alex D", "user_name": "alex.main@example.com",
                          "shortcut_name": "Alex (personal)"},
            "Profile 1": {"name": "Bgmi", "user_name": "bgmi.player@example.com", "shortcut_name": "Bgmi"},
            "Profile 2": {"name": "college.example", "gaia_name": "DOE ALEX", "user_name": "student@college.example",
                          "shortcut_name": "DOE ALEX (college.example)"},
            "Profile 3": {"name": "Alex", "user_name": "demoacct.work@example.com", "shortcut_name": "Alex"},
            "Profile 4": {"name": "Work", "user_name": "", "shortcut_name": "Work"},
        }}}
    f = tmp_path / "Local State"
    f.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(C, "LOCAL_STATE", f)
    monkeypatch.setattr(C, "_chrome_exe", lambda: "chrome.exe")
    launched = []
    monkeypatch.setattr(C.subprocess, "Popen", lambda args, **k: launched.append(args) or SimpleNamespace(poll=lambda: 0))
    return launched


@pytest.mark.parametrize("said, folder", [
    ("bgmi", "Profile 1"),
    ("bgmi wala account", "Profile 1"),
    ("college", "Profile 2"),
    ("my college account", "Profile 2"),
    ("demoacct", "Profile 3"),
    ("demoacct.work@example.com", "Profile 3"),
    ("work", "Profile 4"),
    ("second", "Profile 1"),
    ("default", "Default"),
])
def test_find_profile(chrome, said, folder):
    p, choices = C.find_profile(said)
    assert p and p["dir"] == folder and choices == []


def test_same_name_twice_asks_which_one(chrome):
    p, choices = C.find_profile("alex")
    assert p is None and {c["dir"] for c in choices} == {"Default", "Profile 3"}
    reply = C.open_chrome("alex")
    assert "Which one" in reply and chrome == []


def test_unknown_profile_lists_the_real_ones(chrome):
    reply = C.open_chrome("netflix")
    assert "Bgmi" in reply and chrome == []


def test_open_profile_and_search(chrome):
    reply = C.open_chrome("college", search="python tutorial")
    assert chrome == [["chrome.exe", "--profile-directory=Profile 2",
                       "https://www.google.com/search?q=python+tutorial"]]
    assert "college.example" in reply and reply.endswith("sir.")


def test_youtube_search_in_profile(chrome):
    C.open_chrome("bgmi", search="lofi", search_on="youtube")
    assert chrome[0][-1] == "https://www.youtube.com/results?search_query=lofi"


def test_site_in_profile_and_bad_site(chrome):
    C.open_chrome("demoacct", site="gmail")
    assert chrome[0] == ["chrome.exe", "--profile-directory=Profile 3", "https://mail.google.com"]
    assert "doesn't look like a website" in C.open_chrome("demoacct", site="--disable-security")
    assert len(chrome) == 1                          # nothing that looks like a flag is passed


def test_no_emails_in_the_tool_description(chrome):
    assert all("@" not in name for name in C.profile_names())


# ---------------- Hinglish fast path ----------------
@pytest.mark.parametrize("said, tool, args", [
    ("Chrome kholo bhai", "open_app", {"app": "chrome"}),
    ("YouTube open kar", "open_website", {"site": "youtube"}),
    ("google chrome kholo", "open_app", {"app": "google chrome"}),
    ("guts please open notepad sir", "open_app", {"app": "notepad"}),
    ("gaana change karo", "media", {"action": "next"}),
    ("change the song", "media", {"action": "next"}),
    ("song badlo", "media", {"action": "next"}),
    ("gaana band karo", "media", {"action": "play_pause"}),
    ("play music", "media", {"action": "play_pause"}),
    ("play believer", "play_on_youtube", {"query": "believer"}),
    ("arijit ke gaane chalao", "play_on_youtube", {"query": "arijit ke gaane"}),
    ("awaaz badhao", "volume", {"action": "up"}),
    ("volume kam karo", "volume", {"action": "down"}),
    ("search python tutorials", "open_google_search", {"query": "python tutorials"}),
    ("python tutorials search karo", "open_google_search", {"query": "python tutorials"}),
    ("search lofi beats on youtube", "open_google_search", {"query": "lofi beats", "on": "youtube"}),
    ("youtube pe lofi search karo", "open_google_search", {"query": "lofi", "on": "youtube"}),
    ("notepad band karo", "close_app", {"app": "notepad"}),
    ("screenshot lo", "screenshot", {}),
    ("open chrome with my demoacct account", "chrome", {"profile": "my demoacct account"}),
    ("demoacct account se chrome kholo", "chrome", {"profile": "demoacct"}),
])
def test_hinglish_commands_skip_the_llm(said, tool, args):
    assert R._fast_path(R._norm(said)) == (tool, args)


@pytest.mark.parametrize("said", ["how do i open chrome", "tell me about chrome", "what is python"])
def test_questions_still_go_to_the_llm(said):
    assert R._fast_path(R._norm(said)) is None


def test_fast_commands_are_remembered_for_follow_ups(monkeypatch):
    monkeypatch.setattr(T, "run", lambda n, a=None: T.Result("Opening Chrome, sir."))
    R.route("open chrome", session="s1")
    assert memory.recent_messages() == [
        {"role": "user", "content": "open chrome"},
        {"role": "assistant", "content": "Opening Chrome, sir."},
    ]


def test_chrome_tool_is_registered_with_profile_names():
    assert "chrome" in T.TOOLS and "profile" in T.TOOLS["chrome"].params


def test_profile_plus_search_is_left_to_the_llm():
    assert R._fast_path(R._norm("open chrome with my demoacct account and search python decorators")) is None


@pytest.mark.parametrize("said", ["search lofi on youtube in bgmi account", "bgmi account me youtube kholo",
                                  "play believer in my work profile"])
def test_anything_in_a_profile_goes_to_the_llm(said):
    assert R._fast_path(R._norm(said)) is None


@pytest.mark.parametrize("said", ["pehla", "mera pahla chrome", "first"])
def test_first_profile_in_hindi_or_english(chrome, said):
    p, _ = C.find_profile(said)
    assert p["dir"] == "Default"


def test_same_google_name_prefers_matching_email(monkeypatch):
    people = [{"dir": d, "name": "Alex", "gaia": "Alex Doe", "email": e, "label": "Alex"}
              for d, e in [("Default", "alexhome@example.com"), ("Profile 2", "alexdoe321@example.com"),
                           ("Profile 15", "alexalt321@example.com")]]
    monkeypatch.setattr(C, "list_profiles", lambda: people)
    assert C.find_profile("alex doe")[0]["dir"] == "Profile 2"
    assert C.find_profile("alexalt")[0]["dir"] == "Profile 15"


def test_unknown_nickname_is_not_guessed(chrome):
    p, choices = C.find_profile("ajju")
    assert p is None and choices == []
