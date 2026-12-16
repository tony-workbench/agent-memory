"""Run every regression case through agent_memory and the independent checker."""
import json
import os

import pytest

from agent_memory.memory import Memory, MemoryError
from tests.independent_checker import Checker, simple

HERE = os.path.dirname(__file__)
CASES = [json.loads(line) for line in open(os.path.join(HERE, "cases", "regression.jsonl"))]


def run_service(case):
    m = Memory()
    answers, requests = [], {}
    for i, step in enumerate(case["steps"]):
        a = step.get("args", {})
        if step["op"] == "remember":
            try:
                r = m.remember(a["caller"], a["user"], a["subject"], a["key"], a["value"],
                               scope=a.get("scope") or "profile", task_id=a.get("task_id"),
                               source=a.get("source") or "agent", expected_version=a.get("expected_version"),
                               idempotency_key=a.get("idempotency_key"))
                answers.append({"version": r["version"]})
            except MemoryError as e:
                answers.append({"error": e.code})
        elif step["op"] == "forget":
            answers.append({"removed": m.forget(a["caller"], a["user"], a["subject"], a["key"])["removed"]})
        elif step["op"] == "recall":
            r = m.recall(a["caller"], a["user"], a["subject"], a["keys"], a.get("task_id"))
            got = {it["key"]: simple(it["value"], it["scope"]) for it in r["items"]}
            answers.append({k: got.get(k) for k in a["keys"]})
            requests[i] = (a["caller"], r["request_id"])
        elif step["op"] == "replay":
            caller, rid = requests[step["of"]]
            answers.append({"changed": [d["key"] for d in m.replay(caller, rid)["changed"]]})
    return answers


def run_checker(case):
    c = Checker()
    answers, index = [], {}
    for i, step in enumerate(case["steps"]):
        op = step["op"]
        if op == "recall":
            index[i] = len(c.requests)
            answers.append(c.recall(step["args"]))
        elif op == "replay":
            answers.append(c.replay(index[step["of"]]))
        else:
            answers.append(getattr(c, op)(step["args"]))
    return answers


@pytest.mark.parametrize("case", CASES, ids=[c["id"] + "-" + c["kind"] for c in CASES])
def test_case(case):
    service, checker = run_service(case), run_checker(case)
    assert service == checker, "service and independent checker disagree"
    for step, got in zip(case["steps"], service, strict=True):
        if "expect" in step:
            for k, v in step["expect"].items():
                assert got.get(k) == v, (step, got)


def test_enough_cases():
    assert len(CASES) >= 100
