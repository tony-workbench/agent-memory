"""Copy this file into your agent. It needs only uagents.

    from client import remember, recall
    await remember(ctx, "u17", "budget", {"amount": 30, "currency": "USD"}, subject="mom")
    reply = await recall(ctx, "u17", ["budget"], subject="mom", task_id="t5")
"""
import os

from uagents import Context

from agent_memory.protocol import Confirm, Forget, Learn, MemoryReply, Recall, Remember  # or paste the models

MEMORY = os.environ.get("AGENT_MEMORY_ADDRESS", "")


async def _ask(ctx: Context, msg, request_timeout_s: int = 20):
    if not MEMORY:
        raise RuntimeError("Set AGENT_MEMORY_ADDRESS to the address of the Agent Memory you use")
    reply, status = await ctx.send_and_receive(MEMORY, msg, response_type=MemoryReply, timeout=request_timeout_s)
    if not isinstance(reply, MemoryReply):
        raise RuntimeError(f"Agent Memory did not answer: {status}")  # never treat as "empty"
    return reply


async def remember(ctx: Context, user: str, key: str, value: dict, **kw: object) -> MemoryReply:
    return await _ask(ctx, Remember(user=user, key=key, value=value, **kw))


async def recall(ctx: Context, user: str, keys: list[str], **kw: object) -> MemoryReply:
    return await _ask(ctx, Recall(user=user, keys=keys, **kw))


async def forget(ctx: Context, user: str, key: str, **kw: object) -> MemoryReply:
    return await _ask(ctx, Forget(user=user, key=key, **kw))


async def learn(ctx: Context, user: str, text: str, fields: dict[str, str], **kw: object) -> MemoryReply:
    return await _ask(ctx, Learn(user=user, text=text, fields=fields, **kw), request_timeout_s=45)


async def confirm(ctx: Context, user: str, pending_id: str, yes: bool) -> MemoryReply:
    return await _ask(ctx, Confirm(user=user, pending_id=pending_id, yes=yes))
