"""Gift Elf's shop logic and the plain note memory it is compared with."""
import json
import os
import re

CATALOG = json.load(open(os.path.join(os.path.dirname(__file__), "catalog.json")))


def words(text: str | None) -> set[str]:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def pick(budget: dict | None, likes: str | None = None, dislikes: str | None = None) -> dict | None:
    """Best gift: within budget, nothing disliked, most liked tags, then the priciest."""
    limit = budget["amount"] if budget else None
    liked, disliked = words(likes), words(dislikes)
    ok = [g for g in CATALOG if (limit is None or g["price"] <= limit) and not (disliked & set(g["tags"]))]
    if not ok:
        return None
    return max(ok, key=lambda g: (len(liked & set(g["tags"])), g["price"]))


class PlainNotes:
    """A common kind of memory: keeps every sentence and returns the closest text match."""

    def __init__(self):
        self.notes = []

    def add(self, text: str) -> None:
        self.notes.append(text)

    def search(self, query: str) -> str | None:
        q = words(query)
        return max(self.notes, key=lambda n: len(q & words(n)), default=None)

    def budget(self, query: str) -> dict | None:
        note = self.search(query)
        m = re.search(r"\$\s?(\d+)", note or "")
        return {"amount": int(m.group(1)), "currency": "USD", "note": note} if m else None
