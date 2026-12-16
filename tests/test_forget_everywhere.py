"""Forget must leave nothing behind: not in retries, not in values waiting for a yes."""
from agent_memory import learn
from agent_memory.memory import Memory, MemoryError

F = {"allergies": "sensitive", "budget": "money"}


def test_retry_after_forget_reveals_nothing():
    m = Memory()
    first = m.remember("a", "u", "mom", "budget", {"amount": 50, "currency": "USD"}, idempotency_key="k1")
    m.forget("a", "u", "mom", "budget")
    for guess in (50, 51):   # right or wrong guess: same answer, nothing written
        assert m.remember("a", "u", "mom", "budget", {"amount": guess, "currency": "USD"},
                          idempotency_key="k1") == first
    assert m.recall("a", "u", "mom", ["budget"])["missing"] == ["budget"]
    body = m.store.db.execute("SELECT body FROM idempotency").fetchone()[0]
    assert "50" not in body


def test_forget_drops_values_waiting_for_a_yes():
    m = Memory()
    c = {"action": "set", "key": "allergies", "subject": "mom", "value": {"text": "peanuts"}, "scope": "profile"}
    p = learn.apply(m, "a", "u", "t1", [c], F)["pending"][0]
    m.forget("a", "u", "mom", "allergies")
    assert learn.confirm(m, "a", "u", p["pending_id"], True) is None
    assert m.recall("a", "u", "mom", ["allergies"])["missing"] == ["allergies"]


def test_subject_case_does_not_split_a_person():
    m = Memory()
    m.remember("a", "u", "Mom", "budget", {"amount": 30, "currency": "USD"})
    assert m.recall("a", "u", "mom", ["budget"])["items"][0]["value"]["amount"] == 30
    m.forget("a", "u", "MOM", "budget")
    assert m.recall("a", "u", "Mom", ["budget"])["missing"] == ["budget"]


def test_this_time_without_a_task_is_reported_not_lost():
    m = Memory()
    c = {"action": "set", "key": "budget", "subject": "self", "value": {"amount": 20}, "scope": "task"}
    out = learn.apply(m, "a", "u", None, [c], F)
    assert out["needs_task_id"][0]["key"] == "budget" and out["dropped"] == 0


def test_confirm_keeps_the_item_if_saving_fails(monkeypatch):
    m = Memory()
    c = {"action": "set", "key": "allergies", "subject": "self", "value": {"text": "dust"}, "scope": "profile"}
    p = learn.apply(m, "a", "u", "t1", [c], F)["pending"][0]
    def boom(*a, **k): raise MemoryError("bad_request", "x")
    monkeypatch.setattr(m, "remember", boom)
    try:
        learn.confirm(m, "a", "u", p["pending_id"], True)
    except MemoryError:
        pass
    assert m.store.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0] == 1


def test_bad_numbers_and_unknown_kinds_are_dropped():
    for bad in ("NaN", "inf", "-inf", 10 ** 400):
        assert learn.check({"action": "set", "key": "budget", "value": {"amount": bad}}, F) is None
    assert learn.check({"action": "set", "key": "budget", "value": {"text": "x"}}, {"budget": "weird"}) is None
