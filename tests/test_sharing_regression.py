"""Run every sharing case through agent_memory and the independent sharing checker."""
import json
import os

import pytest

from agent_memory.memory import Memory, MemoryError
from tests.independent_sharing import SharingChecker, hist_entry

HERE = os.path.dirname(__file__)
CASES = [json.loads(line) for line in open(os.path.join(HERE, "cases", "sharing.jsonl"))]


def item(it):
    value = it.get("value")
    return [value.get("text") if value else None, it["version"], it["scope"], it.get("task_id"),
            it.get("writer"), bool(it.get("shared")), it.get("evidence") or None]


def by_key(items):
    return {it["key"]: item(it) for it in items}


def run_service(case):
    m = Memory()
    answers, requests = [], {}
    for i, step in enumerate(case["steps"]):
        a = step.get("args", {})
        op = step["op"]
        try:
            if op == "remember":
                r = m.remember(a["caller"], a["user"], a["subject"], a["key"], a["value"],
                               scope=a.get("scope") or "profile", task_id=a.get("task_id"),
                               source=a.get("source") or "agent", expected_version=a.get("expected_version"),
                               idempotency_key=a.get("idempotency_key"), evidence=a.get("evidence"))
                answers.append({"version": r["version"]})
            elif op == "forget":
                answers.append({"removed": m.forget(a["caller"], a["user"], a["subject"], a["key"])["removed"]})
            elif op == "recall":
                r = m.recall(a["caller"], a["user"], a["subject"], a["keys"], a.get("task_id"))
                requests[i] = r["request_id"]
                answers.append({"items": by_key(r["items"]), "missing": list(r["missing"])})
            elif op == "replay":
                try:
                    r = m.replay(step["caller"], requests[step["of"]])
                except MemoryError:
                    answers.append({"error": "denied"})
                    continue
                answers.append({"then": by_key(r["then"]), "now": by_key(r["now"]),
                                "changed": [d["key"] for d in r["changed"]]})
            elif op == "history":
                rows = m.history(a["caller"], a["user"], a["subject"], a["key"])
                answers.append({"versions": sorted(
                    [hist_entry(x["scope"], x.get("task_id"), x["version"], x.get("value"),
                                x.get("deleted"), x.get("evidence"), x.get("writer")) for x in rows],
                    key=repr)})
            elif op == "grant":
                m.grant(a["caller"], a["user"], a["agent"], a["keys"], write=a.get("write", True))
                answers.append({"ok": True})
            elif op == "revoke":
                m.revoke(a["caller"], a["user"], a["agent"], keys=a.get("keys"))
                answers.append({"ok": True})
        except MemoryError as e:
            answers.append({"error": e.code})
    return answers


def run_checker(case):
    c = SharingChecker()
    answers, index = [], {}
    for i, step in enumerate(case["steps"]):
        op = step["op"]
        if op == "recall":
            index[i] = len(c.requests)
            answers.append(c.recall(step["args"]))
        elif op == "replay":
            answers.append(c.replay(step["caller"], index[step["of"]]))
        else:
            answers.append(getattr(c, op)(step["args"]))
    return answers


def norm(x):
    return json.loads(json.dumps(x))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] + "-" + c["kind"] for c in CASES])
def test_case(case):
    service, checker = norm(run_service(case)), norm(run_checker(case))
    for i, (step, s, c) in enumerate(zip(case["steps"], service, checker, strict=True)):
        assert s == c, f"step {i} {step}: service {s} != checker {c}"
        for k, v in step.get("expect", {}).items():
            assert s.get(k) == v, f"step {i} {step}: got {s}"


def test_enough_cases():
    assert len(CASES) >= 120
