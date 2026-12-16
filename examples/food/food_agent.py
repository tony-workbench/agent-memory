"""Two small Fetch.ai agents that keep what users tell them in Agent Memory.

    python examples/food/food_agent.py recipe     # Recipe Agent: what to cook
    python examples/food/food_agent.py order      # Order Agent: what to order
    (add --local for a local endpoint instead of the Agentverse mailbox)

Each one passes the user's message to Agent Memory (Learn), asks for what it may
know (Recall), and picks a dish. If the user shared a field with both agents,
what they told one is already known to the other, with the words it came from.

Needs AGENT_MEMORY_ADDRESS, and RECIPE_AGENT_SEED or ORDER_AGENT_SEED.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from uuid import uuid4

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from uagents import Agent, Context, Protocol  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement, ChatMessage, EndSessionContent, TextContent, chat_protocol_spec)

from agent_memory import client  # noqa: E402
from food import choose  # noqa: E402

FIELDS = {"diet": "text", "allergies": "sensitive", "budget": "money", "likes": "text", "dislikes": "text"}
KEYS = list(FIELDS)
ROLES = {
    "recipe": {"name": "recipe-agent", "file": "recipes.json", "port": 8104, "seed": "RECIPE_AGENT_SEED",
               "pick": "Cook tonight: {name}.", "none": "I have no recipe that fits."},
    "order": {"name": "order-agent", "file": "menu.json", "port": 8105, "seed": "ORDER_AGENT_SEED",
              "pick": "Ordering: {name} (${price}).", "none": "Nothing on the menu fits."},
}


def who_said(writer: str, me: str, user: str, names: dict[str, str]) -> str:
    if writer == me:
        return "you told me"
    if writer == user:
        return "you told Agent Memory"
    return f"you told {names.get(writer, 'another agent')}"


def reply_text(role: str, dish: dict | None, skipped: list[tuple[dict, str]], items: list[dict],
               me: str, user: str, names: dict[str, str]) -> str:
    """The answer, then why: what was skipped and which memory made the difference."""
    r = ROLES[role]
    lines = [r["pick"].format(**dish) if dish else r["none"]]
    if skipped:
        lines.append("Skipped " + "; ".join(f"{d['name']} ({why})" for d, why in skipped) + ".")
    for i in items:
        if i.get("evidence") and i["key"] in ("allergies", "diet", "budget", "likes"):
            when = "" if i["scope"] == "profile" else " this time"
            lines.append(f"{i['key']}{when}: {who_said(i['writer'], me, user, names)} “{i['evidence']}”.")
    return " ".join(lines)


def build(role: str, local: bool = False) -> Agent:
    r = ROLES[role]
    port = int(os.environ.get(f"{role.upper()}_AGENT_PORT", r["port"]))
    kw = {"endpoint": [f"http://127.0.0.1:{port}/submit"]} if local else {"mailbox": True}
    agent = Agent(name=r["name"], seed=os.environ[r["seed"]], port=port,
                  readme_path=os.path.join(HERE, f"README-{role}.md"), publish_agent_details=True, **kw)
    with open(os.path.join(HERE, r["file"]), encoding="utf-8") as f:
        dishes = json.load(f)
    names = json.loads(os.environ.get("KNOWN_AGENTS", "{}"))   # address -> display name
    waiting = {}                                                # user -> values waiting for a yes, asked one at a time
    chat = Protocol(spec=chat_protocol_spec)

    async def say(ctx, to, text):
        await ctx.send(to, ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                       content=[TextContent(text=text), EndSessionContent()]))

    @chat.on_message(ChatMessage)
    async def on_chat(ctx: Context, user: str, msg: ChatMessage):
        await ctx.send(user, ChatAcknowledgement(timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
        text = msg.text().strip()
        task = f"{role}-{ctx.session}"
        try:
            word = text.lower().strip(" .!")
            if waiting.get(user) and word in ("yes", "y", "no", "n"):
                p = waiting[user].pop(0)
                r = (await client.confirm(ctx, user, p["pending_id"], word.startswith("y"))).data or {}
                note = f"Saved {p['key']}." if r.get("saved") else (
                    "Okay, not saved." if not word.startswith("y") else f"Could not save {p['key']}.")
            else:
                learned = (await client.learn(ctx, user, text, FIELDS, task_id=task)).data or {}
                waiting[user] = list(learned.get("pending") or [])
                note = ""
            if waiting.get(user):   # one question at a time, until every value waiting for a yes is answered
                q = waiting[user][0]
                await say(ctx, user, (note + " " if note else "") +
                          f"Should I remember {q['key']}: {q['value'].get('text')}? Reply yes or no.")
                return
            got = (await client.recall(ctx, user, KEYS, task_id=task)).data or {}
            dish, skipped = choose(dishes, got.get("items", []))
            await say(ctx, user, (note + " " if note else "") +
                      reply_text(role, dish, skipped, got.get("items", []), agent.address, user, names))
        except Exception as e:  # never leave the user waiting
            ctx.logger.exception("chat failed")
            await say(ctx, user, f"Memory is busy for a moment ({type(e).__name__}). Please try again.")

    @chat.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    agent.include(chat, publish_manifest=True)
    return agent


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Recipe Agent or Order Agent, keeping what users say in Agent Memory.")
    ap.add_argument("role", choices=ROLES)
    ap.add_argument("--local", action="store_true", help="local endpoint instead of the Agentverse mailbox")
    a = ap.parse_args()
    if not os.environ.get(ROLES[a.role]["seed"]):
        sys.exit(f"Set {ROLES[a.role]['seed']} in your environment first.")
    build(a.role, local=a.local).run()
