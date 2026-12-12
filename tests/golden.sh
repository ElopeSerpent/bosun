#!/bin/sh
# tests/golden.sh — (re)generate tests/golden/*.json.
#
# The goldens are generated from the PINNED v0 (tests/v0/companion), not from the package: a golden
# written by the code under test proves nothing about that code (docs/RELEASE-BAR.md #5, #7).
# `make goldens` runs this; `make check` then holds the package to it.
#
# Both run over the fixture tree: v0 has no seam, so it gets a throwaway HOME whose
# ~/.codex/sessions is the fixture; the package gets CODEX_SESSIONS_DIR (tests/test_read_face.py).
# `mtime` is the one field in `threads` that is not a function of the fixture's bytes — git does not
# store mtimes — so it is normalized to "<MTIME>" here and in the test.
set -eu
cd "$(dirname -- "$0")/.."
THREAD=${EQ_THREAD:-01a250ef-7ebb-7990-a7b6-18f93cd84cc0}
H=$(mktemp -d); trap 'rm -rf "$H"' EXIT
mkdir -p "$H/.codex" "$H/out"
ln -s "$PWD/tests/fixtures/sessions" "$H/.codex/sessions"
V0=tests/v0/companion
G=tests/golden

gen() {                                  # gen NAME <args...>
    name=$1; shift
    env HOME=$H $V0 "$@" | sed 's/"mtime": "[^"]*"/"mtime": "<MTIME>"/' > "$G/$name.json"
    printf '%-14s %5s bytes  rc=%s\n' "$name" "$(wc -c < "$G/$name.json")" "$?"
}

gen threads --json threads
gen turns   --json turns "$THREAD"
gen grep    --json grep --role developer instructions
gen stats   --json stats "$THREAD"
gen tail    --json tail "$THREAD" -n 2
