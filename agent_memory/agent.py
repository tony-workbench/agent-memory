"""The Fetch.ai agent: typed messages for agents, chat for people.

    python -m agent_memory serve            # mailbox (Agentverse), the default
    python -m agent_memory serve --local    # local endpoint on AGENT_MEMORY_PORT
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.payment import (
    CancelPayment,
    CommitPayment,
    CompletePayment,
    Funds,
    RejectPayment,
    RequestPayment,
    payment_protocol_spec,
)
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from . import billing
from . import learn as learning
from .extract import extract
from .memory import Memory, MemoryError, Timer
from .protocol import Confirm, Forget, Grant, History, Learn, MemoryReply, Recall, Remember, Replay, Revoke

CHAT_FIELDS = {"diet": "text", "allergies": "sensitive", "budget": "money", "likes": "text", "dislikes": "text"}
MAX_TEXT = 4000   # characters of one message read by ASI:One
README = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "LISTING.md")


def build(memory: Memory | None = None, local: bool = False, port: int | None = None,
          seed: str | None = None, name: str = "agent-memory") -> Agent:
    memory = memory or Memory(os.environ.get("AGENT_MEMORY_DB", "agent_memory.db"))
    seed = seed or os.environ.get("AGENT_MEMORY_SEED")
    if not seed:
        raise RuntimeError("Set AGENT_MEMORY_SEED in your environment: any long secret phrase, it fixes the agent's address")
    billing.settings()  # a wrong price or network setting stops here, not at the first payment
    port = port or int(os.environ.get("AGENT_MEMORY_PORT", "8101"))
    kw = {"endpoint": [f"http://127.0.0.1:{port}/submit"]} if local else {"mailbox": True}
    agent = Agent(name=name, seed=seed, port=port, publish_agent_details=True,
                  readme_path=README if os.path.exists(README) else None, **kw)
    agent.memory = memory
    api = Protocol(name="agent-memory", version="1.0.0")

    async def ask_to_pay(ctx, sender):
        ref, funds, what = billing.offer(memory, sender)
        await ctx.send(sender, RequestPayment(accepted_funds=[Funds(**funds)], recipient=str(agent.wallet.address()),
                                              deadline_seconds=600, reference=ref,
                                              description=f"{what}. Put {ref} in the transfer memo."))

    async def answer(ctx, sender, kind, fn):
        if billing.left(memory, sender) <= 0:
            await ctx.send(sender, MemoryReply(ok=False, kind=kind, error="payment_required: free calls used up"))
            await ask_to_pay(ctx, sender)
            return
        with Timer() as t:
            try:
                reply = MemoryReply(ok=True, kind=kind, data=await asyncio.to_thread(fn))
            except MemoryError as e:
                reply = MemoryReply(ok=False, kind=kind, error=f"{e.code}: {e}")
            except Exception as e:  # never leave a caller waiting
                ctx.logger.exception("call failed")
                reply = MemoryReply(ok=False, kind=kind, error=f"unavailable: {type(e).__name__}")
        memory.log_call(sender, kind, t.ms)
        await ctx.send(sender, reply)

    @api.on_message(Remember, replies=MemoryReply)
    async def on_remember(ctx: Context, sender: str, m: Remember):
        await answer(ctx, sender, "remember", lambda: memory.remember(
            sender, m.user, m.subject, m.key, m.value, scope=m.scope, task_id=m.task_id,
            source=m.source, expected_version=m.expected_version, idempotency_key=m.idempotency_key))

    @api.on_message(Recall, replies=MemoryReply)
    async def on_recall(ctx: Context, sender: str, m: Recall):
        await answer(ctx, sender, "recall", lambda: memory.recall(sender, m.user, m.subject, m.keys, m.task_id))

    @api.on_message(Forget, replies=MemoryReply)
    async def on_forget(ctx: Context, sender: str, m: Forget):
        await answer(ctx, sender, "forget", lambda: memory.forget(sender, m.user, m.subject, m.key))

    @api.on_message(Replay, replies=MemoryReply)
    async def on_replay(ctx: Context, sender: str, m: Replay):
        await answer(ctx, sender, "replay", lambda: memory.replay(sender, m.request_id))

    @api.on_message(History, replies=MemoryReply)
    async def on_history(ctx: Context, sender: str, m: History):
        await answer(ctx, sender, "history",
                     lambda: {"versions": memory.history(sender, m.user, m.subject, m.key)})

    @api.on_message(Learn, replies=MemoryReply)
    async def on_learn(ctx: Context, sender: str, m: Learn):
        def run():
            if len(m.text) > MAX_TEXT:
                raise MemoryError("bad_request", f"send at most {MAX_TEXT} characters of text")
            subjects = sorted({s for s, _ in memory.store.keys(sender, m.user)} | {"self"})
            cands, _ = extract(m.text, m.fields, subjects, retries=2)
            out = learning.apply(memory, sender, m.user, m.task_id, cands, m.fields, m.text)
            return {**out, "candidates": cands}
        await answer(ctx, sender, "learn", run)

    @api.on_message(Confirm, replies=MemoryReply)
    async def on_confirm(ctx: Context, sender: str, m: Confirm):
        await answer(ctx, sender, "confirm",
                     lambda: learning.confirm(memory, sender, m.user, m.pending_id, m.yes) or {})

    @api.on_message(Grant, replies=MemoryReply)
    async def on_grant(ctx: Context, sender: str, m: Grant):
        await answer(ctx, sender, "grant", lambda: memory.grant(sender, sender, m.agent, m.keys, m.write))

    @api.on_message(Revoke, replies=MemoryReply)
    async def on_revoke(ctx: Context, sender: str, m: Revoke):
        await answer(ctx, sender, "revoke", lambda: memory.revoke(sender, sender, m.agent, m.keys or None))

    agent.include(api, publish_manifest=True)

    chat = Protocol(spec=chat_protocol_spec)

    @chat.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc),
                                                   acknowledged_msg_id=msg.msg_id))
        text = msg.text().strip()
        if not text:
            return
        if billing.left(memory, sender) <= 0:
            reply = "Your free calls are used up. I sent a payment request for the next pack of calls."
            await ctx.send(sender, ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                               content=[TextContent(text=reply), EndSessionContent()]))
            await ask_to_pay(ctx, sender)
            return
        with Timer() as t:
            try:
                reply = await asyncio.to_thread(chat_reply, memory, sender, text, str(ctx.session))
            except Exception:
                ctx.logger.exception("chat failed")
                reply = "Memory is busy for a moment. Please try again."
        memory.log_call(sender, "chat", t.ms)
        await ctx.send(sender, ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                           content=[TextContent(text=reply), EndSessionContent()]))

    @chat.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    agent.include(chat, publish_manifest=True)

    pay = Protocol(spec=payment_protocol_spec, role="seller")

    @pay.on_message(CommitPayment)
    async def on_commit(ctx: Context, sender: str, m: CommitPayment):
        ok, why = await asyncio.to_thread(billing.accept, memory, sender, m.reference or "", m.transaction_id,
                                          m.funds.dict(), str(agent.wallet.address()))
        ctx.logger.info(f"payment from {sender[:16]}: {why}")
        await ctx.send(sender, CompletePayment(transaction_id=m.transaction_id) if ok else
                       CancelPayment(transaction_id=m.transaction_id, reason=why))

    @pay.on_message(RejectPayment)
    async def on_reject(ctx: Context, sender: str, m: RejectPayment):
        ctx.logger.info(f"payment declined by {sender[:16]}: {m.reason}")

    agent.include(pay, publish_manifest=True)
    return agent


def show(v: dict) -> str:
    return f"{v['amount']} {v['currency']}" if "amount" in v else v["text"]


def chat_reply(memory: Memory, sender: str, text: str, session: str) -> str:
    """People use the service in ASI:One. The chat user's own address is both caller and user,
    so what they say here goes into their own memory, and only they can share it."""
    caller = user = sender
    pending = memory.store.db.execute(
        "SELECT id FROM pending WHERE caller=? AND user=? ORDER BY rowid DESC LIMIT 1", (caller, user)).fetchone()
    word = text.lower().strip(" .!")
    if pending and word in ("yes", "y", "no", "n"):
        r = learning.confirm(memory, caller, user, pending["id"], word.startswith("y"))
        return f"Saved {r['key']}: {show(r['value'])}." if r and r["saved"] else "Okay, not saved."
    if len(text) > MAX_TEXT:
        return f"That message is too long. Tell me in {MAX_TEXT} characters or fewer."
    subjects = sorted({s for s, _ in memory.store.keys(caller, user)} | {"self"})
    cands, _ = extract(text, CHAT_FIELDS, subjects, retries=2, sharing=True)
    out = learning.apply(memory, caller, user, f"chat-{session}", cands, CHAT_FIELDS, text)
    lines = []
    for s in out["saved"]:
        when = "from now on" if s["scope"] == "profile" else "this time"
        who = "" if s["subject"] == "self" else f"{s['subject']}'s "
        lines.append(f"Saved {who}{s['key']}: {show(s['value'])}, {when} (v{s['version']}).")
    for p in out["pending"]:
        lines.append(f"Save {p['key']}: {show(p['value'])}? Reply yes or no.")
    for f in out["forgotten"]:
        lines.append(f"Forgot {f['key']}. No agent will get it again.")
    for g in out.get("shared", []):
        who = "every agent" if g["agents"] == ["*"] else f"{len(g['agents'])} agent(s)"
        what = "your memory" if g["key"] == "*" else f"your {g['key']}"
        lines.append(f"Shared {what} with {who}{'' if g['write'] else ' (read only)'}.")
    for g in out.get("unshared", []):
        what = "your memory" if g["key"] == "*" else f"your {g['key']}"
        lines.append(f"Stopped sharing {what} with {'every agent' if g['agents'] == ['*'] else 'them'}.")
    if out.get("needs_agents"):
        lines.append("Which agents? Mention them with @ in the same message.")
    for a in out["answers"]:
        if a["items"]:
            i = a["items"][0]
            when = "from now on" if i["scope"] == "profile" else "this time"
            lines.append(f"{a['key']}: {show(i['value'])} ({when}, v{i['version']}).")
        else:
            lines.append(f"I have no {a['key']} saved.")
    return " ".join(lines) or "Nothing to save there. Try: \"From now on my budget is $30.\""
