"""protocol — the two surfaces companion touches, and the contract it emits.

Facts here are cited, not remembered (docs/RELEASE-BAR.md #3):
  * rollout JSONL  : ~/.codex/sessions/YYYY/MM/DD/rollout-<thread>[_<window>].jsonl
                     envelope measured 2026-12-12 on a 3467-line rollout:
                     {ordinal, payload, timestamp, type} (+ `metadata` on some `event_msg`).
  * app-server RPC : ws://127.0.0.1:4500, JSON-RPC, one frame per message.
                     Source of truth: ~/work/app-server-schema (293 files under v2/, regenerated
                     2026-12-12 against codex-cli 0.173.0 -- `codex app-server generate-json-schema`
                     produced a byte-identical tree, `diff -rq` = 0).
`SCHEMA_DIR` is where a reader checks a method; it is never read at runtime.
"""
import os
import sys

SCHEMA_DIR = "~/work/app-server-schema"

# --- file face -------------------------------------------------------------
SESSIONS_DEFAULT = "~/.codex/sessions"
# Test seam: point the whole file face at a fixture tree laid out YYYY/MM/DD/.
# Unset it and nothing about behaviour changes.
SESSIONS_ENV = "CODEX_SESSIONS_DIR"

# Record types, as they appear in the envelope's `type`. Counts per surface are in
# docs/PROTOCOL.md#rollout-surface.
R_SESSION_META = "session_meta"
R_TURN_CONTEXT = "turn_context"          # payload.turn_id -- the only record that carries it, plus
                                         # token_usage_record (see PROTOCOL.md#turn-attribution)
R_TOKEN_USAGE = "token_usage_record"
R_COMPACTED = "compacted"                # a rollover; payload carries window_id/window_number
R_RESPONSE_ITEM = "response_item"        # payload.type: message | reasoning | function_call |
                                         #   function_call_output | custom_tool_call(_output)
R_EVENT_MSG = "event_msg"                # payload.type: item_completed | token_count | task_* | ...
R_WORLD_STATE = "world_state"

# `response_item` payload types counted as a tool call. `event_msg`/`item_completed` reports the same
# events under a different vocabulary (AgentMessage, CommandExecution, Reasoning, McpToolCall,
# ImageView, UserMessage). Keeping them apart is what stops double counting.
TOOL_CALL_ITEMS = ("function_call", "custom_tool_call")

# --- live face -------------------------------------------------------------
URI = "ws://127.0.0.1:4500"
TOKEN_FILE = "/run/codex/token"
VENV_PY = os.path.expanduser("~/.venvs/ws/bin/python")   # system python has no `websockets` (11.12)
CLIENT_INFO = {"name": "companion", "title": "elope", "version": "0.1"}

# Methods companion calls; params live in <SCHEMA_DIR>/v2/<Name>Params.json.
M_INITIALIZE = "initialize"                    # InitializeParams
M_INITIALIZED = "initialized"                  # notification, no reply
M_THREAD_LOADED_LIST = "thread/loaded/list"    # {cursor?, limit?}
M_THREAD_READ = "thread/read"                  # {threadId, includeTurns?}
M_THREAD_REVERT = "thread/revert"              # {threadId, beforeTurnId}
M_TURN_START = "turn/start"                    # {threadId, input, ...}
STATUS_ACTIVE = "active"                       # thread/read -> status.type

# --- output contract -------------------------------------------------------
EXIT_OK = 0        # hit
EXIT_ERROR = 1     # error; one line on stderr: `companion: reason: detail`
EXIT_NOMATCH = 2   # no match (argparse also exits 2 on usage errors -- PROTOCOL.md#exit-codes)
DEFAULT_MAX_BYTES = 8192


def sessions_root():
    """Where rollouts live for this process. Env override is the test seam."""
    return os.path.expanduser(os.environ.get(SESSIONS_ENV) or SESSIONS_DEFAULT)


def die(msg, code=EXIT_ERROR):
    """One line on stderr -- a hook or a script parses this, so keep it single-line."""
    sys.stderr.write("companion: %s\n" % msg)
    sys.exit(code)


def cap(s, n):
    """Truncate, never wrap; a `…` marks the cut. A log line can be one token or ten thousand."""
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: max(0, n - 1)] + "\u2026"
