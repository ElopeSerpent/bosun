# Generic hooks — the installable pieces

bosun ships two generic host hooks and one library. They carry no room rules and no
box specifics: everything host-specific (env files, db credentials, trust) stays with
the host that installs them. Nothing installs itself — bosun never writes a host's
hooks.json (README: "No hooks are installed").

## The pieces

- `bosun/hooks/turn_upsert.py` — library, not a hook: `upsert_from_payload(payload)`
  extracts the finished turn's raw user+assistant messages from the rollout (real
  shape, newest turn, harness-injected context skipped by the search/export rules)
  and upserts them via `bosun.log.vector`. Hosts pull it in and extend it.
- `bosun/hooks/stop_turn.py` — Stop hook wrapper: stdin payload -> report on stderr,
  stdout silent, exit 0 always. Fail-open: a memory write that cannot complete never
  holds up or blocks a turn.
- `bosun/hooks/prompt_topics.py` — UserPromptSubmit hook: when a prompt word matches
  a topic name in `$CODEX_HOME/bosun`, the subject listing for that topic joins the
  model context (bounded: 3 topics x 12 subjects, names only — stdout is the
  harness's model-context channel with its own spill limit). Fail-open to silence:
  no store, no match, no payload -> no output, exit 0. An empty store is the clean
  floor (zero-memory bootstrap), not an error.

## Output semantics (verified 25.12 night against codex-rs AND the live wire)

For UserPromptSubmit, a hook's stdout is **either/or**: JSON that parses -> the envelope
(`systemMessage` becomes a user-visible Warning entry, NOT model-visible;
`hookSpecificOutput.additionalContext` goes to the model), or non-JSON -> the whole trimmed
stdout is used as additional context through the SAME channel. Mixing plain text and JSON in
one stdout fails the hook (invalid JSON under a `{` prefix, or trailing garbage after it).
So "both channels in one hook" means one JSON envelope carrying both fields -- which is what
the room's prompt-intent emit() already does.

Where the model-visible part lands: `additionalContext` (and plain stdout) becomes a
**developer-role message at the HEAD of the request, before the whole history** (measured on
the wire 25.12 night: the LIVE-mode injection sits at input index 6 of 477, role=developer,
right after the floor items; earlier turns' injections persist in the history at their own
positions). A hook CANNOT emit a user-role message or append at the tail -- that channel does
not exist for this event. Consequence for hook authors: treat model-visible hook output as
instruction-shaped context (mode announcements, vocabulary), expect one persisted item per
firing, and keep it small (the harness spills beyond its limit). systemMessage is the only
user-visible channel.

## Env the pieces read

`BOSUN_TEST=1` picks the test database. The vector layer is configured by
`BOSUN_PG_DB` / `BOSUN_PG_TEST_DB` (read at connect time), `PGHOST` / `PGUSER` /
`PGPASSWORD`, and `BOSUN_EMBED_URL` / `BOSUN_EMBED_MODEL` / `BOSUN_EMBED_DIM`
(docs/log.md). The prompt hook reads no database: only the set-only store.

## Install pattern (host-side)

Register the hooks in the host's hooks.json, run them under a python that can import
bosun (an editable install or `PYTHONPATH=<repo>`), source an env file in the command
wrapper, and register the trust: the hash is computed per handler, and a handler that
is registered but not trusted never fires (see the installing host's hook-hash tool
or codex-rs `hooks/src/engine/discovery.rs`). Hooks run through the user's shell
(`$SHELL`, fallback `/bin/sh`) with `-lc`, so shell syntax in the command works.

Wrapper shape (paths are the host's own; the hook scripts live at
`<repo>/bosun/hooks/`, so PYTHONPATH is the repo root). Source an env file of plain
assignments inside `set -a` — without it the variables stay shell-local and never
reach the hook process (measured 25.12 night in the sandbox):

    "command": "set -a; . \"$CODEX_HOME/bosun-env\" 2>/dev/null; set +a; export PYTHONPATH=\"$HOME/bosun\"; exec \"$HOME/venv/bin/python\" \"$HOME/bosun/bosun/hooks/stop_turn.py\""
