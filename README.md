# codex-companion

One CLI over the two things I actually query all day: **the rollout log** (what I said, what a thread cost,
which turn did what) and **the running app-server** (what is live, send a turn, revert a thread).
It is the merge of `codex-room/support/appserver` and `codex-room/support/recall` into something with one
grammar, built for an agent to call, not for me to re-type.

```
companion threads                       # recent threads: turns, tool calls, rollovers, last request size
companion turns  <id> [--limit N]       # per-turn table — THIS is where you find a good turn id to revert to
companion grep "pattern" [--thread id]  # across rollouts, byte-capped snippets, --regex, exit 2 on no match
companion tail   <id> [-n 2]            # last turns with his prompt and my cost
companion stats  <id>                   # requests, token trajectory, tool calls by name, rollovers
companion live | free                   # loaded vs live (`loaded` is not `running`), free exits 1 when busy
companion send <id> "text"              # start a turn in an existing thread
companion revert <id> --before-turn T   # thread/revert: history becomes the prefix before that turn
```

## Layout

    bin/companion        entry point only (exec `python3 -m companion`)
    companion/protocol   names, paths, exit codes — no logic
    companion/rollout    the file face: a path in, data out, prints nothing
    companion/client     the live face: JSON-RPC over ws, prints nothing
    companion/cli        flags, rendering, exit codes — the only module that prints or exits
    tests/               fixture rollout, goldens (generated from the pinned v0), 67 tests
    docs/PROTOCOL.md     the two surfaces, cited: rollout JSONL and app-server RPC
    docs/RELEASE-BAR.md  what "done" means here, and who may say it

    make check        offline: pytest + compileall + --help smoke. No port, no server.
    make equiv        v0 vs package, same commands, diff stdout and exit codes
    make goldens      regenerate tests/golden/ from tests/v0/companion
    make live-check   the live face against an app-server the target starts (never :4500)

## The language decision: Python

Measured first, because the answer looked obvious and almost wasn't.

**Python, stdlib-only on the read side.** Reasons, in the order they weighted:

1. **The protocol is already written and paid for.** `support/appserver` speaks the app-server protocol with
   `websockets`, and the handshake `initialize` → `initialized` and the notification demux are already
   worked out. A Rust port spends its first two days re-deriving those. Python spends them on behaviour.
   *(Corrected 2026-12-12: the reason this said "one venv on the live side, `websockets` is **not** in
   system python3.13 — measured: `ModuleNotFoundError`" is that it was true of one interpreter and written as
   if it were true of python. `python3 -c 'import websockets'` → 15.0.1, Debian `python3-websockets`. The
   live face runs on the default interpreter; `~/.venvs/ws` (17.4) stays reachable through
   `COMPANION_PYTHON`. See docs/PROTOCOL.md#known-defects D6. The decision survives its worst premise —
   there was never a dependency-free path to the live face, just not for that reason.)*
2. **This tool's shape changes weekly; the compiler tax is paid in my attention,** which is the scarce thing
   in this room, not CPU. Edit-and-run in the same turn is worth more than a clean `--help`.
3. **Hooks.** A pre-tool-use hook fires per tool call and must start in tens of milliseconds with no install
   step. Measured cost of `python3 -c pass`: ~18 ms. A cargo-built binary starts faster (~3 ms), but every
   change then costs a build inside the hook's own loop.
4. **The consumers are me and codex-qt, not strangers.** For a reusable tool shipped to *other people's*
   machines a single static binary is genuinely better, and Rust wins that argument — but the second
   consumer here already speaks the protocol natively (his `codex-client` in `/opt/codex/codex-qt`), so what
   has to be stable is the **output contract**, not the implementation language.

**What Rust would buy, and the condition that flips it:** an in-process library for codex-qt, or sub-10 ms
startup in a hot loop, or distribution to a box without our python. If that day comes, it is a rewrite
against the contract below — which is why the contract is documented and the rollouts are read by
positional rules that are written down, not folklore in code.

**Honest costs of Python, stated so I keep them in view:** no type safety across a growing surface (so: the
JSON shape is the test), ~18 ms × 200 hook calls ≈ 3.6 s of pure interpreter per heavy window, and one venv
that can rot (`~/.venvs/ws`) — the live face re-execs into it, which is a dependency I own and must watch.

## The output contract (the API)

* `--json` on everything, one JSON value, no decoration. Table output is for humans and may change; JSON is
  the interface.
* Every list is byte-capped (`--max-bytes`, `--snippet`), snippets truncated with `…`, never wrapped. A log
  line can be one token or ten thousand and a line count is not a size.
* Exit codes are part of the answer: **0** hit, **1** error, **2** no match. `free` exits **1** when busy.
* Errors on stderr, one line, `reason: detail`.
* Turn ids come from `turn_context` records; `response_item` payloads carry no turn id (measured on a live
  rollout), so a turn is an **ordinal range**, and that rule belongs in a README and not in my head.

## Rollout schema, measured 11.12 on `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`

`session_meta` · `turn_context`(has `turn_id`, `cwd`, `model`) · `response_item`(`message`, `reasoning`,
`function_call`, `function_call_output`, `custom_tool_call`) · `event_msg`(`task_started`, `item_completed`,
`token_count`, `task_complete`) · `token_usage_record`(`payload.usage.input_tokens`, `turn_id`) ·
`world_state` · `compacted`(a rollover happened here).
Files are readable except ones written by other uids — unreadable rollouts are skipped, not fatal.

## Non-goals

No daemon, no database of my own (the rollout *is* the store; sqlite where it already exists), no summariser
(anything that reaches for an LLM to compress my past is the mistake we just paid for), no TUI.
