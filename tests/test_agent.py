"""The Fetch.ai agent itself: who a message speaks for, the payment stop, and answers when something breaks."""
import asyncio
import logging
from types import SimpleNamespace

import pytest
from uagents import Agent
from uagents_core.contrib.protocols.payment import RequestPayment

from agent_memory import agent as service
from agent_memory.memory import Memory
from agent_memory.protocol import Grant, Learn, Recall, Remember


@pytest.fixture
def serve(monkeypatch):
    """send(sender, message) -> what the agent sent back, with no network."""
    async def stay_here(self, manifest):
        pass
    monkeypatch.setattr(Agent, "publish_manifest", stay_here)   # otherwise making the agent calls Agentverse
    memory = Memory()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)   # uagents takes the current one when the agent is made
    a = service.build(memory, local=True, port=8199, seed="only for this test")
    handlers = {m.build_schema_digest(m): a._signed_message_handlers[m.build_schema_digest(m)]
                for m in (Grant, Learn, Recall, Remember)}

    def send(sender, message):
        out = []

        async def reply(to, m):
            assert to == sender
            out.append(m)
        ctx = SimpleNamespace(send=reply, logger=logging.getLogger("test"), session="s")
        loop.run_until_complete(handlers[type(message).build_schema_digest(type(message))](ctx, sender, message))
        return out
    yield memory, send
    loop.close()
    asyncio.set_event_loop(None)


def test_the_signed_sender_is_the_caller(serve):
    memory, send = serve
    assert send("recipe", Remember(user="maya", key="diet", value={"text": "vegan"}))[0].ok
    assert send("order", Recall(user="maya", keys=["diet"]))[0].data["missing"] == ["diet"]
    assert send("order", Grant(agent="order", keys=["diet"]))[0].ok   # shares the sender's own memory, not Maya's
    assert send("order", Recall(user="maya", keys=["diet"]))[0].data["missing"] == ["diet"]
    assert memory.grants("maya") == []


def test_without_calls_left_nothing_runs_and_a_payment_is_asked_for(serve, monkeypatch):
    memory, send = serve
    monkeypatch.setenv("AGENT_MEMORY_FREE_CALLS", "0")
    first, second = send("a", Remember(user="maya", key="diet", value={"text": "vegan"}))
    assert first.error.startswith("payment_required") and isinstance(second, RequestPayment)
    assert second.reference in second.description and memory.store.keys("a", "maya") == []


def test_a_caller_is_answered_when_the_model_fails_or_the_text_is_too_long(serve, monkeypatch):
    _, send = serve
    monkeypatch.setattr(service, "extract", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("key abc")))
    learn = Learn(user="maya", text="I like tea", fields={"likes": "text"})
    assert send("a", learn)[0].error == "unavailable: RuntimeError"   # no detail of the failure leaves
    long = Learn(user="maya", text="x" * (service.MAX_TEXT + 1), fields={"likes": "text"})
    assert send("a", long)[0].error.startswith("bad_request")
