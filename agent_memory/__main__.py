"""python -m agent_memory serve|address|demo|attack|stats"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> None:
    ap = argparse.ArgumentParser(prog="agent_memory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the Fetch.ai agent")
    s.add_argument("--local", action="store_true", help="local endpoint instead of the Agentverse mailbox")
    sub.add_parser("address", help="print the agent address for AGENT_MEMORY_SEED")
    d = sub.add_parser("demo", help="replay the recorded real run, no key needed")
    d.add_argument("--run", default=os.path.join(ROOT, "data", "run.json"))
    sub.add_parser("attack", help="try to bring old or other people's values back")
    sub.add_parser("stats", help="calls served, callers, median reply time")
    a = ap.parse_args()
    if a.cmd == "serve":
        from .agent import build
        try:
            agent = build(local=a.local)
        except (RuntimeError, ValueError) as e:  # a missing or wrong setting
            sys.exit(str(e))
        agent.run()
    elif a.cmd == "address":
        from uagents.crypto import Identity
        if not os.environ.get("AGENT_MEMORY_SEED"):
            sys.exit("Set AGENT_MEMORY_SEED in your environment first.")
        print(Identity.from_seed(os.environ["AGENT_MEMORY_SEED"], 0).address)
    elif a.cmd == "demo":
        from .demo import show
        with open(a.run, encoding="utf-8") as f:
            show(json.load(f))
    elif a.cmd == "attack":
        sys.path.insert(0, ROOT)
        from tests.attacks import run_all
        sys.exit(0 if run_all(verbose=True) else 1)
    elif a.cmd == "stats":
        from .memory import Memory
        print(json.dumps(Memory(os.environ.get("AGENT_MEMORY_DB", "agent_memory.db")).stats()))


if __name__ == "__main__":
    main()
