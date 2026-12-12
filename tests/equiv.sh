#!/bin/sh
# tests/equiv.sh [OLD] [NEW] — run the same commands through two builds and diff stdout + exit code.
#
# Default OLD = tests/v0/companion (the single-file v0, pinned at git b426408), NEW = bin/companion.
#
# Phase 1 (fixture): both run over tests/fixtures/sessions — OLD through a throwaway HOME
#   (v0 hardcodes ~/.codex/sessions and has no seam), NEW through CODEX_SESSIONS_DIR. The tree is
#   fixed, so every byte here is behaviour and nothing else. That is the proof.
# Phase 2 (real rollouts): the same commands over ~/.codex/sessions, back to back. `threads` and
#   bare `grep` walk by mtime while a thread is being written, so a diff in those can be world
#   drift; the file-scoped ones (turns / grep --thread / stats / tail) cannot.
#
# Exit 0 = no delta in phase 1. Phase 2 deltas are printed, not swallowed.
set -u
cd "$(dirname -- "$0")/.." || exit 1
OLD=${1:-tests/v0/companion}
NEW=${2:-bin/companion}
THREAD=${EQ_THREAD:-01a2687a-caac-79d1-bdf6-4f742adc6271}
EQHOME=$(mktemp -d)
trap 'rm -rf "$EQHOME"' EXIT
mkdir -p "$EQHOME/.codex"
ln -s "$PWD/tests/fixtures/sessions" "$EQHOME/.codex/sessions"
FIX=$PWD/tests/fixtures/sessions

fails=0
# Deltas that are decisions, not forks: each row is a defect fixed in the package after the port was
# frozen, with the doc row that authorises it. Kept visible on purpose — a list this short is a promise,
# a list of forty is where a fork hides.
intended() {
    case "$1" in
        "--json stats"|"stats"|"--json stats "*"") echo "D7 fixed 2026-12-12: stats --json is compact" ;;
        # D9 changed `first_prompt` everywhere: v0 prints the harness block that a real rollout writes
        # as the first role=user record, the package prints what the human typed.
        "--json threads"|"threads"|"--json threads --limit 1"|"--json threads --limit 5"|"threads --limit 3")
            echo 'D9 fixed 2026-12-12: `first_prompt` is the human prompt, not v0'"'"'s leading harness block' ;;
        "--json tail -n 3") echo "D10 fixed 2026-12-12: over --bytes is an error, the document goes to --json-file" ;;
        # Two fixes move grep bytes, and both are visible in the same hits: D8 marks every snippet
        # that was cut, and D4 reports the 36-char thread id where v0 reports a filename. The four
        # labels below are the fixture cases; `--json grep --regex` is also phase 2.
        "grep --role developer"|"--json grep --regex"|"grep --max-hits 1"|"--json grep --max-hits 1")
            echo 'D8+D4 fixed 2026-12-12: a cut snippet ends in …, and thread is the 36-char id, not v0'"'"'s filename chopped at 46' ;;
        "turns --before matched"|"--json turns --before matched --inclusive false")
            echo "D1 fixed 2026-12-12: --before X no longer includes X; v0 could not turn --inclusive off" ;;
        "turns --before"|"--json turns --before")
            echo "ruled 2026-12-12: a boundary that matches nothing is refused (rc 1); v0 returned every turn" ;;
        "turns --before matched --inclusive")
            echo "D1 fixed 2026-12-12: v0 required a value for --inclusive (bare flag was an argparse error rc 2); the package accepts bare as true" ;;
        *) return 1 ;;
    esac
}
# cmp2 LABEL <args...> — run args through OLD (HOME=fixture) and NEW (CODEX_SESSIONS_DIR=fixture).
cmp2() {
    label=$1; shift
    env HOME=$EQHOME $OLD "$@" > "$EQHOME/o" 2>"$EQHOME/e"; echo $? > "$EQHOME/rc"
    cp "$EQHOME/o" "$EQHOME/o.old"; cp "$EQHOME/rc" "$EQHOME/rc.old"
    env CODEX_SESSIONS_DIR=$FIX $NEW "$@" > "$EQHOME/o" 2>"$EQHOME/e"; echo $? > "$EQHOME/rc"
    if diff -q "$EQHOME/o.old" "$EQHOME/o" >/dev/null && diff -q "$EQHOME/rc.old" "$EQHOME/rc" >/dev/null; then
        printf 'ok    %-58s rc %s  %s bytes\n' "$label" "$(cat "$EQHOME/rc.old")" "$(wc -c < "$EQHOME/o.old")"
    elif why=$(intended "$label"); then
        printf 'delta   %-58s %s\n' "$label" "$why"
        diff "$EQHOME/o.old" "$EQHOME/o" | head -4 | sed 's/^/      /'
    else
        printf 'DIFF  %-58s rc %s->%s\n' "$label" "$(cat "$EQHOME/rc.old")" "$(cat "$EQHOME/rc")"
        diff "$EQHOME/o.old" "$EQHOME/o" | head -20
        fails=$((fails + 1))
    fi
}
# cmp3 LABEL <args...> — same command, two binaries, real sessions dir, back to back.
cmp3() {
    label=$1; shift
    $OLD "$@" > "$EQHOME/a" 2>/dev/null; echo $? > "$EQHOME/a.rc"
    $NEW "$@" > "$EQHOME/b" 2>/dev/null; echo $? > "$EQHOME/b.rc"
    if diff -q "$EQHOME/a" "$EQHOME/b" >/dev/null && diff -q "$EQHOME/a.rc" "$EQHOME/b.rc" >/dev/null; then
        printf 'ok    %s\n' "$label"
    elif why=$(intended "$label"); then
        printf 'delta %s  %s\n' "$label" "$why"
    else
        printf 'DIFF  %s (rc %s->%s)\n' "$label" "$(cat "$EQHOME/a.rc")" "$(cat "$EQHOME/b.rc")"
        diff "$EQHOME/a" "$EQHOME/b" | head -6 | sed 's/^/      /'
    fi
}

