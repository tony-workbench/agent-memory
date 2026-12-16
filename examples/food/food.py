"""Pick a dish from a list, honouring what Agent Memory returned.

Dishes are listed best first. A dish is skipped if it contains something the
user is allergic to, does not fit their diet, or costs more than the budget.
The words are read from the dish data (its "diets" and "contains" lists), so
the same code works for any list of dishes.
"""
import re


def words(text: str | None) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]+", (text or "").lower())}


def text_of(item: dict | None) -> str:
    v = (item or {}).get("value") or {}
    return v.get("text") or ""


def choose(dishes: list[dict], memory_items: list[dict]) -> tuple[dict | None, list[tuple[dict, str]]]:
    """memory_items: the items list of a Recall reply. Returns (dish, skipped [(dish, reason)])."""
    got = {i["key"]: i for i in memory_items}
    allergy = words(text_of(got.get("allergies")))
    diet = words(text_of(got.get("diet")))
    dislikes = words(text_of(got.get("dislikes")))
    likes = words(text_of(got.get("likes")))
    budget = ((got.get("budget") or {}).get("value") or {}).get("amount")
    skipped, ok = [], []
    for d in dishes:
        hit = sorted(c for c in d["contains"] if c.rstrip("s") in allergy)
        known = {x.rstrip("s") for x in d["diets"]}
        diet_words = diet & {x.rstrip("s") for dd in dishes for x in dd["diets"]}
        if hit:
            skipped.append((d, f"contains {', '.join(hit)}"))
        elif diet_words and not diet_words & known:
            skipped.append((d, f"not {' '.join(sorted(diet_words))}"))
        elif budget is not None and d.get("price", 0) > budget:
            skipped.append((d, f"over ${budget:g}"))
        elif dislikes & words(d["name"]):
            skipped.append((d, "you dislike it"))
        else:
            ok.append(d)
    liked = [d for d in ok if likes & (words(d["name"]) | words(" ".join(d["contains"])))]
    pick = (liked or ok or [None])[0]
    return pick, [s for s in skipped if pick is None or dishes.index(s[0]) < dishes.index(pick)]
