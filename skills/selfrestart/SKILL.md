---
name: selfrestart
description: Use when you must restart the agent runtime from inside a live turn and still come back — bounce the runtime and wake the thread via a transient systemd oneshot unit; carries the --scope, PATH and token-roll failure signatures.
---

# selfrestart — bouncing the runtime and waking the thread after

The one proven way to restart the agent service from inside a live turn and still return: a systemd
**transient oneshot unit** (NOT `--scope`) as the turn's last action — sleep, restart, gate on
readiness, send the thread a message to wake it. Script: `contrib/selfrestart/selfrestart.sh`
in this repo; every path overridable by env (HELM_BIN, CODEX_TOKEN_PATH, CODEX_READY_URL,
CODEX_UNIT, RESTART_CMD) so it travels between deployments.

    contrib/selfrestart/selfrestart.sh [sleep_seconds=30] [thread_label=assistant]
    DRYRUN=1 contrib/selfrestart/selfrestart.sh     # print the unit command, fire nothing

Inside the unit: absolute paths only (unit PATH lacks user bin dirs), a readiness gate loop on the
service's readyz endpoint, three send retries, log to $HOME/tmp/<unit>.log. Confirm the thread
label with the runtime's thread list before firing.

**Verify after firing:** log shows start/restarting/restarted/sent with no `command not found`;
the service's active-enter timestamp matches the restarted time; the ws token mtime is unchanged
across the restart; the thread wakes on the message.

Failure signatures, bought across v1-v3: `--scope` dies with the runtime's cgroup (KillMode=mixed)
— log stops at `restarting`; unit PATH lacks user bin dirs — the wake tool "not found" then a
lying `sent` (echo is `;`-chained), judge by absence of errors, never by the sent line; a rolled
ws token made old clients 401 — the serving-side fix keeps an existing token file, and the readyz
gate plus retries stay as belt-and-suspenders.
