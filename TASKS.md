# TASKS — bosun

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
      `thread/loaded/list` + `thread/read` through bosun, then the reference client beside it.
      Measured: `FREE: loaded 0, live 0`, `bosun live -> rc 0`. State-changing calls are **not** in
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

- [x] **T3 · the defect batch** — closed 2026-12-12, one commit per defect, each marker deleted in
      its own commit: **D5** (`free --json` exited 0 while busy — the one a scheduler would get
      backwards), **D1** (`--inclusive` could not turn itself off and the default was on) together with
      the ruling that a `--before` boundary matching nothing is **refused** (exit 1) rather than "the
      whole thread", **D3** (`--days` is a window over the session date; `--days 0` is no window),
      **D8** (a cut `grep` snippet carried no `…`), **D2** (a `turn_context` with no `turn_id` answered
      with a traceback), **D4** (a grep hit named the file where `threads`/`stats` name the thread),
      **D9** (`first_prompt` was a harness block; attributed by `turn_context` the way `turn_index`
      already does, with the no-`turn_context` fallback kept). `make check` → **75 passed, 0 xfailed**.
      Tracker copy: serpentina/bosun#1. What is left on the known-defects list is **D6** only,
      and its premise is stale (dead branch on this box).

## Blocked — no test yet, so no work

- [ ] **T4 · live round-trip** (unblocks C2, C3) — extend the harness with `turn/start` on a scratch
      thread and `thread/revert` back over it, reading the result with `thread/read`. `--kill` and a port
      of our own are what make this safe; the run that reverts a thread is the run that can hurt me.
      Test: fork/send → revert to turn 1 → read it back → the child is gone and my runtime never moved.
- [ ] **C1 · `doctor`** — print python version, `websockets` present?, `/run/codex/token` readable?,
      app-server ws connectable, newest rollout path. Its body needs correcting first: it said "names
      `~/.venvs/ws` as the live-face interpreter", and the premise is stale — `python3` has websockets
      15.0.1 on this box (docs/PROTOCOL.md#known-defects D6), so the live face already runs there.
      Test: `bosun doctor --json` exits 0 here and names the interpreter that is actually running.
- [ ] **C2 · `fork <id> [--before-turn T]`** — `thread/fork` params are unverified; read
      `~/work/app-server-schema/v2/ThreadForkParams.json` first, then implement. Blocked: T4.
- [ ] **C3 · `revert <id> --before-turn T --yes`** — implemented, never run. It takes my turns, not my
      files (`v2/ThreadRevertParams.json`: "does not revert local file changes"). Guard: refuse without
      `--yes`, and refuse to revert the thread I am running in. Blocked: T4.
- [ ] **C4 · `--format tsv`** — for piping into `awk`/`sort | column`.
      Test: `bosun turns <id> --format tsv | awk '{s+=$2} END {print s}'` equals the tool_calls sum in
      `stats`. Test to write: a golden per command in tsv form, same normalization as T1.
- [ ] **C5 · `export <id>`** — foldable markdown transcript export (port `support/recall md`),
      byte-capped per item. Test: a thread exports under 40 KB and his messages are verbatim.
      Test to write: an export golden over the fixture with a byte-budget assertion.
- [ ] **C6 · `grep --fuzzy`** — stdlib `difflib` against a vocabulary built from note titles and first
      lines, so "I rg and declare I never researched this" gets an answer before I start.
      Test: query "memory without llm" returns `cognee-remember-mechanics-and-floor-plan-2026-12-11.md`.
- [ ] **C7 · `stats --all --since 7d`** — the cost table for a standing question: does the
      handover make me dumber? Depends on D3 (`--days` does not filter by date) and on
      `token_usage_record.thread_token_usage` (docs/PROTOCOL.md#token-usage) rather than summing requests.
      Test: reproduces the P2 table (156/282/175) from files, without me counting by hand.
- [ ] **C9 · hook wiring** — a `PreToolUse` hook that answers "you have N notes matching X" via C6, and
      the measured startup cost of running this from a hook at 200 calls/window. Test: the hook output
      stays under 400 tokens and adds under 4 s to a heavy window.
- [ ] **C10 · retire the parents** — `support/appserver` and `support/recall` keep working until this
      covers them; then they become thin shims and the heartbeat switches over. Nothing is deleted while a
      caller still exists. `del`, not `rm`. Blocked: T3 (D5 decides whether the heartbeat can switch).
- [ ] **C8 · tool-use and file-access statistics** — `grep --tools` already carries `by_tool` counts;
      missing: per-file access statistics (read/write/edit paths) and a roll-up face. His pain, 22.12.
- [ ] **C11 · live-turns face + contrib hooks** — obtain the last live turns from the app-server and ship a
      contrib hook example that uses it, sanitized of personal parts. His pain, 22.12.
- [x] **C12 · prove doctor's resume claim** — PROVEN 22.12 end2end on the local agent across six
      break patterns (matrix: docs/doctor-test-matrix.md on feat/bosun-doctor): resume runs turns
      on broken rollouts and after doctor cleaning; the 21.12 400 shape was reproduced organically
      by the wrongrole break and removed by doctor. Blind spots found and tracked in C13.
- [ ] **C13 · doctor blind spots: ordinal gaps and duplicates** — delete/dupordinal cycles resume
      fine but doctor reports nothing (22.12 matrix). Detecting non-contiguous or duplicated
      ordinals is a candidate feature; the runtime tolerates both at turn level.
- [ ] **C14 · repo review batch (cgpt whole-repo review, 22.12)** — the second review pass
      (review-repo.log, 240 KB, in /home/cgpt/workspace/bosun; driver log DONE marker 13:01Z)
      filed 8 P1 + 14 P2 repo-wide. Not feature tickets: per RELEASE-BAR #2 each item needs its
      own closing test before code — pick one up, write the test, fix it, delete the item.
      **CLOSED — fixed (dafd9c0); PR #1 merged 23.12 (c2cf270), so the close condition fired:** "Exclude Helm backups from rollout
      resolution" (rollout.py:29-34) — the lookup glob is .jsonl-only now, so .bkp/.doctor-tmp/
      helm backups cannot shadow a rollout.
      P1: Makefile:68-71 install the Python package alongside the CLI launchers —
      RESOLVED 23.12: issue #6 (pyproject + console scripts; pipx editable install;
      `make check-install` proves a clean-venv `pip install .`) · client.py:85-88
      follow loaded-thread pagination before reporting the server free ·
      contrib/matrix-helm/matrix-bridge.py:90-97 apply Matrix authorization checks to every
      incoming event · contrib/selfrestart/selfrestart.sh:15-19 keep restart arguments out of the
      generated shell program · Makefile:56-61 fail live-check when either client fails ·
      Makefile:52-61 restrict live-check cleanup to the server the target started ·
      cli.py:261-269 refuse ambiguous thread names before mutating live state.
      P2: Makefile:33-36 offline smoke tests independent of personal sessions · client.py:64-68
      absolute RPC deadline during notification traffic · client.py:66-71 distinguish server
      requests from replies with matching IDs · rollout.py:304-312 preserve turn attribution for
      message grep hits · cli.py:247-252 filter live threads before truncating display names ·
      cli.py:279-290 handle missing and null names in live thread resolution ·
      tests/test_schema_facts.py:33-46 validate actual outbound RPC values against the schemas ·
      tests/equiv.sh:57-63 no arbitrary regressions in equivalence exceptions ·
      selfrestart.sh:15-25 restart readiness and delivery failures observable ·
      contrib/matrix-helm/bridge.env.example:18-20 default the distributed Matrix config to
      dry-run · cli.py:378-384 report file-face input errors through the documented CLI contract ·
      README.md:7-10 document request token sizes separately from thread cost ·
      docs/PROTOCOL.md:267-275 correct the documented missing-boundary behavior (cmd_turns
      refuses with exit 1, it does not return every turn) · **README.md:21-24 verify fixture
      redistribution rights — the committed fixture embeds Rust source carrying explicit
      LGPL-3.0-or-later notices (fixture lines 130-131), which conflicts with the blanket
      CC-BY-SA-4.0 claim; the repo is public now, so this one is the outward face —
      RESOLVED 23.12: issue #5 ordered the fixture sanitized (96 license-identifier
      replacements to Lorem ipsum, structure/census unchanged, goldens regenerated,
      make check+equiv green); the blanket claim holds, no third-party license text
      remains in the fixture.**
