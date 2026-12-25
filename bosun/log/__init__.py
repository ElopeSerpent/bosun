# SPDX-License-Identifier: CC-BY-SA-4.0
"""A small, explicit index over rollouts. Reads never bootstrap a store."""
import os
from pathlib import Path

from .. import protocol as P


def home():
    return Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()


def sessions():
    return P.sessions_root() if os.environ.get(P.SESSIONS_ENV) else home() / "sessions"
