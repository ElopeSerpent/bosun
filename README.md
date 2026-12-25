# bosun

An agent’s own rollout log and its live Codex app-server are the only dependable
records of what it actually said and what the runtime is doing now. bosun puts
both behind one CLI. Query the record, steer a thread, and use the same commands
from hooks and workers.

## Read the rollout log

Use `bin/bosun` in the checkout or `bosun` after installation. Start with
`threads` and use a thread ID from the first column for `THREAD`.
These commands work offline.

```sh
bosun threads                         # newest 15 rollouts, tool counts, last input tokens
bosun turns THREAD --limit 5          # recent turn IDs, prompts and counts
bosun grep "handover"                 # message text across the last five days
bosun grep --tools --days 0 README.md # tool names and arguments across all dates
bosun stats THREAD                    # requests, rollovers, token counts and tool calls
bosun tail THREAD -n 2                # recent turns with capped user prompts
bosun doctor ROLLOUT                  # scan for error records, back up, remove them — stop the runtime first
bosun last-user THREAD                # latest user text, skipping harness injections
bosun last-agent THREAD               # latest answer
bosun --json threads --limit 1        # machine output
```

## Keep a rollout-backed log

```sh
bosun search 'incremental JSONL'         # one match and what was skipped
bosun search --user 'incremental JSONL'  # original user messages across all windows
bosun log topics                         # 25 slots, empty until you set one
bosun log subject matrix --list          # scan headings before reading a subject
bosun log note list --limit 5
bosun log markdown THREAD [TURN] -o turn.md  # one turn as Markdown
```

[The log guide](docs/log.md) covers Git-backed notes and topics, skill lookup,
the ranking rules and the optional pgvector experiment. Ordinary search works
offline. No hooks are installed.

## Inspect and steer the live app-server

Check the target before sending commands. `CODEX_APP_SERVER_URL` selects the
server and `BOSUN_TOKEN_FILE` selects the bearer token file.

```sh
bosun live                            # loaded threads and their status
bosun free --json                     # exit 1 if a listed thread is active
bosun send THREAD "Continue."         # start a turn
bosun compact THREAD                  # request compaction, refuse an active thread
bosun revert THREAD TURN_ID           # revert to just before this turn
```

Both reads request one page of up to 50 loaded threads.
Put `--json` **before** file commands and **after** `live` or `free`.
See [README-AGENTS.md](README-AGENTS.md) for output, exit codes and fixture examples.

## Steer with helm

[bin/helm](bin/helm) lists history with `list-threads`, `list-turns` and
`list-items`. Use `list-loaded-threads` for current state. It can `rename`,
`fork` or `revert` a thread. `send-message` steers an active turn or starts
one on an idle thread. `send-message --inject` inserts a message without starting a turn.

Before a large investigation, mark the end of a completed turn. Save the findings
to a file, then restore the idle thread with a summary and the file path.

```sh
helm drop my-thread before-review
# Investigate and write artifact.md, then wait for the thread to be idle.
helm revert-to before-review "Review complete. Read artifact.md" --run
```

The marker records the endpoint, thread, turn and item. Reverting changes
conversation history and leaves files in place. Use `fork-at` to keep the original history.

## Install

`make install` installs the package properly: pipx (editable — the PATH commands
run the checkout code) where available, `pip install --user` otherwise. `bosun`
and `helm` then live on PATH as console scripts; the package needs Python 3.10+
and `websockets>=15,<17`, which the install pulls in. `bin/bosun` and `bin/helm`
remain checkout wrappers (they put the checkout root on `PYTHONPATH`), and
`make check-install` proves pip-ability in a clean venv (needs network).

## Integrations

- [matrix-helm](contrib/matrix-helm/README.md) filters Matrix messages by room and
  sender, then queues them for one-way delivery to a thread through helm.
- [selfrestart](contrib/selfrestart/selfrestart.sh) schedules a restart in a separate
  systemd user unit, polls readiness and asks helm to wake the thread.

## Documentation

- [PROTOCOL](docs/PROTOCOL.md) pairs rollout and app-server facts with the commands that produced them.
- [RELEASE-BAR](docs/RELEASE-BAR.md) defines done and who signs off.
- [HACKING](HACKING.md) lists commands by task.
- [helm notes](docs/helm.md) cover steering, markers and additional context.
- [skills/](skills/) contains the bosun and selfrestart procedures.

## Verification

- `make check` runs offline tests, compilation and CLI smoke checks.
- `make equiv` compares the pinned v0 baseline with the package on fixtures and real rollouts.
- `make live-check` starts its own app-server on its own port. Never point tests at a runtime anyone is using.

## License

CC-BY-SA-4.0 — see LICENSE. The whole repository carries it; code files also carry the SPDX
identifier.
