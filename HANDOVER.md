# Handover — codex-companion (2026-12-12 late afternoon: defect batch 6 of 7 landed, **pushed**)

## State

`master` = `25fdfe2`, remote **`ssh://forgejo@git.serpentina.net/serpentina/codex-companion.git`**,
pushed with plain `git push origin master` (the remote was renamed from `elope/codex-companion` on
2026-12-12, Andre's call; the first push that ever happened here was `d66c3cc`).

`make check` → **73 passed, 1 xfailed** (offline). `make equiv` → rc 0, phase 1 "no fork", deltas named
one by one rather than allowed. `make live-check` was last measured `FREE: loaded 0, live 0` on `:4222`
and has not been re-run since; **T4 is the one that needs it.**

**`https://git.serpentina.net/serpentina/codex-companion/issues/1`** is the batch, in plain words. It
exists because Andre reads the tracker and the tracker had nothing — keep it updated, do not append a
second one.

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

**D9** — the last one (`docs/PROTOCOL.md#known-defects`): `threads` prints a harness block as
`first_prompt`, because `scan_thread` keeps the first `role=user` record and a real rollout writes
`environment_context` before the human prompt. Fix = attribute the way `turn_index` already does (only a
user message **after** the first `turn_context` counts), keep the old behaviour for a file that has no
`turn_context` at all. Delete the `xfail(strict=True)` marker in `tests/test_defects.py` in the same
commit, move the docs row to the fixed paragraph, and make `tests/golden/threads.json` package-sourced in
`tests/golden.sh` with a sentence why — as `stats`, `tail` and `grep` already are. Then
`./tests/golden.sh && make check && make equiv`.

Then **T4** (`turn/start` + `thread/revert` on a scratch thread), which unblocks C2/C3.

**Landed in this batch** (one commit each, marker deleted in the same commit): D5 `f2e4d96`,
D1 `c6d0f87` + the `--before` refusal ruling `7f15c1f`, D3 `464e64e`, D10 `9c37be5`, D8 `6d72d66`,
D2 `ca2dd3d`, D4 `25fdfe2`. The rule the batch set for itself: a characterisation test is **deleted** by
the fix that makes its premise false, never left behind to negotiate for the bug.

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
