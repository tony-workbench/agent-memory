"""The recorded real run must come out the same when replayed offline.

The model's candidates are taken from data/gift_run.json; everything after that
(what is saved, what recall returns, which gift is picked) runs again here.
"""
import json
import os
import sys

from agent_memory import learn
from agent_memory.memory import Memory

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "examples", "gift_helper"))
from shop import pick  # noqa: E402

RUN = json.load(open(os.path.join(ROOT, "data", "gift_run.json")))
FIELDS = {"budget": "money", "likes": "text", "dislikes": "text", "allergies": "sensitive"}


def test_replay_matches_recording():
    m = Memory()
    caller, user = RUN["elf_agent"], RUN["user"]
    for step in RUN["steps"]:
        out = learn.apply(m, caller, user, step["task_id"], step["learn"]["data"]["candidates"], FIELDS)
        for p in out["pending"]:
            assert step["confirm"]["data"]["saved"]
            learn.confirm(m, caller, user, p["pending_id"], True)
        r = m.recall(caller, user, "mom", ["budget", "likes", "dislikes"], step["task_id"])
        strip = lambda items: [(i["key"], i["value"], i["scope"], i["version"]) for i in items]  # noqa: E731
        assert strip(r["items"]) == strip(step["recall"]["data"]["items"]), step["id"]
        got = {i["key"]: i["value"] for i in r["items"]}
        if got.get("budget"):
            g = pick(got["budget"], (got.get("likes") or {}).get("text"), (got.get("dislikes") or {}).get("text"))
            assert g["id"] == step["gift"]["id"], step["id"]
        else:
            assert step["gift"] is None


def test_the_story():
    s = {st["id"]: st for st in RUN["steps"]}
    assert s["s5"]["gift"]["price"] == 24 and s["s5"]["plain"]["gift"]["price"] == 42
    assert s["s3"]["gift"]["price"] == 42          # "this time" did not stick to the next task
    assert s["s5"]["replay_of_s3"]["data"]["changed"][0]["now"]["value"]["amount"] == 30
    assert s["s7"]["recall"]["data"]["missing"] == ["budget"]
