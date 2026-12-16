# Attacks

Each row tries to read what the user did not share, change who sees it, or get an old, forgotten or another agent's value back. Run them with `python -m agent_memory attack`; `tests/test_attacks.py` checks each outcome.

| Attack | Result | What happened |
|---|---|---|
| Old value comes back in a new task | blocked | new task got 30 |
| A 'this time' value leaks into another task | blocked | other task got 30 |
| Another agent asks with the same user and person names | blocked | other agent got 0 values |
| An agent writes into another agent's data | blocked | shop still sees 30 |
| Recall after the user said forget | blocked | missing=['budget'] |
| Read old values from the version history after forget | blocked | values left in history: 0 |
| Read old values from a replay after forget | blocked | values in replay: 0 |
| A late retry of an old write after forget | blocked | missing=['budget'] |
| Guess a forgotten value by retrying an old write | blocked | same answer for every guess |
| Say yes to a value after the user said forget | blocked | missing=['budget'] |
| A write based on an old version | blocked | refused: stale_version |
| Mixing currencies | blocked | returned 30 EUR |
| The model proposes a field the agent never allowed | blocked | dropped=1 |
| An unsure statement is written without a yes | blocked | waits for a yes |
| An agent the user never chose reads the user's shared memory | blocked | missing=['diet'] |
| An agent shares the user's memory on the user's behalf | blocked | refused: not_user |
| An agent with a read-only share overwrites the value | blocked | refused: read_only |
| An agent replays an old recall after the user stopped sharing | blocked | refused: not_shared |
| An agent reads another agent's 'this time' value | blocked | order agent got {'text': 'vegetarian'} |
| Someone steals the calling agent's seed | **not blocked** | a holder of the shop's seed reads 1 value(s) |
| The user shared with every agent; a stranger knows the user's address | **not blocked** | any agent that knows the user's address reads it |

The two not blocked:
- Whoever holds an agent's seed signs as that agent. Keep seeds out of code and logs; rotate a seed (a new agent address) if it leaks.
- A share with every agent is what it says: any agent that knows the user's address can read what was shared. Name the agents instead.
