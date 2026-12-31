import pytest

from core import tools as T


def test_every_schema_is_well_formed():
    for s in T.schemas():
        fn = s["function"]
        assert s["type"] == "function" and fn["name"] in T.TOOLS and fn["description"]
        props = fn["parameters"]["properties"]
        assert set(fn["parameters"]["required"]) <= set(props)


def test_read_only_names_are_real_tools():
    assert T.READ_ONLY <= set(T.TOOLS)


def test_unknown_tool():
    res = T.run("format_c_drive", {})
    assert not res.ok and "Unknown tool" in res.text


def test_missing_required_argument():
    res = T.run("get_weather", {})
    assert not res.ok and "city" in res.text


def test_extra_arguments_are_dropped(monkeypatch):
    seen = {}

    def fn(city):
        seen["city"] = city
        return T.Result("ok")
    monkeypatch.setitem(T.TOOLS, "get_weather", T.Tool(
        "get_weather", "x", {"city": T.S("c")}, fn, required=["city"]))
    assert T.run("get_weather", {"city": "Pune", "evil": "rm -rf"}).ok
    assert seen == {"city": "Pune"}


def test_tool_exception_becomes_a_result(monkeypatch):
    def boom():
        raise OSError("disk gone")
    monkeypatch.setitem(T.TOOLS, "tell_joke", T.Tool("tell_joke", "x", {}, boom))
    res = T.run("tell_joke")
    assert not res.ok and "disk gone" in res.text


@pytest.mark.parametrize("name, args", [
    ("power", {"action": "shutdown"}),
    ("close_app", {"app": "chrome"}),
    ("cancel_reminders", {}),
])
def test_risky_tools_always_ask(name, args):
    assert T.needs_confirm(name, args)


def test_safe_tools_run_directly_normally():
    assert T.needs_confirm("open_website", {"site": "github"}) is None
    assert T.needs_confirm("remember_fact", {"key": "a", "value": "b"}) is None


def test_after_web_content_actions_need_a_yes():
    q = T.needs_confirm("open_website", {"site": "evil.example"}, untrusted_context=True)
    assert q and "evil.example" in q
    assert T.needs_confirm("remember_fact", {"key": "a", "value": "b"}, untrusted_context=True)


def test_after_web_content_reading_is_still_free():
    for name in T.READ_ONLY:
        assert T.needs_confirm(name, {}, untrusted_context=True) is None
