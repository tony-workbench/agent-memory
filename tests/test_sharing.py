"""Say it once, every agent the user chose knows it."""
import pytest

from agent_memory.memory import Memory, MemoryError

U = "agent1user"          # the user's own address
RECIPE, ORDER, OTHER = "agent1recipe", "agent1order", "agent1stranger"


def veg(m, who=RECIPE, **kw):
    return m.remember(who, U, "self", "diet", {"text": "vegetarian"}, evidence="from now on I'm vegetarian", **kw)


def diet(m, who, task_id=None):
    r = m.recall(who, U, "self", ["diet"], task_id)
    return r["items"][0] if r["items"] else None


def test_without_sharing_each_agent_keeps_its_own():
    m = Memory()
    veg(m)
    assert diet(m, ORDER) is None


def test_shared_with_named_agents_reaches_them_with_where_it_came_from():
    m = Memory()
    m.grant(U, U, RECIPE, ["diet"])
    m.grant(U, U, ORDER, ["diet"])
    veg(m)
    got = diet(m, ORDER)
    assert got["value"] == {"text": "vegetarian"} and got["writer"] == RECIPE and got["shared"]
    assert got["evidence"] == "from now on I'm vegetarian"
    assert diet(m, OTHER) is None


def test_this_time_stays_with_the_agent_and_task():
    m = Memory()
    for a in (RECIPE, ORDER):
        m.grant(U, U, a, ["diet"])
    veg(m)
    m.remember(ORDER, U, "self", "diet", {"text": "chicken is fine"}, scope="task", task_id="t9")
    assert diet(m, ORDER, "t9")["value"] == {"text": "chicken is fine"}
    assert diet(m, RECIPE, "t9")["value"] == {"text": "vegetarian"}     # same task name, other agent
    assert diet(m, ORDER, "t10")["value"] == {"text": "vegetarian"}
    assert [h["task_id"] for h in m.history(RECIPE, U, "self", "diet")] == [None]


def test_from_now_on_change_reaches_everyone():
    m = Memory()
    for a in (RECIPE, ORDER):
        m.grant(U, U, a, ["diet"])
    veg(m)
    m.remember(ORDER, U, "self", "diet", {"text": "vegan"}, evidence="from now on vegan")
    assert diet(m, RECIPE)["value"] == {"text": "vegan"} and diet(m, RECIPE)["version"] == 2


def test_only_the_user_can_share_or_stop():
    m = Memory()
    with pytest.raises(MemoryError) as e:
        m.grant(ORDER, U, ORDER, ["diet"])
    assert e.value.code == "not_user"
    m.grant(U, U, ORDER, ["diet"])
    with pytest.raises(MemoryError):
        m.revoke(ORDER, U, RECIPE)


def test_read_only_share_cannot_write_or_forget():
    m = Memory()
    m.grant(U, U, RECIPE, ["diet"])
    m.grant(U, U, ORDER, ["diet"], write=False)
    veg(m)
    assert diet(m, ORDER)["value"] == {"text": "vegetarian"}
    for f in (lambda: veg(m, ORDER), lambda: m.forget(ORDER, U, "self", "diet")):
        with pytest.raises(MemoryError) as e:
            f()
        assert e.value.code == "read_only"


def test_stop_sharing_cuts_off_at_once():
    m = Memory()
    for a in (RECIPE, ORDER):
        m.grant(U, U, a, ["diet"])
    veg(m)
    rid = m.recall(ORDER, U, "self", ["diet"])["request_id"]
    m.revoke(U, U, ORDER)
    assert diet(m, ORDER) is None
    with pytest.raises(MemoryError) as e:
        m.replay(ORDER, rid)
    assert e.value.code == "not_shared"
    assert diet(m, RECIPE)["value"] == {"text": "vegetarian"}


def test_stop_beats_an_earlier_share_with_everyone():
    m = Memory()
    m.grant(U, U, "*", ["diet"])
    veg(m)
    m.revoke(U, U, ORDER, ["diet"])
    assert diet(m, ORDER) is None and diet(m, OTHER)["value"] == {"text": "vegetarian"}
    m.grant(U, U, RECIPE, ["*"])
    m.revoke(U, U, RECIPE, ["diet"])
    assert diet(m, RECIPE) is None
    m.grant(U, U, "*", ["diet"])          # sharing with everyone again lifts the stops
    assert diet(m, ORDER)["value"] == {"text": "vegetarian"}


def test_the_most_specific_grant_wins():
    m = Memory()
    m.grant(U, U, ORDER, ["*"], write=True)
    m.grant(U, U, ORDER, ["diet"], write=False)
    veg(m, who=U)
    with pytest.raises(MemoryError) as e:
        veg(m, who=ORDER)
    assert e.value.code == "read_only"


def test_read_only_agent_keeps_its_own_this_time_values():
    m = Memory()
    m.grant(U, U, ORDER, ["diet"], write=False)
    m.remember(ORDER, U, "self", "diet", {"text": "pizza"}, scope="task", task_id="t1")
    assert diet(m, ORDER, "t1")["value"] == {"text": "pizza"}
    assert diet(m, RECIPE, "t1") is None


def test_user_forget_also_clears_copies_agents_kept_privately():
    m = Memory()
    m.remember(ORDER, U, "self", "allergies", {"text": "peanuts"})        # never shared, kept privately
    m.remember(RECIPE, U, "self", "allergies", {"text": "peanuts"})       # kept before any grant
    m.grant(U, U, RECIPE, ["allergies"])
    m.forget(U, U, "self", "allergies")
    m.revoke(U, U, RECIPE)
    for a in (ORDER, RECIPE):
        assert m.recall(a, U, "self", ["allergies"])["missing"] == ["allergies"]
        assert all(h["value"] is None for h in m.history(a, U, "self", "allergies"))


