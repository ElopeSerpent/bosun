# Handover — codex-companion (2026-12-12, salvage turn)

## State

`master` = `ff60d7b` + **one local commit, not pushed**. The split is finished and the offline bar is
enforceable: `make check` green, goldens derived from the pinned v0, the port proven equal to it.

- `bin/companion` is now a 4-line shim → `python3 -m companion`. The single-file v0 lives at
  `tests/v0/companion`, pinned, because the goldens are generated from it and `make equiv` needs it.
- `companion/{protocol,rollout,client,cli}.py` + `__init__`/`__main__`. Behaviour did not change; the
  proof is `make equiv`, not this sentence.
- `docs/PROTOCOL.md` — the two surfaces, every fact with the command that measured it.
- `docs/RELEASE-BAR.md` still governs. **The author does not sign off**: the fixture, `docs/PROTOCOL.md`
  and `tests/golden/` want a read from a context that did not write them.
- Nothing was pushed. Two things are his to read before that: `docs/PROTOCOL.md` and the redacted
  fixture (it carries text from a real rollout).

## Measured this turn (each one reproducible)

- Schema current: `codex app-server generate-json-schema --out ~/tmp/schema-1212` → 293 files under `v2/`,
  `diff -rq ~/work/app-server-schema/v2 ~/tmp/schema-1212/v2` → **0**, against `codex-cli 0.173.0`.
- **Port equivalence: no delta.** `./tests/equiv.sh` — 22 commands over the fixture tree (v0 through a
  throwaway `HOME`, package through `CODEX_SESSIONS_DIR`) and 6 over the real rollouts: stdout and exit
  codes identical. The v0 baselines from last turn reproduce byte-for-byte:
  `diff <(./tests/v0/companion --json stats $T) ~/tmp/base-stats.json` → 0, same for `--json turns`.
  `~/tmp/base-threads.json` cannot be compared — `threads` is mtime-ordered and my own thread rolled a
  window mid-turn; that is world drift, and it is the reason the fixture exists.
  `~/tmp/base-grep.json` holds no pattern, so it is unreproducible as written.
- **The live face ran for the first time** (v0 shipped `live`/`free` unrun): `make live-check` boots its
  own app-server on `ws://127.0.0.1:4222`, `companion live` → `FREE: loaded 0, live 0`, rc 0; the
  reference client's `model-list` on the same server → rc 0. `:4500` got nothing from this turn.
- Two stale premises died: `websockets` **is** in system python3 (15.0.1, Debian `python3-websockets`), so
  the venv re-exec never fires; and `metadata` is on `response_item`, never on `event_msg`
  (3092/3092 and 1464/1464). Both are in `docs/PROTOCOL.md` with their numbers.
- One real bug fixed on the way: `rollout.thread_id_of()` raised `TypeError` on an `os.PathLike`.

## Next action, exactly

**T3 — the seven defects** (`docs/PROTOCOL.md#known-defects`), one commit each, in this order:
D5 (`free --json` exits 0 while busy — the heartbeat cannot switch until it is fixed), D1
(`--inclusive` cannot be turned off), D3 (`grep --days` is a file count, not a date), D8 (a cut grep
snippet carries no `…`), D2 (a `turn_context` without `turn_id` prints a traceback), D4 (a grep hit
reports a filename as `thread`), D7 (`stats --json` is indented; regenerate the golden in the same
commit). Their tests are already written and red-by-design: the seven `xfail(strict=True)` cases in
`tests/test_defects.py`. A fix that lands without deleting its marker did not fix the thing.

Then T4 (`make live-check` gains `turn/start` + `thread/revert` on a scratch thread), which is what
unblocks C2/C3. `TASKS.md` has the order and the blocking.

## Test commands

```bash
cd ~/work/codex-companion
make check          # 55 passed, 7 xfailed + compileall + --help smoke. Offline, always.
make equiv          # v0 vs package; "phase 1: no delta" is the line that matters
./tests/golden.sh   # regenerate tests/golden/ from tests/v0/companion (not from the package)
make live-check     # boots its own app-server on :4222. Never :4500 — that is this room's runtime.
.venv/bin/pytest -q tests/test_defects.py -rx   # the seven defects, and why each is still open
```

`pytest` lives in `.venv/` (gitignored); `make check` finds it there and falls back to `python3 -m pytest`.

## Decisions (do not re-litigate without new facts)

Python, not Rust — `README.md`, whose worst premise is now corrected in place rather than hidden.
No LLM in this tool. Goldens come from the pinned v0, never from the package under test.
Behaviour of the port was frozen first (equivalence), so every change after it is a named defect with a
test — that is why `--inclusive` and the `stats` indent are still broken: they are T3's, not the port's.
`docs/RELEASE-BAR.md` #4 says one artifact per turn, so T3 is seven commits in a new context, not this one.
