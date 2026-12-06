#!/usr/bin/env bash
# Master gate of this repository. Exit 0 only when each check passes.
# A failure prints FAIL[name] and, on the next line, FIX[name] with the command that repairs it.
# usage: bash gates/verify_pickle-relay.sh [repository root]
set -u
ROOT="$(cd "${1:-$(dirname "$0")/..}" && pwd)" || exit 2
cd "$ROOT" || exit 2
rc=0
fail() { echo "FAIL[$1]: $2"; echo "FIX[$1]: $3"; rc=1; }

out="$(python3 -I tests/test_relay.py 2>&1)" \
  || fail tests "$(printf '%s\n' "$out" | tail -3 | tr '\n' ' ')" "run: python3 -I tests/test_relay.py -v, then repair the test or the code"

# Tracked files must not hold a machine path or a key.
hits="$(git ls-files -z | xargs -0 grep -I -n -E '(/Users/[A-Za-z]|/Volumes/|/home/[a-z]+/|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{24,}|BEGIN [A-Z ]*PRIVATE KEY)' 2>/dev/null | grep -v '^gates/verify_pickle-relay.sh:' | head -5)"
[ -z "$hits" ] || fail leaks "$(printf '%s' "$hits" | cut -c1-200 | tr '\n' ' ')" "remove the path or the key from the file and commit again"

# Personal words kept in a local, untracked list (one per line) must not be in the tracked files or in commit identities.
DENY=".github/publish-denylist.txt"
if [ -f "$DENY" ]; then
  while IFS= read -r w; do
    [ -n "$w" ] || continue
    case "$w" in \#*) continue ;; esac
    f="$(git ls-files -z | xargs -0 grep -I -l -i -F -- "$w" 2>/dev/null | head -3)"
    [ -z "$f" ] || fail private "a word from $DENY is in: $(printf '%s' "$f" | tr '\n' ' ')" "remove it from those files"
    git log --all --format='%an %ae %cn %ce' | grep -q -i -F -- "$w" \
      && fail private-history "a word from $DENY is in a commit identity" "rewrite the author and committer of those commits"
  done < "$DENY"
fi

# The manifests are valid JSON and name the same plugin.
python3 -I - <<'PY' || fail manifest ".claude-plugin/plugin.json or marketplace.json is wrong" "fix the JSON and give both the name pickle-relay"
import json
p = json.load(open(".claude-plugin/plugin.json"))
m = json.load(open(".claude-plugin/marketplace.json"))
assert p["name"] == "pickle-relay" and m["plugins"][0]["name"] == "pickle-relay"
PY

# Sub-gates: gates/<name>_gate.sh, found by name.
for g in "$ROOT"/gates/*_gate.sh; do
  [ -e "$g" ] || continue
  bash "$g" "$ROOT" || fail "$(basename "$g" .sh)" "the sub-gate failed" "run: bash $g $ROOT"
done

[ "$rc" -eq 0 ] && echo "PASS[verify_pickle-relay]: tests, leak scan, private words, manifests"
exit "$rc"
