# PROTOCOL — the two surfaces companion touches

Every number here came from a command; the command is printed with it,
so a reader can re-run the fact instead of trusting me. Nothing in this file is from memory
(RELEASE-BAR #3). Where this file and `~/work/app-server-schema` disagree, the schema is right and this
file has a bug.

```
codex-cli 0.173.0            # codex --version
293 files in ~/work/app-server-schema/v2/
diff -rq ~/work/app-server-schema/v2 ~/tmp/schema-1212/v2   -> 0 lines
             # regenerated with `codex app-server generate-json-schema --out <dir>`
```

---

## 1. Rollout surface

### Files

`~/.codex/sessions/YYYY/MM/DD/rollout-<started-ISO8601-dashes>-<threadId>[_<windowId>].jsonl` — the
date path is the *thread's* start date, the file is appended for its whole life, and a context rollover
appends a **sibling file** whose name carries a second uuid (`_<windowId>`). 52 such files on this box
(2026-12-12, `find ~/.codex/sessions -name 'rollout-*.jsonl' | wc -l`). Mode `0600`, owner `elope`;
another uid's rollout is unreadable and companion skips it rather than failing
(`rollout.iter_records` catches `OSError`).

`thread_id_of()` takes the **first** uuid in the filename = the thread, so a rollover sibling reports
the parent thread and both appear as separate rows in `threads`. `rollout_path()` returns the
lexicographically last match, which is the newest window.

Test seam: `CODEX_SESSIONS_DIR` points the whole file face at another tree with the same layout;
unset means `~/.codex/sessions` and nothing else changes.

### Envelope

Written by `RolloutLineRef` — `timestamp`, optional `ordinal`, then the `RolloutItem` flattened:
`~/work/codex/codex-rs/rollout/src/recorder.rs:2067`, type strings from
`~/work/codex/codex-rs/rollout/src/persistence_metrics.rs:254`.

Measured over 12 newest rollouts (7 326 lines) and over the 3 467-line rollout
`2026/12/07/rollout-2026-12-07T15-36-42-01a250ef-…​.jsonl` — identical key sets in both:

| `type` | keys | notes |
| --- | --- | --- |
| `event_msg` | `ordinal,payload,timestamp,type` | `payload.type` ∈ `item_completed`, `token_count`, `thread_settings_applied`, `task_started`, `task_complete`, `turn_aborted` |
| `response_item` | `metadata,ordinal,payload,timestamp,type` | the **only** type that carries `metadata` (`client_authored`, `history_sequence`, `sampled_through_sequence`, sometimes `user_input_order`, `fallback_token_limit_override`, `retained_source`) |
| `token_usage_record` | `ordinal,payload,timestamp,type` | one per model request |
| `turn_context` | `ordinal,payload,timestamp,type` | one per turn |
| `world_state` | `ordinal,payload,timestamp,type` | |
| `session_meta` | `ordinal,payload,timestamp,type` | first line |
| `compacted` | `ordinal,payload,timestamp,type` | one per rollover |
| `retained_context` | `ordinal,payload,timestamp,type` | `payload.type = verified_answer` |

`metadata` is on `response_item`, **not** on `event_msg` — measured 3092/3092 and 1464/1464, not "some
`event_msg`" (the claim in `protocol.py`'s docstring before this measurement). Re-measured on the
shipped fixture, where anyone can check it: **100/100** `response_item` carry `metadata`, **133/133** of
the other records do not (`python3 -c` over `tests/fixtures`, 233 records).

`ordinal` is per-file and dense from 0, so it is a valid positional index *within one file*.

### Turn attribution

`turn_id` is carried by: `turn_context` 43/43, `token_usage_record` 989/989, `retained_context` 3/3,
`event_msg` 2153/3193 — and by `response_item` **0/3110** (12 files, same scan). So the items companion
counts — `function_call`, `custom_tool_call`, `message` — carry no turn id at all.

`turn_index()` therefore attributes **positionally**: a `turn_context` opens a turn, everything until the
next one belongs to it. That is the only option for items today. It is *not* needed for tokens:
`token_usage_record.payload.turn_id` is exact, so per-turn token counts can be taken by id instead of by
position — that is the difference between an estimate and a measurement, and it is a ticket, not a change
to make inside a port.

### Two vocabularies, one file

The same event is written twice, in different shapes, under different `payload.type` vocabularies:

- `response_item` payloads: `message`, `reasoning`, `function_call`, `function_call_output`,
  `custom_tool_call`, `custom_tool_call_output`.
- `event_msg` payloads: `item_completed` wraps the same item under `payload.item` with the protocol
  vocabulary (`AgentMessage`, `UserMessage`, `CommandExecution`, `Reasoning`, `McpToolCall`, `ImageView`).

`TOOL_CALL_ITEMS = ("function_call", "custom_tool_call")` is the `response_item` vocabulary and counts a
tool call **once**; counting `item_completed` too would double every turn. `grep` reads
`payload.type == "message"` — the `response_item` form — and never `item_completed`, which is why grepping
the log finds my messages but not the harness's echo of them.

### The shipped fixture

`tests/fixtures/sessions/2026-12-12/rollout-2026-12-12T05-20-07-01a2687a-….jsonl` — 233 records,
654 129 bytes, 116 894 bytes gzipped. Produced by the **`codex` test user** (`codex exec`, cwd
`/home/codex/workspace/exercise/repo`, `model_provider: ik_llama`) against a harness-owned serving, on a
task with a generic prompt: no text in it is anybody's diary, so it can be copied, quoted and diffed.
Census, read off the file (`support/…` recipe in `tests/test_rollout.py`):

| `payload.type` | n | note |
| --- | --- | --- |
| `event_msg`/`item_completed` | 67 | the same texts as the `response_item`s, which is why grep must not walk it |
| `response_item`/`reasoning` | 30 | one per request |
| `response_item`/`function_call` | 30 | all `exec_command` |
| `response_item`/`function_call_output` | 30 | |
| `response_item`/`message` | 10 | 6 assistant · 2 developer · 2 **user** (harness block at 4, prompt at 8 → D9, fixed) |
| `token_usage_record` | 30 | one per model request |
| `session_meta`, `world_state`, `turn_context`, `event_msg`/`task_started`, `/task_complete`, `/token_count` | 1/1/1/1/1/30 | |

**It holds no `compacted` record** — the run never rolled over — so `stats.rollovers == 0` is asserted
here and the rollover branch is covered by the synthetic trees in `tests/test_rollout.py`. A fixture is
evidence, not a sculpture: it is shipped whole, and the tests were adapted to it rather than the other
way round.

**Sanitized 23.12, ordered in issue #5** (Andre): the embedded tool-output text carried third-party
license identifiers (SPDX/LGPL-3.0-or-later, Apache-2.0, MIT, CC BY-SA, LicenseRef-Qt, COPYING /
LICENSE-APACHE references) that could be misconstrued as influencing the repo's blanket CC-BY-SA-4.0
claim — 96 identifier replacements to `Lorem ipsum`. Structure untouched: 233 records, the census
above reads off the file unchanged, ordinals and escapes included (raw-text replacement; the 6
`\u`-escaped lines keep their escapes). Residual by design: the word "license" survives 36x as
Cargo-metadata field names (`license = "Lorem ipsum"`) and conversation prose; zero identifiers,
notices or preambles remain. "A fixture is evidence, not a sculpture" keeps its single documented
exception: the edit was ordered in the issue, so the provenance is the issue. Goldens were regenerated
from the pinned v0 baseline afterwards; `make check` and `make equiv` are green on the result.

### Token usage

`token_usage_record.payload` = `thread_id`, `turn_id`, `session_id`, `root_turn_id`, `response_id`,
`usage`, `turn_token_usage`, `thread_token_usage`; `usage` = `input_tokens`, `cached_input_tokens`,
`cache_write_input_tokens`, `output_tokens`, `reasoning_output_tokens`, `total_tokens`.

The three usage fields are three different questions. Measured on the shipped fixture (the file is in
the repo, so this table is checkable by anyone who clones it):

| ordinal | `usage.input_tokens` | `turn_token_usage.input` | `thread_token_usage.input` |
| --- | --- | --- | --- |
| 16 | 11 284 | 11 284 | 11 284 |
| 25 | 12 008 | 23 292 | 23 292 |
| 230 | 53 277 | 871 560 | 871 560 |

`usage` is **this request**; `turn_token_usage` is that turn so far; `thread_token_usage` is the thread
so far. The two cumulative ones coincide here only because the fixture is one turn, and the last row is
the check: `sum(usage.input_tokens)` over its 30 records is 871 560, exactly the cumulative value — the
cumulative fields are a sum of `usage`, not a resampling of the context.
`stats` reports the request series (`first/peak/last_request_tokens`) — the peak request is the context
size, which is the number the floor argument needs; it is *not* spend, and `thread_token_usage` is the
number that is. Do not read one as the other.

### Exit codes

`0` hit · `1` error (one line on stderr, `bosun: reason: detail`) · `2` no match. argparse also exits
`2` on a usage error, so `2` means "nothing was found or nothing was said", not a separate class.
`stats` and `tail` exit `0` whenever they ran; `threads`/`turns`/`grep` exit `2` on an empty result set.

### Known defects

Pinned by tests, in the sense that a fix which does not update the test turns the suite red. **One row
is left**, and it is live-face with a stale premise; everything else on this list was fixed on 2026-12-12
and is listed below with what it cost.

| id | defect | why it survived |
| --- | --- | --- |
| D6 | v0 re-exec'd into `~/.venvs/ws/bin/python` whenever `websockets` was missing; a venv that exists but is broken re-exec'd forever. Now guarded by `BOSUN_REEXEC`. **The premise is stale**: `python3 -c 'import websockets'` → 15.0.1 from Debian `python3-websockets` (measured 2026-12-12), so on this box the re-exec never fires and the branch is dead weight — the venv (`17.4`) is only reachable by naming it (`BOSUN_PYTHON`, renamed with the package on 13.12) | a hang, not a wrong answer, so nothing caught it |

Fixed, each with a test that says so: **D3** — `grep --days N` is a window over the **session date** (from the rollout filename, falling back to mtime), inclusive at both ends: `--days 1` is today alone, and `--days 0` now means *no window*. v0 used the same argument as a file-count switch (non-zero = everything, `0` = the newest 40), which got both ends wrong: it widened a one-day query to the whole archive and silently dropped results at zero. Date comes from the name because these files get copied and a copy keeps its session, not its clock. **D1** — `turns --before X` kept X whatever `--inclusive` said: `type=bool` made `--inclusive false` truthy, so the flag could not turn itself off, and the default was on. `--inclusive` is a real boolean now — bare, `true/1/yes/on`, or `false/0/no/off` — a word that is neither is refused, and **the default is off**, so `--before X` means what it reads as: everything strictly before X. This is the behaviour a revert script needs (one turn too many in that list is one turn of work destroyed). The cut applies only when the boundary is actually found: with no match there is no boundary, and the old all-rows behaviour is kept rather than guessing — see the typo hazard below. **D5** — `free --json` read the positional filter **before** `--json` was stripped, so it filtered on the literal `--json`, counted nothing and exited 0 while the server was busy — the one defect here that a scheduler could be built on and get it backwards. The filter is now the first *positional* argument, so `free --json` and `free NAME --json` both count what the server says; the exit code for busy is 1 in both faces (`tests/test_defects.py`, the xfail is gone). **D2** — a `turn_context` with no `turn_id` made `turns --before X` print a
Python traceback where the contract is a list of turns. A turn that carries no id matches nothing: it is
not the boundary and it is not "before" it, so it stays in the list and the search moves on; when the
boundary is nowhere in the file the answer is the ruling (exit 1, one line), not a stack. That shape is
not in the fixture — every turn there has an id — so it is pinned on a synthetic two-turn tree, which is
also why `make equiv` shows no new delta for it. **D10** — `tail --json` ignored its budget and printed a 7 150-byte document under a flag that said 900, which is worse than being big: the caller believed the cap. One budget and one answer now. What fits in `--bytes` goes to stdout; anything bigger is a *document*, and a document goes to `--json-file PATH` — which prints one line, path and byte count, and reads back as a file rather than as context. `--json-file -` streams to stdout for a read-only filesystem. Over budget without a file: one line on stderr, exit 1, naming the flag. No second budget flag — `--max-output` existed for about an hour and was the same quantity twice. `tests/golden/tail.json` is the second golden taken from the package rather than the pinned v0 (`--json-file` does not exist in v0), and `make equiv` names the divergence. `thread_id_of()` raised `TypeError` on an `os.PathLike` (it now
takes `str` or path; the rest of the module always did); **D7** — `stats --json` printed indented while
every other command printed compact — is gone, one JSON shape across the CLI; `tests/golden/stats.json` was the first golden taken from the package rather than the pinned v0.
**D8** — a cut `grep` snippet was invisible as a cut: the text was sliced to `snippet` **before** `cap()`
saw it, so the `…` could not fire there and a 2 494-character message printed exactly like a 40-character
one — the reader could not tell "short" from "there is more". `cap()` gets the tail now, so `…` means *this
is not the whole message* and its absence means the opposite; the window (40 chars before the match) and the
byte budget are untouched, so no snippet got longer. `tests/golden/grep.json` is the third golden
from the package — the pinned v0 can only print the unmarked form — and `make equiv` names the
four `grep` invocations whose bytes moved. Tests: a marked cut, an unmarked whole message, and a hit late in a
long message still inside its own snippet (`tests/test_defects.py`, the xfail is gone).
**D4** — a `grep` hit reported the file, not the thread: `thread` was the filename minus
`rollout-` chopped at 46 chars, while `threads` and `stats` already reported the 36-char id. One
tool, two names for one file, and the one in the docs was not the one in the output. `grep` uses
`thread_id_of()` now — the same rule as everywhere else. The shape was never the point: the
caller is another command, so the test that matters feeds the reported value back through
`rollout_path` and asks for the file, and does the same for the 16-column prefix the human table
prints. What the old column gave for free — the session date at a glance — is gone from the grep
line; `threads` still shows it, and `at` still shows the time.
**D9** — `threads` printed a harness block where the question should be: `scan_thread` kept the
first `role=user` record, and a real rollout writes `environment_context` and the `AGENTS.md` floor as
`role=user` **before** the human prompt (fixture ordinals 4 and 5 against 8), so every row of the table
opened with markup. Attribution now follows `turn_index` — only a user message after the first
`turn_context` counts — which is the rule that already makes `turns` correct, so the two commands agree
by construction rather than by coincidence. Both halves matter: a rollout with no `turn_context` keeps
the old answer, because there the first user record *is* the prompt; and a window that has a turn and no
human message after it falls back rather than printing a blank, because `threads` is a table you scan.
Measured on the 12.12 rollouts: the fixed rule returns the human prompt in every file that has a turn.
`tests/golden/threads.json` is the fourth golden from the package.

`custom_tool_call` is in `TOOL_CALL_ITEMS` but the fixture has none (2 occurrences across 12 real
rollouts), so that branch is covered by a synthetic micro-rollout in `tests/test_rollout.py`, not by the
golden fixture.

---

## 2. App-server surface

**Transport.** WebSocket, one JSON-RPC message per frame. The live runtime is
`ws://127.0.0.1:4500` with `Authorization: Bearer $(cat /run/codex/token)`; nftables makes it
loopback-local. `CODEX_APP_SERVER_URL` overrides the URI and `BOSUN_TOKEN_FILE` the token file — the
seam exists so tests can point at their **own** server. `:4500` is where I run: no test sends a turn, a
revert or a fork there.

**Handshake.** `initialize` with `clientInfo{name,version}` (`name`,`version` required —
`~/work/app-server-schema/v1/InitializeParams.json`; `capabilities` optional, `experimentalApi` among
them), wait for the response (`InitializeResponse` requires `codexHome`, `platformFamily`, `platformOs`,
`userAgent`), then send the `initialized` notification. Until both are done the server answers nothing
else. `client.py:AppServer.hello()`.

**Methods companion calls.** Params/response schemas are files, not prose —
`~/work/app-server-schema/v2/<Name>{Params,Response}.json`; method strings are declared in
`~/work/codex/codex-rs/app-server-protocol/src/protocol/common.rs` at the lines below.

| method | params (required) | schema | source | used by |
| --- | --- | --- | --- | --- |
| `initialize` | `clientInfo{name,version}` | `v1/InitializeParams.json` | `common.rs:531` | `hello` |
| `initialized` | notification, no reply | — | `common.rs:3088` | `hello` |
| `thread/loaded/list` | `{cursor?, limit?}` — none required | `v2/ThreadLoadedListParams.json` | `common.rs:927` | `live`, `free` |
| `thread/read` | `threadId`; `includeTurns?` | `v2/ThreadReadParams.json` | `common.rs:932` | `live`, `free` |
| `thread/revert` | `beforeTurnId`, `threadId` | `v2/ThreadRevertParams.json` | `common.rs:818` | `revert` |
| `turn/start` | `input`, `threadId` (+17 optional) | `v2/TurnStartParams.json` | `common.rs:1145` | `send` |
| `config/read` | none | `v2/ConfigReadParams.json` | `common.rs:1573` | `helm get-config` |
| `config/batchWrite` | `edits` | `v2/ConfigBatchWriteParams.json` | `common.rs:1604` | `helm set-config` |

Each Helm edit supplies `keyPath`, `value` and `mergeStrategy: "replace"`.
`--runtime` sets `reloadUserConfig` to true, including when `edits` is empty.
Inspect the generated schema with
`jq '{properties, definitions}' ~/work/app-server-schema/v2/ConfigBatchWriteParams.json`.

`thread/loaded/list` → `{data: [threadId], nextCursor?}` — **loaded is not running**: a finished thread
stays loaded, so a loaded count is worthless for scheduling. The live signal is `thread/read → thread.status`,
whose schema (`v2/ThreadReadResponse.json`, definitions `ThreadStatus`) is a `oneOf` of
`notLoaded | idle | systemError | active`, `active` carrying `activeFlags[]`. `STATUS_ACTIVE = "active"`
is the only value that means "a turn is running right now".

`thread/read`'s own docs say `includeTurns` full-history hydration is deprecated for paginated threads
and to prefer `thread/turns/list` + `thread/items/list`; companion asks for `includeTurns: false` because
it only wants `status`, `name`, `path`.

`thread/revert` replaces durable history with the prefix before one turn and **does not revert local file
changes** — quoted from `v2/ThreadRevertParams.json`, and the reason C3 says "it takes my turns, not my
files".

`thread/fork` (`v2/ThreadForkParams.json`) is not called yet; C2 reads that file before it is implemented.

**Requests and notifications share the socket.** While a turn streams, the server pushes
`item/started`, `item/completed`, `turn/started`, `thread/status/changed`… — frames with no `id`. The
client matches replies by `id` and skips everything else, so a notification can never be mistaken for a
reply; a request in flight must not be interrupted by a second request (`AppServer` keeps one `id`
counter and awaits each reply).

### Testing the live face

`CODEX_APPSERVER_TEST_CLIENT` is the upstream mock/test client
(`codex-rs/app-server-test-client`, README there is the contract). It boots its **own**
`codex app-server` on another port — default `ws://127.0.0.1:4222`, `--kill` clears the port first — and
its subcommands speak the same wire (`--url`, `[env: CODEX_APP_SERVER_URL]`). Logs go to
`/tmp/codex-app-server-test-client/`. `make live-check` uses it, and `make check` never touches the
network, so the offline bar stays enforceable on a box with the serving down.

Measured 2026-12-12, first time the live face ever ran (v0 shipped `live`/`free` written and unrun):

```
$ make live-check
started codex app-server / listen: ws://127.0.0.1:4222 / pid: 2391374 (launcher process)
-- bosun live
FREE: loaded 0, live 0
bosun live -> rc 0
-- reference client, same server
model-list     -> rc 0  (log: /tmp/live-check-model-list.log)
```

So `initialize` → `initialized` → `thread/loaded/list` → `thread/read` work against a real server that
is not `:4500`. `turn/start` and `thread/revert` are still unrun: they change state, and the harness that
runs them is TASKS ticket 2. The test client's own `clientInfo` says
`0.159.10-serpentina.1` while this box runs `codex-cli 0.173.0` — its log is a reference for the wire, not
for the version, and everything version-shaped is taken from the schema tree instead.

## Open question, not yet a defect: `--before` with a boundary that matches nothing

`--before ffffffff` cuts nothing and returns every turn, because "before X" has no answer when X is not in
the thread. That is the least-surprising reading for a script (`no boundary => no cut`), but it is also how a
**typo'd turn id silently returns the whole thread** — and the caller of `--before` is a revert script, where
"the whole thread" is the maximum-damage answer. The honest alternatives are an empty result, or one line on
stderr and a non-zero exit ("boundary not found"). That is an exit-code contract, so it is not changed inside
D1's commit. **Recommendation: refuse.** A ruling is wanted; until then the behaviour is pinned by
`test_before_that_matches_nothing_keeps_everything`.

## `grep --days` — what the window means (since D3)

`--days N` keeps rollouts whose **session date** is in `[today-(N-1), today]`, default `N=5`;
`--days 0` is no window. The session date is the date inside `rollout-YYYY-MM-DDT…`, not the file's
mtime: rollouts get archived, restored and copied, and a copy's mtime is the minute it was copied while
its name still says which session it was. Tests that are not about the window pass `--days 0` explicitly
(including `tests/golden.sh` for the `grep` golden), so a golden does not silently expire as the fixture
ages out of five days.
