#!/usr/bin/env bash
# One command checks what a reader can check without a key:
# the tests, the recorded real run, the attack table, every published number, and no keys in the repo.
#   ./verify.sh     (after: pip install -r requirements.txt)
set -uo pipefail
cd "$(dirname "$0")" || exit 1
PY="${PYTHON:-python3}"
passed=0; failed=0
check() {
  local what="$1"; shift
  if out="$("$@" 2>&1)"; then echo "ok    $what"; passed=$((passed + 1))
  else echo "FAIL  $what"; echo "$out" | tail -15 | sed 's/^/      /'; failed=$((failed + 1)); fi
}

check "tests: regression, independent checker, attacks, recorded run" "$PY" -m pytest -q
check "replay of the recorded real run" bash -c "'$PY' -m agent_memory demo | grep -q 'Order Agent read from memory: diet vegetarian (told to Recipe Agent)'"
check "attack table matches docs/attacks.md" "$PY" - <<'PYEOF'
import re, subprocess, sys
out = subprocess.run([sys.executable, "-m", "agent_memory", "attack"], check=True, capture_output=True, text=True).stdout
doc = open("docs/attacks.md").read()
for line in [l for l in out.splitlines() if l.startswith(("blocked", "NOT blocked"))]:
    m = re.match(r"(NOT blocked|blocked)\s+(.+?)  \((.*)\)$", line)
    assert m, line
    row = f"| {m[2]} | {'blocked' if m[1] == 'blocked' else '**not blocked**'} | {m[3]} |"
    assert row in doc, f"docs/attacks.md lacks: {row}"
PYEOF
check "published numbers match a fresh count" "$PY" - <<'PYEOF'
import json, subprocess, sys
before = json.load(open("data/proof.json"))
subprocess.run([sys.executable, "scripts/build_proof.py"], check=True, capture_output=True)
after = json.load(open("data/proof.json"))
assert before == after, "data/proof.json is out of date"
readme = open("README.md").read()
for text in (before["big"].replace(" ", ""), f"{before['attacks_blocked']} of {before['attacks']}",
             f"{before['blind_lowest_class_pct']:g}%", f"{before['regression_cases']}"):
    assert text in readme.replace(" / ", "/"), f"README does not show {text}"
PYEOF
check "demo site uses the same run and menu" bash -c "cmp -s data/run.json web/data/run.json && cmp -s data/proof.json web/data/proof.json && cmp -s examples/food/menu.json web/data/menu.json"
check "no keys or seeds in the repo" bash -c "! git grep --untracked -nIE '(sk[-_][A-Za-z0-9]{20,}|[0-9a-f]{64}|SEED=[^\$ ]+)' -- . ':!verify.sh'"

echo
if [ "$failed" -eq 0 ]; then echo "ALL CHECKS PASSED ($passed)"; else echo "$failed FAILED, $passed passed"; exit 1; fi
