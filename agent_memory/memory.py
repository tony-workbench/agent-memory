"""Agent Memory: remember, recall, forget, replay, and sharing between agents.

Every call names the caller (the agent address Fetch.ai signed the message
with). A value lives in one of two places:
- the caller's own memory, which no other agent can see; or
- the user's shared memory, for a field the user shared with this caller.
Only the user grants or revokes sharing. "This time" values stay with the
agent and task that wrote them even in shared memory.
"""
from __future__ import annotations

import json
import time

from . import rules
from .store import Store

SCOPES = ("task", "profile")
FORGOTTEN = "forgotten"


def norm(subject: str | None) -> str:
    return str(subject or "self").strip().lower() or "self"


SHARED = "user:"   # prefix of a user's shared memory in the caller column
EVERY = "*"
DENY = -1          # can_write value of a stop-sharing row
SOURCES = ("user_edit", "user_confirmed", "agent")
MAX_VALUE = 8000   # characters of one saved value, as JSON
MAX_KEYS = 100     # keys in one recall, share or stop


class MemoryError(Exception):
    """A refused call. code is short and stable: conflict, stale_version, bad_request."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def few(keys: list[str]) -> None:
    if len(keys) > MAX_KEYS:
        raise MemoryError("bad_request", f"name at most {MAX_KEYS} keys at a time")


class Memory:
    def __init__(self, path: str = ":memory:"):
        self.store = Store(path)

    # ---------- sharing ----------
    def access(self, caller: str, user: str, key: str) -> str | None:
        """None, "read" or "write": what the user let this caller do with this key.

        The most specific grant wins: this agent and this key, then this agent and every key,
        then every agent and this key, then every agent and every key. A stop-sharing row (DENY)
        counts as a grant of nothing, so "stop sharing with @order" beats an earlier "share with everyone"."""
        rows = {(r[0], r[1]): r[2] for r in self.store.db.execute(
            "SELECT agent, key, can_write FROM grants WHERE user=? AND agent IN (?, ?) AND key IN (?, ?)",
            (user, caller, EVERY, key, EVERY))}
        for k in ((caller, key), (caller, EVERY), (EVERY, key), (EVERY, EVERY)):
            if k in rows:
                return None if rows[k] == DENY else ("write" if rows[k] else "read")
        return None

    def place(self, caller: str, user: str, key: str, write: bool = False, scope: str = "profile") -> tuple[str, str]:
        """Where this caller's value for this key lives: (space, task prefix)."""
        if caller == user:   # the user talking to Agent Memory directly writes their own shared memory
            return SHARED + user, caller + "/"
        a = self.access(caller, user, key)
        if a is None:
            return caller, ""
        # A read-only agent may still keep its own "this time" values: nobody else ever sees them.
        if write and a != "write" and scope != "task":
            raise MemoryError("read_only", f"the user shared {key} with this agent to read only")
        return SHARED + user, caller + "/"

    def grant(self, caller: str, user: str, agent: str, keys: list[str], write: bool = True) -> dict:
        """The user lets an agent (or every agent) use these keys. Only the user may call this."""
        if caller != user:
            raise MemoryError("not_user", "only the user can share their memory")
        if not keys or not agent:
            raise MemoryError("bad_request", "name an agent and at least one key")
        few(keys)
        with self.store.transaction():
            for k in keys:
                if agent == EVERY:   # sharing with everyone again lifts earlier stops for this key (all keys for "*")
                    self.store.db.execute("DELETE FROM grants WHERE user=? AND can_write=? AND (key=? OR ?=?)",
                                          (user, DENY, k, k, EVERY))
                self.store.db.execute(
                    "INSERT INTO grants(user, agent, key, can_write) VALUES (?,?,?,?) "
                    "ON CONFLICT(user, agent, key) DO UPDATE SET can_write=excluded.can_write",
                    (user, agent, k, int(bool(write))))
        return {"agent": agent, "keys": list(keys), "write": bool(write)}

    def revoke(self, caller: str, user: str, agent: str, keys: list[str] | None = None) -> dict:
        """Stop sharing keys (all keys when None) with an agent, or with every agent.

        Always takes effect, even when a broader grant (every agent, every key) would still cover it:
        a stop row is written for this agent and key. Values stay in the user's memory."""
        if caller != user:
            raise MemoryError("not_user", "only the user can stop sharing")
        if not agent:
            raise MemoryError("bad_request", "name an agent")
        few(keys or [])
        db = self.store.db
        with self.store.transaction():
            for k in (keys or [EVERY]):
                if agent == EVERY:   # stop with everyone: drop every grant of this key (all keys for "*")
                    if k == EVERY:
                        db.execute("DELETE FROM grants WHERE user=?", (user,))
                        continue
                    db.execute("DELETE FROM grants WHERE user=? AND key=?", (user, k))
                    # Grants of every key, to everyone or to one agent, would still cover it: stop each.
                    wide = [r[0] for r in db.execute("SELECT agent FROM grants WHERE user=? AND key=? AND can_write>=0",
                                                     (user, EVERY))]
                    for a in wide:
                        db.execute("INSERT INTO grants(user, agent, key, can_write) VALUES (?,?,?,?)", (user, a, k, DENY))
                    continue
                if k == EVERY:
                    db.execute("DELETE FROM grants WHERE user=? AND agent=?", (user, agent))
                db.execute("INSERT INTO grants(user, agent, key, can_write) VALUES (?,?,?,?) "
                           "ON CONFLICT(user, agent, key) DO UPDATE SET can_write=excluded.can_write",
                           (user, agent, k, DENY))
        return {"agent": agent, "keys": list(keys or [EVERY])}

    def grants(self, user: str) -> list[dict]:
        """Who the user shares with now (stop rows left out)."""
        return [dict(r) for r in self.store.db.execute(
            "SELECT agent, key, can_write FROM grants WHERE user=? AND can_write != ? ORDER BY agent, key",
            (user, DENY))]

    # ---------- write ----------
    def remember(self, caller: str, user: str, subject: str, key: str, value: dict, scope: str = "profile",
                 task_id: str | None = None, source: str = "agent", expected_version: int | None = None,
                 idempotency_key: str | None = None, evidence: str | None = None) -> dict:
        if scope not in SCOPES:
            raise MemoryError("bad_request", f"scope must be one of {SCOPES}")
        if scope == "task" and not task_id:
            raise MemoryError("bad_request", "a task value needs task_id")
        if scope == "profile":
            task_id = None
        if source not in SOURCES:
            raise MemoryError("bad_request", f"source must be one of {SOURCES}")
        if value is None:
            raise MemoryError("bad_request", "value is required; use forget to remove")
        if len(json.dumps(value)) > MAX_VALUE:
            raise MemoryError("bad_request", f"a value is at most {MAX_VALUE} characters")
        subject = norm(subject)
        s = self.store
        with s.lock:
            space, prefix = self.place(caller, user, key, write=True, scope=scope)
            body = json.dumps([user, subject, key, value, scope, task_id, source, space], sort_keys=True)
            slot_task = prefix + task_id if task_id else None
            s.db.execute("BEGIN IMMEDIATE")
            try:
                if idempotency_key:
                    old = s.db.execute("SELECT body, result FROM idempotency WHERE caller=? AND key=?",
                                       (caller, idempotency_key)).fetchone()
                    if old:
                        s.db.execute("COMMIT")
                        # After a forget the stored body is gone: answer with the old result, write nothing,
                        # and give no hint whether the retried value matched the forgotten one.
                        # Same request = same content; where it was written (the last item) only tells forget
                        # which copies to erase, so a grant changed since then does not make it a conflict.
                        if old["body"] != FORGOTTEN and json.loads(old["body"])[:7] != json.loads(body)[:7]:
                            raise MemoryError("conflict", "idempotency key reused with a different body")
                        return json.loads(old["result"])
                slot = [r for r in s.rows(space, user, subject, key)
                        if r["scope"] == scope and r["task_id"] == slot_task]
                current = max((r["version"] for r in slot), default=0)
                if expected_version is not None and expected_version != current:
                    raise MemoryError("stale_version",
                                      f"expected version {expected_version}, current is {current}")
                seq = s.next("seq")
                row_id = f"m{seq}"
                version = current + 1
                s.db.execute(
                    "INSERT INTO versions(id, seq, caller, user, subject, key, scope, task_id, version,"
                    " value, source, deleted, evidence, writer) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?)",
                    (row_id, seq, space, user, subject, key, scope, slot_task, version,
                     json.dumps(value), source, evidence, caller),
                )
                result = {"id": row_id, "version": version, "key": key, "scope": scope}
                if idempotency_key:
                    s.db.execute("INSERT INTO idempotency(caller, key, body, result) VALUES (?,?,?,?)",
                                 (caller, idempotency_key, body, json.dumps(result)))
                s.db.execute("COMMIT")
                return result
            except BaseException:
                if s.db.in_transaction:
                    s.db.execute("ROLLBACK")
                raise

    def forget(self, caller: str, user: str, subject: str, key: str) -> dict:
        """Stop returning every value of this key: long-term and all tasks.

        When the user forgets (caller == user) it reaches every agent: the shared value and any
        copy an agent kept in its own memory for this user. An agent with a write grant forgets
        the shared value for everyone, as the user asked it to; an agent without one forgets its own."""
        subject = norm(subject)
        s = self.store
        with s.lock:
            by_user = caller == user
            if by_user:
                spaces = [SHARED + user] + [r[0] for r in s.db.execute(
                    "SELECT DISTINCT caller FROM versions WHERE user=? AND subject=? AND key=? AND caller NOT LIKE ?",
                    (user, subject, key, SHARED + "%"))]
            else:
                spaces = [self.place(caller, user, key, write=True)[0]]
            shared = spaces[0].startswith(SHARED)
            s.db.execute("BEGIN IMMEDIATE")
            try:
                removed = 0
                for space in spaces:
                    # An agent forgetting in the shared space takes the shared long-term value and its own
                    # "this time" values; other agents' "this time" values stay theirs.
                    mine_only = not by_user and space.startswith(SHARED)
                    for scope, task_id in self._tombstone(space, caller, user, subject, key, mine_only):
                        removed += 1
                        # Erase the old values too, so nothing can bring them back.
                        s.db.execute("UPDATE versions SET value=NULL, evidence=NULL WHERE caller=? AND user=? AND "
                                     "subject=? AND key=? AND scope=? AND task_id IS ?",
                                     (space, user, subject, key, scope, task_id))

                def reaches(req_caller, item=None):   # which stored copies this forget erases
                    if by_user or req_caller == caller:
                        return True
                    return shared and (item is None or item.get("shared"))
                for req in s.db.execute("SELECT id, caller, returned FROM requests WHERE user=? AND subject=?",
                                        (user, subject)).fetchall():
                    items = json.loads(req["returned"])
                    hit = [i for i in items if i["key"] == key and reaches(req["caller"], i)
                           and (i["value"] is not None or i.get("evidence"))]
                    for i in hit:
                        i["value"] = None
                        i["evidence"] = None
                    if hit:
                        s.db.execute("UPDATE requests SET returned=? WHERE id=?", (json.dumps(items), req["id"]))
                # Retries of old writes and values still waiting for a yes must not bring it back.
                for r in s.db.execute("SELECT caller, key, body FROM idempotency").fetchall():
                    if r["body"] == FORGOTTEN:
                        continue
                    b = json.loads(r["body"])
                    if b[:3] != [user, subject, key]:
                        continue
                    if (b[7] in spaces) if len(b) > 7 else reaches(r["caller"]):
                        s.db.execute("UPDATE idempotency SET body=? WHERE caller=? AND key=?",
                                     (FORGOTTEN, r["caller"], r["key"]))
                for r in s.db.execute("SELECT id, caller, body FROM pending WHERE user=?", (user,)).fetchall():
                    b = json.loads(r["body"])
                    # a value waiting for a yes belongs to the agent that asked; only it or the user drops it
                    if b["subject"] == subject and b["key"] == key and (by_user or r["caller"] == caller):
                        s.db.execute("DELETE FROM pending WHERE id=?", (r["id"],))
                s.db.execute("COMMIT")
                return {"key": key, "removed": removed}
            except BaseException:
                if s.db.in_transaction:
                    s.db.execute("ROLLBACK")
                raise

    def _tombstone(self, space, caller, user, subject, key, mine_only=False):
        """Mark every live slot of this key deleted; returns the (scope, task_id) slots it marked."""
        s = self.store
        rows = s.rows(space, user, subject, key)
        marked = []
        for scope, task_id in sorted({(r["scope"], r["task_id"]) for r in rows}, key=str):
            slot = [r for r in rows if r["scope"] == scope and r["task_id"] == task_id]
            live = rules.newest(slot)
            if live is None:
                continue
            if mine_only and scope != "profile" and live["writer"] != caller:
                continue
            seq = s.next("seq")
            s.db.execute(
                "INSERT INTO versions(id, seq, caller, user, subject, key, scope, task_id,"
                " version, value, source, deleted, writer) VALUES (?,?,?,?,?,?,?,?,?,NULL,'user_edit',1,?)",
                (f"m{seq}", seq, space, user, subject, key, scope, task_id, max(r["version"] for r in slot) + 1,
                 caller))
            marked.append((scope, task_id))
        return marked

    # ---------- read ----------
    def _pick(self, caller, user, subject, keys, task_id):
        items, missing = [], []
        for key in keys:
            space, prefix = self.place(caller, user, key)
            row = rules.pick(self.store.rows(space, user, subject, key), prefix + task_id if task_id else None)
            if row is None:
                missing.append(key)
            else:
                items.append({**{k: row[k] for k in ("id", "key", "value", "version", "scope", "source", "evidence")},
                              "task_id": task_id if row["task_id"] else None,
                              "shared": space != caller, "writer": row["writer"] or caller})
        return items, missing

    def recall(self, caller: str, user: str, subject: str, keys: list[str], task_id: str | None = None) -> dict:
        subject = norm(subject)
        keys = list(dict.fromkeys(keys))
        if not keys:
            raise MemoryError("bad_request", "ask for at least one key")
        few(keys)
        s = self.store
        with s.lock:
            items, missing = self._pick(caller, user, subject, keys, task_id)
            seq = s.next("seq")
            request_id = f"r{seq}"
            s.db.execute(
                "INSERT INTO requests(id, seq, caller, user, subject, keys, task_id, returned)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (request_id, seq, caller, user, subject, json.dumps(keys), task_id, json.dumps(items)),
            )
        return {"request_id": request_id, "items": items, "missing": missing}

    def replay(self, caller: str, request_id: str) -> dict:
        """Run a past recall again on today's data. Read-only; logs nothing."""
        row = self.store.db.execute("SELECT * FROM requests WHERE id=? AND caller=?",
                                    (request_id, caller)).fetchone()
        if row is None:
            raise MemoryError("bad_request", "no such request for this caller")
        keys = json.loads(row["keys"])
        then = {i["key"]: i for i in json.loads(row["returned"])}
        for i in then.values():   # a value the user has since stopped sharing is not shown again
            if i.get("shared") and caller != row["user"] and self.access(caller, row["user"], i["key"]) is None:
                raise MemoryError("not_shared", "the user stopped sharing this with you")
        items, _ = self._pick(caller, row["user"], row["subject"], keys, row["task_id"])
        now = {i["key"]: i for i in items}
        diff = []
        for key in keys:
            a, b = then.get(key), now.get(key)
            if (a and a["id"]) != (b and b["id"]):
                diff.append({"key": key, "then": a, "now": b})
        return {"request_id": request_id, "user": row["user"], "subject": row["subject"],
                "task_id": row["task_id"], "then": list(then.values()), "now": items, "changed": diff}

    def history(self, caller: str, user: str, subject: str, key: str) -> list[dict]:
        """Every version of a key, newest first, marking which one recall uses now."""
        subject = norm(subject)
        space = SHARED + user if caller == user else self.place(caller, user, key)[0]
        rows = self.store.rows(space, user, subject, key)
        if space.startswith(SHARED):
            # The user sees everything; an agent sees long-term values and its own "this time" values.
            keep = []
            for r in rows:
                t = r["task_id"]
                if t is None:
                    keep.append(r)
                elif caller == user or t.startswith(caller + "/"):
                    keep.append(dict(r, task_id=t.split("/", 1)[1]))
            rows = keep
        live = {}
        for scope_task in {(r["scope"], r["task_id"]) for r in rows}:
            n = rules.newest([r for r in rows if (r["scope"], r["task_id"]) == scope_task])
            if n:
                live[n["id"]] = True
        out = []
        for r in sorted(rows, key=lambda r: -r["seq"]):
            out.append({k: r[k] for k in ("id", "scope", "task_id", "version", "value", "source",
                                          "deleted", "evidence")}
                       | {"in_use": r["id"] in live, "writer": r["writer"] or caller})
        return out

    def library(self, caller: str, user: str) -> list[dict]:
        """Everything one user has, as the memory library page shows it."""
        out = []
        shared = set(self.store.keys(SHARED + user, user))
        mine = set() if caller == user else set(self.store.keys(caller, user))
        for subject, key in sorted(shared | mine):
            # each key is read from one place: shared if the user shared it with this caller, else its own
            if ((subject, key) in shared) != self.place(caller, user, key)[0].startswith(SHARED):
                continue
            hist = self.history(caller, user, subject, key)
            live = [h for h in hist if h["in_use"]]
            out.append({"subject": subject, "key": key, "live": live, "versions": len(hist)})
        return out

    # ---------- stats ----------
    def log_call(self, caller: str, kind: str, ms: float) -> None:
        s = self.store
        with s.lock:
            s.db.execute("INSERT INTO calls(seq, caller, kind, ms) VALUES (?,?,?,?)",
                         (s.next("call"), caller, kind, ms))

    def stats(self) -> dict:
        db = self.store.db
        calls = db.execute("SELECT COUNT(*), COUNT(DISTINCT caller) FROM calls").fetchone()
        ms = sorted(r[0] for r in db.execute("SELECT ms FROM calls"))
        median = ms[len(ms) // 2] if ms else None
        return {"calls": calls[0], "callers": calls[1],
                "median_ms": round(median, 1) if median is not None else None}


class Timer:
    def __enter__(self):
        self.t = time.perf_counter()
        return self

    def __exit__(self, *a):
        self.ms = (time.perf_counter() - self.t) * 1000
