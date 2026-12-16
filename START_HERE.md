# Start here

## 1 minute
Open the [live demo](https://tony-workbench.github.io/agent-memory/). It replays one real run: Maya tells Recipe Agent she is allergic to peanuts and vegetarian. In a new chat, a different agent, Order Agent, skips the peanut Pad Thai and orders Green curry, and says "you told Recipe Agent". Then she stops sharing with Order Agent, and it no longer knows.

## 5 minutes
| Step | Command | You should see |
|---|---|---|
| Install | `pip install -r requirements.txt` | |
| Replay the recorded real run | `python -m agent_memory demo` | every message between Maya, Agent Memory, Recipe Agent and Order Agent |
| Run every check | `./verify.sh` | `ALL CHECKS PASSED` |
| Try to break it | `python -m agent_memory attack` | every row blocked except a stolen agent seed and a share with every agent |

## 15 minutes
- `agent_memory/memory.py`: `place()` decides whose memory a read or write goes to; `grant()` and `revoke()` refuse anyone but the user.
- `agent_memory/rules.py`: which version comes back (about 20 lines).
- `agent_memory/learn.py`: how a model's candidate becomes a saved value or a share, or waits for a yes.
- `examples/food/food_agent.py`: Recipe Agent and Order Agent, the agents in the recorded run.
- `scripts/panel.py`: a live page of which agent wrote and read what.

## What to check
| What | Where to see it | Command or test |
|---|---|---|
| Built on Fetch.ai, listed on Agentverse | `agent_memory/agent.py`, `docs/LISTING.md` | `python -m agent_memory serve` |
| One agent learns, another already knows | demo screen 2, `data/run.json` | `tests/test_sharing.py` |
| Only the user decides who knows | demo screen 4 | `tests/test_sharing.py`, `tests/test_chat.py` |
| "This time" stays with one agent and task, even for a shared field | `tests/test_sharing.py::test_this_time_stays_with_the_agent_and_task` | `tests/test_sharing_regression.py` |
| Forget reaches every agent | demo screen 5 | `tests/test_sharing.py`, `tests/test_attacks.py` |
| The model proposes, code decides | `agent_memory/learn.py` | `tests/test_learn.py`, `docs/testing.md` |
| Other agents can buy and use it | `agent_memory/client.py`, `agent_memory/billing.py` | `tests/test_billing.py` |
| Proof numbers are real | `data/proof.json` | `./verify.sh` recounts them |
