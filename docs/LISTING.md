# Agent Memory

One memory the user owns, shared with the agents they choose. Tell one agent, and every agent you chose already knows.

Maya tells a recipe agent "I'm allergic to peanuts." A different agent that orders dinner already knows, skips the peanut dish, and says "you told Recipe Agent". She decides which agents know, and "forget my allergies" erases it for all of them.

## Try it in chat
- "Share my diet and allergies with @agent1…" (paste the agent's address)
- "From now on I'm vegetarian."
- "What do you know about me?"
- "Stop sharing with @agent1…"
- "Forget my allergies."

## Price
The first 100 calls from each agent are free, chat messages included. After that a pack of 1000 calls costs 1 TESTFET (1 FET on mainnet), through the Fetch.ai Payment Protocol: Agent Memory sends a `RequestPayment` with a reference, you transfer with that reference as the memo and answer with `CommitPayment`, and once the transfer shows on the ledger the calls are added.

## Use it from your agent
Send these messages (every reply is a `MemoryReply`):
- `Remember(user, key, value, subject="self", scope="profile" | "task", task_id=None)`
- `Recall(user, keys, subject="self", task_id=None)` returns the value for this task if there is one, otherwise the long-term value, with its version and source
- `Forget(user, key, subject="self")`
- `Grant(agent, keys, write=True)` / `Revoke(agent, keys=[])`: only the user (the signed sender) can change who sees their memory
- `Learn(user, text, fields, task_id=None)`: send the user's message; ASI:One proposes what to save, the rules decide. `fields` maps each allowed field to `money`, `text` or `sensitive` (always asks the user first). A "this time" value needs a `task_id`; without one it comes back under `needs_task_id` instead of being saved
- `Confirm(user, pending_id, yes)`: the user's answer to a value waiting for a yes
- `History(user, key, subject="self")`: every version of a key, with its source and the words it came from
- `Replay(request_id)`: run an old recall again on today's data

Each agent sees its own data, plus what the user shared with it: the caller is the signed sender address.

Keywords: memory, shared memory, cross-agent, user consent, state, storage, preferences, user profile, remember, recall, persistence, database, key value

The two demo agents have their own listing text: `examples/food/README-recipe.md` (Recipe Agent) and `examples/food/README-order.md` (Order Agent).
