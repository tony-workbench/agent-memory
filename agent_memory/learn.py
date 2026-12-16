"""Decide what happens to each candidate the model proposed.

The model never writes. Code checks every candidate against the caller's
fields, then:
- a value the user stated plainly is saved (source: user_confirmed);
- a value the user sounded unsure about waits for a yes (pending);
- a sensitive field (health, such as allergies) always waits for a yes;
- "forget" stops the key from being returned again;
- "ask" reads the current value back.
"""
from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence

from .memory import Memory, MemoryError

KINDS = ("money", "text", "sensitive")


def check(c: dict, fields: dict[str, str]) -> dict | None:
    """Return a clean candidate, or None if it does not fit the caller's fields."""
    action = c.get("action")
    key = c.get("key")
    if action in ("share", "unshare"):
        if key != "*" and key not in fields:
            return None
        names = c.get("names") if isinstance(c.get("names"), list) else []
        return {"action": action, "key": key, "agents": "all" if c.get("agents") == "all" else "named",
                "write": c.get("read_only") is not True, "names": [str(n) for n in names][:20]}
    if action not in ("set", "forget", "ask") or key not in fields or fields[key] not in KINDS:
        return None
    subject = str(c.get("subject") or "self").strip().lower() or "self"
    out = {"action": action, "subject": subject, "key": key,
           "scope": c.get("scope") if c.get("scope") in ("task", "profile") else "task",
           "certain": c.get("certain") is not False,
           "evidence": str(c.get("evidence") or "")[:200]}
    if action == "set":
        v = c.get("value")
        kind = fields[key]
        if kind == "money":
            try:
                amount = float(v["amount"])
            except (TypeError, KeyError, ValueError, OverflowError):
                return None
            if not math.isfinite(amount):
                return None
            try:
                whole = amount == int(amount)
            except OverflowError:
                return None
            cur = str(v.get("currency") or "USD").upper()
            if amount < 0 or len(cur) != 3 or not cur.isalpha():
                return None
            out["value"] = {"amount": int(amount) if whole else amount, "currency": cur}
        else:
            text = v.get("text") if isinstance(v, dict) else v
            if not isinstance(text, str) or not text.strip():
                return None
            out["value"] = {"text": text.strip()}
    return out


AGENT_ADDRESS = re.compile(r"agent1[02-9ac-hj-np-z]{50,70}")


def named_agents(text: str, names: Sequence[str] = ()) -> list[str]:
    """The agent addresses one share or unshare is about.

    Addresses always come from the user's own message (ASI:One writes one there for every @mention),
    never from the model. The model only says which of them this instruction means; a name it gives
    must be an address in the message, or the start (10+ characters) of exactly one. With no usable
    names, a message holding exactly one address means that one; otherwise nobody (the user is asked)."""
    in_text = list(dict.fromkeys(AGENT_ADDRESS.findall(text or "")))
    picked = []
    for n in names:
        n = n.strip().lstrip("@")
        hits = [a for a in in_text if a == n] or (
            [a for a in in_text if len(n) >= 10 and a.startswith(n)] if n.startswith("agent1") else [])
        if len(hits) == 1 and hits[0] not in picked:
            picked.append(hits[0])
    if not picked and not names and len(in_text) == 1:
        picked = in_text
    return picked


def apply(memory: Memory, caller: str, user: str, task_id: str | None, candidates: list[dict],
          fields: dict[str, str], text: str = "") -> dict:
    result = {"saved": [], "pending": [], "forgotten": [], "answers": [], "dropped": 0}
    for raw in candidates:
        c = check(raw, fields)
        if c is None:
            result["dropped"] += 1
            continue
        if c["action"] in ("share", "unshare"):
            if caller != user:      # only the user, talking for themself, changes who may see their memory
                result["dropped"] += 1
                continue
            # "Everyone" is only taken from a message that names no agent. "Everyone" next to an
            # address ("everyone except @x") is not guessed at: the user is asked which agents.
            if c["agents"] == "all":
                agents = [] if AGENT_ADDRESS.search(text or "") else ["*"]
            else:
                agents = named_agents(text, c["names"])
            if not agents:
                result.setdefault("needs_agents", []).append(c)
                continue
            for a in agents:
                if c["action"] == "share":
                    memory.grant(caller, user, a, [c["key"]], write=c["write"])
                else:
                    memory.revoke(caller, user, a, None if c["key"] == "*" else [c["key"]])
            result.setdefault(c["action"] + "d", []).append({"key": c["key"], "agents": agents,
                                                             "write": c["write"]})
            continue
        if c["action"] == "set" and c["scope"] == "task" and not task_id:
            # Without a task there is nothing for "this time" to belong to; say so instead of losing it.
            result.setdefault("needs_task_id", []).append(c)
            continue
        if c["action"] == "forget":
            memory.forget(caller, user, c["subject"], c["key"])
            result["forgotten"].append({"subject": c["subject"], "key": c["key"]})
        elif c["action"] == "ask":
            r = memory.recall(caller, user, c["subject"], [c["key"]], task_id)
            result["answers"].append({"subject": c["subject"], "key": c["key"], **r})
        elif not c["certain"] or fields[c["key"]] == "sensitive":
            result["pending"].append(add_pending(memory, caller, user, task_id, c))
        else:
            try:
                w = memory.remember(caller, user, c["subject"], c["key"], c["value"], scope=c["scope"],
                                    task_id=task_id, source="user_confirmed", evidence=c["evidence"])
            except MemoryError:
                result["dropped"] += 1
                continue
            result["saved"].append({**c, **w})
    return result


def add_pending(memory: Memory, caller: str, user: str, task_id: str | None, c: dict) -> dict:
    with memory.store.transaction():
        pid = f"p{memory.store.next('seq')}"
        memory.store.db.execute("INSERT INTO pending VALUES (?,?,?,?,?)", (pid, caller, user, task_id, json.dumps(c)))
    return {"pending_id": pid, **c}


def confirm(memory: Memory, caller: str, user: str, pending_id: str, yes: bool) -> dict | None:
    """A yes saves the pending value; a no drops it. Either way it leaves the queue."""
    with memory.store.lock:  # two answers sent at the same moment: the second finds nothing waiting
        db = memory.store.db
        row = db.execute("SELECT * FROM pending WHERE id=? AND caller=? AND user=?",
                         (pending_id, caller, user)).fetchone()
        if row is None:
            return None
        if not yes:
            db.execute("DELETE FROM pending WHERE id=?", (pending_id,))
            return {"pending_id": pending_id, "saved": False}
        c = json.loads(row["body"])
        w = memory.remember(caller, user, c["subject"], c["key"], c["value"], scope=c["scope"],
                            task_id=row["task_id"], source="user_confirmed", evidence=c["evidence"])
        db.execute("DELETE FROM pending WHERE id=?", (pending_id,))  # only once it is saved
        return {"pending_id": pending_id, "saved": True, **c, **w}
