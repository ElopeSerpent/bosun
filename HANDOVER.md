# Handover — codex-companion (2026-12-12, T5 landed, **pushed**)

## State

`master` = `d66c3cc`, remote is **`ssh://forgejo@git.serpentina.net/serpentina/codex-companion.git`**
(was `elope/codex-companion`, which was a misunderstanding — Andre's call 2026-12-12). This was the
first push this repo ever had: `ls-remote` was empty, `push -u origin master` created the branch, and
`ls-remote` now returns `d66c3cc` for `refs/heads/master`.

`make check` → **58 passed, 8 xfailed** (offline). `make equiv` → phase 1 "no fork", one intended delta
(`stats`), phase 2 over 53 real rollouts. `make live-check` was not re-run this turn; it last measured
`FREE: loaded 0, live 0` on `:4222`.

## What landed (T5, measured)

The fixture is now `tests/fixtures/sessions/2026-12-12/rollout-2026-12-12T05-20-07-01a2687a-….jsonl`:
233 records written by the **`codex` test user** (`codex exec`, `model_provider: ik_llama`, cwd
`/home/codex/workspace/exercise/repo`) on a generic exercise. It is shipped **whole** — 655 422 bytes,
116 KB gzipped — because a fixture I hand-cut is a fixture I argue about. Census and the commands that
produced it: `docs/PROTOCOL.md#the-shipped-fixture`.

Numbers in `tests/test_rollout.py` were read off the file with `python3 -c`, never out of companion:
1 turn (`turn_context` at ordinal 6, attributed through 232), 30 requests, 30 `function_call` (all
`exec_command`), 10 messages, **no `compacted` record** — so `stats.rollovers == 0` is what the fixture
proves and rollover coverage lives in the synthetic trees.

## What the review found (this turn was also the fresh-eyes read)

* **D9** — `scan_thread`/`threads` prints a harness block as `first_prompt`: in a real rollout the first
  `role=user` record is `environment_context` (ordinal 4), the human prompt is ordinal 8. `turns` is
  fine because `turn_index` starts attributing at `turn_context`. The hand-cut fixture had no such
  record, so the bug was invisible while the fixture was a slice of my own thread.
* **D10** — `tail --json` ignores `--bytes`; the only bound on that path is `-n`. Characterised, no
  xfail, because the fix is a decision (TASKS.md).
* **`tail -n 2` over a one-turn fixture is byte-identical to `turns`** (`tests/golden/tail.json` ==
  `turns.json`, 7 151 bytes). The golden cannot prove the bound any more, so `-n` is pinned on a
  synthetic three-turn tree.
* **D1 moved off the fixture entirely** — `--before` needs several turns and the new fixture has one.
  A defect should be pinned to its own shape, not to somebody's thread.
* The envelope claim (`metadata` on `response_item` only) now has an in-repo check: 100/100 and 133/133.

## Next action, exactly

**T3 — the seven open defects** (`docs/PROTOCOL.md#known-defects`), one commit each, in this order:
**D5** (`free --json` exits 0 while busy — the heartbeat cannot switch off `support/appserver free` until
it is fixed), **D1** (`--inclusive` cannot be turned off), **D3** (`--days` is a file count, not a date),
**D8** (a cut grep snippet carries no `…`), **D2** (a `turn_context` without `turn_id` prints a
traceback), **D4** (a grep hit reports a filename as `thread`), **D9** (see above). Their tests are the
eight `xfail(strict=True)` cases in `tests/test_defects.py` (D1 has two). **A fix that lands without
deleting its marker did not fix the thing.** Regenerate goldens after any output-visible change:
`./tests/golden.sh`, then `make check && make equiv`.

Then **T4** (`turn/start` + `thread/revert` on a scratch thread), which unblocks C2/C3. D10 needs a
ruling, not a patch — see TASKS.md.

## Test commands

```bash
cd ~/work/codex-companion
make check          # 58 passed, 8 xfailed + compileall + --help smoke. Offline, always.
make equiv          # v0 vs package; "phase 1: no fork" is the line that matters
./tests/golden.sh   # regenerate tests/golden/ from the pinned v0 (stats comes from the package)
make live-check     # boots its own app-server on :4222. Never :4500 — that is this room's runtime.
pytest -q tests/test_defects.py -rx        # the open defects, and why each is open
```

## Decisions (do not re-litigate without new facts)

Python, not Rust — `README.md`. No LLM in this tool. Goldens come from the pinned v0, never from the
package under test (`stats` excepted since D7, and `tests/golden.sh` prints `PACKAGE` for it).
Behaviour of the port was frozen first, so every change after it is a named defect with a test.
**A fixture is evidence: ship it whole and adapt the tests to it.** If a fixture swap exposes a defect,
document the defect (D9, D10) instead of trimming the fixture back to what the code already handled.
`docs/RELEASE-BAR.md` #4 says one artifact per turn — T3 is seven commits in fresh contexts.

## Serving caveat

The visor (chat template) is on **v2** (codex-room `5c3e63a`) and the cache was cold for the T5 turn.
Anything in `docs/PROTOCOL.md` that was measured through the wire before v2 went live was measured on
v1; say which one a number came from when you touch one.
