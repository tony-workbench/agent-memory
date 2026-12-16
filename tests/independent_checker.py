"""A second, separate implementation of the memory rules.

It shares no code with agent_memory: plain dictionaries, no SQL. Every
regression case runs through both; their answers must match exactly.
"""


class Checker:
    def __init__(self):
        self.slots = {}   # (caller, user, subject, key) -> {"profile": [(version, value)], "task:<id>": [...]}
        self.idem = {}    # (caller, idempotency key) -> (body, result)
        self.requests = []

    def _slot(self, a, scope, task):
        keyset = self.slots.setdefault((a["caller"], a["user"], a["subject"], a["key"]), {})
        return keyset.setdefault("profile" if scope == "profile" else f"task:{task}", [])

    def remember(self, a):
        scope = a.get("scope") or "profile"
        task = a.get("task_id") if scope == "task" else None
        body = (a["user"], a["subject"], a["key"], repr(a["value"]), scope, task, a.get("source") or "agent")
        ik = a.get("idempotency_key")
        if ik and (a["caller"], ik) in self.idem:
            old_body, old = self.idem[(a["caller"], ik)]
            return old if old_body == body else {"error": "conflict"}
        history = self._slot(a, scope, task)
        current = history[-1][0] if history else 0
        if a.get("expected_version") is not None and a["expected_version"] != current:
            return {"error": "stale_version"}
        history.append((current + 1, a["value"]))
        result = {"version": current + 1}
        if ik:
            self.idem[(a["caller"], ik)] = (body, result)
        return result

    def forget(self, a):
        keyset = self.slots.get((a["caller"], a["user"], a["subject"], a["key"]), {})
        removed = 0
        for history in keyset.values():
            if history and history[-1][1] is not None:
                history.append((history[-1][0] + 1, None))
                removed += 1
        for history in keyset.values():
            for i, (v, _) in enumerate(history):
                history[i] = (v, None)
        return {"removed": removed}

    def recall(self, a):
        out, ident = {}, {}
        for key in a["keys"]:
            keyset = self.slots.get((a["caller"], a["user"], a["subject"], key), {})
            found = None
            name = f"task:{a.get('task_id')}"
            task = keyset.get(name) if a.get("task_id") is not None else None
            if task and task[-1][1] is not None:
                found = (task[-1][1], "task", (name, task[-1][0]))
            else:
                prof = keyset.get("profile")
                if prof and prof[-1][1] is not None:
                    found = (prof[-1][1], "profile", ("profile", prof[-1][0]))
            out[key] = None if found is None else simple(found[0], found[1])
            ident[key] = None if found is None else found[2]
        self.requests.append((dict(a), ident))
        return out

    def replay(self, index_of_request):
        args, then = self.requests[index_of_request]
        saved = self.requests
        self.recall(args)
        now = self.requests.pop()[1]
        self.requests = saved
        return {"changed": [k for k in args["keys"] if then[k] != now[k]]}


def simple(value, scope):
    if "amount" in value:
        return [value["amount"], value["currency"], scope]
    return [value["text"], None, scope]

