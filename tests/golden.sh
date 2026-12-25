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
THREAD=${EQ_THREAD:-01a2687a-caac-79d1-bdf6-4f742adc6271}
H=$(mktemp -d); trap 'rm -rf "$H"' EXIT
mkdir -p "$H/.codex" "$H/out"
ln -s "$PWD/tests/fixtures/sessions" "$H/.codex/sessions"
V0=tests/v0/companion
G=tests/golden

gen() {                                  # gen NAME <args...>   — source: the pinned v0
    name=$1; shift
    env HOME=$H $V0 "$@" | sed 's/"mtime": "[^"]*"/"mtime": "<MTIME>"/' > "$G/$name.json"
    printf 'v0       %-14s %5s bytes\n' "$name" "$(wc -c < "$G/$name.json")"
}
genp() {                                 # genp NAME <args...>  — source: the package, on purpose
    name=$1; shift
    env CODEX_SESSIONS_DIR=$PWD/tests/fixtures/sessions bin/bosun "$@" | sed 's/"mtime": "[^"]*"/"mtime": "<MTIME>"/' > "$G/$name.json"
    printf 'PACKAGE  %-14s %5s bytes  (intentional delta from v0, see docs/PROTOCOL.md#known-defects)\n' \
        "$name" "$(wc -c < "$G/$name.json")"
}

gen turns   --json turns "$THREAD"
# D7 (stats --json was indented, everything else compact) was fixed 2026-12-12,
# so its golden is the package's output — the one place a golden is not v0.
genp stats  --json stats "$THREAD"
# tail is the package's second golden (after `stats`): `--json-file` does not exist in v0, and the
# whole point of D10 is that a 7 151-byte document is not a stdout read. See docs/PROTOCOL.md#known-defects.
genp tail   --json tail "$THREAD" -n 2 --json-file -
# grep is the package's third golden, on two counts (both fixed 2026-12-12): D8 makes a cut snippet
# end in `…` — v0 slices before it caps, so it can only print the unmarked form — and D4 reports the
# 36-char thread id where v0 reports a filename. Both are visible in the one real hit in the fixture
# (`developer` text at ordinal 2: 2 494 chars under a 160 budget).
genp grep   --json grep --days 0 --role developer instructions
# threads is the package's fourth golden (D9, fixed 2026-12-12): `first_prompt` is the human prompt now,
# and the pinned v0 takes the first `role=user` record, which in a real rollout is `environment_context`.
# v0 can never produce the fixed line, so the golden comes from the package.
genp threads --json threads
# --tools (2026-12-21) has no v0 parent at all -- v0 grep searches message text only --
# so its golden is the package's, like the four above. It pins the tool-call scope, the
# by_tool count, and the hit's `tool`/`turn_id` fields against the fixture (rev-parse: 1).
genp grep_tools --json grep --tools --days 0 rev-parse
# search has no v0 implementation. The fixture's final answer is at ordinal 229.
genp search_agent --json search --agent 'behavior test suite'
