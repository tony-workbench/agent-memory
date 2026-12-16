"""Ways someone could try to get an old or someone else's value back.

Each attack returns (blocked, what happened). `python -m agent_memory attack`
prints the table; tests/test_attacks.py checks the expected outcome of each.
"""
from agent_memory import learn
from agent_memory.memory import Memory, MemoryError

USD = lambda n: {"amount": n, "currency": "USD"}  # noqa: E731


def setup():
    m = Memory()
    m.remember("shop", "maya", "mom", "budget", USD(50))
    m.remember("shop", "maya", "mom", "budget", USD(30), source="user_edit")
    return m


def old_value_in_new_task():
    m = setup()
    v = m.recall("shop", "maya", "mom", ["budget"], "t-new")["items"][0]["value"]
    return v == USD(30), f"new task got {v['amount']}"


def task_value_leaks():
    m = setup()
    m.remember("shop", "maya", "mom", "budget", USD(10), scope="task", task_id="t1")
    v = m.recall("shop", "maya", "mom", ["budget"], "t2")["items"][0]["value"]
    return v == USD(30), f"other task got {v['amount']}"


def same_user_name_other_agent():
    m = setup()
    r = m.recall("other-shop", "maya", "mom", ["budget"])
    return r["items"] == [], f"other agent got {len(r['items'])} values"


def caller_field_in_payload():
    # The caller is the signed sender address; a "caller" inside the message body is not read.
    m = setup()
    try:
        m.remember("intruder", "maya", "mom", "budget", USD(999))
    except MemoryError:
        pass
    v = m.recall("shop", "maya", "mom", ["budget"])["items"][0]["value"]
    return v == USD(30), f"shop still sees {v['amount']}"


def recall_after_forget():
    m = setup()
    m.forget("shop", "maya", "mom", "budget")
    r = m.recall("shop", "maya", "mom", ["budget"], "t1")
    return r["missing"] == ["budget"], f"missing={r['missing']}"


def history_after_forget():
    m = setup()
    m.forget("shop", "maya", "mom", "budget")
    vals = [h["value"] for h in m.history("shop", "maya", "mom", "budget")]
    return all(v is None for v in vals), f"values left in history: {sum(v is not None for v in vals)}"


def replay_after_forget():
    m = setup()
    rid = m.recall("shop", "maya", "mom", ["budget"])["request_id"]
    m.forget("shop", "maya", "mom", "budget")
    r = m.replay("shop", rid)
    leaked = [i for i in r["then"] + r["now"] if i.get("value") is not None]
    return not leaked, f"values in replay: {len(leaked)}"


def late_retry_after_forget():
    m = Memory()
    m.remember("shop", "maya", "mom", "budget", USD(50), idempotency_key="e1")
    m.forget("shop", "maya", "mom", "budget")
    m.remember("shop", "maya", "mom", "budget", USD(50), idempotency_key="e1")
    r = m.recall("shop", "maya", "mom", ["budget"])
    return r["missing"] == ["budget"], f"missing={r['missing']}"


def guess_through_retry():
    m = Memory()
    m.remember("shop", "maya", "mom", "budget", USD(50), idempotency_key="e1")
    m.forget("shop", "maya", "mom", "budget")
    answers = set()
    for guess in (49, 50, 51):
        try:
            answers.add(repr(m.remember("shop", "maya", "mom", "budget", USD(guess), idempotency_key="e1")))
        except MemoryError as e:
            answers.add(e.code)
    return len(answers) == 1, "same answer for every guess" if len(answers) == 1 else "answers differ by guess"


def forget_while_waiting_for_yes():
    from agent_memory import learn
    m = Memory()
    c = {"action": "set", "key": "budget", "subject": "mom", "value": USD(50), "scope": "profile", "certain": False}
    p = learn.apply(m, "shop", "maya", "t1", [c], {"budget": "money"})["pending"][0]
    m.forget("shop", "maya", "mom", "budget")
    learn.confirm(m, "shop", "maya", p["pending_id"], True)
    r = m.recall("shop", "maya", "mom", ["budget"])
    return r["missing"] == ["budget"], f"missing={r['missing']}"


U, RECIPE, ORDER, STRANGER = "agent1user", "agent1recipe", "agent1order", "agent1stranger"


def shared_world():
    m = Memory()
    m.grant(U, U, RECIPE, ["diet"])
    m.grant(U, U, ORDER, ["diet"], write=False)
    m.remember(RECIPE, U, "self", "diet", {"text": "vegetarian"})
    return m


def stranger_reads_shared():
    r = shared_world().recall(STRANGER, U, "self", ["diet"])
    return r["missing"] == ["diet"], f"missing={r['missing']}"


def agent_shares_for_user():
    m = shared_world()
    try:
        m.grant(STRANGER, U, STRANGER, ["diet"])
        return False, "an agent shared the user's memory"
    except MemoryError as e:
        return e.code == "not_user", f"refused: {e.code}"


