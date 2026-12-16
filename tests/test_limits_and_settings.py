"""Limits, settings, retries of the model call, and all-or-nothing writes."""
import importlib.util
import json
import pathlib
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from agent_memory import agent, billing, extract, learn
from agent_memory.memory import MAX_KEYS, MAX_VALUE, Memory, MemoryError

FIELDS = {"likes": "text"}


class Refused(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f"status {status}")
        self.status_code = status
        self.response = SimpleNamespace(headers=headers or {})


def client(*answers):
    """A stand-in for the ASI:One client: raises or returns the answers in turn, and counts the calls."""
    left, calls = list(answers), []

    def create(**kw):
        calls.append(kw)
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=a))])
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), calls


@pytest.fixture
def waits(monkeypatch):
    seen = []
    monkeypatch.setattr(extract.time, "sleep", seen.append)
    return seen


def test_a_refused_request_is_not_sent_again(waits):
    c, calls = client(Refused(401))
    with pytest.raises(RuntimeError, match="after 1 tries"):
        extract.extract("hi", FIELDS, client=c)
    assert len(calls) == 1 and waits == []


def test_busy_waits_as_long_as_asked_then_longer(waits):
    c, calls = client(Refused(429, {"retry-after": "7"}), Refused(503), "", '{"candidates": []}')
    assert extract.extract("hi", FIELDS, client=c)[0] == []
    assert waits == [7.0, 2.0, 4.0] and len(calls) == 4
    assert all(k["max_tokens"] == extract.MAX_OUT for k in calls)


def test_retries_are_capped(waits):
    c, calls = client(*[Refused(500)] * 3)
    with pytest.raises(RuntimeError, match="after 3 tries"):
        extract.extract("hi", FIELDS, client=c, retries=2)
    assert len(calls) == 3


def test_too_large_values_and_too_many_keys_are_refused():
    m = Memory()
    with pytest.raises(MemoryError, match="at most"):
        m.remember("a", "u", "self", "likes", {"text": "x" * MAX_VALUE})
    many = [f"k{i}" for i in range(MAX_KEYS + 1)]
    for call in (lambda: m.recall("a", "u", "self", many), lambda: m.grant("u", "u", "a", many),
                 lambda: m.revoke("u", "u", "a", many)):
        with pytest.raises(MemoryError, match="at most"):
            call()


@pytest.mark.parametrize("text", ["José 🌶️", "أحب الشاي", "辣的面条", "Zoë’s crème brûlée"])
def test_any_language_comes_back_unchanged(text):
    m = Memory()
    learn.apply(m, "a", "مريم", "t", [{"action": "set", "subject": "Zoë", "key": "likes", "value": {"text": text},
                                       "scope": "profile"}], FIELDS)
    assert m.recall("a", "مريم", "zoë", ["likes"])["items"][0]["value"] == {"text": text}


def test_a_stop_that_fails_half_way_changes_nothing():
    m = Memory()
    m.grant("u", "u", "a", ["diet"])
    with pytest.raises(sqlite3.IntegrityError):   # the second key cannot be stored
        m.revoke("u", "u", "a", ["diet", None])
    assert m.access("a", "u", "diet") == "write"


def test_two_yes_answers_at_once_save_one_value():
    m = Memory()
    p = learn.apply(m, "a", "u", "t", [{"action": "set", "key": "likes", "value": {"text": "tea"}, "scope": "profile",
                                        "certain": False}], FIELDS)["pending"][0]["pending_id"]
    got = []
    threads = [threading.Thread(target=lambda: got.append(learn.confirm(m, "a", "u", p, True))) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(bool(g) for g in got) == 1 and len(m.history("a", "u", "self", "likes")) == 1


@pytest.mark.parametrize("name,value", [("AGENT_MEMORY_NETWORK", "testnot"), ("AGENT_MEMORY_PRICE", "free"),
                                        ("AGENT_MEMORY_PACK_CALLS", "many")])
def test_a_wrong_setting_is_named_at_the_start(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        billing.settings()


def test_no_seed_no_start(monkeypatch):
    monkeypatch.delenv("AGENT_MEMORY_SEED", raising=False)
    with pytest.raises(RuntimeError, match="AGENT_MEMORY_SEED"):
        agent.build(Memory())


def test_the_panel_shows_one_user_and_nothing_of_others(monkeypatch, tmp_path):
    db = str(tmp_path / "m.db")
    m = Memory(db)
    m.grant("u", "u", "a", ["diet"])
    m.remember("a", "u", "self", "diet", {"text": "vegan"})
    m.remember("u2", "u2", "self", "diet", {"text": "keto"})
    monkeypatch.setenv("AGENT_MEMORY_DB", db)
    monkeypatch.setenv("PANEL_USER", "u")
    path = pathlib.Path(__file__).parents[1] / "scripts" / "panel.py"
    spec = importlib.util.spec_from_file_location("panel", path)
    panel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel)
    s = panel.state()
    assert [c["value"] for c in s["cards"]] == ["vegan"] and "keto" not in json.dumps(s)
