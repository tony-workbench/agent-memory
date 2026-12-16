"""The recorded real run (data/run.json) must hold together when checked offline.

For every answer Recipe Agent or Order Agent gave, the dish is picked again here
from exactly what that agent read from Agent Memory, and the sharing story is
checked: a different agent knew, "this time" stayed with one agent, a stopped
share and a forget took effect.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "examples", "food"))
from food import choose  # noqa: E402

RUN = json.load(open(os.path.join(ROOT, "data", "run.json")))
STEP = {s["id"]: s for s in RUN["steps"]}
DISHES = {"Recipe Agent": json.load(open(os.path.join(ROOT, "examples", "food", "recipes.json"))),
          "Order Agent": json.load(open(os.path.join(ROOT, "examples", "food", "menu.json")))}


def keys(step):
    return {i["key"]: i for r in step["recalls"] for i in r["items"]}


def test_every_dish_follows_from_what_the_agent_read():
    checked = 0
    for s in RUN["steps"]:
        for r in s["recalls"]:
            dish, _ = choose(DISHES[r["by"]], r["items"])
            assert re.search(r"(Ordering|Cook tonight): " + re.escape(dish["name"]), s["reply"]), (s["id"], dish)
            checked += 1
    assert checked >= 5


def test_a_different_agent_already_knew():
    got = keys(STEP["other_agent"])
    assert got["allergies"]["value"] == {"text": "peanuts"} and got["allergies"]["writer"] == "Recipe Agent"
    assert "you told Recipe Agent" in STEP["other_agent"]["reply"]
    assert "peanut" in STEP["other_agent"]["no_memory_pick"].lower()
    assert "peanut" not in STEP["other_agent"]["reply"].split(".")[0].lower()


def test_this_time_order_is_kept_for_tonight_only():
    # The run shares only diet and allergies, so this checks the recorded scope; the rule for a shared
    # field is checked in tests/test_sharing.py and tests/test_sharing_regression.py.
    assert keys(STEP["this_time"])["likes"]["scope"] == "task"
    assert "likes" not in keys(STEP["still"])


def test_stopped_share_and_forget_took_effect():
    assert keys(STEP["cut_off"]) == {}
    assert "allergies" not in keys(STEP["after_forget"]) and "diet" in keys(STEP["after_forget"])
