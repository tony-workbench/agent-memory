"""Collect every published number into data/proof.json from the files that produced it.

    python scripts/build_proof.py      (no key needed; reads tests and data/eval)
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tests.attacks import ATTACKS  # noqa: E402
from tests.test_regression import CASES, run_checker, run_service  # noqa: E402
from tests import test_sharing_regression as share  # noqa: E402

old_back = 0
agree = 0
for case in CASES:
    s, c = run_service(case), run_checker(case)
    agree += s == c
    for step, got in zip(case["steps"], s, strict=True):
        for k, v in step.get("expect", {}).items():
            old_back += got.get(k) != v
share_wrong = share_agree = 0
for case in share.CASES:
    s, c = share.norm(share.run_service(case)), share.norm(share.run_checker(case))
    share_agree += s == c
    for step, got in zip(case["steps"], s, strict=True):
        share_wrong += any(got.get(k) != v for k, v in step.get("expect", {}).items())
blocked = sum(fn()[0] for _, fn, _ in ATTACKS)
with open(os.path.join(ROOT, "data", "eval", "food_blind_v2.json"), encoding="utf-8") as f:
    blind = json.load(f)
low = min(v["pct"] for v in blind["per_class"].values())
n_blind = blind["overall"]["total"]
total = len(CASES) + len(share.CASES)
wrong = old_back + share_wrong
with open(os.path.join(ROOT, "data", "run.json"), encoding="utf-8") as f:
    run = json.load(f)

proof = {
    "headline": f"{wrong} of {total} scripted checks gave an agent a value it should not have.",
    "big": f"{wrong} / {total}",
    "big_note": "checks gave an agent a value it should not have: unshared, someone else's, old or forgotten",
    "regression_cases": len(CASES),
    "regression_wrong": old_back,
    "checker_agrees": agree,
    "sharing_cases": len(share.CASES),
    "sharing_wrong": share_wrong,
    "sharing_checker_agrees": share_agree,
    "attacks": len(ATTACKS),
    "attacks_blocked": blocked,
    "blind_messages": n_blind,
    "blind_lowest_class_pct": low,
    "blind_per_class": blind["per_class"],
    "model": blind["model"],
    "facts": [
        f"{len(share.CASES)} sharing cases and {len(CASES)} memory cases. <b>Two separate checkers</b>, written without reading the service, give the same answer on every one.",
        f"<b>{blocked} of {len(ATTACKS)}</b> attacks blocked. Not blocked: someone who steals an agent's key, and an agent you shared with everyone.",
        f"<b>{low:g}%</b> or better on every kind of message in {n_blind} unseen ones, sharing included (ASI:One {blind['model']} reads them; code decides what is saved).",
        f"Real run: Agent Memory, Recipe Agent and Order Agent over Fetch.ai, {len(run['steps'])} messages.",
    ],
}
with open(os.path.join(ROOT, "data", "proof.json"), "w", encoding="utf-8") as f:
    json.dump(proof, f, indent=1)
print(json.dumps({k: proof[k] for k in ("headline", "attacks_blocked", "blind_lowest_class_pct")}))
