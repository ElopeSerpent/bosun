# TASKS — codex-companion

Ordered by what unblocks the next thing. Each has the test that closes it, because "done" without a command
is a mood. Numbers in `memory/research/p2-rollover-stats-2026-12-09.md` (rollout cost: 156/282/175 tool calls
after a rollover) are the reason this tool exists.

- [ ] **C1 · `doctor`** — print python version, `websockets` present?, `/run/codex/token` readable?,
      app-server ws connectable, newest rollout path. Test: `./companion doctor --json` exits 0 here and
      names `~/.venvs/ws` as the live-face interpreter.
- [ ] **C2 · `fork <id> [--before-turn T]`** — `thread/fork` params are unverified; read
      `~/work/app-server-schema/v2/ThreadForkParams.json` first, then implement. Test: fork a finished thread,
      confirm the child's first request size, then delete the child.
- [ ] **C3 · `revert <id> --before-turn T --yes`** — implemented, **not yet run against a real thread**.
      It takes my turns, not my files (`ThreadRevertParams`: "does not revert local file changes").
      Test: on a scratch thread started with `companion send`, revert to turn 1 and read it back with
      `thread/read`. Guard: refuse without `--yes`, and refuse to revert the thread I am running in.
- [ ] **C4 · `--format tsv`** — for piping into `awk`/`sort | column`. Test:
      `companion turns <id> --format tsv | awk '{s+=$2} END {print s}'` equals the tool_calls sum in `stats`.
- [ ] **C5 · `export <id>`** — foldable markdown transcript for Andre (port `support/recall md`), byte-capped
      per item. Test: a thread exports under 40 KB and his messages are verbatim.
- [ ] **C6 · `grep --fuzzy`** — stdlib `difflib` against a vocabulary built from note titles and first lines,
      so the failure "I rg and declare I never researched this" gets an answer before I start. Test: query
      "memory without llm" returns `cognee-remember-mechanics-and-floor-plan-2026-12-11.md`.
- [ ] **C7 · `stats --all --since 7d`** — the cost table for the question Andre asked on 11.12: does the
      handover make me dumber? Turns, tool calls, and the re-derivation share per thread.
      Test: reproduces the P2 table (156/282/175) from files, without me counting by hand.
- [ ] **C8 · tests, offline** — one fixture rollout (a 30-line slice of a real one, redacted) + golden
      `--json` outputs for `turns`/`stats`/`grep`. The live face gets a fake-socket test only if it earns one.
- [ ] **C9 · hook wiring** — a `PreToolUse` hook that answers "you have N notes matching X" via C6, and the
      measured startup cost of running this from a hook at 200 calls/window. Test: the hook output stays under
      400 tokens and adds under 4 s to a heavy window.
- [ ] **C10 · retire the parents** — `support/appserver` and `support/recall` keep working until this covers
      them; then they become thin shims and the heartbeat switches over. Nothing is deleted while a caller
      still exists. `del`, not `rm`.
