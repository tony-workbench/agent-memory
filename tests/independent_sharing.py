"""A second, separate implementation of the sharing-between-agents rules.

Written from the written rules only; it shares no code with agent_memory.
Plain dictionaries, no SQL. Every sharing case runs through both.

Answers are normalised so they can be compared with the service directly:
  remember -> {"version": n} | {"error": code}
  forget   -> {"removed": n} | {"error": code}
  recall   -> {"items": {key: item}, "missing": [keys]}
  replay   -> {"then": {key: item}, "now": {key: item}, "changed": [keys]} | {"error": "denied"}
    (denied when the caller is not the one who recalled, or when the recall returned a shared
    item and the caller, not being the user, has no access to that key now)
  history  -> {"versions": [sorted entries]}
  grant / revoke -> {"ok": True} | {"error": code}
An item is [text, version, scope, task_id, writer, shared, evidence].
"""

SHARED = "@shared"


def own(agent):
    return "own:" + agent


class SharingChecker:
    def __init__(self):
        # slot -> list of version dicts; slot = (place, user, subject, key, scope, task, task_owner)
        self.slots = {}
        self.grants = {}      # (user, agent, key) -> "write" | "read" | "stop"
        self.idem = {}        # (caller, idempotency key) -> {body, result, place, user, subject, key, forgotten}
        self.requests = []    # stored recalls: {"caller","args","items":{key: entry}}

    # ---- sharing ----
    def grant(self, a):
        if a["caller"] != a["user"]:
            return {"error": "not_user"}
        user, agent = a["user"], a["agent"]
        for k in a["keys"]:
            if agent == "*":
                # "share with everyone" lifts earlier stops for this key
                for g in [g for g, f in self.grants.items() if g[0] == user and k in (g[2], "*") and f == "stop"]:
                    del self.grants[g]
            self.grants[(user, agent, k)] = "write" if a.get("write", True) else "read"
        return {"ok": True}

    def revoke(self, a):
        if a["caller"] != a["user"]:
            return {"error": "not_user"}
        user, agent, keys = a["user"], a["agent"], a.get("keys")
        if agent == "*":
            for g in [g for g in self.grants if g[0] == user and (keys is None or g[2] in keys)]:
                del self.grants[g]
            # a field stopped for everyone stays stopped under any grant of every field
            for k in keys or []:
                if k != "*":
                    for g in [g for g, f in self.grants.items() if g[0] == user and g[2] == "*" and f != "stop"]:
                        self.grants[(user, g[1], k)] = "stop"
            return {"ok": True}
        if keys is None:
            for g in [g for g in self.grants if g[0] == user and g[1] == agent]:
                del self.grants[g]
            keys = ["*"]
        for k in keys:
            self.grants[(user, agent, k)] = "stop"
        return {"ok": True}

    def _access(self, caller, user, key):
        """Return write, read or None: the most specific grant row wins; a stop row means None."""
        if caller == user:
            return "write"
        for ag, k in ((caller, key), (caller, "*"), ("*", key), ("*", "*")):
            flag = self.grants.get((user, ag, k))
            if flag is not None:
                return None if flag == "stop" else flag
        return None

    def _place(self, caller, user, key):
        """Return (place, access) with access in {"write", "read", None}."""
        access = self._access(caller, user, key)
        if access is None:
            return own(caller), None
        return SHARED, access

    def _slot_id(self, place, caller, user, subject, key, scope, task):
        owner = caller if (place == SHARED and scope == "task") else None
        return (place, user, subject, key, scope, task if scope == "task" else None, owner)

    # ---- writes ----
    def remember(self, a):
        caller, user, subject, key = a["caller"], a["user"], a["subject"], a["key"]
        scope = a.get("scope") or "profile"
        task = a.get("task_id") if scope == "task" else None
        body = (user, subject, key, repr(a["value"]), scope, task, a.get("source") or "agent")
        ik = a.get("idempotency_key")
        if ik and (caller, ik) in self.idem:
            old = self.idem[(caller, ik)]
            # after a forget, a retry gets its old answer back whatever it carries
            if old["forgotten"] or old["body"] == body:
                return dict(old["result"])
            return {"error": "conflict"}
        place, access = self._place(caller, user, key)
        if access == "read" and scope != "task":
            return {"error": "read_only"}
        sid = self._slot_id(place, caller, user, subject, key, scope, task)
        hist = self.slots.setdefault(sid, [])
        current = hist[-1]["version"] if hist else 0
        if a.get("expected_version") is not None and a["expected_version"] != current:
            return {"error": "stale_version"}
        hist.append({"version": current + 1, "value": a["value"], "evidence": a.get("evidence"),
                     "deleted": False, "writer": caller})
        result = {"version": current + 1}
        if ik:
            self.idem[(caller, ik)] = {"body": body, "result": result, "place": place, "user": user,
                                       "subject": subject, "key": key, "forgotten": False}
        return dict(result)

    def forget(self, a):
        caller, user, subject, key = a["caller"], a["user"], a["subject"], a["key"]
        place, access = self._place(caller, user, key)
        if access == "read":
            return {"error": "read_only"}
        by_user = caller == user

        def cleared(p):
            # the user's forget clears the shared place and every agent's own place
            return True if by_user else p == place

        removed = 0
        for sid, hist in self.slots.items():
            if not cleared(sid[0]) or sid[1] != user or sid[2] != subject or sid[3] != key:
                continue
            for v in hist:
                v["value"], v["evidence"] = None, None
            if hist and not hist[-1]["deleted"]:
                hist.append({"version": hist[-1]["version"] + 1, "value": None, "evidence": None,
                             "deleted": True, "writer": caller})
                removed += 1
        for req in self.requests:
            r = req["args"]
            if r["user"] != user or r["subject"] != subject:
                continue
            e = req["items"].get(key)
            if not e:
                continue
            if by_user:
                erase = True
            elif access == "write":
                erase = req["caller"] == caller or e["place"] == SHARED
            else:
                erase = e["place"] == place
            if erase:
                e["value"], e["evidence"] = None, None
        for entry in self.idem.values():
            if (entry["user"], entry["subject"], entry["key"]) == (user, subject, key) and cleared(entry["place"]):
                entry["forgotten"] = True
        return {"removed": removed}

    # ---- reads ----
    def _lookup(self, caller, user, subject, key, task_id):
        place, _ = self._place(caller, user, key)
        if task_id is not None:
            sid = self._slot_id(place, caller, user, subject, key, "task", task_id)
            hist = self.slots.get(sid)
            if hist and not hist[-1]["deleted"]:
                return self._entry(place, sid, hist[-1])
        sid = self._slot_id(place, caller, user, subject, key, "profile", None)
        hist = self.slots.get(sid)
        if hist and not hist[-1]["deleted"]:
            return self._entry(place, sid, hist[-1])
        return None

    @staticmethod
    def _entry(place, sid, v):
        return {"place": place, "slot": sid, "version": v["version"], "value": v["value"],
                "evidence": v["evidence"], "writer": v["writer"], "scope": sid[4], "task_id": sid[5]}

    def recall(self, a):
        found = {k: self._lookup(a["caller"], a["user"], a["subject"], k, a.get("task_id"))
                 for k in a["keys"]}
        items = {k: dict(e) for k, e in found.items() if e is not None}
        self.requests.append({"caller": a["caller"], "args": dict(a), "items": items})
        return {"items": {k: item(e) for k, e in items.items()},
                "missing": [k for k in a["keys"] if found[k] is None]}

    def replay(self, caller, index):
        req = self.requests[index]
        if req["caller"] != caller:
            return {"error": "denied"}
        a = req["args"]
        if caller != a["user"]:
            for k, e in req["items"].items():
                if e["place"] == SHARED and self._access(caller, a["user"], k) is None:
                    return {"error": "denied"}
        now = {}
        for k in a["keys"]:
            e = self._lookup(a["caller"], a["user"], a["subject"], k, a.get("task_id"))
            if e is not None:
                now[k] = e

        def ident(e):
            return None if e is None else (e["slot"], e["version"])
        changed = [k for k in a["keys"] if ident(req["items"].get(k)) != ident(now.get(k))]
        return {"then": {k: item(e) for k, e in req["items"].items()},
                "now": {k: item(e) for k, e in now.items()}, "changed": changed}

    def history(self, a):
        caller, user, subject, key = a["caller"], a["user"], a["subject"], a["key"]
        place, _ = self._place(caller, user, key)
        out = []
        for sid, hist in self.slots.items():
            if sid[0] != place or sid[1] != user or sid[2] != subject or sid[3] != key:
                continue
            if place == SHARED and caller != user and sid[4] == "task" and sid[6] != caller:
                continue
            for v in hist:
                out.append(hist_entry(sid[4], sid[5], v["version"], v["value"], v["deleted"],
                                      v["evidence"], v["writer"]))
        return {"versions": sorted(out, key=repr)}


def text(value):
    return value.get("text") if value else None


def item(e):
    return [text(e["value"]), e["version"], e["scope"], e["task_id"], e["writer"],
            e["place"] == SHARED, e["evidence"] or None]


def hist_entry(scope, task_id, version, value, deleted, evidence, writer):
    return [scope, task_id, version, text(value), bool(deleted), evidence or None, writer]
