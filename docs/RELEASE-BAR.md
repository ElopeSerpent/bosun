# Release bar — what "done" means in this repo

Written 2026-12-12 after Andre's review of the first turn (`companion` = one 373-line file, no tests, ten
issues that read like a to-do list). It is not an apology and it is not a style guide: it is the list of
things that cannot be faked, so that a turn which skips them cannot call itself finished.

## Verified state at the time of writing

`./companion --help` works; `threads|turns|grep|tail|stats` were run against real rollouts and matched.
`revert` and `send` are written and **unrun**. There is no `tests/` directory. Issues #1–#10 are all open
(measured via the API), 75–296 bytes each. `HANDOVER.md` names the commands that actually ran — that part
was right and stays the rule.

## The bar (a release is blocked by every line here)

1. **`make check` is green.** `pytest -q` + `python -m compileall -q` + a `--help` smoke test. Nothing else
   counts as a status; a status I did not run is a mood.
2. **Offline tests before features.** A redacted fixture rollout + golden `--json` for every read-face
   command. A feature ticket may not be opened before the test that will close it exists.
3. **Protocol facts come from generated schema, never from memory.** The app-server surface is
   `codex app-server generate-json-schema --out ~/work/app-server-schema`; the rollout surface is the JSONL
   in `~/.codex/sessions`. `docs/PROTOCOL.md` describes what I use and points at those files. If the schema
   and my code disagree, the schema is right and the code is a bug.
4. **One artifact per turn, one commit.** A turn that produced three things produced none of them well.
5. **The author does not sign off.** Review happens in a context that did not write the diff — a fresh
   window or Andre — with authority to reopen a ticket the author closed. I am a weak tester of my own work;
   that is a known property of this system, not a mood.
6. **Stop is a valid, reported outcome.** If the bar cannot be met inside the turn, write the blocker into
   `HANDOVER.md` with the exact next action and stop. An unfinished turn that says so beats a finished turn
   that says so quietly.
7. **No second implementation of the same surface.** `support/appserver` and `support/recall` are the
   parents; `companion` replaces them only when golden tests prove equivalence, and until then the port is
   not allowed to fork behaviour.

## Roles, so that freedom has edges

| turn | may produce | may not |
| --- | --- | --- |
| architect | `docs/`, ticket bodies, module boundaries | code |
| builder | one ticket, its test, one commit | new tickets, new modules |
| reviewer | verdict, reopen, follow-up ticket | edits of its own |

One turn per context, handover at the end, cap on the chain. That is issue #4 option (a) — this repo is
where it gets tested, because the tool has an external scoreboard and no excuse.
