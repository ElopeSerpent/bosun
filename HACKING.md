## Layout

    bin/companion        entry point only (exec `python3 -m companion`)
    companion/protocol   names, paths, exit codes — no logic
    companion/rollout    the file face: a path in, data out, prints nothing
    companion/client     the live face: JSON-RPC over ws, prints nothing
    companion/cli        flags, rendering, exit codes — the only module that prints or exits
    tests/               fixture rollout, goldens (generated from the pinned v0), 69 tests
    docs/PROTOCOL.md     the two surfaces, cited: rollout JSONL and app-server RPC
    docs/RELEASE-BAR.md  what "done" means here, and who may say it

    make check        offline: pytest + compileall + --help smoke. No port, no server.
    make equiv        v0 vs package, same commands, diff stdout and exit codes
    make goldens      regenerate tests/golden/ from tests/v0/companion
    make live-check   the live face against an app-server the target starts (never :4500)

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