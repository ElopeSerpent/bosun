# Handover — codex-companion (2026-12-12, architect turn, unfinished)

## State

`master` = `57ab22c` + one **local, unpushed** commit: the protocol facts, the fixture, and two of four
package modules. **Do not push until Andre has read `docs/PROTOCOL.md` and the fixture** — the fixture is
derived from a real rollout and carries redacted text, and the protocol doc is the thing he asked to review.

- `bin/companion` — v0, unchanged, still the working CLI. `./bin/companion --json threads --limit 3`.
- `companion/protocol.py`, `companion/rollout.py` — written, imported by nothing yet.
- Missing: `companion/client.py`, `companion/cli.py`, `companion/__init__.py`, `__main__.py`,
  `tests/`, `Makefile`, TASKS.md reorder. The split is **not finished**; the package is not runnable.
- Baselines for the equivalence run, from v0 on real rollouts: `~/tmp/base-{stats,turns,grep,threads}.json`.

## Measured this turn (cited in docs/PROTOCOL.md)

Schema current: `codex app-server generate-json-schema --out ~/tmp/schema-fresh` → `diff -rq` against
`~/work/app-server-schema` = **0**, 293 files, against `codex-cli 0.173.0`.
Rollout envelope `{ordinal, payload, timestamp, type}` (+`metadata` on some `event_msg`); record types and
counts per rollout are in the doc. Sessions live in `~/.codex/sessions/YYYY/MM/DD/` — slashes, not dashes.

## Next action, exactly

1. Finish the split: `client.py` (port `_live_main` verbatim), `cli.py` (argparse + renderers + the venv
   re-exec), `__init__.py`, `__main__.py`; `bin/companion` becomes a shim.
2. Equivalence before goldens: run v0 and the package over the same real rollouts, diff against
   `~/tmp/base-*.json`, and only then generate `tests/golden/` from the fixture.
3. `tests/test_read_face.py` (subprocess, `CODEX_SESSIONS_DIR=tests/fixtures/sessions`) + `Makefile`
   `check` = `pytest -q` + `compileall` + `--help` smoke.
4. Reorder TASKS.md (tests = ticket 1), rewrite this file, commit; push only when he says.

## Test commands

```bash
cd ~/work/codex-companion && ./bin/companion --json threads --limit 2   # v0 face alive
python3 -c "import ast,glob;[ast.parse(open(f).read()) for f in glob.glob('companion/*.py')]"  # parse gate
diff -rq ~/work/app-server-schema/v2 ~/tmp/schema-fresh/v2 && echo "schema current"
```

## Decisions (do not re-litigate without new facts)

Python, not Rust — `README.md`. No LLM in this tool. `docs/RELEASE-BAR.md` governs: `make check` green,
fixtures before features, schema over memory, one artifact per turn, **author does not sign off**,
stop is a valid reported outcome.
