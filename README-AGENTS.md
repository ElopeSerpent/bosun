# bosun for agents

Use the rollout log to recover a conversation, locate a tool call or measure
token use. Ask the Codex app-server whether a turn is running. A recent log
entry cannot establish that a thread is still active.

## Start offline

When installed (`make install`), the `bosun` and `helm` console scripts work from
any directory. From a checkout, run from the checkout root — [bin/bosun](bin/bosun)
puts the checkout on `PYTHONPATH`. The file commands read `~/.codex/sessions` by
default.
Use the [fixture](tests/fixtures/sessions/) for a reproducible first read.

```sh
THREAD=01a2687a-caac-79d1-bdf6-4f742adc6271
CODEX_SESSIONS_DIR=tests/fixtures/sessions bin/bosun stats "$THREAD"
```

```text
requests=30 rolls=0 tokens 11284->53277 (peak 53277) tool_calls=30
```

Compare machine output directly with [the golden file](tests/golden/stats.json).

```sh
CODEX_SESSIONS_DIR=tests/fixtures/sessions bin/bosun --json stats "$THREAD" |
  diff tests/golden/stats.json -
```

## Read a session

For the following commands, set `THREAD` to a full ID from the first command.
A partial ID can match several paths. The reader takes the last sorted match.

```sh
bin/bosun --json threads --limit 5
bin/bosun --json turns "$THREAD" --limit 2
bin/bosun tail "$THREAD" -n 2 --bytes 900
bin/bosun last-user "$THREAD" --bytes 8192
bin/bosun last-agent "$THREAD" --bytes 8192
bin/bosun --json stats "$THREAD"
bin/bosun --json grep --thread "$THREAD" exec_command
bin/bosun --json grep --regex 'context_window|permissions'
bin/bosun --json grep --tools --days 0 README.md
```

- `threads` sorts by modification time. `LAST_TOK` is the last input token count.
- `turns --before` matches a turn ID prefix and excludes that turn by default.
  Add `--inclusive` to keep it. Check the boundary before planning a revert.
- `tail` shows turn summaries. To recover the actual exchange, read both
  `last-user` and `last-agent`. They search independently and can span turns.
  `last-user` skips known harness messages. Both keep the newest UTF-8 bytes.
- `grep` searches message text over five session dates by default. Use
  `--days 0` for all dates or `--thread` for one rollout regardless of date.
  `--tools` searches tool names and arguments.

## Parse output and status together

Put `--json` before a file command. Parse one JSON value on stdout.
Check the exit status even when the value parses.

| Command | JSON result |
| --- | --- |
| `threads`, `turns`, `tail` | Array of rows |
| `last-user`, `last-agent` | `thread`, `role`, `shown`, `total`, `text`. Compare byte counts to detect truncation. |
| `grep` | `matches` counts all hits, `hits` defaults to at most 25. `--tools` adds `by_tool`. |
| `stats` | Request, rollover, token and tool counts, including `by_tool` |

JSON `tail` refuses output over `--bytes` (default 900). With `--json-file PATH`
it writes the full selection and prints a receipt. Use `--json-file -` for
uncapped JSON on stdout.

| Exit | Interpret in context |
| --- | --- |
| 0 | Success. For a live write, verify the effect with a second read. |
| 1 | Error. Check stderr for `bosun:`. A busy `free` also returns 1 with status output. |
| 2 | No match, empty selection or active-thread compaction refusal. Usage errors also return 2 with argparse diagnostics. |

### Reproduce failures offline

Run each probe separately in a shell with the fixture selected. Check `$?`
immediately after each command.

```sh
export CODEX_SESSIONS_DIR=tests/fixtures/sessions
THREAD=01a2687a-caac-79d1-bdf6-4f742adc6271
bin/bosun --json grep --days 0 nomatch_zzzq     # 2, {"matches": 0, "hits": []}
bin/bosun --json turns "$THREAD" --before 01a2687a  # 2, [] before the first turn
bin/bosun turns "$THREAD" --before 01a25127     # 1, no turn matches
bin/bosun --json tail "$THREAD" --bytes 1       # 1, over budget
bin/bosun stats missing                         # 1, no rollout for thread missing
unset CODEX_SESSIONS_DIR
```

