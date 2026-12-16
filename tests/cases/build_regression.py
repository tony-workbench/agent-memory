"""Build tests/cases/regression.jsonl.

Each case is a list of steps. A step is a call plus what it must return:
  {"op": "remember", "args": {...}, "expect": {"version": 2} | {"error": "stale_version"}}
  {"op": "recall",   "args": {...}, "expect": {"budget": [30, "USD", "task"] | null}}
  {"op": "forget",   "args": {...}}
  {"op": "replay",   "of": <index of an earlier recall step>, "expect": {"changed": ["budget"]}}
The expectations are written per scenario below, by hand.
"""
import itertools
import json
import os

CURRENCIES = ["USD", "EUR", "GBP", "JPY", "CAD"]
SUBJECTS = ["mom", "dad", "self", "alex"]
OUT = os.path.join(os.path.dirname(__file__), "regression.jsonl")


def money(a, c):
    return {"amount": a, "currency": c}


def rem(caller, user, subject, value, scope="profile", task=None, key="budget", **kw):
    args = {"caller": caller, "user": user, "subject": subject, "key": key, "value": value,
            "scope": scope, "task_id": task, **kw}
    return {"op": "remember", "args": args}


def rec(caller, user, subject, task=None, keys=("budget",)):
    return {"op": "recall", "args": {"caller": caller, "user": user, "subject": subject,
                                     "keys": list(keys), "task_id": task}}


def fgt(caller, user, subject, key="budget"):
    return {"op": "forget", "args": {"caller": caller, "user": user, "subject": subject, "key": key}}


def want(step, **expect):
    return {**step, "expect": expect}


def get(v, scope):
    return [v["amount"], v["currency"], scope] if "amount" in v else [v["text"], None, scope]


cases = []


def add(kind, steps):
    cases.append({"id": f"c{len(cases) + 1:03d}", "kind": kind, "steps": steps})


for i, (cur, subj) in enumerate(itertools.product(CURRENCIES, SUBJECTS)):
    a, b, c = 50 + i, 30 + i, 70 + i
    A, U = f"agent{i % 3}", f"u{i}"
    p, t, p2 = money(a, cur), money(b, cur), money(c, cur)
    # 1 long-term value comes back in any task
    add("profile_only", [want(rem(A, U, subj, p), version=1),
                         want(rec(A, U, subj, "t1"), budget=get(p, "profile")),
                         want(rec(A, U, subj), budget=get(p, "profile"))])
    # 2 "this time" wins only inside its task
    add("task_override", [rem(A, U, subj, p), want(rem(A, U, subj, t, "task", "t1"), version=1),
                          want(rec(A, U, subj, "t1"), budget=get(t, "task")),
                          want(rec(A, U, subj, "t2"), budget=get(p, "profile")),
                          want(rec(A, U, subj), budget=get(p, "profile"))])
    # 3 "from now on" replaces the old long-term value; replay shows the change
    add("profile_change", [rem(A, U, subj, p), want(rec(A, U, subj, "t9"), budget=get(p, "profile")),
                           want(rem(A, U, subj, t, source="user_edit"), version=2),
                           want(rec(A, U, subj, "t10"), budget=get(t, "profile")),
                           want({"op": "replay", "of": 1}, changed=["budget"]),
                           want({"op": "replay", "of": 3}, changed=[])])
    # 4 a task value still wins in its task after the long-term value changes
    add("task_then_profile", [rem(A, U, subj, p), rem(A, U, subj, t, "task", "t1"), rem(A, U, subj, p2),
                              want(rec(A, U, subj, "t1"), budget=get(t, "task")),
                              want(rec(A, U, subj, "t2"), budget=get(p2, "profile"))])
    # 5 forget removes every value of the key
    add("forget", [rem(A, U, subj, p), rem(A, U, subj, t, "task", "t1"),
                   want(fgt(A, U, subj), removed=2),
                   want(rec(A, U, subj, "t1"), budget=None), want(rec(A, U, subj), budget=None)])
    # 6 saying it again after a forget starts a new version
    add("forget_then_set", [rem(A, U, subj, p), fgt(A, U, subj), want(rem(A, U, subj, p2), version=3),
                            want(rec(A, U, subj), budget=get(p2, "profile"))])
    # 7 another caller never sees it, even with the same user and subject names
    add("isolation_caller", [rem(A, U, subj, p), want(rec("intruder", U, subj), budget=None),
                             want(rec(A, U, subj), budget=get(p, "profile"))])
    # 8 another user of the same caller never sees it
    add("isolation_user", [rem(A, U, subj, p), want(rec(A, U + "x", subj), budget=None)])

for i, cur in enumerate(CURRENCIES * 2):
    A, U = "shop", f"r{i}"
    p, t = money(40 + i, cur), money(20 + i, cur)
    # 9 a retried write with the same idempotency key is saved once
    add("retry_same", [want(rem(A, U, "mom", p, idempotency_key=f"e{i}"), version=1),
                       want(rem(A, U, "mom", p, idempotency_key=f"e{i}"), version=1),
                       want(rem(A, U, "mom", t), version=2),
                       want(rec(A, U, "mom"), budget=get(t, "profile"))])
    # 10 a late retry after a forget does not bring the value back
    add("retry_after_forget", [rem(A, U, "mom", p, idempotency_key=f"k{i}"), fgt(A, U, "mom"),
                               want(rem(A, U, "mom", p, idempotency_key=f"k{i}"), version=1),
                               want(rec(A, U, "mom"), budget=None)])
    # 11 a write based on an old version is refused
    add("stale_version", [rem(A, U, "mom", p), rem(A, U, "mom", t),
                          want(rem(A, U, "mom", money(999, cur), expected_version=1), error="stale_version"),
                          want(rec(A, U, "mom"), budget=get(t, "profile"))])
    # 12 the same idempotency key with a different value is refused
    add("retry_conflict", [rem(A, U, "mom", p, idempotency_key=f"z{i}"),
                           want(rem(A, U, "mom", t, idempotency_key=f"z{i}"), error="conflict"),
                           want(rec(A, U, "mom"), budget=get(p, "profile"))])
    # 13 people are kept apart
    add("subjects_apart", [rem(A, U, "mom", p), rem(A, U, "dad", t),
                           want(rec(A, U, "mom"), budget=get(p, "profile")),
                           want(rec(A, U, "dad"), budget=get(t, "profile"))])
    # 14 newest task value wins inside the task
    add("task_newest", [rem(A, U, "mom", p, "task", "t1"), want(rem(A, U, "mom", t, "task", "t1"), version=2),
                        want(rec(A, U, "mom", "t1"), budget=get(t, "task")),
                        want(rec(A, U, "mom", "t2"), budget=None)])
    # 15 forgetting one key keeps the others
    likes = {"text": "gardening"}
    add("forget_one_key", [rem(A, U, "mom", p), rem(A, U, "mom", likes, key="likes"), fgt(A, U, "mom"),
                           want(rec(A, U, "mom", keys=("budget", "likes")), budget=None,
                                likes=get(likes, "profile"))])
    # 16 a stale write cannot undo a forget
    add("stale_after_forget", [rem(A, U, "mom", p), fgt(A, U, "mom"),
                               want(rem(A, U, "mom", t, expected_version=1), error="stale_version"),
                               want(rec(A, U, "mom"), budget=None)])

with open(OUT, "w") as f:
    for c in cases:
        f.write(json.dumps(c) + "\n")
print(len(cases), "cases")
