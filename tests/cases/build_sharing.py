"""Build tests/cases/sharing.jsonl: cases for the sharing-between-agents rules.

A step is one call plus what it must return (answers are in the normalised form
described in tests/independent_sharing.py):
  {"op": "grant",    "args": {caller, user, agent, keys, write}, "expect": {"ok": true} | {"error": "not_user"}}
  {"op": "revoke",   "args": {caller, user, agent, keys|null}}
  {"op": "remember", "args": {...}, "expect": {"version": 2} | {"error": "read_only"}}
  {"op": "forget",   "args": {...}, "expect": {"removed": 3}}
  {"op": "recall",   "args": {...}, "expect": {"items": {key: item}, "missing": [...]}}
  {"op": "replay",   "caller": "...", "of": <index of an earlier recall step>, "expect": {...}}
  {"op": "history",  "args": {...}, "expect": {"versions": [...]}}
An item is [text, version, scope, task_id, writer, shared, evidence].

Part 1 ("scenario" cases): fixed scenarios, one per rule, written out by hand and
repeated with different agents, users, subjects and keys.
Part 2 ("random" cases): seeded random sequences of operations; their expected
answers come from the independent checker, so for those the test is "the service
agrees with the checker".
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from tests.independent_sharing import SharingChecker  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "sharing.jsonl")
cases = []


def add(kind, steps):
    cases.append({"id": f"s{len(cases) + 1:03d}", "kind": kind, "steps": steps})


def v(t):
    return {"text": t}


def rem(caller, user, subject, key, t, scope="profile", task=None, **kw):
    return {"op": "remember", "args": {"caller": caller, "user": user, "subject": subject, "key": key,
                                       "value": v(t), "scope": scope, "task_id": task, **kw}}


def fgt(caller, user, subject, key):
    return {"op": "forget", "args": {"caller": caller, "user": user, "subject": subject, "key": key}}


def rec(caller, user, subject, keys, task=None):
    return {"op": "recall", "args": {"caller": caller, "user": user, "subject": subject,
                                     "keys": list(keys), "task_id": task}}


def grant(caller, user, agent, keys, write=True):
    return {"op": "grant", "args": {"caller": caller, "user": user, "agent": agent,
                                    "keys": list(keys), "write": write}}


def revoke(caller, user, agent, keys=None):
    return {"op": "revoke", "args": {"caller": caller, "user": user, "agent": agent,
                                     "keys": None if keys is None else list(keys)}}


def replay(caller, of):
    return {"op": "replay", "caller": caller, "of": of}


def hist(caller, user, subject, key):
    return {"op": "history", "args": {"caller": caller, "user": user, "subject": subject, "key": key}}


def want(step, **expect):
    return {**step, "expect": expect}


def it(t, version, writer, shared, scope="profile", task=None, evidence=None):
    return [t, version, scope, task, writer, shared, evidence]


def h(scope, task, version, t, deleted, evidence, writer):
    return [scope, task, version, t, deleted, evidence, writer]


def versions(*entries):
    return sorted([list(e) for e in entries], key=repr)


OK = {"ok": True}

# ---------------- Part 1: hand-written scenarios ----------------
VARIANTS = [
    ("agentA", "agentB", "ann", "mom", "budget", "diet"),
    ("planner", "booker", "bob", "self", "seat", "meal"),
    ("cal", "mail", "cy", "dad", "tz", "lang"),
    ("x1", "x2", "dee", "alex", "hotel", "airline"),
    ("shop", "trip", "eve", "kid", "size", "color"),
    ("a9", "b9", "fay", "self", "pin", "city"),
    ("w", "z", "gus", "mom", "note", "tone"),
    ("alpha", "beta", "hal", "boss", "deadline", "format"),
]

for n, (A, B, U, S, K, K2) in enumerate(VARIANTS):
    U2 = U + "_other"

    # rule 3/4: read-only grant -> sees user's value, cannot write or forget
    add("read_grant", [
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(U, U, S, K, f"pref{n}", evidence=f"said{n}"), version=1),
        want(rec(A, U, S, [K]), items={K: it(f"pref{n}", 1, U, True, evidence=f"said{n}")}, missing=[]),
        want(rem(A, U, S, K, "nope"), error="read_only"),
        want(fgt(A, U, S, K), error="read_only"),
        want(rec(U, U, S, [K]), items={K: it(f"pref{n}", 1, U, True, evidence=f"said{n}")}, missing=[]),
    ])

    # rule 1/3: no grant -> own memory, invisible to the user and other agents
    add("own_memory", [
        want(rem(A, U, S, K, f"mine{n}"), version=1),
        want(rec(U, U, S, [K]), items={}, missing=[K]),
        want(rec(B, U, S, [K]), items={}, missing=[K]),
        want(rec(A, U, S, [K]), items={K: it(f"mine{n}", 1, A, False)}, missing=[]),
        want(rem(U, U, S, K, "shared"), version=1),
        want(rec(A, U, S, [K]), items={K: it(f"mine{n}", 1, A, False)}, missing=[]),
    ])

    # rule 2/3: "*" agent and "*" key
    add("star_grant", [
        want(grant(U, U, "*", ["*"], write=True), **OK),
        want(rem(A, U, S, K, "one"), version=1),
        want(rec(B, U, S, [K]), items={K: it("one", 1, A, True)}, missing=[]),
        want(rem(B, U, S, K, "two"), version=2),
        want(rec(U, U, S, [K, K2]), items={K: it("two", 2, B, True)}, missing=[K2]),
        want(rem(A, U, S, K2, "other"), version=1),
        want(rec(B, U, S, [K2]), items={K2: it("other", 1, A, True)}, missing=[]),
    ])

    # rule 2: only the user changes sharing
    add("not_user", [
        want(grant(A, U, A, [K]), error="not_user"),
        want(grant(B, U, "*", ["*"]), error="not_user"),
        want(rem(A, U, S, K, "own"), version=1),
        want(rec(U, U, S, [K]), items={}, missing=[K]),
        want(grant(U, U, A, [K], write=True), **OK),
        want(revoke(A, U, A), error="not_user"),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rem(A, U, S, K, "shared"), version=1),
        want(rec(U, U, S, [K]), items={K: it("shared", 1, A, True)}, missing=[]),
    ])

    # rule 2: re-grant replaces the write flag
    add("regrant", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "w1"), version=1),
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(A, U, S, K, "w2"), error="read_only"),
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "w3"), version=2),
        want(rec(U, U, S, [K]), items={K: it("w3", 2, A, True)}, missing=[]),
    ])

    # most specific grant wins: (A, "*") write beats ("*", K) read for A; B only has ("*", K) read
    add("mixed_grants", [
        want(grant(U, U, "*", [K], write=False), **OK),
        want(grant(U, U, A, ["*"], write=True), **OK),
        want(rem(A, U, S, K, "a"), version=1),
        want(rem(B, U, S, K, "b"), error="read_only"),
        want(rec(B, U, S, [K, K2]), items={K: it("a", 1, A, True)}, missing=[K2]),
        want(rem(B, U, S, K2, "bown"), version=1),
        want(rec(A, U, S, [K2]), items={}, missing=[K2]),
    ])

    # rule 5/6/9: task slots belong to the writing agent in shared memory
    add("task_per_agent", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(A, U, S, K, "pa"), version=1),
        want(rem(A, U, S, K, "ta", scope="task", task="t1"), version=1),
        want(rem(B, U, S, K, "tb", scope="task", task="t1"), version=1),
        want(rem(A, U, S, K, "ta2", scope="task", task="t1"), version=2),
        want(rec(A, U, S, [K], task="t1"), items={K: it("ta2", 2, A, True, "task", "t1")}, missing=[]),
        want(rec(B, U, S, [K], task="t1"), items={K: it("tb", 1, B, True, "task", "t1")}, missing=[]),
        want(rec(U, U, S, [K], task="t1"), items={K: it("pa", 1, A, True)}, missing=[]),
        want(rec(B, U, S, [K], task="t2"), items={K: it("pa", 1, A, True)}, missing=[]),
        want(hist(B, U, S, K), versions=versions(h("profile", None, 1, "pa", False, None, A),
                                                 h("task", "t1", 1, "tb", False, None, B))),
        want(hist(U, U, S, K), versions=versions(h("profile", None, 1, "pa", False, None, A),
                                                 h("task", "t1", 1, "ta", False, None, A),
                                                 h("task", "t1", 2, "ta2", False, None, A),
                                                 h("task", "t1", 1, "tb", False, None, B))),
    ])

    # user forget clears every agent's task slot and stored recalls
    add("forget_shared", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(U, U, S, K, "p", evidence="ev"), version=1),
        want(rem(A, U, S, K, "ta", scope="task", task="t1"), version=1),
        want(rem(B, U, S, K, "tb", scope="task", task="t1", evidence="evb"), version=1),
        want(rec(B, U, S, [K], task="t1"), items={K: it("tb", 1, B, True, "task", "t1", "evb")}, missing=[]),
        want(fgt(U, U, S, K), removed=3),
        want(rec(A, U, S, [K], task="t1"), items={}, missing=[K]),
        want(replay(B, 4), then={K: it(None, 1, B, True, "task", "t1")}, now={}, changed=[K]),
        want(hist(A, U, S, K), versions=versions(h("profile", None, 1, None, False, None, U),
                                                 h("profile", None, 2, None, True, None, U),
                                                 h("task", "t1", 1, None, False, None, A),
                                                 h("task", "t1", 2, None, True, None, U))),
        want(rem(A, U, S, K, "again"), version=3),
    ])

    # replay of a recall that returned a shared item is refused once the agent lost access
    add("revoke_replay", [
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(U, U, S, K, "shared"), version=1),
        want(rec(A, U, S, [K]), items={K: it("shared", 1, U, True)}, missing=[]),
        want(revoke(U, U, A), **OK),
        want(replay(A, 2), error="denied"),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rem(A, U, S, K, "own"), version=1),
        want(replay(A, 2), error="denied"),
        want(replay(B, 2), error="denied"),
    ])

    # revoke with keys stops exactly those keys; revoke("*") deletes every grant row
    add("revoke_keys", [
        want(grant(U, U, A, [K, K2], write=True), **OK),
        want(revoke(U, U, A, [K]), **OK),
        want(rem(U, U, S, K, "k1"), version=1),
        want(rem(U, U, S, K2, "k2"), version=1),
        want(rec(A, U, S, [K, K2]), items={K2: it("k2", 1, U, True)}, missing=[K]),
        want(revoke(U, U, "*"), **OK),
        want(rec(A, U, S, [K2]), items={}, missing=[K2]),
    ])

    # rule 11: other users are separate
    add("other_user", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "for_u"), version=1),
        want(rec(A, U2, S, [K]), items={}, missing=[K]),
        want(rem(A, U2, S, K, "for_u2"), version=1),
        want(rec(U2, U2, S, [K]), items={}, missing=[K]),
        want(rec(A, U2, S, [K]), items={K: it("for_u2", 1, A, False)}, missing=[]),
        want(fgt(U2, U2, S, K), removed=1),
        want(rec(A, U2, S, [K]), items={}, missing=[K]),
        want(rec(U, U, S, [K]), items={K: it("for_u", 1, A, True)}, missing=[]),
        want(grant(U2, U, A, [K]), error="not_user"),
    ])

    # rule 10: idempotency across a forget
    add("idempotency", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "x", idempotency_key=f"ik{n}"), version=1),
        want(rem(A, U, S, K, "x", idempotency_key=f"ik{n}"), version=1),
        want(rem(A, U, S, K, "y", idempotency_key=f"ik{n}"), error="conflict"),
        want(rem(B, U, S, K, "y", idempotency_key=f"ik{n}"), version=1),
        want(fgt(U, U, S, K), removed=2),
        want(rem(A, U, S, K, "x", idempotency_key=f"ik{n}"), version=1),
        want(rem(B, U, S, K, "z", idempotency_key=f"ik{n}"), version=1),
        want(rec(U, U, S, [K]), items={}, missing=[K]),
        want(rec(B, U, S, [K]), items={}, missing=[K]),
    ])

    # rule 7: forget in own memory
    add("forget_own", [
        want(rem(A, U, S, K, "o1", evidence="e"), version=1),
        want(rem(A, U, S, K, "ot", scope="task", task="t9"), version=1),
        want(rec(A, U, S, [K], task="t9"), items={K: it("ot", 1, A, False, "task", "t9")}, missing=[]),
        want(fgt(A, U, S, K), removed=2),
        want(replay(A, 2), then={K: it(None, 1, A, False, "task", "t9")}, now={}, changed=[K]),
        want(rem(A, U, S, K, "o2"), version=3),
        want(rec(A, U, S, [K], task="t9"), items={K: it("o2", 3, A, False)}, missing=[]),
    ])

    # rule 5: expected_version on a shared profile slot
    add("stale_shared", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(U, U, S, K, "v1"), version=1),
        want(rem(A, U, S, K, "v2", expected_version=1), version=2),
        want(rem(B, U, S, K, "v2b", expected_version=1), error="stale_version"),
        want(rem(B, U, S, K, "v3", expected_version=2), version=3),
        want(rec(A, U, S, [K]), items={K: it("v3", 3, B, True)}, missing=[]),
    ])

    # rule 6: an agent's own task slot from before a grant stays in own memory
    add("grant_switches_place", [
        want(rem(A, U, S, K, "own"), version=1),
        want(grant(U, U, A, [K], write=True), **OK),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rem(A, U, S, K, "sh"), version=1),
        want(revoke(U, U, A, [K]), **OK),
        want(rec(A, U, S, [K]), items={K: it("own", 1, A, False)}, missing=[]),
        want(rec(U, U, S, [K]), items={K: it("sh", 1, A, True)}, missing=[]),
    ])

# ---------------- Part 1b: the changed sharing rules, by hand ----------------
# R1 most specific grant wins: (agent, key) > (agent, "*") > ("*", key) > ("*", "*").
# R2 revoke always takes effect (stop rows; "*" revoke deletes rows; "*" grant lifts stops).
# R3 a read-only agent may still write its own task values into the shared place.
# R4 a forget by the user also clears every agent's own place for that user/subject/key.
# R5 a forget marks an idempotency entry forgotten only if its write went into a cleared place.
# R6 replay of a recall that returned a shared item needs access to that key now.
for A, B, U, S, K, K2 in VARIANTS:
    S2 = S + "_2"

    # R1: (A, K) read beats ("*", "*") write
    add("r1_agent_key_first", [
        want(grant(U, U, "*", ["*"], write=True), **OK),
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(A, U, S, K, "a1"), error="read_only"),
        want(rem(B, U, S, K, "b1"), version=1),
        want(rec(A, U, S, [K]), items={K: it("b1", 1, B, True)}, missing=[]),
        want(rem(A, U, S, K2, "a2"), version=1),
        want(rec(U, U, S, [K2]), items={K2: it("a2", 1, A, True)}, missing=[]),
    ])

    # R1: (A, "*") read beats ("*", K) write; then (A, K) write beats (A, "*") read
    add("r1_agent_star_second", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(grant(U, U, A, ["*"], write=False), **OK),
        want(rem(A, U, S, K, "a"), error="read_only"),
        want(rem(B, U, S, K, "b"), version=1),
        want(rec(A, U, S, [K]), items={K: it("b", 1, B, True)}, missing=[]),
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "a2"), version=2),
        want(rem(A, U, S, K2, "x"), error="read_only"),
        want(rem(B, U, S, K2, "y"), version=1),
        want(rec(B, U, S, [K2]), items={K2: it("y", 1, B, False)}, missing=[]),
        want(rec(U, U, S, [K, K2]), items={K: it("a2", 2, A, True)}, missing=[K2]),
    ])

    # R1: ("*", K) write beats ("*", "*") read; (A, K) read beats ("*", K) write
    add("r1_star_key_third", [
        want(grant(U, U, "*", ["*"], write=False), **OK),
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(A, U, S, K, "k"), version=1),
        want(rem(A, U, S, K2, "k2"), error="read_only"),
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(A, U, S, K, "k3"), error="read_only"),
        want(rem(B, U, S, K, "kb"), version=2),
        want(rec(A, U, S, [K, K2]), items={K: it("kb", 2, B, True)}, missing=[K2]),
    ])

    # R2: a named revoke of one key beats a share-with-everyone; a later grant replaces the stop
    add("r2_named_stop", [
        want(grant(U, U, "*", ["*"], write=True), **OK),
        want(rem(U, U, S, K, "u1"), version=1),
        want(rem(U, U, S, K2, "u2"), version=1),
        want(revoke(U, U, A, [K]), **OK),
        want(rec(A, U, S, [K, K2]), items={K2: it("u2", 1, U, True)}, missing=[K]),
        want(rem(A, U, S, K, "own"), version=1),
        want(rec(A, U, S, [K]), items={K: it("own", 1, A, False)}, missing=[]),
        want(rec(B, U, S, [K]), items={K: it("u1", 1, U, True)}, missing=[]),
        want(grant(U, U, A, [K], write=True), **OK),
        want(rec(A, U, S, [K]), items={K: it("u1", 1, U, True)}, missing=[]),
    ])

    # R2: revoke(A, all) deletes A's rows and stops A on every key; a "*" grant for K
    # lifts stop rows for K only, not A's ("*") stop
    add("r2_revoke_all_named", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(grant(U, U, A, [K2], write=True), **OK),
        want(rem(U, U, S, K, "uk"), version=1),
        want(rem(U, U, S, K2, "uk2"), version=1),
        want(revoke(U, U, A), **OK),
        want(rec(A, U, S, [K, K2]), items={}, missing=[K, K2]),
        want(rem(A, U, S, K, "ak"), version=1),
        want(rec(B, U, S, [K]), items={K: it("uk", 1, U, True)}, missing=[]),
        want(grant(U, U, A, [K2], write=False), **OK),
        want(rec(A, U, S, [K, K2]), items={K: it("ak", 1, A, False), K2: it("uk2", 1, U, True)}, missing=[]),
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rec(A, U, S, [K]), items={K: it("ak", 1, A, False)}, missing=[]),
    ])

    # R2: share-with-everyone for K again lifts an earlier stop of A on K
    add("r2_star_grant_lifts_stop", [
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(U, U, S, K, "u"), version=1),
        want(revoke(U, U, A, [K]), **OK),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rem(A, U, S, K, "own"), version=1),
        want(grant(U, U, "*", [K], write=False), **OK),
        want(rec(A, U, S, [K]), items={K: it("u", 1, U, True)}, missing=[]),
        want(rem(A, U, S, K, "w"), error="read_only"),
        want(rem(B, U, S, K, "w"), error="read_only"),
    ])

    # R2: revoke("*", keys) deletes every row for those keys; revoke("*") deletes all rows, stops too
    add("r2_star_revoke", [
        want(grant(U, U, A, [K, K2], write=True), **OK),
        want(rem(U, U, S, K, "uk"), version=1),
        want(rem(U, U, S, K2, "uk2"), version=1),
        want(revoke(U, U, "*", [K]), **OK),
        want(rec(A, U, S, [K, K2]), items={K2: it("uk2", 1, U, True)}, missing=[K]),
        want(revoke(U, U, A, [K2]), **OK),
        want(rec(A, U, S, [K2]), items={}, missing=[K2]),
        want(revoke(U, U, "*"), **OK),
        want(grant(U, U, "*", ["*"], write=False), **OK),
        want(rec(A, U, S, [K, K2]), items={K: it("uk", 1, U, True), K2: it("uk2", 1, U, True)}, missing=[]),
        want(rem(A, U, S, K, "x"), error="read_only"),
        want(revoke(A, U, "*"), error="not_user"),
        want(rec(A, U, S, [K]), items={K: it("uk", 1, U, True)}, missing=[]),
    ])

    # R2: revoke("*", [K]) also deletes A's stop row for K
    add("r2_star_revoke_key_stops_for_everyone", [
        want(grant(U, U, "*", ["*"], write=True), **OK),
        want(rem(U, U, S, K, "u"), version=1),
        want(revoke(U, U, A, [K]), **OK),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(revoke(U, U, "*", [K]), **OK),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rec(B, U, S, [K]), items={}, missing=[K]),
        want(rem(B, U, S, K2, "b2"), version=1),
        want(rec(U, U, S, [K2]), items={K2: it("b2", 1, B, True)}, missing=[]),
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rec(A, U, S, [K]), items={K: it("u", 1, U, True)}, missing=[]),
    ])

    # R3: read-only agent writes its own task value into the shared place
    add("r3_read_only_task", [
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(U, U, S, K, "p"), version=1),
        want(rem(A, U, S, K, "ta", scope="task", task="t1"), version=1),
        want(rec(A, U, S, [K], task="t1"), items={K: it("ta", 1, A, True, "task", "t1")}, missing=[]),
        want(rec(U, U, S, [K], task="t1"), items={K: it("p", 1, U, True)}, missing=[]),
        want(rem(A, U, S, K, "pp"), error="read_only"),
        want(fgt(A, U, S, K), error="read_only"),
        want(rem(A, U, S, K, "ta2", scope="task", task="t1", expected_version=1), version=2),
        want(hist(A, U, S, K), versions=versions(h("profile", None, 1, "p", False, None, U),
                                                 h("task", "t1", 1, "ta", False, None, A),
                                                 h("task", "t1", 2, "ta2", False, None, A))),
    ])

    # R3: two read-only agents keep separate task values; the user's forget clears both
    add("r3_read_only_task_two_agents", [
        want(grant(U, U, "*", [K], write=False), **OK),
        want(rem(A, U, S, K, "a", scope="task", task="t1"), version=1),
        want(rem(B, U, S, K, "b", scope="task", task="t1"), version=1),
        want(rec(A, U, S, [K], task="t1"), items={K: it("a", 1, A, True, "task", "t1")}, missing=[]),
        want(rec(B, U, S, [K], task="t1"), items={K: it("b", 1, B, True, "task", "t1")}, missing=[]),
        want(rem(B, U, S, K, "bp"), error="read_only"),
        want(fgt(U, U, S, K), removed=2),
        want(rec(A, U, S, [K], task="t1"), items={}, missing=[K]),
        want(rem(A, U, S, K, "a3", scope="task", task="t1"), version=3),
        want(hist(B, U, S, K), versions=versions(h("task", "t1", 1, None, False, None, B),
                                                 h("task", "t1", 2, None, True, None, U))),
    ])

    # R3: read-only via (A, "*"); after a stop on K2 the task write goes to A's own place
    add("r3_read_only_then_stop", [
        want(grant(U, U, A, ["*"], write=False), **OK),
        want(rem(A, U, S, K2, "x", scope="task", task="t2"), version=1),
        want(rec(U, U, S, [K2], task="t2"), items={}, missing=[K2]),
        want(revoke(U, U, A, [K2]), **OK),
        want(rec(A, U, S, [K2], task="t2"), items={}, missing=[K2]),
        want(rem(A, U, S, K2, "y", scope="task", task="t2"), version=1),
        want(rec(A, U, S, [K2], task="t2"), items={K2: it("y", 1, A, False, "task", "t2")}, missing=[]),
        want(hist(U, U, S, K2), versions=versions(h("task", "t2", 1, "x", False, None, A))),
        want(rem(A, U, S, K, "z"), error="read_only"),
    ])

    # R4: the user's forget reaches agents' own places and their stored recalls
    add("r4_user_forget_private", [
        want(rem(A, U, S, K, "ao"), version=1),
        want(rem(B, U, S, K, "bt", scope="task", task="t1", evidence="ev"), version=1),
        want(rec(A, U, S, [K]), items={K: it("ao", 1, A, False)}, missing=[]),
        want(fgt(U, U, S, K), removed=2),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(replay(A, 2), then={K: it(None, 1, A, False)}, now={}, changed=[K]),
        want(hist(B, U, S, K), versions=versions(h("task", "t1", 1, None, False, None, B),
                                                 h("task", "t1", 2, None, True, None, U))),
        want(rem(A, U, S, K, "new"), version=3),
    ])

    # R4: the user's forget clears shared + every own place for this subject/key only
    add("r4_user_forget_scope", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "sh"), version=1),
        want(rem(B, U, S, K, "bo"), version=1),
        want(rem(B, U, S, K2, "bk2"), version=1),
        want(rem(B, U, S2, K, "bs2"), version=1),
        want(fgt(U, U, S, K), removed=2),
        want(rec(B, U, S, [K, K2]), items={K2: it("bk2", 1, B, False)}, missing=[K]),
        want(rec(B, U, S2, [K]), items={K: it("bs2", 1, B, False)}, missing=[]),
        want(fgt(U, U, S, K), removed=0),
    ])

    # R4: an agent with write access forgets the shared place only; other agents' stored
    # recalls lose shared items only; its own stored recalls lose the key entirely
    add("r4_agent_forget_shared", [
        want(rem(A, U, S, K, "apriv"), version=1),
        want(rec(A, U, S, [K]), items={K: it("apriv", 1, A, False)}, missing=[]),
        want(rem(B, U, S, K, "bpriv"), version=1),
        want(rec(B, U, S, [K]), items={K: it("bpriv", 1, B, False)}, missing=[]),
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "ash", evidence="e"), version=1),
        want(rec(U, U, S, [K]), items={K: it("ash", 1, A, True, evidence="e")}, missing=[]),
        want(fgt(A, U, S, K), removed=1),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(replay(A, 1), then={K: it(None, 1, A, False)}, now={}, changed=[K]),
        want(replay(B, 3), then={K: it("bpriv", 1, B, False)}, now={K: it("bpriv", 1, B, False)}, changed=[]),
        want(replay(U, 6), then={K: it(None, 1, A, True)}, now={}, changed=[K]),
        want(revoke(U, U, A, [K]), **OK),
        want(rec(A, U, S, [K]), items={K: it("apriv", 1, A, False)}, missing=[]),
    ])

    # R4: an agent without access forgets its own place only
    add("r4_agent_forget_own", [
        want(rem(A, U, S, K, "a"), version=1),
        want(rem(B, U, S, K, "b"), version=1),
        want(rec(B, U, S, [K]), items={K: it("b", 1, B, False)}, missing=[]),
        want(rem(U, U, S, K, "u"), version=1),
        want(fgt(A, U, S, K), removed=1),
        want(rec(B, U, S, [K]), items={K: it("b", 1, B, False)}, missing=[]),
        want(replay(B, 2), then={K: it("b", 1, B, False)}, now={K: it("b", 1, B, False)}, changed=[]),
        want(rec(U, U, S, [K]), items={K: it("u", 1, U, True)}, missing=[]),
        want(hist(A, U, S, K), versions=versions(h("profile", None, 1, None, False, None, A),
                                                 h("profile", None, 2, None, True, None, A))),
    ])

    # R4: the user's forget erases the key from an agent's stored recall, not other keys
    add("r4_user_forget_recalls", [
        want(rem(A, U, S, K, "a", evidence="ea"), version=1),
        want(rem(A, U, S, K2, "a2"), version=1),
        want(rec(A, U, S, [K, K2]), items={K: it("a", 1, A, False, evidence="ea"),
                                           K2: it("a2", 1, A, False)}, missing=[]),
        want(fgt(U, U, S, K), removed=1),
        want(replay(A, 2), then={K: it(None, 1, A, False), K2: it("a2", 1, A, False)},
             now={K2: it("a2", 1, A, False)}, changed=[K]),
        want(hist(A, U, S, K), versions=versions(h("profile", None, 1, None, False, None, A),
                                                 h("profile", None, 2, None, True, None, U))),
        want(rec(U, U, S, [K, K2]), items={}, missing=[K, K2]),
    ])

    # R5: the user's forget marks an agent's private write forgotten
    add("r5_user_forget_private_retry", [
        want(rem(A, U, S, K, "x", idempotency_key="i1"), version=1),
        want(rem(A, U, S, K, "y", idempotency_key="i1"), error="conflict"),
        want(fgt(U, U, S, K), removed=1),
        want(rem(A, U, S, K, "y", idempotency_key="i1"), version=1),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(rem(A, U, S, K, "z"), version=3),
    ])

    # R5: an agent's forget of its own place leaves its shared write's entry live
    add("r5_own_forget_keeps_shared_entry", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "s", idempotency_key="p1"), version=1),
        want(revoke(U, U, A, [K]), **OK),
        want(rem(A, U, S, K, "o", idempotency_key="p2"), version=1),
        want(fgt(A, U, S, K), removed=1),
        want(rem(A, U, S, K, "s2", idempotency_key="p1"), error="conflict"),
        want(rem(A, U, S, K, "o2", idempotency_key="p2"), version=1),
        want(rec(U, U, S, [K]), items={K: it("s", 1, A, True)}, missing=[]),
    ])

    # R5: an agent's forget of the shared place leaves its own-place write's entry live
    add("r5_shared_forget_keeps_own_entry", [
        want(rem(A, U, S, K, "own", idempotency_key="q1"), version=1),
        want(grant(U, U, "*", [K], write=True), **OK),
        want(rem(A, U, S, K, "sh", idempotency_key="q2"), version=1),
        want(rem(B, U, S, K, "shb", idempotency_key="q3"), version=2),
        want(fgt(A, U, S, K), removed=1),
        want(rem(A, U, S, K, "diff", idempotency_key="q1"), error="conflict"),
        want(rem(A, U, S, K, "diff", idempotency_key="q2"), version=1),
        want(rem(B, U, S, K, "diff", idempotency_key="q3"), version=2),
        want(rem(A, U, S, K, "own", idempotency_key="q1"), version=1),
        want(rec(B, U, S, [K]), items={}, missing=[K]),
    ])

    # R5: the user's forget of K leaves entries for another key or subject live
    add("r5_user_forget_other_keys_live", [
        want(rem(A, U, S, K, "a", idempotency_key="r1"), version=1),
        want(rem(A, U, S, K2, "b", idempotency_key="r2"), version=1),
        want(rem(A, U, S2, K, "c", idempotency_key="r3"), version=1),
        want(fgt(U, U, S, K), removed=1),
        want(rem(A, U, S, K, "zz", idempotency_key="r1"), version=1),
        want(rem(A, U, S, K2, "zz", idempotency_key="r2"), error="conflict"),
        want(rem(A, U, S2, K, "zz", idempotency_key="r3"), error="conflict"),
        want(rec(A, U, S, [K2]), items={K2: it("b", 1, A, False)}, missing=[]),
    ])

    # R5: a read-only agent's shared task write is marked by the user's forget
    add("r5_read_only_task_retry", [
        want(grant(U, U, A, [K], write=False), **OK),
        want(rem(A, U, S, K, "t", scope="task", task="t1", idempotency_key="w1"), version=1),
        want(rem(A, U, S, K, "t", scope="task", task="t1", idempotency_key="w1"), version=1),
        want(rem(A, U, S, K, "t2", scope="task", task="t1", idempotency_key="w1"), error="conflict"),
        want(fgt(U, U, S, K), removed=1),
        want(rem(A, U, S, K, "t2", scope="task", task="t1", idempotency_key="w1"), version=1),
        want(rec(A, U, S, [K], task="t1"), items={}, missing=[K]),
    ])

    # R6: a recall of private items only replays fine without access
    add("r6_private_replay_ok", [
        want(rem(A, U, S, K, "o"), version=1),
        want(rec(A, U, S, [K]), items={K: it("o", 1, A, False)}, missing=[]),
        want(revoke(U, U, A), **OK),
        want(replay(A, 1), then={K: it("o", 1, A, False)}, now={K: it("o", 1, A, False)}, changed=[]),
        want(grant(U, U, A, [K], write=True), **OK),
        want(replay(A, 1), then={K: it("o", 1, A, False)}, now={}, changed=[K]),
    ])

    # R6: read access is enough; a stop denies; share-with-everyone again allows
    add("r6_stop_then_lift", [
        want(grant(U, U, "*", [K], write=False), **OK),
        want(rem(U, U, S, K, "u"), version=1),
        want(rec(A, U, S, [K]), items={K: it("u", 1, U, True)}, missing=[]),
        want(replay(A, 2), then={K: it("u", 1, U, True)}, now={K: it("u", 1, U, True)}, changed=[]),
        want(revoke(U, U, A, [K]), **OK),
        want(replay(A, 2), error="denied"),
        want(grant(U, U, "*", [K], write=False), **OK),
        want(replay(A, 2), then={K: it("u", 1, U, True)}, now={K: it("u", 1, U, True)}, changed=[]),
    ])

    # R6: the user's own replay is never refused for lack of a grant
    add("r6_user_replay", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(A, U, S, K, "a"), version=1),
        want(rec(U, U, S, [K]), items={K: it("a", 1, A, True)}, missing=[]),
        want(revoke(U, U, "*"), **OK),
        want(replay(U, 2), then={K: it("a", 1, A, True)}, now={K: it("a", 1, A, True)}, changed=[]),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(replay(A, 2), error="denied"),
    ])

    # R6: one shared item without access is enough to refuse; recalls of still-allowed keys replay
    add("r6_mixed_keys", [
        want(grant(U, U, A, [K, K2], write=True), **OK),
        want(rem(U, U, S, K, "k"), version=1),
        want(rem(U, U, S, K2, "k2"), version=1),
        want(rec(A, U, S, [K, K2]), items={K: it("k", 1, U, True), K2: it("k2", 1, U, True)}, missing=[]),
        want(rec(A, U, S, [K2]), items={K2: it("k2", 1, U, True)}, missing=[]),
        want(revoke(U, U, A, [K]), **OK),
        want(replay(A, 3), error="denied"),
        want(replay(A, 4), then={K2: it("k2", 1, U, True)}, now={K2: it("k2", 1, U, True)}, changed=[]),
        want(rec(A, U, S, [K, K2]), items={K2: it("k2", 1, U, True)}, missing=[K]),
        want(replay(A, 8), then={K2: it("k2", 1, U, True)}, now={K2: it("k2", 1, U, True)}, changed=[]),
    ])

    # R6: a shared item erased by a forget still counts as shared
    add("r6_forgotten_shared_item", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rem(U, U, S, K, "u"), version=1),
        want(rec(A, U, S, [K]), items={K: it("u", 1, U, True)}, missing=[]),
        want(fgt(U, U, S, K), removed=1),
        want(replay(A, 2), then={K: it(None, 1, U, True)}, now={}, changed=[K]),
        want(revoke(U, U, A, [K]), **OK),
        want(replay(A, 2), error="denied"),
    ])

    # R6: a recall that returned nothing replays without access
    add("r6_empty_recall", [
        want(grant(U, U, A, [K], write=True), **OK),
        want(rec(A, U, S, [K]), items={}, missing=[K]),
        want(revoke(U, U, A), **OK),
        want(replay(A, 1), then={}, now={}, changed=[]),
        want(rem(A, U, S, K, "o"), version=1),
        want(replay(A, 1), then={}, now={K: it("o", 1, A, False)}, changed=[K]),
    ])

# ---------------- Part 2: seeded random sequences ----------------
rng = random.Random(20261212)
AGENTS = ["ag1", "ag2", "ag3"]
USERS = ["ua", "ub"]
KEYS = ["k1", "k2", "k3"]
SUBJ = ["s1", "s2"]
TASKS = [None, "t1", "t2"]


def random_case():
    users = rng.sample(USERS, rng.choice([1, 2]))
    steps, recalls, counter = [], [], 0
    for _ in range(rng.randint(8, 22)):
        u, s = rng.choice(users), rng.choice(SUBJ)
        caller = rng.choice(AGENTS + [u] * 1)
        r = rng.random()
        if r < 0.15:
            who = u if rng.random() < 0.9 else rng.choice(AGENTS)
            keys = rng.sample(KEYS + ["*"], rng.randint(1, 2))
            steps.append(grant(who, u, rng.choice(AGENTS + ["*"]), keys, write=rng.random() < 0.6))
        elif r < 0.22:
            who = u if rng.random() < 0.9 else rng.choice(AGENTS)
            keys = None if rng.random() < 0.5 else rng.sample(KEYS + ["*"], 1)
            steps.append(revoke(who, u, rng.choice(AGENTS + ["*"]), keys))
        elif r < 0.52:
            scope = rng.choice(["profile", "task"])
            task = rng.choice(["t1", "t2"]) if scope == "task" else None
            counter += 1
            kw = {}
            if rng.random() < 0.3:
                kw["evidence"] = f"ev{counter}"
            if rng.random() < 0.15:
                kw["idempotency_key"] = rng.choice(["i1", "i2"])
            if rng.random() < 0.1:
                kw["expected_version"] = rng.randint(0, 2)
            steps.append(rem(caller, u, s, rng.choice(KEYS), rng.choice([f"v{counter}", "same"]),
                             scope=scope, task=task, **kw))
        elif r < 0.62:
            steps.append(fgt(caller, u, s, rng.choice(KEYS)))
        elif r < 0.82:
            recalls.append(len(steps))
            steps.append(rec(caller, u, s, rng.sample(KEYS, rng.randint(1, 3)), task=rng.choice(TASKS)))
        elif r < 0.92 and recalls:
            of = rng.choice(recalls)
            who = steps[of]["args"]["caller"] if rng.random() < 0.85 else rng.choice(AGENTS)
            steps.append(replay(who, of))
        else:
            steps.append(hist(caller, u, s, rng.choice(KEYS)))
    return steps


def run_checker(steps):
    c, answers, index = SharingChecker(), [], {}
    for i, step in enumerate(steps):
        op = step["op"]
        if op == "recall":
            index[i] = len(c.requests)
            answers.append(c.recall(step["args"]))
        elif op == "replay":
            answers.append(c.replay(step["caller"], index[step["of"]]))
        else:
            answers.append(getattr(c, op)(step["args"]))
    return answers


for _ in range(80):
    steps = random_case()
    add("random", [{**s, "expect": a} for s, a in zip(steps, run_checker(steps), strict=True)])

with open(OUT, "w") as f:
    for c in cases:
        f.write(json.dumps(c) + "\n")
print(f"wrote {len(cases)} cases to {OUT}")
