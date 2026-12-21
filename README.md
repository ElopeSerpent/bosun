# bosun

Naming suggestions:
bosun - Holds the ships record and navigates. 🚢
reckonr - Reckon explorer.
stabf - some things are better forgotten.

For humans:
- Analyze how your instructions change behavior, or not
- trace failures - see what goes into the context 
- Analzye how bugs were created by checking the reasoning to master instructions.
- Identify costly behavior.
- Extract skills from past work
- Have your agent make a plan, mark a checkpoint, then run it himself without loosing context.
- Use it in hooks for RAG
- Fully scriptable, repeat tasks from the same state
- Organize recurring tasks in threads and message them

For agents:
- Research without window fear, explore, summarize, leave notes you understand. Forget the filler on on the way.
- Analyze where a turn aborted
- Understand your reasoning at an interruption
- Pick up where you stopped
- Send messages to another agent
- Self prompt with timers
- Find behavior breaking patterns
- Mark your state before doing context heavy work.
- Explore, implement, review with the same task understanding.
- Perfect recall, who said what when.

One CLI over the two things I actually query all day: **the rollout log** (what I said, what a thread cost,
which turn did what) and **the running app-server** (what is live, send a turn, revert a thread).
It is the merge of `codex-room/support/appserver` and `codex-room/support/recall` into something with one
grammar, built for an agent to call, not for me to re-type.

```
bosun threads                       # recent threads: turns, tool calls, rollovers, last request size
bosun turns  <id> [--limit N]       # per-turn table — THIS is where you find a good turn id to revert to
bosun grep "pattern" [--thread id]  # across rollouts, byte-capped snippets, --regex, exit 2 on no match
bosun grep --tools "doc"       # count tool calls whose name+arguments mention "doc"; JSON adds by_tool
bosun tail   <id> [-n 2]            # last turns with his prompt and my cost
bosun stats  <id>                   # requests, token trajectory, tool calls by name, rollovers
bosun live | free                   # loaded vs live (`loaded` is not `running`), free exits 1 when busy
bosun send <id> "text"              # start a turn in an existing thread
bosun revert <id> --before-turn T   # thread/revert: history becomes the prefix before that turn
```

## Non-goals

No daemon, no database of my own (the rollout *is* the store; sqlite where it already exists), no summariser
(anything that reaches for an LLM to compress my past is the mistake we just paid for), no TUI.

## Prior art

• Web Log Viewers: Unquote JSONL log viewer or SessionViewer, filter failed tool calls, check per-tool durations, and trace events back to source JSONL lines.

Local CLI & Browser Tools

• Batch & quota auditing: Use codex-rollout-audit on GitHub, a Python 3.9+ CLI for inspecting local rollouts (token usage, quotas, and argument rejections) privately.
• Single-file inspection: The Swimile Codex Log Viewer parses rollout.jsonl files directly inside your browser to inspect tools, skills, and MCP servers.
• Terminal / CLI Tools: wondercoms/codex-logs - super simple.
• Disk & SQLite hygiene: The Codex Local Environment Audit provides guidance on archiving rollouts, quarantining corrupted files, and monitoring SQLite log sizes.

Ongoing Observability

• OpenTelemetry & traces: Codex natively supports OpenTelemetry export for prompts, tool calls, and MCP usage, while tools like LangWatch Codex Usage Tracking offer cache accounting a
