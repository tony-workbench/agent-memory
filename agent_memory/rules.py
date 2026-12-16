"""The one rule: which saved value does the assistant get back.

A key can hold one long-term value ("from now on") and one value per task
("this time"). Every write adds a new version; a forget adds a tombstone.

    pick(slots, task_id) -> the row to return, or None

1. Only the newest version of each slot counts. A tombstone empties the slot.
2. A value saved for this task beats the long-term value.
3. Values saved for other tasks are never returned.
"""
from __future__ import annotations


def newest(rows: list[dict]) -> dict | None:
    """Newest row of one slot, or None if it was forgotten."""
    if not rows:
        return None
    row = max(rows, key=lambda r: r["version"])
    return None if row["deleted"] else row


def pick(rows: list[dict], task_id: str | None = None) -> dict | None:
    """rows: every version of one (caller, user, subject, key)."""
    profile = newest([r for r in rows if r["scope"] == "profile"])
    if task_id is not None:
        task = newest([r for r in rows if r["scope"] == "task" and r["task_id"] == task_id])
        if task is not None:
            return task
    return profile
