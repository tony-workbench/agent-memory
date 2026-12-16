"""Messages other agents send to Agent Memory. Every reply is a MemoryReply."""
from typing import Optional

from uagents import Model


class Remember(Model):
    user: str
    key: str
    value: dict
    subject: str = "self"
    scope: str = "profile"          # "profile" = from now on, "task" = this time only
    task_id: Optional[str] = None
    source: str = "agent"           # "user_edit", "user_confirmed" or "agent"
    expected_version: Optional[int] = None
    idempotency_key: Optional[str] = None


class Recall(Model):
    user: str
    keys: list[str]
    subject: str = "self"
    task_id: Optional[str] = None


class Forget(Model):
    user: str
    key: str
    subject: str = "self"


class Replay(Model):
    request_id: str


class History(Model):
    user: str
    key: str
    subject: str = "self"


class Learn(Model):
    """One user message; ASI:One proposes candidates, code decides what is saved."""
    user: str
    text: str
    fields: dict[str, str]          # allowed fields: name -> "money", "text" or "sensitive" (always asks for a yes)
    task_id: Optional[str] = None


class Confirm(Model):
    user: str
    pending_id: str
    yes: bool


class Grant(Model):
    """Sent by the user's own agent: let another agent (or "*", every agent) use these fields."""
    agent: str
    keys: list[str]
    write: bool = True


class Revoke(Model):
    """Sent by the user's own agent: stop sharing these fields (all when empty) with an agent."""
    agent: str
    keys: list[str] = []


class MemoryReply(Model):
    ok: bool
    kind: str
    data: dict = {}
    error: Optional[str] = None