echo "== phase 1: fixture tree ($(cat tests/fixtures/sessions/2026/*/*/*.jsonl | wc -l) records) =="
cmp2 "--json threads"                --json threads
cmp2 "threads"                        threads
cmp2 "--json threads --limit 1"      --json threads --limit 1
cmp2 "--json turns"                  --json turns $THREAD
cmp2 "turns"                          turns $THREAD
cmp2 "--json turns --limit 2"        --json turns $THREAD --limit 2
cmp2 "--json tail -n 3"              --json tail $THREAD -n 3
cmp2 "tail"                            tail $THREAD
cmp2 "--json stats"                  --json stats $THREAD
cmp2 "stats"                           stats $THREAD
cmp2 "--json grep exec_command"      --json grep exec_command
cmp2 "grep exec_command"              grep exec_command
cmp2 "--json grep --thread"          --json grep --thread $THREAD exec_command
cmp2 "--json grep --role user"       --json grep --role user sudo
cmp2 "grep --role developer"          grep --role developer instructions
cmp2 "--json grep --regex"           --json grep --regex 'context_window|permissions'
cmp2 "grep listConfigs"               grep listConfigs
cmp2 "--json grep nomatch"           --json grep nomatch_zzzq
cmp2 "grep --max-hits 1"              grep --max-hits 1 --regex '.'
cmp2 "--json grep --max-hits 1"      --json grep --max-hits 1 --regex '.'
# A boundary that matches nothing is the vacuous case (it cuts nothing in either build), so it is
# kept but it proves nothing on its own.
cmp2 "turns --before"                  turns $THREAD --before 01a25127
cmp2 "--json turns --before"         --json turns $THREAD --before 01a25127
# D1: a boundary that IS the thread's only turn. v0 was always inclusive; the package is exclusive
# by default and inclusive only when told. `--inclusive` must still agree with v0.
cmp2 "turns --before matched"                 turns $THREAD --before 01a2687a
cmp2 "turns --before matched --inclusive"     turns $THREAD --before 01a2687a --inclusive
cmp2 "--json turns --before matched --inclusive false" \
     --json turns $THREAD --before 01a2687a --inclusive false
[ "$fails" -eq 0 ] && echo "phase 1: no fork (intended deltas are listed above as \`delta\`)" \
    || echo "phase 1: $fails UNEXPECTED delta(s)"

echo
echo "== phase 2: real rollouts ($(find ~/.codex/sessions -name 'rollout-*.jsonl' | wc -l) files) =="
cmp3 "--json stats"                  --json stats $THREAD
cmp3 "--json turns"                  --json turns $THREAD
cmp3 "--json grep --thread"          --json grep --thread $THREAD exec_command
cmp3 "--json threads --limit 5"      --json threads --limit 5
cmp3 "threads --limit 3"              threads --limit 3
cmp3 "--json grep --regex"           --json grep --regex 'handover|whales'
exit "$fails"
