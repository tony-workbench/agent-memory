"""The ASI:One chat path, with the model call replaced by fixed candidates."""
from agent_memory import agent
from agent_memory.memory import Memory


def fake(cands):
    return lambda text, fields, subjects, **kw: (cands, "")


def test_chat_save_ask_unsure_forget(monkeypatch):
    m = Memory()
    budget = {"action": "set", "subject": "self", "key": "budget", "value": {"amount": 30, "currency": "USD"},
              "scope": "profile", "certain": True}
    monkeypatch.setattr(agent, "extract", fake([budget]))
    assert agent.chat_reply(m, "user1", "From now on my budget is $30.", "s1") == \
        "Saved budget: 30 USD, from now on (v1)."
    monkeypatch.setattr(agent, "extract", fake([{"action": "ask", "subject": "self", "key": "budget"}]))
    assert agent.chat_reply(m, "user1", "What's my budget?", "s2") == "budget: 30 USD (from now on, v1)."
    assert agent.chat_reply(m, "user2", "What's my budget?", "s2") == "I have no budget saved."
    monkeypatch.setattr(agent, "extract", fake([{**budget, "key": "likes", "value": {"text": "tea"}, "certain": False}]))
    assert "Reply yes or no" in agent.chat_reply(m, "user1", "I think I like tea", "s3")
    assert agent.chat_reply(m, "user1", "yes", "s3") == "Saved likes: tea."
    monkeypatch.setattr(agent, "extract", fake([{"action": "forget", "subject": "self", "key": "budget"}]))
    assert agent.chat_reply(m, "user1", "Forget my budget", "s4").startswith("Forgot budget")
    monkeypatch.setattr(agent, "extract", fake([]))
    assert agent.chat_reply(m, "user1", "thanks", "s5").startswith("Nothing to save")


ORDER = "agent1q08l6w9lyguf75he07cdlpk8udvyd9q873rfnqxzzcj45fp0c3xgkq4jc7w"


def test_user_shares_and_stops_sharing_in_chat(monkeypatch):
    m = Memory()
    me = "agent1qme"
    diet = {"action": "set", "subject": "self", "key": "diet", "value": {"text": "vegetarian"},
            "scope": "profile", "certain": True}
    monkeypatch.setattr(agent, "extract", fake([{"action": "share", "key": "diet", "agents": "named"}]))
    assert agent.chat_reply(m, me, f"share my diet with @{ORDER}", "s1") == "Shared your diet with 1 agent(s)."
    assert agent.chat_reply(m, me, "share my diet", "s1") == "Which agents? Mention them with @ in the same message."
    monkeypatch.setattr(agent, "extract", fake([diet]))
    agent.chat_reply(m, me, "From now on I'm vegetarian", "s2")
    assert m.recall(ORDER, me, "self", ["diet"])["items"][0]["value"] == {"text": "vegetarian"}
    monkeypatch.setattr(agent, "extract", fake([{"action": "unshare", "key": "*", "agents": "named"}]))
    assert agent.chat_reply(m, me, f"stop sharing with @{ORDER}", "s3") == "Stopped sharing your memory with them."
    assert m.recall(ORDER, me, "self", ["diet"])["missing"] == ["diet"]


def test_an_agent_cannot_share_on_the_users_behalf(monkeypatch):
    from agent_memory import learn
    m = Memory()
    out = learn.apply(m, ORDER, "agent1qme", None, [{"action": "share", "key": "diet", "agents": "all"}],
                      agent.CHAT_FIELDS, "share everything")
    assert out["dropped"] == 1 and m.grants("agent1qme") == []


def test_a_very_long_message_never_reaches_the_model(monkeypatch):
    monkeypatch.setattr(agent, "extract", lambda *a, **k: 1 / 0)
    assert agent.chat_reply(Memory(), "user1", "x" * (agent.MAX_TEXT + 1), "s1").startswith("That message is too long")
