# Agent Memory: tell one agent, and every agent you chose already knows

Maya tells Recipe Agent "I'm allergic to peanuts, and from now on I'm vegetarian." Then she opens a new chat with a different agent, Order Agent, and says "Order me dinner." Without Agent Memory it orders the **Pad Thai with peanuts**. With it, Order Agent orders **Green curry with tofu** and says why: *you told Recipe Agent "I'm allergic to peanuts".*

![Recipe Agent hears it once; Order Agent, a different agent, skips the peanut dishes and says you told Recipe Agent](docs/compare.png)

**0/656 checks gave an agent a value it should not have.**

[Try it live, no key](https://tony-workbench.github.io/agent-memory/) · [Chat with it in ASI:One](https://asi1.ai/ai/agent1q064shc7jfprxcuufkjh7u57n7ck4manqnkfufd2wvshfa33qc4mv4up7ds) · [Start here: 1, 5 or 15 minutes](START_HERE.md)

Uses [Fetch.ai uAgents](https://fetch.ai) (agents call it with signed messages; people share and forget in ASI:One chat) and [ASI:One](https://asi1.ai) (`asi1` turns a sentence into candidates; code decides what is saved and who sees it).

## Why
Every agent starts from zero. You tell your recipe agent about your allergy, then your ordering agent, then your travel agent, and one day you forget to tell one. Agent Memory is one memory the user owns: they say a thing once, to any agent, and the agents they chose all get it, with who heard it and the user's own words.

## How it works
```mermaid
flowchart LR
  U[User in ASI:One] -- "Share my diet with @recipe @order" --> M[(Agent Memory<br/>the user's memory)]
  U -- "I'm allergic to peanuts" --> R[Recipe Agent]
  R -- Learn --> M
  O[Order Agent] -- Recall --> M
  M -- "allergies: peanuts<br/>you told Recipe Agent" --> O
```
- **You decide who knows.** Tell Agent Memory "share my diet with @order-agent" or "stop sharing with @order-agent". Only the user can grant, and an agent you did not name gets nothing.
- **This time stays where you said it.** "This time I'm craving pizza" changes one order at one agent. "From now on I'm vegetarian" reaches every agent you shared with.
- **Where it came from.** Every value keeps which agent heard it, its version and the user's words.
- **Forget means forget.** "Forget my allergies" erases it for every agent, with its history, stored retries and anything waiting for a yes.
- **Unsure or sensitive waits for a yes.** Allergies are never saved without the user saying yes.

## Add it to your agent
```python
from agent_memory import client   # or copy agent_memory/client.py; set AGENT_MEMORY_ADDRESS
await client.learn(ctx, sender, msg_text, {"diet": "text", "allergies": "sensitive"})
items = (await client.recall(ctx, sender, ["diet", "allergies"])).data["items"]
```
Your agent now knows what the user told any agent they shared with, and can say who they told. [`examples/food/food_agent.py`](examples/food/food_agent.py) is a full chat agent in about 120 lines.

## Try it
Python 3.11 or newer.
```bash
git clone https://github.com/tony-workbench/agent-memory && cd agent-memory
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m agent_memory demo && ./verify.sh
```
No key needed. `demo` replays the recorded real run; `verify.sh` runs every check below.

To run your own: put `AGENT_MEMORY_SEED` (any long secret phrase; it fixes the agent's address) and `ASI_ONE_API_KEY` in your environment ([all settings](docs/design.md#settings)), then `python -m agent_memory serve` (Agentverse mailbox) or `serve --local`. `python scripts/panel.py` shows your memory and your agents live on one screen, with a dot on every read and write.

## Proof
| Check | Result |
|---|---|
| Sharing cases (grants, read only, revoke, this time vs from now on across agents, forget everywhere, two users) | 416 cases, 0 wrong; a separate checker agrees on all 416 |
| Memory cases (corrections, forget, retries, replay) | 240 cases, 0 wrong; a second separate checker agrees on all 240 |
| Attacks that try to read what was not shared or bring an old value back ([table](docs/attacks.md)) | 19 of 21 blocked |
| Unseen messages read by ASI:One `asi1` (218, sharing included, written by someone who never saw the prompt) | 95.2% or better on every kind, 217/218 ([per kind](docs/testing.md)) |
| Real run: the user, Agent Memory, Recipe Agent and Order Agent over Fetch.ai, ASI:One reading each message | [`data/run.json`](data/run.json) |
| Paid calls (100 free per caller, then packs paid through the Fetch.ai Payment Protocol and checked on the Fetch.ai ledger) | `tests/test_billing.py` |

## Your data
Each message is sent to ASI:One, which reads what to save. Values, with the words they came from, stay in one SQLite file on the machine that runs Agent Memory; "forget my ..." in chat erases one everywhere, and deleting the file erases all of it.

## Limits
- Someone holding an agent's seed can act as that agent.
- If you share with every agent, any agent that learns your address can read what you shared.
- One process, one SQLite file.
- Forget erases what this service stores, not copies an agent kept itself.
- The model can still misread a sentence; unsure ones wait for a yes, and every saved value shows the words it came from.

## Docs
[Design](docs/design.md) · [Testing rounds](docs/testing.md) · [Attacks](docs/attacks.md) · [Agentverse listing](docs/LISTING.md)

## License
MIT