## Inspect a live runtime

Never point tests at a runtime someone else talks to. For authorized operations,
verify `CODEX_APP_SERVER_URL` and `BOSUN_TOKEN_FILE` first. The defaults are
`ws://127.0.0.1:4500` and `/run/codex/token`. Live dispatch requires `websockets`
and runs before the file parser. Put `--json` **after** the live read command.

```sh
bin/bosun live --json
bin/bosun free --json
```

Both return rows with `thread`, `status` and `name`. Only `active` counts as
busy. An optional name substring filters the busy count, leaving all rows
in the result. [The client](bosun/client.py) requests one page of 50 IDs.
A free result only covers the threads inspected.

These are separate operations. Verify the target and set full thread and turn
IDs before choosing one. Each command changes state.
The offline gates never exercise these three and `make live-check` covers reads
only — verify every effect with a second read; the live round-trip acceptance for
`send`/`revert` is tracked in [TASKS.md](TASKS.md) (T4, C3).

```sh
bin/bosun send "$THREAD" "Continue."
bin/bosun compact "$THREAD"
bin/bosun revert "$THREAD" "$TURN_ID"
```

Successful writes print JSON directly. `send` requests a new turn. `compact`
refuses an active thread. `revert` removes history starting at `TURN_ID`.

## Mark a boundary with helm

[bin/helm](bin/helm) uses its own `HELM_REMOTE` and `HELM_WS_TOKEN_PATH`.
Check the endpoint and thread. Use a completed turn for an exact restore.

```sh
bin/helm list-loaded-threads
bin/helm list-turns my-thread -N 3 --offset 1
bin/helm list-items my-thread agentMessage
bin/helm drop my-thread before-review
```

Write the findings to disk. Once the thread is idle, choose one operation.

```sh
bin/helm fork-at before-review "Read artifact.md" --run
bin/helm revert-to before-review "Read artifact.md" --run
```

`fork-at` preserves the source. `revert-to` changes its history. Both keep the
marked item. Without `--run`, a supplied message is injected without starting a
turn. Mid-turn reconstruction requires `--replay-prefix` and loses state.
Never wait for the current turn to become idle from inside that turn.

`revert` and `send-message` accept `--wait-idle SECONDS`: run the operation
when the thread goes idle instead of polling from inside the running turn.

## Verify a change

[RELEASE-BAR](docs/RELEASE-BAR.md) defines done. Track work in [TASKS.md](TASKS.md).
Write the closing offline test before opening a feature ticket. Keep one artifact
and one commit per turn. A separate reviewer signs off and can reopen the work.

- Pair each rollout or app-server fact with the command that produced it in
  [PROTOCOL](docs/PROTOCOL.md). Check JSONL records for rollout claims.
  Generate the RPC schema with `codex app-server generate-json-schema --out <dir>`.
- Check flags and exits in [cli.py](bosun/cli.py), paths in [protocol.py](bosun/protocol.py)
  and record handling in [rollout.py](bosun/rollout.py).
- Run `make check` offline. The smoke check needs at least one rollout.
  Use `CODEX_SESSIONS_DIR=tests/fixtures/sessions make check` on an empty setup.
- Run `make equiv` to compare stdout and exit codes against pinned v0.
  Unexpected fixture differences fail the gate. Inspect real-rollout differences
  separately because they only print. See [tests/equiv.sh](tests/equiv.sh).
- For live verification, `make live-check` starts its own server on
  `ws://127.0.0.1:4222` by default. Reserve that port for the target.
  Check both printed return codes. The target exercises reads only.

See [HACKING.md](HACKING.md) for commands by task, [helm notes](docs/helm.md)
for additional context, and the [bosun](skills/bosun/SKILL.md) and
[selfrestart](skills/selfrestart/SKILL.md) skills for operating procedures.
