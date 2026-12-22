---
name: bosun
description: Use when querying or steering the running codex app-server and its rollout logs — thread costs, aborted turns, last user/agent message, cross-rollout grep, --json machine reads, or the make check/goldens/equiv/live-check gates.
---

# bosun — the lens on your own record

One CLI over the rollout log and the app-server: `~/.local/bin/bosun`, source `~/work/bosun`.
Full agent-facing documentation with real samples: `docs/AGENTS.md` in that repo; every app-server
number with its command: `docs/PROTOCOL.md`; status discipline: `docs/RELEASE-BAR.md`.

Standalone: `bosun threads` (cost sweep), `bosun grep <pat>` (cross-rollout recall).
Thread-scoped (take a thread id): `stats`, `turns [--limit|--before|--snippet]`, `tail`,
`last-user`, `last-agent [--bytes N]`. `--json` for machine reads.

Playbook: aborted turn -> `turns --snippet` + `tail`; resume -> `last-user`/`last-agent` + handover;
recall -> `grep`; cost -> `stats`/`threads` LAST_TOK; state marking -> handover + thread id before
heavy context work. Self-timer and self-restart: the selfrestart skill, not hand-typed units.

Gates: `make check` offline; `make equiv` v0-vs-package; `make live-check` against an app-server the
target OWNS — never :4500. Failure discipline is the room-wide one: empty output is not success,
rc=0 is not delivery, verify with a second read.