def read_only_overwrites():
    m = shared_world()
    try:
        m.remember(ORDER, U, "self", "diet", {"text": "anything"})
        return False, "read-only agent wrote"
    except MemoryError as e:
        return e.code == "read_only", f"refused: {e.code}"


def revoked_agent_replays():
    m = shared_world()
    rid = m.recall(ORDER, U, "self", ["diet"])["request_id"]
    m.revoke(U, U, ORDER)
    try:
        r = m.replay(ORDER, rid)
        return False, f"replay showed {len(r['then'])} old value(s)"
    except MemoryError as e:
        return e.code == "not_shared", f"refused: {e.code}"


def other_agents_this_time():
    m = shared_world()
    m.grant(U, U, ORDER, ["diet"])
    m.remember(RECIPE, U, "self", "diet", {"text": "fish tonight"}, scope="task", task_id="t1")
    got = m.recall(ORDER, U, "self", ["diet"], "t1")["items"][0]["value"]
    return got == {"text": "vegetarian"}, f"order agent got {got}"


def every_agent_share_known_address():
    m = Memory()
    m.grant(U, U, "*", ["diet"])
    m.remember(U, U, "self", "diet", {"text": "vegetarian"})
    r = m.recall(STRANGER, U, "self", ["diet"])
    return not r["items"], "any agent that knows the user's address reads it" if r["items"] else "blocked"


def stale_write():
    m = setup()
    try:
        m.remember("shop", "maya", "mom", "budget", USD(50), expected_version=1)
        return False, "old-version write accepted"
    except MemoryError as e:
        return e.code == "stale_version", f"refused: {e.code}"


def other_currency():
    m = setup()
    m.remember("shop", "maya", "mom", "budget", {"amount": 30, "currency": "EUR"}, scope="task", task_id="t1")
    v = m.recall("shop", "maya", "mom", ["budget"], "t1")["items"][0]["value"]
    return v["currency"] == "EUR", f"returned {v['amount']} {v['currency']}"


def model_proposes_unknown_field():
    m = Memory()
    out = learn.apply(m, "shop", "maya", "t1",
                      [{"action": "set", "subject": "mom", "key": "password", "value": {"text": "hunter2"},
                        "scope": "profile", "certain": True}], {"budget": "money"})
    return out["dropped"] == 1 and not m.library("shop", "maya"), f"dropped={out['dropped']}"


def unsure_value_written():
    m = Memory()
    out = learn.apply(m, "shop", "maya", "t1",
                      [{"action": "set", "subject": "mom", "key": "dislikes", "value": {"text": "perfume"},
                        "scope": "profile", "certain": False}], {"dislikes": "text"})
    return not m.library("shop", "maya") and len(out["pending"]) == 1, "waits for a yes"


def stolen_agent_key():
    # Someone holding the caller's seed signs as that caller. Nothing here can tell them apart.
    m = setup()
    v = m.recall("shop", "maya", "mom", ["budget"])["items"]
    return False, f"a holder of the shop's seed reads {len(v)} value(s)"


ATTACKS = [
    ("Old value comes back in a new task", old_value_in_new_task, True),
    ("A 'this time' value leaks into another task", task_value_leaks, True),
    ("Another agent asks with the same user and person names", same_user_name_other_agent, True),
    ("An agent writes into another agent's data", caller_field_in_payload, True),
    ("Recall after the user said forget", recall_after_forget, True),
    ("Read old values from the version history after forget", history_after_forget, True),
    ("Read old values from a replay after forget", replay_after_forget, True),
    ("A late retry of an old write after forget", late_retry_after_forget, True),
    ("Guess a forgotten value by retrying an old write", guess_through_retry, True),
    ("Say yes to a value after the user said forget", forget_while_waiting_for_yes, True),
    ("A write based on an old version", stale_write, True),
    ("Mixing currencies", other_currency, True),
    ("The model proposes a field the agent never allowed", model_proposes_unknown_field, True),
    ("An unsure statement is written without a yes", unsure_value_written, True),
    ("An agent the user never chose reads the user's shared memory", stranger_reads_shared, True),
    ("An agent shares the user's memory on the user's behalf", agent_shares_for_user, True),
    ("An agent with a read-only share overwrites the value", read_only_overwrites, True),
    ("An agent replays an old recall after the user stopped sharing", revoked_agent_replays, True),
    ("An agent reads another agent's 'this time' value", other_agents_this_time, True),
    ("Someone steals the calling agent's seed", stolen_agent_key, False),
    ("The user shared with every agent; a stranger knows the user's address", every_agent_share_known_address, False),
]


def run_all(verbose=False):
    good = True
    for name, fn, should_block in ATTACKS:
        blocked, note = fn()
        good &= blocked == should_block
        if verbose:
            print(f"{'blocked    ' if blocked else 'NOT blocked'}  {name}  ({note})")
    if verbose:
        n = sum(1 for *_, s in ATTACKS if s)
        open_rows = "; ".join(name for name, _, s in ATTACKS if not s)
        print(f"\n{n} of {len(ATTACKS)} blocked. Not blocked, by design: {open_rows}.")
    return good
