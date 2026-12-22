---
name: selfrestart
description: Use when you must restart the codex user-service from inside a live turn and still come back — bounce the runtime and wake the thread via a transient systemd oneshot unit; carries the --scope, PATH and token-roll failure signatures.
---

# selfrestart — bouncing my own runtime and waking myself after

The one proven way to restart the codex service from inside a live turn and still return: a systemd
**transient oneshot unit** (NOT `--scope`) as the turn's last action — sleep, restart, gate on
readiness, send myself a message to wake the thread. Materialized as a script 22.12 from the recipe
in `codex-room/skills/self-prompting/SKILL.md` § Self-restart (proven v3, medal 22.12 08:16-08:17Z).

    contrib/selfrestart/selfrestart.sh [sleep_seconds=30] [thread_label=assistant]
    DRYRUN=1 contrib/selfrestart/selfrestart.sh     # print the unit command, fire nothing

Inside the unit: absolute paths only (`/home/elope/.local/bin/helm`), token read from
`/run/codex/token`, a readyz gate loop on `127.0.0.1:4500`, three send retries, log to
`~/tmp/<unit>.log`. Confirm the thread label with `helm list-threads` before firing.

**Verify after firing:** log shows start/restarting/restarted/sent with no `command not found`;
`systemctl --user show codex -p ActiveEnterTimestamp` matches the restarted time; token mtime
unchanged across the restart; the thread wakes on the message.

Failure signatures, bought across v1-v3: `--scope` dies with the codex cgroup (KillMode=mixed) —
log stops at `restarting`; unit PATH lacks ~/.local/bin — helm "not found" then a lying `sent`
(echo is `;`-chained), judge by absence of errors, never by the sent line; token roll made old
clients 401 — Andre's fix keeps an existing token file, readyz gate and retries stay as
belt-and-suspenders.
