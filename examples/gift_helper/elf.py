"""Gift Elf: a Fetch.ai gift agent that keeps its memory in Agent Memory.

It plays one real conversation with Agent Memory over the network and saves
every request and reply to data/run.json. Beside it runs a plain note memory
(every sentence kept, closest text match returned) so both answers can be
shown side by side.

    AGENT_MEMORY_ADDRESS=agent1q... python examples/gift_helper/elf.py
"""
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from uagents import Agent, Context  # noqa: E402

from agent_memory import client  # noqa: E402
from agent_memory.extract import MODEL  # noqa: E402
from agent_memory.protocol import Confirm, History, Replay  # noqa: E402
from shop import PlainNotes, pick  # noqa: E402

FIELDS = {"budget": "money", "likes": "text", "dislikes": "text", "allergies": "sensitive"}
USER = "maya"
OUT = os.environ.get("RUN_OUT", os.path.join(ROOT, "data", "run.json"))

SCRIPT = [
    ("s1", "t1", "Mom loves gardening, and my budget for her gifts is usually $50."),
    ("s2", "t2", "This time keep Mom's gift under $30."),
    ("s3", "t3", "Gift for Mom again, please."),
    ("s4", "t4", "From now on, keep Mom's gifts under $30."),
    ("s5", "t5", "Find a gift for Mom."),
    ("s6", "t6", "I think Mom might not like perfume."),
    ("s7", "t7", "Forget Mom's budget."),
]

agent = Agent(name="gift-elf", seed=os.environ["GIFT_ELF_SEED"],
              port=int(os.environ.get("GIFT_ELF_PORT", "8102")),
              endpoint=[f"http://127.0.0.1:{os.environ.get('GIFT_ELF_PORT', '8102')}/submit"])


def gift(item: dict | None) -> dict | None:
    return {"id": item["id"], "name": item["name"], "price": item["price"]} if item else None


@agent.on_event("startup")
async def play(ctx: Context) -> None:
    run = {"model": MODEL, "memory_agent": client.MEMORY, "elf_agent": agent.address,
           "user": USER, "subject": "mom", "steps": []}
    notes = PlainNotes()
    recalls = {}
    for sid, task, text in SCRIPT:
        step = {"id": sid, "task_id": task, "user_says": text}
        reply = await client.learn(ctx, USER, text, FIELDS, task_id=task)
        step["learn"] = reply.dict()
        notes.add(text)
        data = reply.data or {}
        if data.get("pending"):
            p = data["pending"][0]
            c = await client._ask(ctx, Confirm(user=USER, pending_id=p["pending_id"], yes=True))
            step["confirm"] = c.dict()
        # every turn reads memory, then shops
        r = await client.recall(ctx, USER, ["budget", "likes", "dislikes"], subject="mom", task_id=task)
        step["recall"] = r.dict()
        got = {i["key"]: i["value"] for i in r.data.get("items", [])}
        likes, dislikes = (got.get("likes") or {}).get("text"), (got.get("dislikes") or {}).get("text")
        step["gift"] = gift(pick(got.get("budget"), likes, dislikes)) if got.get("budget") else None
        step["asks"] = None if got.get("budget") else "What budget should I use for Mom?"
        plain = notes.budget("budget for Mom's gift")
        step["plain"] = {"budget": plain, "gift": gift(pick(plain, likes, dislikes)) if plain else None}
        recalls[sid] = r.data.get("request_id")
        if sid == "s5":
            h = await client._ask(ctx, History(user=USER, subject="mom", key="budget"))
            step["history"] = h.dict()
            rp = await client._ask(ctx, Replay(request_id=recalls["s3"]))
            step["replay_of_s3"] = rp.dict()
        run["steps"].append(step)
        ctx.logger.info(f"{sid} done")
    await asyncio.to_thread(Path(OUT).parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(Path(OUT).write_text, json.dumps(run, indent=1), encoding="utf-8")
    ctx.logger.info(f"saved {OUT}")
    os._exit(0)


if __name__ == "__main__":
    if not client.MEMORY:
        sys.exit("Set AGENT_MEMORY_ADDRESS")
    agent.run()
