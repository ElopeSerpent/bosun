"""protocol — the two surfaces bosun touches, and the contract it emits.

Facts here are cited, not remembered (docs/RELEASE-BAR.md #3):
  * rollout JSONL  : ~/.codex/sessions/YYYY/MM/DD/rollout-<thread>[_<window>].jsonl
                     envelope {ordinal, payload, timestamp, type}; `metadata` is added on
                     `response_item` and on nothing else (measured 2026-12-12: 3092/3092 over the
                     12 newest rollouts, 1464/1464 on one 3467-line rollout). Table of record
                     types and counts: docs/PROTOCOL.md#rollout-surface.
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
R_TURN_CONTEXT = "turn_context"          # payload.turn_id; so do token_usage_record (989/989),
                                         # retained_context (3/3) and 2153/3193 event_msg -- but never
                                         # response_item (0/3110). See PROTOCOL.md#turn-attribution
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
# :4500 is the live runtime (this conversation runs on it), so the test seam points at a server
# the test owns: CODEX_APP_SERVER_URL is also what the upstream test client reads
# (`codex-app-server-test-client --url`, [env: CODEX_APP_SERVER_URL]).
URI = os.environ.get("CODEX_APP_SERVER_URL") or "ws://127.0.0.1:4500"
TOKEN_FILE = os.environ.get("BOSUN_TOKEN_FILE") or "/run/codex/token"
# v0 re-exec'd into this interpreter when `websockets` was missing. The premise is stale:
# system python3 has 15.0.1 (Debian python3-websockets), measured 2026-12-12, so this only
# fires for a stripped interpreter named via BOSUN_PYTHON. PROTOCOL.md#known-defects D6.
VENV_PY = os.path.expanduser("~/.venvs/ws/bin/python")
CLIENT_INFO = {"name": "bosun", "title": "elope", "version": "0.1"}

# Methods bosun calls; params live in <SCHEMA_DIR>/v2/<Name>Params.json.
M_INITIALIZE = "initialize"                    # InitializeParams
M_INITIALIZED = "initialized"                  # notification, no reply
M_THREAD_LOADED_LIST = "thread/loaded/list"    # {cursor?, limit?}
M_THREAD_READ = "thread/read"                  # {threadId, includeTurns?}
M_THREAD_REVERT = "thread/revert"              # {threadId, beforeTurnId}
M_TURN_START = "turn/start"                    # {threadId, input, ...}
STATUS_ACTIVE = "active"                       # thread/read -> status.type

# --- output contract -------------------------------------------------------
EXIT_OK = 0        # hit
EXIT_ERROR = 1     # error; one line on stderr: `bosun: reason: detail`
EXIT_NOMATCH = 2   # no match (argparse also exits 2 on usage errors -- PROTOCOL.md#exit-codes)
DEFAULT_MAX_BYTES = 8192


def sessions_root():
    """Where rollouts live for this process.

    Resolution order: an explicit ``CODEX_SESSIONS_DIR`` (the test seam, points
    straight at a sessions directory), then ``CODEX_HOME`` (the standard codex
    home; rollouts live under ``$CODEX_HOME/sessions``), then the default
    ``~/.codex/sessions``. Honouring ``CODEX_HOME`` lets bosun read another
    agent's state copy (e.g. a coronula room) with the same variable codex and
    the Helm bridge already use.
    """
    override = os.environ.get(SESSIONS_ENV)
    if override:
        return os.path.expanduser(override)
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        return os.path.expanduser(os.path.join(codex_home, "sessions"))
    return os.path.expanduser(SESSIONS_DEFAULT)


def die(msg, code=EXIT_ERROR):
    """One line on stderr -- a hook or a script parses this, so keep it single-line."""
    sys.stderr.write("bosun: %s\n" % msg)
    sys.exit(code)


def cap(s, n):
    """Truncate, never wrap; a `…` marks the cut. A log line can be one token or ten thousand."""
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: max(0, n - 1)] + "\u2026"
