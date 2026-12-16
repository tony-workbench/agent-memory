# Design

## Sharing
A value lives in one of two places:
- the calling agent's own space, which only that agent sees (the default, as before);
- the user's shared space, which the user and the agents they granted see.

Only the user can grant or revoke: a `Grant`/`Revoke` is accepted only when the signed sender is the user, which is how ASI:One chat reaches Agent Memory ("Share my diet with @recipe-agent"). A grant names an agent (or every agent) and a key (or every key), and says whether the agent may write or only read. When several grants match, the most specific wins: this agent and this key, then this agent and every key, then every agent and this key, then every agent and every key. A revoke always takes effect: it writes a stop for that agent and key, so "stop sharing with @order-agent" holds even after "share with everyone".

An agent with a write grant saves into the shared space and may change or forget the shared value, as the user asked it to. With a read grant, a long-term write or a forget is refused with `read_only`; the agent can still keep its own "this time" values, which nobody else sees. An agent without a grant keeps its own private memory and never sees the shared one.

"This time" values in the shared space are kept per agent: Order Agent's pizza for tonight is never returned to Recipe Agent. "From now on" values are one slot for everyone. Every shared value records the agent that wrote it, so a reader can say "you told Recipe Agent". A forget from the user clears the key everywhere: the shared value, any copy an agent kept in its own memory for that user, stored recalls, stored retries and anything waiting for a yes. Revoking stops future recalls at once; a replay of an old recall that showed a value the user has since stopped sharing is refused with `not_shared`.

In chat, ASI:One proposes `share`/`unshare` candidates (which key, all agents or named ones, read only or not). The model also says which assistants each instruction is about; code accepts only addresses written in the user's own message (`agent1…`), never one the model made up, and acts only when the sender is the user. If it cannot tell which agents are meant, it asks.

## The rule
A key (say Mom's `budget`) has one long-term slot and one slot per task. Each write adds a version; a forget adds a tombstone and erases the old text.

Recall returns, per key:
1. the newest value saved for this task, if any;
2. otherwise the newest long-term value;
3. nothing if the user forgot it.

Values saved for other tasks are never returned. The whole rule is `agent_memory/rules.py` (about 20 lines).

## Who decides what
| Step | Who |
|---|---|
| Turning a sentence into candidates (field, person, "this time" or "from now on", sure or unsure) | ASI:One (`asi1`) |
| Checking a candidate fits the fields the agent allows (`money`, `text`, or `sensitive`, which always asks for a yes) | code (`learn.check`) |
| Saving: sure statements are saved, unsure ones wait for a yes | code (`learn.apply`) |
| Versions, which value recall returns, forgetting | code (`memory.py`, `rules.py`) |
| Who may read or write the shared memory, and which agents a share names | code (`memory.place`, `learn.named_agents`) |

The model never writes and never picks which version is returned.

## Storage
One SQLite file. Tables: `versions` (every version of every value, with source and the quote it came from), `requests` (every recall and what it returned, for replay), `idempotency`, `pending` (values waiting for a yes), `calls` (for stats and the free allowance), `counters`, `grants` (user, agent, key, write or read only), and for paid calls `offers`, `payments`, `credits`.

Writes run in one transaction. A write with `expected_version` that is out of date is refused, never silently applied. The same idempotency key returns the first result; after a forget, a late retry does not bring the value back.

## Forget
Forget writes a tombstone on every slot of the key, erases the old values from the version history, clears them from stored recall results and from stored retries, and drops any value of that key still waiting for a yes. A retry of an old write then gets its old answer back and writes nothing, whatever value it carries, so it cannot be used to guess the forgotten value. SQLite runs with `secure_delete`, so erased values are overwritten in the file.

## Fetch.ai
`agent_memory/agent.py` is a uAgents agent with two ways in:
- typed messages (`Remember`, `Recall`, `Forget`, `Learn`, `Confirm`, `History`, `Replay`) for other agents, and `Grant`/`Revoke`, which only the user's own address may send;
- the Chat Protocol, so people can try it in ASI:One.

The caller is the address that signed the message, so one agent cannot read another's data, and only the user's own address can change who sees the user's memory. Every call is logged with its duration for `stats`.

## Paid calls
`agent_memory/billing.py`. Each calling agent gets a free allowance (100 calls). After that a typed call is answered with `payment_required` and a `RequestPayment` for one pack. A `CommitPayment` is accepted only if it answers an open offer to that same agent, pays at least the price in the right currency, and its transaction id was never used before, and the Fetch.ai ledger shows that transaction succeeded, carries the offer's reference as its memo, and moved at least the price to this agent's wallet; then the pack is credited and a `CompletePayment` is sent. Chat calls count against the same allowance. Price and pack size come from the environment; `AGENT_MEMORY_NETWORK` picks the test ledger (TESTFET, the default) or mainnet (FET). A chat user who runs out gets the same payment request.

## Settings
Read from the environment when a program starts. A missing seed or a wrong network, price or number of calls stops the start and says which one.

| Variable | Default | What it sets |
|---|---|---|
| `AGENT_MEMORY_SEED` | none, needed | secret phrase that fixes the agent's address |
| `ASI_ONE_API_KEY` | none, needed to read messages | the ASI:One key |
| `AGENT_MEMORY_MODEL` | `asi1` | the ASI:One model that reads messages |
| `AGENT_MEMORY_DB` | `agent_memory.db` | the SQLite file |
| `AGENT_MEMORY_PORT` | `8101` | the agent's port |
| `AGENT_MEMORY_FREE_CALLS` | `100` | free calls per calling agent |
| `AGENT_MEMORY_PACK_CALLS`, `AGENT_MEMORY_PRICE` | `1000`, `1` | calls in a pack and its price |
| `AGENT_MEMORY_NETWORK` | `testnet` | `testnet` (TESTFET) or `mainnet` (FET) |
| `AGENT_MEMORY_PAY_METHOD` | `fet_direct` | payment method named in the request |

Programs around it:

| Variable | Used by |
|---|---|
| `AGENT_MEMORY_ADDRESS` | every agent that calls Agent Memory (`agent_memory/client.py`) |
| `RECIPE_AGENT_SEED`, `ORDER_AGENT_SEED`, `RECIPE_AGENT_PORT` (8104), `ORDER_AGENT_PORT` (8105) | `examples/food/food_agent.py` |
| `KNOWN_AGENTS` | the food agents and `scripts/panel.py`: JSON of address to display name |
| `PANEL_USER`, `PANEL_PORT` (8110) | `scripts/panel.py`: whose memory to show, and where |
| `USER_SEED`, `USER_PORT` (8106), `RECIPE_ADDRESS`, `ORDER_ADDRESS`, `RUN_OUT` | `examples/food/record_run.py`, which records `data/run.json` |
| `GIFT_ELF_SEED`, `GIFT_ELF_PORT` (8102), `RUN_OUT` | `examples/gift_helper/elf.py` |

## Limits
- A chat message or a `Learn` text is at most 4000 characters, a saved value 8000, and a call names at most 100 keys.
- Someone holding an agent's seed can act as that agent.
- A share with every agent lets any agent that knows the user's address read what was shared. Name agents to avoid this.
- One process and one SQLite file. Fine for one service; more replicas would need a shared database.
- Forget erases the stored text at once. Copies outside this service (the caller's own logs) are not reached.
- A new agent address gets a new free allowance.
- Payments are checked on the Fetch.ai ledger. A marketplace that settles in another currency needs its own check in `billing.verify`.
- Task values do not expire by time; they stop mattering once the task id is no longer used.
