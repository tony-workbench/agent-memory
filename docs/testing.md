# Testing

## Code (no key needed)
- `tests/test_regression.py`: 240 scripted cases in 16 kinds (long-term only, this-time override, long-term change with replay, forget, forget then set again, two agents, two users, retries, stale versions, conflicting retries, several people, several keys). Each case runs through the service and through `tests/independent_checker.py`, a separate implementation written from the rule alone; both must agree and match the expected values.
- `tests/test_sharing_regression.py`: 416 sharing cases (grants, read-only grants, every agent and every key, revoke, replay after revoke, "this time" kept per agent, forget from the user reaching every agent, two users, plus 80 random mixes of all of these). Each runs through the service and through `tests/independent_sharing.py`, a second separate implementation written from the sharing rules alone, without reading the service code.
- `tests/test_sharing.py`: the sharing rules one by one.
- `tests/test_food_run.py`: checks the recorded real run in `data/run.json`; every dish is picked again from exactly what that agent read from memory.
- `tests/test_attacks.py`: the [attack table](attacks.md).
- `tests/test_learn.py`, `tests/test_chat.py`, `tests/test_billing.py`, `tests/test_forget_everywhere.py`: candidate checks, the yes/no step, the ASI:One chat path with the model call replaced, paid calls and the ledger check, forget reaching retries and values waiting for a yes.
- `tests/test_recorded_run.py`: feeds the model output saved in `data/gift_run.json` (an earlier real run with a gift agent) back through the rules and checks every recall and every gift is the same.

## Reading messages (ASI:One `asi1`)
Each set was read once, at temperature 0. 217 right of 218 means a true rate between about 97% and 99.9% (95% interval); a single kind has only 20 to 25 messages, so its percentage is rougher.

The model only proposes candidates; a message counts as right when the candidates match the expected action, field, person, this time or from now on, sure or unsure, amount, and for sharing which field, all agents or named ones, and read only or not.

Nine kinds of message, in the food setting the demo agents use (diet, allergies, budget, likes, dislikes): a value for this order, a lasting value, an unsure value, a value about someone else, forget, a question, nothing to save, share with agents, stop sharing.

| Round | Set | Who wrote it | Used for | Lowest kind | Overall |
|---|---|---|---|---|---|
| dev | 45 messages | a separate writer | looked at freely while writing the prompt | 100% | 45/45 |
| 1 | 225 messages | the same separate writer, never saw the prompt | first blind score, then tuning (223/225 after the changes below, `data/eval/food_tune_v1.json`) | 88% (this order) | 218/225 |
| 2 | 218 messages | a new separate writer who saw neither the prompt nor round 1; 7 messages that also appeared in the earlier sets were taken out | final score, never used for tuning | 95.2% (nothing to save) | 217/218 |

What changed after round 1: a way of eating (meatless, plant-based) is the diet field even for one meal; a general taste is lasting; a budget is for this order unless it is called usual; saying what you are making is not a like; a bare ¥ is yen; taking something back from agents is "stop sharing". Round 1 now lives in `tests/extraction/food_tune_v1.jsonl` as tuning material; the final set is `tests/blind/food_blind_v2.jsonl`, with every model answer in `data/eval/food_blind_v2.json`; `tests/test_blind_is_unseen.py` checks it shares no message with the earlier sets.

| Kind | Final round |
|---|---|
| A value for this order | 25/25 |
| A lasting value | 25/25 |
| An unsure value | 25/25 |
| A value about someone else | 24/24 |
| Forget | 24/24 |
| A question | 24/24 |
| Nothing to save | 20/21 |
| Share with agents | 25/25 |
| Stop sharing | 25/25 |

Earlier, in a gift setting without sharing, three rounds of 140 to 175 messages ended at 173/175 (96% or better on every kind); those sets are in `tests/extraction/` and `tests/blind/blind_set_v3.jsonl`.
