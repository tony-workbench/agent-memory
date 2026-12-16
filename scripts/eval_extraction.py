"""Score the ASI:One extraction step on a labelled set.

    python scripts/eval_extraction.py tests/extraction/dev_set.jsonl out.json          # gift fields
    python scripts/eval_extraction.py SET.jsonl out.json --food                          # food fields, sharing on

Saves after every item, so a cut run resumes where it stopped.
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent_memory.extract import MODEL, extract  # noqa: E402
from agent_memory.learn import check  # noqa: E402

FOOD = "--food" in sys.argv
if FOOD:   # the fields Agent Memory's own chat and the food demo agents use; the user talks to their memory
    FIELDS = {"diet": "text", "allergies": "sensitive", "budget": "money", "likes": "text", "dislikes": "text"}
else:
    FIELDS = {"budget": "money", "likes": "text", "dislikes": "text", "allergies": "sensitive"}
SUBJECTS = ("self", "mom", "dad")


def matches(got: dict, exp: dict) -> bool:
    if exp["action"] in ("share", "unshare"):
        return (got["action"] == exp["action"] and got["key"] == exp["key"]
                and got["agents"] == exp.get("agents", "named") and got["write"] == exp.get("write", True))
    if got["action"] != exp["action"] or got["key"] != exp["key"] or got["subject"] != exp["subject"]:
        return False
    if exp["action"] == "set":
        if got["scope"] != exp["scope"] or got["certain"] != exp.get("certain", True):
            return False
        if "amount" in exp:
            v = got.get("value") or {}
            if float(v.get("amount", -1)) != float(exp["amount"]) or v.get("currency") != exp["currency"]:
                return False
    return True


def score(item: dict, cands: list[dict]) -> bool:
    got = [c for c in (check(c, FIELDS) for c in cands) if c]
    exp = item["expect"]
    if len(got) != len(exp):
        return False
    return all(any(matches(g, e) for g in got) for e in exp)


def save(done: dict, out: str) -> None:
    """Write beside the file, then rename: a run cut in the middle keeps every answer it already paid for."""
    with open(out + ".part", "w", encoding="utf-8") as f:
        json.dump(done, f, indent=1)
    os.replace(out + ".part", out)


def main(path: str, out: str) -> None:
    with open(path, encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    done = {"model": MODEL, "results": {}}
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = json.load(f)
    for it in items:
        if it["id"] in done["results"]:
            continue
        cands, _ = extract(it["text"], FIELDS, SUBJECTS, sharing=FOOD)
        done["results"][it["id"]] = {"ok": score(it, cands), "candidates": cands}
        save(done, out)
    per = defaultdict(lambda: [0, 0])
    for it in items:
        r = done["results"][it["id"]]
        per[it["class"]][0] += r["ok"]
        per[it["class"]][1] += 1
    done["per_class"] = {k: {"right": a, "total": b, "pct": round(100 * a / b, 1)} for k, (a, b) in per.items()}
    done["overall"] = {"right": sum(a for a, _ in per.values()), "total": len(items)}
    save(done, out)
    for k, v in done["per_class"].items():
        print(f"{k:14s} {v['right']}/{v['total']}  {v['pct']}%")
    print("overall", done["overall"])
    if "dev" in os.path.basename(path):
        for it in items:
            if not done["results"][it["id"]]["ok"]:
                print("MISS", it["id"], it["class"], it["text"], "->", done["results"][it["id"]]["candidates"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Score the ASI:One extraction step on a labelled set.")
    ap.add_argument("set", help="a .jsonl file of messages with the expected candidates")
    ap.add_argument("out", help="the result file; a cut run resumes from it")
    ap.add_argument("--food", action="store_true", help="the food fields, sharing on")
    args = ap.parse_args()
    main(args.set, args.out)
