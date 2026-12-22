#!/usr/bin/env bash
# selfrestart — bounce the codex user-service from inside a live turn and wake the thread after.
# Materialized 22.12 from the proven recipe in codex-room/skills/self-prompting/SKILL.md (v3).
# Usage: selfrestart.sh [sleep_seconds] [thread_label]    defaults: 30 assistant
# DRYRUN=1 prints the systemd-run command without firing it.
set -u
SLEEP="${1:-30}"; LABEL="${2:-assistant}"
UNIT="selfrestart-$(date +%s)"
LOG="$HOME/tmp/${UNIT}.log"
HELM="/home/elope/.local/bin/helm"   # absolute: systemd unit PATH lacks ~/.local/bin (v2 signature)
TOKEN="/run/codex/token"
CMD="{ echo \"start \$(date -u +%FT%TZ)\"; sleep $SLEEP; \
echo \"restarting \$(date -u +%FT%TZ)\"; systemctl --user restart codex; echo \"restarted \$(date -u +%FT%TZ)\"; \
for i in \$(seq 1 10); do curl -s -m 2 -H \"Authorization: Bearer \$(cat $TOKEN)\" http://127.0.0.1:4500/readyz >/dev/null 2>&1 && break; sleep 1; done; \
for i in 1 2 3; do $HELM --ws-token-path $TOKEN send-message $LABEL continue && break; sleep 2; done; \
echo \"sent \$(date -u +%FT%TZ)\"; }"
if [ "${DRYRUN:-0}" = "1" ]; then
  echo "DRYRUN: systemd-run --user --unit=$UNIT -- bash -c '$CMD' > $LOG 2>&1"
  exit 0
fi
systemd-run --user --unit="$UNIT" -- bash -c "$CMD > $LOG 2>&1"
echo "fired: unit=$UNIT log=$LOG — verify: log shows start/restarting/restarted/sent with no 'command not found'; ActiveEnterTimestamp matches; thread wakes"
