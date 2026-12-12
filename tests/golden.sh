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
    env CODEX_SESSIONS_DIR=$PWD/tests/fixtures/sessions bin/companion "$@" | sed 's/"mtime": "[^"]*"/"mtime": "<MTIME>"/' > "$G/$name.json"
    printf 'PACKAGE  %-14s %5s bytes  (intentional delta from v0, see docs/PROTOCOL.md#known-defects)\n' \
        "$name" "$(wc -c < "$G/$name.json")"
}

gen threads --json threads
gen turns   --json turns "$THREAD"
gen grep    --json grep --role developer instructions
# D7 (stats --json was indented, everything else compact) was fixed 2026-12-12,
# so its golden is the package's output — the one place a golden is not v0.
genp stats  --json stats "$THREAD"
# --bytes 9000 because D10 (2026-12-12): `--json` now refuses above its budget, and the fixture's single
# turn needs 7 151. The v0 ignores the flag, so the golden is the same bytes either way.
gen tail    --json tail "$THREAD" -n 2 --bytes 9000
