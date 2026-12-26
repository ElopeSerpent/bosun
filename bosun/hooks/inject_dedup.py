# SPDX-License-Identifier: CC-BY-SA-4.0
"""Inject-once-per-thread dedup for UserPromptSubmit hooks (Andre 25.12 night design).

The danger: a hook that injects stable content (topic vocabulary, mode text) re-injects
it on every matching prompt, and each inject persists as a developer item -- the every-
matrix-message-reinjects-matrix spiral. The cure: hash each inject, log the hash with
the thread id, inject only when this thread has not already carried it.

The ledger is plain lines "<thread> <sha256hex>", one file per CODEX_HOME (default
$CODEX_HOME/bosun/inject.log, override BOSUN_INJECT_LOG) -- a hook's own log may carry
the same lines. Fail-open both ways: an unreadable or missing ledger means "not seen"
(inject), and neither call raises into the caller.
"""
import hashlib
import os
from pathlib import Path


def _ledger_path():
    env = os.environ.get("BOSUN_INJECT_LOG")
    if env:
        return Path(env)
    from ..log import home  # home() = CODEX_HOME or ~/.codex
    return home() / "bosun" / "inject.log"


def _digest(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def thread_of(payload=None):
    """Thread id for the ledger: CODEX_THREAD_ID from the harness (measured 26.12 in
    the tool env), else the transcript_path's rollout id, else "unknown"."""
    t = os.environ.get("CODEX_THREAD_ID")
    if t:
        return t
    path = (payload or {}).get("transcript_path") or ""
    if path:
        from .. import rollout as R
        return R.thread_id_of(path)
    return "unknown"


def seen(thread, text, path=None):
    """True when this thread's ledger already carries the text's hash."""
    p = Path(path) if path else _ledger_path()
    try:
        want = "%s %s" % (thread, _digest(text))
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip() == want:
                    return True
    except OSError:
        return False  # no ledger yet = nothing injected = fail open to injecting
    return False


def record(thread, text, path=None):
    """Append the (thread, hash) line. Never raises."""
    p = Path(path) if path else _ledger_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (thread, _digest(text)))
    except OSError:
        pass
