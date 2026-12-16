"""Play the whole story over Fetch.ai and save every message to data/run.json.

A user agent (playing Maya in ASI:One) chats with Agent Memory, Recipe Agent and
Order Agent. Beside each Order Agent answer it records what Order Agent would
pick with no memory at all.

    AGENT_MEMORY_ADDRESS=$A RECIPE_ADDRESS=$R ORDER_ADDRESS=$O USER_SEED=$S python examples/food/record_run.py
"""
import asyncio
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from uagents import Agent, Context, Protocol  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement, ChatMessage, TextContent, chat_protocol_spec)

from agent_memory.extract import MODEL  # noqa: E402
from food import choose  # noqa: E402

MEMORY, RECIPE, ORDER = (os.environ[k] for k in ("AGENT_MEMORY_ADDRESS", "RECIPE_ADDRESS", "ORDER_ADDRESS"))
OUT = os.environ.get("RUN_OUT", os.path.join(ROOT, "data", "run.json"))
MENU = json.load(open(os.path.join(HERE, "menu.json")))
NAMES = {MEMORY: "Agent Memory", RECIPE: "Recipe Agent", ORDER: "Order Agent"}

# (step, to, message). Every step opens a new chat except a direct answer in the same chat.
SAME_CHAT = {"yes", "this_time"}
SCRIPT = [
    ("share", MEMORY, f"Share my diet and allergies with @{RECIPE} and @{ORDER}."),
    ("tell", RECIPE, "I'm allergic to peanuts, and from now on I'm vegetarian."),
    ("yes", RECIPE, "yes"),
    ("other_agent", ORDER, "Order me dinner."),
    ("this_time", ORDER, "This time I'm craving pizza."),
    ("still", RECIPE, "What should I cook tonight?"),
    ("stop", MEMORY, f"Stop sharing my memory with @{ORDER}."),
    ("cut_off", ORDER, "Order me dinner."),
    ("forget", MEMORY, "Forget my allergies."),
    ("after_forget", RECIPE, "What should I cook tonight?"),
]

port = int(os.environ.get("USER_PORT", "8106"))
user = Agent(name="maya", seed=os.environ["USER_SEED"], port=port, endpoint=[f"http://127.0.0.1:{port}/submit"])
inbox: asyncio.Queue = asyncio.Queue()
chat = Protocol(spec=chat_protocol_spec)


@chat.on_message(ChatMessage)
async def got(ctx: Context, sender: str, msg: ChatMessage) -> None:
    await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
    await inbox.put((sender, msg.text()))


@chat.on_message(ChatAcknowledgement)
async def ack(ctx: Context, sender: str, msg: ChatAcknowledgement) -> None:
    pass


user.include(chat)


DB = os.environ.get("AGENT_MEMORY_DB")   # read only; a forget later erases values from stored recalls
seen = [0]


def new_recalls() -> list[dict]:
    if not DB:
        return []
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute("SELECT seq, caller, returned FROM requests WHERE seq > ? ORDER BY seq", (seen[0],)).fetchall()
    con.close()
    out = []
    for seq, caller, returned in rows:
        seen[0] = max(seen[0], seq)
        out.append({"by": NAMES.get(caller, caller), "items": [
            {"key": i["key"], "value": i["value"], "scope": i["scope"], "shared": i.get("shared", False),
             "writer": NAMES.get(i.get("writer"), "the user" if i.get("writer") == user.address else i.get("writer")),
             "evidence": i.get("evidence")} for i in json.loads(returned)]})
    return out


@user.on_event("startup")
async def play(ctx: Context) -> None:
    await asyncio.sleep(3)
    run = {"model": MODEL, "user": user.address, "agents": NAMES, "steps": []}
    for sid, to, text in SCRIPT:
        if sid not in SAME_CHAT:
            ctx._session = uuid4()   # a new chat, as when the user opens a new conversation in ASI:One
        await ctx.send(to, ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                       content=[TextContent(text=text)]))
        while True:
            sender, reply = await asyncio.wait_for(inbox.get(), timeout=600)
            if sender == to:
                break
        step = {"id": sid, "to": NAMES[to], "user_says": text.replace(RECIPE, "recipe-agent")
                .replace(ORDER, "order-agent"), "reply": reply}
        if to == ORDER:
            step["no_memory_pick"] = choose(MENU, [])[0]["name"]
        step["recalls"] = new_recalls()   # what the agent read from memory before answering
        run["steps"].append(step)
        ctx.logger.info(f"{sid}: {reply}")
    run["user"] = "maya"
    await asyncio.to_thread(Path(OUT).write_text, json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
    ctx.logger.info(f"saved {OUT}")
    os._exit(0)


if __name__ == "__main__":
    user.run()
