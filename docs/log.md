# Bosun log

Rollouts are the record. Use a topic for a current answer, a note for a dated
observation, and a reference for the evidence. Nothing runs at turn end. There
is no import of old memory files, summary generation or background indexing.

## Try it with the shipped rollout

Run these commands from the checkout. The subshell keeps the example separate
from your usual log. The first search reads the rollout. The second finds the
note. The role filter goes directly back to the original message.

```sh
(
  export CODEX_HOME="$(mktemp -d)"
  export CODEX_SESSIONS_DIR="$PWD/tests/fixtures/sessions"
  bin/bosun --json search 'incremental JSONL'
  bin/bosun log note set codec 'The incremental JSONL requirements are in the first prompt.' \
    --ref '01a2687a-caac-79d1-bdf6-4f742adc6271/01a2687a-cabe-7ea2-8bf9-e084e553fecc/8'
  bin/bosun search 'incremental JSONL'
  bin/bosun search --user 'incremental JSONL'
  git -C "$CODEX_HOME/bosun" log --oneline
)
```

The user hit is ordinal 8 on physical line 9. The JSON result has a filename,
line, thread, turn, ordinal, role, source ID, timestamp and bounded snippet.
Use the filename as well as the thread ID because sibling windows have their
own ordinals. Check the message again if a rollout has been edited.

## Search

```sh
bosun search 'sending messages'
bosun search --user 'incremental JSONL'
bosun search --agent 'behavior test suite'
bosun search --full 'tool output'
bosun grep --days 0 'JSONL'
```

Each whitespace-separated term must occur as a literal substring in the same
entry, in any order, after Unicode case folding. Search checks note keys and
text, topic names, subject headings and bodies, and skill names and descriptions.
A miss scans all rollout dates. The newest matching timestamp wins within the
chosen set. Missing dates rank last. Ties use source priority (note, topic,
subject, skill), then higher ordinal and lexically greater reference, subject
and key. File modification times never decide.

`--user` and `--agent` bypass the index. `--full` adds recorded tool calls,
outputs and readable reasoning to the rollout fallback. Only response items
count. Bosun skips harness blocks, additional context, developer messages and
event echoes. `excluded.other_matches` counts other hits on the surfaces
actually searched. `excluded.skipped` identifies surfaces bypassed by ranking
or flags. Use `grep` to see multiple message matches or `grep --tools` for calls.

Put `--json` before the command. Exit codes follow the file commands (0 for a
result, 2 for no match or usage, 1 for an operational error). The log commands
use `$CODEX_HOME` or `~/.codex`. For rollout reads `CODEX_SESSIONS_DIR` takes
precedence over that home's `sessions/`. Existing commands keep their defaults.

## Markdown export

`bosun log markdown` renders one rollout turn as a Markdown document: every
message becomes a section headed by its role (`## user`, `## assistant`, …),
reasoning appears as blockquotes under the assistant role, and tool calls —
which the JSONL interleaves with the messages — are lifted into a single
`## tool calls` section at the end, each call paired with its output by
`call_id`. Only the conversation roles render: harness context (`developer`
records, the `environment_context` block, the `AGENTS.md` floor) is skipped by
the same rules `search` and `last-user` apply. The document is deterministic —
no timestamps, the same rollout always produces the same bytes.

```sh
bin/bosun turns 01a2687a --limit 1                    # turn ids to export
bin/bosun log markdown 01a2687a                       # newest turn, to stdout
bin/bosun log markdown 01a2687a 01a2687a-cabe -o turn.md
```

