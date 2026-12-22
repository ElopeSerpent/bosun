# doctor test matrix — break / resume / doctor / resume, 22.12

Method: a real thread on the local agent (`codex@xilope`, `CODEX_HOME=agent-home/.codex`,
`history.persistence="save-all"` set 22.12 at Andre's instruction), thread started with
`codex exec "reply with exactly: ok"`. Each cycle: reset from a clean copy, inject one break
pattern, resume the thread driven through tmux (pane captured), run `bosun doctor --renumber`,
resume again. Harness on the agent: `~/tmp-doctor-test/{break.py,cycle2.sh,tmux-resume.sh}`;
panes `c2-*.pane`, logs `c2-*.log`.

| pattern | break | resume1 | doctor | resume2 |
| --- | --- | --- | --- | --- |
| torn | truncate a line mid-json | turn ran ("ok"), records appended | torn 1 reported, not removed | turn ran |
| badjson | line replaced by `{"broken": ` | turn ran | torn 1 reported | turn ran |
| delete | drop a line (ordinal gap) | turn ran | no error records — gap NOT flagged (blind spot) | turn ran |
| dupordinal | duplicate a line (ordinal dup) | turn ran | no error records — dup NOT flagged (blind spot) | turn ran |
| wrongrole | inject a tool-role message mid-history (Andre's hacked-helm pattern) | turn ran; the bad history made the next request 400 and the runtime APPENDED the error record (line 24) — the break reproduced organically | error record found, backed up, removed, renumbered | turn ran |
| errorrecord | inject task_complete + payload.error (control, the 21.12 shape) | turn ran | found line 6, backed up, removed, renumbered | turn ran |

Observations worth keeping:

- A timeout-killed resume (non-tmux harness, first cycle) left the rollout one line short: the
  line following the torn one vanished in a mid-turn rewrite. Not reproduced under clean tmux
  resume.
- doctor does not flag ordinal gaps or duplicates (delete/dupordinal cycles come back clean);
  detection there is a candidate feature, not a fix — the runtime resumed through both.
- After wrongrole cleaning, resume2's turn still completed with the tool-role message still in
  the file; whether it is inert or was digested is unconfirmed.
- Resume mechanics that work: `ssh -tt` + `TERM=xterm-256color` + tmux drive + Enter. Non-tty
  resume dies with "stdin is not a terminal"; `TERM=dumb` refuses the TUI; redirecting stdout
  kills it too ("stdout is not a terminal"). `script(1)` capture loses the turn text; tmux
  `capture-pane` keeps it.
- An empty CODEX_HOME cannot stand in for the agent home: it falls back to OpenAI auth login
  (Andre, 22.12) — the test needs a real home with a provider.
