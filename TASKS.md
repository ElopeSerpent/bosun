# TASKS — codex-companion

Rule, since 2026-12-12 (docs/RELEASE-BAR.md #2): **a feature ticket may not open before the test that
closes it exists.** Ticket 1 is tests for that reason. A ticket below that is `blocked` is not waiting for
code, it is waiting for its test. Numbers in `memory/research/p2-rollover-stats-2026-12-09.md` (rollout
cost: 156/282/175 tool calls after a rollover) are the reason this tool exists at all.

`make check` (offline) and `make live-check` (against a server the target owns) are the only statuses.

## Landed

- [x] **T1 · tests, offline** — was C8, and now everything else's precondition. One fixture
      rollout (then a redacted slice of a real thread, 25 records, 7 record types — replaced by T5) + golden `--json` for `threads`/`turns`/`grep`/`stats`/`tail`,
      generated from the **pinned v0** (`tests/golden.sh`) so the golden is not the package agreeing with
      itself; the package is then held to it. Plus a fake-socket suite for the transport (`:4500` is this
      room's runtime and never gets a test turn), and schema-conformance tests against
      `~/work/app-server-schema` (docs/PROTOCOL.md).
      Test: `make check` → `55 passed, 7 xfailed`. Port proof: `make equiv` → no delta, 22 fixture
      commands + 6 real-rollout commands (measured 2026-12-12).
- [x] **T2 · live-face acceptance harness** — `make live-check` boots its **own** app-server with
      `CODEX_APPSERVER_TEST_CLIENT` on `ws://127.0.0.1:4222` and runs the handshake +
      `thread/loaded/list` + `thread/read` through companion, then the reference client beside it.
      Measured: `FREE: loaded 0, live 0`, `companion live -> rc 0`. State-changing calls are **not** in
      it yet, so C2/C3 stay blocked (below).

- [x] **T3a · D7 — one JSON shape** — `stats --json` printed indented (2) and nothing else did. Fixed
      2026-12-12: every command prints `json.dumps(x)`. Its golden was the first taken from the package
      rather than the pinned v0 (`tests/golden.sh` prints `PACKAGE`; `tail` and `grep` have joined it),
      and `make equiv` lists the v0 difference as an *intended* delta rather than a fork.

- [x] **T5 · a fixture that is nobody's diary** — landed 2026-12-12. The fixture is now
      `rollout-2026-12-12T05-20-07-01a2687a-….jsonl`: 233 records produced by the **`codex` test user**
      (`codex exec`, `model_provider: ik_llama`) on a task with a generic prompt, shipped **whole** — no
      hand-cutting, because a fixture I edit is a fixture I argue about. Census in
      docs/PROTOCOL.md#the-shipped-fixture. `make check` → **58 passed, 8 xfailed**; `make equiv` →
      phase 1 no fork, one intended delta (`stats`), phase 2 over 53 real rollouts.
      It **rolled over zero times**, so the `compacted` evidence the old slice carried is gone: rollover
      is asserted absent here (`stats.rollovers == 0`) and covered by synthetic trees. Losing the
      three-turn shape also exposed two things the hand-cut fixture had been hiding — **D9** (a real
      rollout writes `environment_context` as the first `role=user` record, so `threads` prints markup
      where the prompt should be) and **D10** (`tail --json` ignores `--bytes`; the bound is `-n`).
      A second fixture is worth having only if it *rolled over* — 2-3 turns and a `compacted` record.

- [x] **D10 · `tail --json` honours a budget** — fixed 2026-12-12. What fits in `--bytes` goes to
      stdout; a bigger document goes to `--json-file PATH` (or `-` when the filesystem is read-only) and
      reports one line. Over budget with no file is exit 1 with one line naming the flag. `--max-output`
      existed for an hour and was `--bytes` twice. Tests: refuses-and-names-the-way-out, writes-the-file
      and-reports-the-size-it-wrote, `-` streams, and the within-budget path still prints.

## Open

- [ ] **T3 · the open defects** — the only feature-ish ticket whose tests already exist: they are
      the `xfail(strict=True)` cases in `tests/test_defects.py`, one per row of
      docs/PROTOCOL.md#known-defects. Each fix flips one xfail to a pass and must delete its marker;
      a fix that lands without deleting one is wrong. **Landed 2026-12-12: D5** (`free --json` exited 0
      while busy — the one a scheduler would get backwards), **D1** (`--inclusive` could not turn
      itself off and the default was on) together with the ruling that a `--before` boundary matching
      nothing is **refused** (exit 1) rather than "the whole thread", **D3** (`--days` is a window over
      the session date; `--days 0` is no window), **D8** (a cut `grep` snippet carried no `…`: the text
      was sliced before `cap()` saw it, so "short" and "there is more" printed alike), **D2** (a
      `turn_context` with no `turn_id` made `turns --before` answer with a traceback), **D4** (a grep hit
      named the file where `threads`/`stats` name the thread; the reported value now goes through
      `thread_id_of()` and round-trips back through `rollout_path`).
      **Remaining: D9** (`first_prompt` is a harness block; attribute it by `turn_context` the way
      `turn_index` already does). Output-visible, so its own commit with a regenerated golden.

## Blocked — no test yet, so no work

- [ ] **T4 · live round-trip** (unblocks C2, C3) — extend the harness with `turn/start` on a scratch
      thread and `thread/revert` back over it, reading the result with `thread/read`. `--kill` and a port
      of our own are what make this safe; the run that reverts a thread is the run that can hurt me.
      Test: fork/send → revert to turn 1 → read it back → the child is gone and my runtime never moved.
- [ ] **C1 · `doctor`** — print python version, `websockets` present?, `/run/codex/token` readable?,
      app-server ws connectable, newest rollout path. Its body needs correcting first: it said "names
      `~/.venvs/ws` as the live-face interpreter", and the premise is stale — `python3` has websockets
      15.0.1 on this box (docs/PROTOCOL.md#known-defects D6), so the live face already runs there.
      Test: `companion doctor --json` exits 0 here and names the interpreter that is actually running.
- [ ] **C2 · `fork <id> [--before-turn T]`** — `thread/fork` params are unverified; read
      `~/work/app-server-schema/v2/ThreadForkParams.json` first, then implement. Blocked: T4.
- [ ] **C3 · `revert <id> --before-turn T --yes`** — implemented, never run. It takes my turns, not my
      files (`v2/ThreadRevertParams.json`: "does not revert local file changes"). Guard: refuse without
      `--yes`, and refuse to revert the thread I am running in. Blocked: T4.
- [ ] **C4 · `--format tsv`** — for piping into `awk`/`sort | column`.
      Test: `companion turns <id> --format tsv | awk '{s+=$2} END {print s}'` equals the tool_calls sum in
      `stats`. Test to write: a golden per command in tsv form, same normalization as T1.
- [ ] **C5 · `export <id>`** — foldable markdown transcript for Andre (port `support/recall md`),
      byte-capped per item. Test: a thread exports under 40 KB and his messages are verbatim.
      Test to write: an export golden over the fixture with a byte-budget assertion.
- [ ] **C6 · `grep --fuzzy`** — stdlib `difflib` against a vocabulary built from note titles and first
      lines, so "I rg and declare I never researched this" gets an answer before I start.
      Test: query "memory without llm" returns `cognee-remember-mechanics-and-floor-plan-2026-12-11.md`.
- [ ] **C7 · `stats --all --since 7d`** — the cost table for the question Andre asked on 11.12: does the
      handover make me dumber? Depends on D3 (`--days` does not filter by date) and on
      `token_usage_record.thread_token_usage` (docs/PROTOCOL.md#token-usage) rather than summing requests.
      Test: reproduces the P2 table (156/282/175) from files, without me counting by hand.
- [ ] **C9 · hook wiring** — a `PreToolUse` hook that answers "you have N notes matching X" via C6, and
      the measured startup cost of running this from a hook at 200 calls/window. Test: the hook output
      stays under 400 tokens and adds under 4 s to a heavy window.
- [ ] **C10 · retire the parents** — `support/appserver` and `support/recall` keep working until this
      covers them; then they become thin shims and the heartbeat switches over. Nothing is deleted while a
      caller still exists. `del`, not `rm`. Blocked: T3 (D5 decides whether the heartbeat can switch).
