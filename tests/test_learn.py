from agent_memory import learn
from agent_memory.extract import parse
from agent_memory.memory import Memory

F = {"budget": "money", "likes": "text"}


def test_check_money_and_defaults():
    c = learn.check({"action": "set", "key": "budget", "subject": "Mom", "value": {"amount": "30", "currency": "usd"}}, F)
    assert c["value"] == {"amount": 30, "currency": "USD"} and c["subject"] == "mom" and c["scope"] == "task"


def test_check_drops_bad_candidates():
    assert learn.check({"action": "set", "key": "password", "value": {"text": "x"}}, F) is None
    assert learn.check({"action": "set", "key": "budget", "value": {"amount": "lots"}}, F) is None
    assert learn.check({"action": "set", "key": "budget", "value": {"amount": -5}}, F) is None
    assert learn.check({"action": "delete-all", "key": "budget"}, F) is None


def test_unsure_waits_then_yes_saves_and_no_drops():
    m = Memory()
    c = {"action": "set", "key": "likes", "subject": "mom", "value": {"text": "tea"}, "scope": "profile", "certain": False}
    p = learn.apply(m, "a", "u", "t1", [c], F)["pending"][0]
    assert m.recall("a", "u", "mom", ["likes"])["missing"] == ["likes"]
    assert learn.confirm(m, "a", "u", p["pending_id"], True)["saved"]
    assert m.recall("a", "u", "mom", ["likes"])["items"][0]["value"] == {"text": "tea"}
    p2 = learn.apply(m, "a", "u", "t1", [{**c, "value": {"text": "coffee"}}], F)["pending"][0]
    assert learn.confirm(m, "a", "u", p2["pending_id"], False) == {"pending_id": p2["pending_id"], "saved": False}
    assert learn.confirm(m, "other", "u", p2["pending_id"], True) is None


def test_parse_tolerates_code_fences():
    assert parse('```json\n{"candidates": [{"action": "ask", "key": "budget"}]}\n```')[0]["action"] == "ask"