def test_an_agents_forget_leaves_other_agents_private_retries_alone():
    m = Memory()
    m.grant(U, U, RECIPE, ["budget"])
    m.remember(ORDER, U, "self", "budget", {"amount": 9, "currency": "USD"}, idempotency_key="b")
    m.forget(RECIPE, U, "self", "budget")
    with pytest.raises(MemoryError) as e:
        m.remember(ORDER, U, "self", "budget", {"amount": 10, "currency": "USD"}, idempotency_key="b")
    assert e.value.code == "conflict"


def test_the_user_sees_their_library():
    m = Memory()
    veg(m, who=U)
    assert [x["key"] for x in m.library(U, U)] == ["diet"]


def test_every_agent_share_and_other_fields_stay_private():
    m = Memory()
    m.grant(U, U, "*", ["diet"])
    veg(m)
    m.remember(RECIPE, U, "self", "budget", {"amount": 20, "currency": "USD"})
    assert diet(m, OTHER)["value"] == {"text": "vegetarian"}
    assert m.recall(ORDER, U, "self", ["budget"])["missing"] == ["budget"]


def test_user_forget_reaches_every_agent_and_every_copy():
    m = Memory()
    for a in (RECIPE, ORDER):
        m.grant(U, U, a, ["diet"])
    veg(m, idempotency_key="k1")
    rid = m.recall(ORDER, U, "self", ["diet"])["request_id"]
    m.forget(U, U, "self", "diet")
    assert diet(m, RECIPE) is None and diet(m, ORDER) is None
    assert all(i["value"] is None and i["evidence"] is None for i in m.replay(ORDER, rid)["then"])
    assert all(h["value"] is None and h["evidence"] is None for h in m.history(U, U, "self", "diet"))
    veg(m, idempotency_key="k1")              # a late retry writes nothing
    assert diet(m, ORDER) is None


def test_another_users_shared_memory_is_separate():
    m = Memory()
    m.grant(U, U, ORDER, ["diet"])
    veg(m)
    assert m.recall(ORDER, "agent1someoneelse", "self", ["diet"])["missing"] == ["diet"]


A1 = "agent1q08l6w9lyguf75he07cdlpk8udvyd9q873rfnqxzzcj45fp0c3xgkq4jc7w"
A2 = "agent1qd92za48xsedusr2xpjvhn9m92ag3yd9n0hy493h6kdpkwk24j8uvpzyk9r"


def test_a_share_goes_only_to_the_agents_named_for_it():
    from agent_memory import learn
    m = Memory()
    text = f"share my diet with @{A1} but not @{A2}"
    out = learn.apply(m, U, U, None, [{"action": "share", "key": "diet", "agents": "named", "names": [A1]}],
                      {"diet": "text"}, text)
    assert out["shared"][0]["agents"] == [A1]
    assert m.access(A1, U, "diet") == "write" and m.access(A2, U, "diet") is None


def test_named_agents_never_takes_an_address_the_user_did_not_write():
    from agent_memory.learn import named_agents
    text = f"share my diet with @{A1} and @{A2}"
    assert named_agents(text, [A1[:14]]) == [A1]                    # a shortened copy of one address
    assert named_agents(text, ["agent1qmadeup" + "x" * 50]) == []    # not in the message
    assert named_agents(text, []) == []                              # two addresses, nothing said: ask
    assert named_agents(f"share with @{A1}", []) == [A1]              # one address: that one


def test_stop_with_everyone_for_one_field_beats_every_wider_share():
    m = Memory()
    m.grant(U, U, "*", ["*"])
    m.grant(U, U, ORDER, ["*"])
    m.revoke(U, U, "*", ["diet"])
    assert m.access(RECIPE, U, "diet") is None and m.access(ORDER, U, "diet") is None
    assert m.access(ORDER, U, "budget") == "write"       # other fields stay shared
    m.grant(U, U, "*", ["*"])                            # "share everything with everyone" again
    assert m.access(RECIPE, U, "diet") == "write"


def test_the_model_cannot_widen_a_named_share_to_everyone():
    from agent_memory import learn
    m = Memory()
    out = learn.apply(m, U, U, None, [{"action": "share", "key": "diet", "agents": "all", "names": []}],
                      {"diet": "text"}, f"share my diet with everyone except @{A1}")
    assert "shared" not in out and out["needs_agents"]           # asks instead of guessing
    assert m.access(A1, U, "diet") is None and m.access(A2, U, "diet") is None
    out = learn.apply(m, U, U, None, [{"action": "share", "key": "diet", "agents": "all", "names": []}],
                      {"diet": "text"}, "share my diet with every agent")
    assert out["shared"][0]["agents"] == ["*"]


def test_an_agents_forget_leaves_other_agents_waiting_and_this_time_values():
    from agent_memory import learn
    m = Memory()
    m.grant(U, U, RECIPE, ["diet"])
    m.grant(U, U, ORDER, ["diet"])
    veg(m)
    m.remember(ORDER, U, "self", "diet", {"text": "pescatarian"}, scope="task", task_id="t1")
    unsure = {"action": "set", "key": "diet", "subject": "self", "value": {"text": "vegan"}, "scope": "profile",
              "certain": False}
    learn.apply(m, OTHER, U, None, [unsure], {"diet": "text"})
    m.forget(RECIPE, U, "self", "diet")
    assert diet(m, ORDER) is None                                       # the shared value is gone
    assert diet(m, ORDER, "t1")["value"] == {"text": "pescatarian"}      # Order Agent's tonight value stays
    assert m.store.db.execute("SELECT COUNT(*) FROM pending WHERE caller=?", (OTHER,)).fetchone()[0] == 1
