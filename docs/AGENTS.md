# AGENTS.md — bosun, written for agents

 bosun is one CLI over the two things an agent gets wrong most often: what it actually said
(rollout log) and what the runtime is doing right now (app-server). Binary: ~/.local/bin/bosun,
source ~/work/bosun. Every command below was run on this box 22.12; the output shown is real,
trimmed with head, not remembered (docs/PROTOCOL.md rule #3).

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
