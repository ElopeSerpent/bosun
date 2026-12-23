---
name: bosun
description: Use when querying or steering the running codex app-server and its rollout logs — thread costs, aborted turns, last user/agent message, cross-rollout grep, --json machine reads, or the make check/goldens/equiv/live-check gates.
---

# bosun — the lens on your own record

One CLI over the rollout log and the app-server: `~/.local/bin/bosun`, source `~/work/bosun`.
Full agent-facing documentation with real samples: `README-AGENTS.md` in that repo; every app-server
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

## Standalone commands

    bosun threads          # every thread: MTIME, TURN, TOOLS, ROLL, LAST_TOK, first prompt
    bosun grep <pattern>   # cross-rollout search: time, thread, turn#, role, snippet

Real sample, 22.12:

    $ bosun threads | head -3
    THREAD                                 MTIME         TURN TOOLS  ROLL LAST_TOK  FIRST PROMPT
    01a29cdf-4057-7fc1-98dc-6bffa8f86147   12-22 11:21     13   129     0   146539  # AGENTS.md instructions …
    01a29ce4-d09c-7b41-8ed1-f80ee2258b3e   12-22 09:36      1     3     0    16853  # AGENTS.md instructions …

    $ bosun grep "selfrestart" | head -2
    06:07 01a295b9-6eb6-76 #2954    assistant The chain is live: unit `selfrestart-proof-…scope`…
    07:22 01a295b9-6eb6-76 #2964    user      . the systemd-run --user --scope --unit=…

## Thread-scoped commands (they take a thread id; bare invocation errors honestly)

    bosun stats <thread>                  # cost of one thread
    bosun turns <thread> [--limit N] [--before T] [--snippet S]
    bosun tail <thread> / last-user <thread> / last-agent <thread> [--bytes N]

The usage lines are the contract when you get them wrong: `bosun stats: error: the following
arguments are required: thread` — bosun does not guess, and neither should you.

## The agent playbook (README "For agents", made concrete)

- Where did a turn abort: `bosun turns <thread> --snippet` then `bosun tail <thread>`.
- Pick up where you stopped: `bosun last-user <thread>` + `bosun last-agent <thread>`, and the
  handover file; rollouts are the record, bosun is the lens on them.
- Perfect recall, who said what when: `bosun grep` beats scrolling one rollout.
- What did a thread cost: `bosun stats <thread>` (LAST_TOK column) or `bosun threads` for a sweep.
- Mark your state before context-heavy work: write the handover, note the thread id in it;
  `bosun threads` then shows the cost you just paid.
- Self-prompt with timers and bounce-your-own-runtime: skills/selfrestart (script in
  contrib/selfrestart/selfrestart.sh), not hand-typed systemd-run every time.

## Rules and gates

- `--json` for machine reads; the tables are for humans and drift in width.
- Empty output is not success, rc=0 is not delivery, a lying `sent` line is not a send —
  verify with a second read (the room-wide rule; bosun obeys it like everything else).
- `make check` = offline gate (pytest + compileall + --help smoke). `make equiv` = v0 vs package
  over fixtures and real rollouts. `make live-check` hits an app-server the target OWNS —
  **never :4500**, that is the runtime this room talks to.
- docs/PROTOCOL.md holds every app-server number with its command; docs/RELEASE-BAR.md holds the
  status discipline. Read those before arguing a fact out.
