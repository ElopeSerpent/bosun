# bosun

One CLI over the two things an agent gets wrong most often: what it actually said (the rollout
log) and what the runtime is doing right now (the app-server). Query it, steer it, and let hooks
or workers share the same surface.

    bosun threads          # every thread: mtime, turns, tools, last-token cost
    bosun grep <pattern>   # cross-rollout recall: time, thread, turn, role, snippet
    bosun stats <thread>   # cost of one thread
    bosun tail <thread>    # end of the record, capped

`--json` for machine reads. Install with `make install` (PREFIX defaults to $HOME/.local).

Docs: docs/PROTOCOL.md (every rollout and app-server fact, each with the command that produced
it), docs/RELEASE-BAR.md (what "done" means here), HACKING.md (commands, by task), skills/
(bosun and selfrestart — the procedures this repo ships).

Gates: `make check` offline; `make equiv` v0-baseline vs package over real rollouts;
`make live-check` against an app-server the target owns — never the one your room talks to.

## License

CC-BY-SA-4.0 — see LICENSE. The whole repository carries it; code files also carry the SPDX
identifier.