The turn argument is optional (default: the thread's newest turn) and may be a
prefix of the full id. `-o PATH` writes the document to a file and prints its
size; without it the document goes to stdout. Exit codes are the file
commands': 0 on a document, 2 when the thread or turn matches nothing.

## Write only what you want to recall

```sh
bosun log topics
bosun log topics set 4 - --name matrix <<'TOPIC'
== Sending messages
See the send procedure in skills/matrix/SKILL.md.
== Room names
Use the room alias in the project configuration.
TOPIC
bosun log topics sections matrix --limit 5
bosun log topics section 4 'Room names' --limit 300
bosun log subject matrix --list
bosun log subject matrix 'Sending messages'
bosun log topics set matrix revised.md

bosun log note set grep-case 'Verify the spelling in the original prompt.' --ref 'file:docs/log.md'
bosun log note list --limit 5
bosun log note rm grep-case
```

The 25 numbered slots start empty. A new name claims the first free slot.
An empty numbered slot defaults to `topic-N` unless given `--name`. Set
replaces a complete Markdown file from a path or stdin. Use unique `==` or
`##` subject headings. Listings compute `[N]` from the current body in
characters, ignoring any pasted count. Subject reads default to 2,000
characters. JSON reports the original length and whether a cut occurred.

A note replacement keeps the born date. Give `--ref` or `BOSUN_LOG_REF` a
rollout address, path or commit. Otherwise Bosun uses the last recorded turn
boundary for `CODEX_THREAD_ID` if available. A note requires a reference.
Topics accept the same provenance and otherwise point to their Markdown file.
References are opaque strings. Bosun never follows them to ingest documents.

The first write initializes a private Git repository in `$CODEX_HOME/bosun/`.
It tracks `notes.md`, `topics.md` and `topics/NAME.md` as needed. Bosun locks
writers, refuses pending edits to affected paths and commits just the changed
files. An identical set makes no commit. Removal and replacement leave history
in Git. Keep this directory private.

## Skills

```sh
bosun log skills 'matrix'
bosun log skills set matrix ./SKILL.md
bosun log skills del matrix
```

Search reads `$CODEX_HOME/skills/*/SKILL.md` names and descriptions. It ranks
exact names first, then the number of terms in the name, then alphabetically.
Read the full file at the returned path. Set requires matching `name` and a
`description` in the front matter. The reader supports simple scalar fields
and indented descriptions. Set preserves existing hard links by writing those
files in place. Delete unlinks only the standard `SKILL.md` path. Other hard
links and helper files remain. Linked skill directories and symlinked files are
read-only through this interface. The skills checkout owns its Git history.

## Optional pgvector experiment

Install the extra in the environment that runs Bosun. For a pipx install use
`pipx inject bosun 'psycopg[binary]>=3.1,<4'`. Configure libpq through
`PGUSER`, `PGHOST` (socket directory if needed), `PGPORT` and a password file.
Database names are configuration, not fixed: `--test` selects `BOSUN_PG_TEST_DB`
(default `bosun_memory_test`); omitting it selects `BOSUN_PG_DB` (default `bosun_memory`).
Nothing box-specific is baked in.

```sh
python3 -m pip install -e '.[vector]'
bosun log vector --test probe ./logbook.md --line 3
bosun log vector --test index THREAD TURN
bosun log vector --test index THREAD TURN --note KEY
bosun --json log vector --test search 'sending messages' -k 5
```

Probe is test-only. Pick a nonempty logbook line. It prints the raw line and
the separately retrieved row, checking both ID and text after commit. Index
takes exact thread and turn IDs. It sends raw user and assistant messages and
an optional explicitly selected note to the configured embeddings endpoint
(`BOSUN_EMBED_URL`, default `http://127.0.0.1:8081`; model via `BOSUN_EMBED_MODEL`).
The server must return indexed 1,024-dimensional vectors. The default model
alias is `BAII/bge-m3`. Set `BOSUN_EMBED_MODEL` to match the local server.
Use the same model for queries and indexing. A rejected or oversized request
fails the whole turn before any database write.

The existing table needs `id bigserial primary key`, `source text`,
`source_id text`, `body text`, `meta jsonb`, `embedding vector(1024)` and
`created_at timestamptz`. The role needs SELECT, UPDATE, INSERT and use of
the ID sequence. No migration runs. Bosun serializes its writes with a
transaction advisory lock because the initial schema has no unique constraint
on source IDs. Only Bosun should write rows with `source = 'bosun'`.

`bosun.log.vector.upsert_turn(lines, test=True)` takes dictionaries with
`source_id`, `role` (`user`, `assistant` or `logbook`) and raw `body`. Supply
address fields such as `ref`, `thread`, `turn` and `ordinal` as metadata.
Retries replace the row for that source ID. Message IDs are preferred, with
filename and ordinal as a fallback. `search(query, k, test=True)` orders by
cosine distance, then source ID and row ID. Both functions default to the
production database. Neither is called by ordinary lexical search.

This disposable index contains **copies of private message text**. A note
removal, rollout edit or model change does not automatically invalidate old
rows. Rebuild the Bosun rows from source when necessary. Treat the returned
references as leads and check the originals.

Run `BOSUN_TEST_PGVECTOR=1 python3 -m pytest -q tests/test_log_vector.py` to
exercise SQL against a temporary table in the test database with deterministic
vectors. This requires TEMP privilege and the vector extension. The probe
above exercises the actual embedding service and leaves its row in the test
database.

## Vector (pgvector) — optional, opt-in

The vector layer is an accelerator, never the store, and never participates implicitly:
lexical search (`bosun search`) is the default deterministic path. The vector index is
enabled only when you ask for it, and every connection detail is configuration, not
hard-coded, so it runs anywhere:

- A PostgreSQL database with the `vector` extension, a login role, and a password the
  tool can read (env or a secret store — your choice). Point the tool at it via env
  (database/role/password or a DSN), never via baked-in hostnames or paths.
- A table like `memory_items(id bigserial PK, source text, source_id text, body text,
  meta jsonb, embedding vector(<dim>), created_at timestamptz)` plus an HNSW cosine
  index. `<dim>` MUST equal your embedding model's dimension; grant on tables AND
  sequences to the role.
- Authentication: let the role connect with a password over the socket/host the tool
  uses. In `pg_hba.conf` matching is first-match-wins, so place the role-specific
  password line above any generic `peer`/`trust` line, then reload the config.
- An OpenAI-shaped embeddings endpoint (`POST /v1/embeddings`) and the model name via
  env (e.g. `BOSUN_EMBED_URL`, `BOSUN_EMBED_MODEL`); the returned dimension must match
  `<dim>`. Reach it over a direct connection (no HTTP proxy, no redirects).
- Install the extra (`pip install 'bosun[vector]'`) to enable pgvector. Without it the
  vector path stays off and everything else works — the default, golden-tested path.
