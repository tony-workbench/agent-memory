"""Print the recorded real run in the terminal. No key, no network."""


def show(run: dict) -> None:
    print("Agent Memory: replay of one real run (Maya, Agent Memory, Recipe Agent and Order Agent over"
          f" Fetch.ai, ASI:One {run['model']} reading each message)\n")
    for step in run["steps"]:
        print(f"  Maya -> {step['to']}: \"{step['user_says']}\"")
        for r in step.get("recalls", []):
            got = ", ".join(f"{i['key']} {i['value'].get('text') or i['value'].get('amount')}"
                            f" (told to {i['writer']})" for i in r["items"]) or "nothing"
            print(f"      {r['by']} read from memory: {got}")
        print(f"      {step['to']}: {step['reply']}")
        if step.get("no_memory_pick"):
            print(f"      (without Agent Memory: {step['no_memory_pick']})")
        print()