- [ ] **C15 · doctor hardening residuals (cgpt review rounds 4-6, 22.12)** — after five
      review rounds and 28 findings fixed (commits dafd9c0..1810453 on feat/bosun-doctor,
      115 tests green, real data measured over 64k rollout lines at every round), round 6
      still returns 1 P1 + 3 P2, all latent on this box:
      (a) P1 ACL preservation — mode+uid/gid copies drop named ACL entries: a 0600 rollout
      with a named-user read becomes group-readable in backup and replacement while the
      named user loses access. Measured: 0/101 readable real rollouts carry named ACL
      entries here — latent, live on ACL filesystems. Repro: setfacl u:USER:r on a 0600
      rollout, doctor it, getfacl both outputs.
      (b) P2 escaped ordinal keys — `"ord\u0069nal"` decodes for the JSON parser but not
      for the raw-byte matcher, so such a record keeps its ordinal and consumes no counter:
      --renumber reports success on a non-contiguous sequence. Measured: 0/64 459 real
      lines carry an escaped top-level ordinal key. Repro: mixed file with `{"ord\u0069nal":1}`
      and `{"ordinal":2}`, doctor --renumber -> [1, 0].
      (c) P2 stdout encoding — the printable-report guard is a UTF-8 round-trip only; under
      PYTHONIOENCODING=ascii a non-ASCII message raises UnicodeEncodeError at print AFTER
      the replacement ran, backup path unreported. Repro: PYTHONIOENCODING=ascii bosun
      doctor on a rollout with a non-ASCII error message.
      (d) P2 filesystem failures — an unreadable-but-existing rollout passes isfile() and
      raises PermissionError at scan; ENOSPC/read-only dir raise OSError at backup/staging
      outside the RuntimeError handler; a staging failure after backup completion leaves
      the backup unreported. Repro: chmod 000 the rollout / full fs / read-only dir.
      Each needs its closing test per RELEASE-BAR #2. Merge decision — fix-first vs
      merge-with-ticket — is Andre's; the gate is his ruleset review-requirement click. **Exercised 23.12: Andre merged PR #1 on github (c2cf270) after the branch was rebased onto main (119 tests green, equiv no-fork, mirror verified); the residuals below remain open exactly as measured — latent on this box, live on ACL filesystems.**
