#!/usr/bin/env bash
# selfrestart — bounce the agent runtime from inside a live turn and wake the thread after.
# Materialized 22.12 from a proven recipe (three failure signatures, see the skill).
# Usage: selfrestart.sh [sleep_seconds] [thread_label]    defaults: 30 assistant
# Env overrides: HELM_BIN, CODEX_TOKEN_PATH, CODEX_READY_URL, CODEX_UNIT, RESTART_CMD.
# DRYRUN=1 prints the systemd-run command without firing it.
set -u
SLEEP="${1:-30}"; LABEL="${2:-assistant}"
UNIT="${CODEX_UNIT:-selfrestart-$(date +%s)}"
LOG="$HOME/tmp/${UNIT}.log"
HELM="${HELM_BIN:-$(command -v helm || echo /usr/local/bin/helm)}"   # absolute: unit PATH is minimal
TOKEN="${CODEX_TOKEN_PATH:-/run/codex/token}"
READY="${CODEX_READY_URL:-http://127.0.0.1:4500/readyz}"
RESTART="${RESTART_CMD:-systemctl --user restart codex}"
CMD="{ echo \"start \$(date -u +%FT%TZ)\"; sleep $SLEEP; \
echo \"restarting \$(date -u +%FT%TZ)\"; $RESTART; echo \"restarted \$(date -u +%FT%TZ)\"; \
for i in \$(seq 1 10); do curl -s -m 2 -H \"Authorization: Bearer \$(cat $TOKEN)\" $READY >/dev/null 2>&1 && break; sleep 1; done; \
for i in 1 2 3; do $HELM --ws-token-path $TOKEN send-message $LABEL continue && break; sleep 2; done; \
echo \"sent \$(date -u +%FT%TZ)\"; }"
if [ "${DRYRUN:-0}" = "1" ]; then
  echo "DRYRUN: systemd-run --user --unit=$UNIT -- bash -c '$CMD' > $LOG 2>&1"
  exit 0
fi
systemd-run --user --unit="$UNIT" -- bash -c "$CMD > $LOG 2>&1"
echo "fired: unit=$UNIT log=$LOG — verify: log shows start/restarting/restarted/sent with no 'command not found'; service restart time matches; thread wakes"
