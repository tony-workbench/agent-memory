"""Turn one sentence into memory candidates with ASI:One.

The model only proposes. Code checks each candidate against the caller's
fields and decides what is written (see learn.py).
"""
from __future__ import annotations

import json
import os
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from openai import OpenAI

MODEL = os.environ.get("AGENT_MEMORY_MODEL", "asi1")
BASE_URL = "https://api.asi1.ai/v1"
MAX_OUT = 4096   # tokens of one answer; a real one is a few hundred

PROMPT = """You read one message a user sent to an assistant and list what the assistant should remember, forget or look up.

Fields the assistant may store (use these exact names):
{fields}

People already known: {subjects}. The user themself is "self".

Return JSON only: {{"candidates": [ ... ]}} with zero or more items:
{{"action": "set" | "forget" | "ask",
  "subject": "self" or a person's short lowercase name (e.g. "mom"),
  "key": one of the field names,
  "value": for set only, shaped by the field type (money: {{"amount": number, "currency": "ISO code"}}; text or sensitive: {{"text": "..."}}),
  "scope": "task" if it is meant only for the current request or occasion, "profile" if the user means it to hold for later requests too,
  "certain": false if the user sounds unsure about it, otherwise true,
  "evidence": the shortest quote from the message that supports it}}

How to decide:
- Scope: ask whether the user means it to still apply next time. Only a clear sign of lasting intent (a habit, a standing rule, a lasting trait of a person) makes it "profile". A value tied to this request, this order, this occasion, or how the user feels right now is "task", and so is a plain value with no sign either way.
- A general taste (finding a food gross, loving a cuisine) is a lasting "likes" or "dislikes" value, "profile", unless the user ties it to this meal. A budget is "task" unless the user says it is usual or always.
- A way of eating (vegetarian, vegan, meatless, plant-based, keto, halal, no pork) is "diet" when that field exists, even for a single meal; "likes" and "dislikes" are for particular foods, dishes or cuisines.
- A wish about what to show or pick right now ("in the mood for X", "go with X this time") is a "likes" (or "dislikes") value with scope "task".
- Saying what they are already making or ordering ("doing tacos tonight", "ordering thai") is not a like; a like needs the user to want, crave or enjoy it.
- A body reacting to something (sneezing, itching, rashes, swelling) is "allergies". It is a lasting fact about the body, so its scope is "profile" even when the user mentions it for one order.
- One fact gives one candidate. Do not add a second candidate that restates it as a like or dislike, or for another person ("allergic to peanuts, so nothing nutty" is only the allergy).
- Subject: a person's first name if the user gives one ("aunt linda" -> "linda"), otherwise the relation ("mom", "dad", "sister"). Lowercase.
- A value the user gives for another person goes under that person's subject; a budget for a gift for someone is stored under that person.
Use "forget" when the user asks to drop or stop using something. Use "ask" when the user asks what is stored. Small talk gives no candidates.
If no currency is named, use USD. A bare ¥ means JPY unless the user says yuan or RMB."""

SHARING = """

This user is talking to their own memory service, so two more actions are possible:
{{"action": "share" | "unshare", "key": a field name or "*" for every field,
  "agents": "all" if the user means every assistant, otherwise "named",
  "names": for "named", the assistants this instruction is about, each copied exactly as written in the message (for example "agent1q..."); leave out assistants the user excludes,
  "read_only": true only if the user says those assistants may look but not change it; leave it out otherwise}}
Use "share" when the user wants other assistants to know or use something, and "unshare" when they want to take it back from assistants (stop, remove, revoke, pull it from them). Sharing or taking back is never an "ask".
Give one candidate per field."""


def _client() -> OpenAI:
    from openai import OpenAI

    key = os.environ.get("ASI_ONE_API_KEY")
    if not key:
        raise RuntimeError("ASI_ONE_API_KEY is not set")
    return OpenAI(base_url=BASE_URL, api_key=key, timeout=30, max_retries=0)  # extract() does the retrying


def describe(fields: dict[str, str]) -> str:
    return "\n".join(f"- {name} ({kind})" for name, kind in fields.items())


def extract(text: str, fields: dict[str, str], subjects: Iterable[str] = ("self",),
            client: OpenAI | None = None, retries: int = 8, sharing: bool = False) -> tuple[list[dict], str]:
    """Return (candidates, raw) for one message. Retries with growing waits, except when the
    request itself is refused (a wrong key or a bad request gives the same answer again)."""
    client = client or _client()
    system = PROMPT.format(fields=describe(fields), subjects=", ".join(subjects))
    if sharing:
        system += SHARING.format()
    wait = 1.0
    for attempt in range(retries + 1):
        try:
            r = client.chat.completions.create(
                model=MODEL, temperature=0, max_tokens=MAX_OUT,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
            )
            raw = r.choices[0].message.content or ""
            return parse(raw), raw
        except Exception as e:  # network, 429, 5xx, bad JSON
            status = getattr(e, "status_code", None)
            refused = isinstance(status, int) and 400 <= status < 500 and status not in (408, 429)
            if refused or attempt == retries:
                raise RuntimeError(f"ASI:One call failed after {attempt + 1} tries: {e}") from e
            after = getattr(getattr(e, "response", None), "headers", {}) or {}
            try:
                pause = float(after.get("retry-after", wait))
            except (TypeError, ValueError):
                pause = wait
            time.sleep(min(max(pause, wait), 60))
            wait = min(wait * 2, 60)


def parse(raw: str) -> list[dict]:
    s = raw.strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[s.find("{"):]
    s = s[s.find("{"): s.rfind("}") + 1]
    data = json.loads(s)
    items = data.get("candidates", []) if isinstance(data, dict) else []
    return [c for c in items if isinstance(c, dict)]
