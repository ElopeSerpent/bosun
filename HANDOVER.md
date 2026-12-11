# Handover — codex-companion (2026-12-11 ~20:40)

## Where it stands

Repo: https://git.serpentina.net/elope/codex-companion — `master` = `b426408`, pushed.
`companion` is one python file, 373 lines, no build step.

**Works, run this thread:**
- `./companion threads --limit 3` → thread table with turns / tool_calls / rollovers / last request tokens.
- `./companion turns <id> --limit 3` → per-turn ids with tools and his prompt. Verified against this thread:
  the three turns printed matched what actually happened, at 129 471 / 141 234 / 159 153 input tokens.
- `./companion grep "FUCK YOU" --max-hits 2` → 18 matches across rollouts, snippets capped, exit 0.
- `./companion stats <id>` → requests=108, tokens 22 691 → 151 455 (peak 151 455), tool_calls=101.
- `./companion live` → `active live / BUSY: loaded 1, live 1`, and it re-execed into `~/.venvs/ws/bin/python`
  because system python3.13 has no `websockets` (measured: `ModuleNotFoundError`).

**Written but not yet run:** `revert` and `send` — the wire calls are modelled on `support/appserver`, which
is proven, but neither has been exercised from here. `revert` has no `--yes` guard yet (that is C3 — do it
before running it against anything, and never against the thread you are in).

## Next action, exactly

C1 `doctor` (repo issue #1): a command that reports python, `websockets`, `/run/codex/token`, ws reachability
and the newest rollout path. It is the smallest thing that makes every later failure legible, and it costs no
new dependency. Then C2 `fork` — read `~/work/app-server-schema/v2/ThreadForkParams.json` **before** writing
the call; do not guess a schema.

## Test commands

```bash
cd ~/work/codex-companion && ./companion threads --limit 2      # read face alive
./companion live                                               # live face + venv re-exec
python3 -c "import ast;ast.parse(open('companion').read())"     # syntax
```

## Decisions already made (do not re-litigate without new facts)

**Python, not Rust** — full reasoning and the measurements in `README.md`; the short version: the protocol
client already exists, the shape changes weekly, hooks need no install, and the thing a Rust consumer targets
is the **output contract** (`--json`, byte caps, exit 0/1/2), not my source. Rust re-enters if codex-qt wants
an in-process library or if a hot hook loop can't afford ~18 ms start.

**No LLM anywhere in this tool** — the mistake we paid for in November was a memory product whose value was
LLM-authored. This tool reads files and speaks JSON-RPC. See `codex-room/memory/research/
cognee-remember-mechanics-and-floor-plan-2026-12-11.md`.

Tickets C1–C10 are forgejo issues #1–#10 on this repo, each with the command that closes it.
