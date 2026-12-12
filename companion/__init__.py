"""companion — introspection for a codex app-server: the rollout log and the live server.

Layering, and the only rule it has:
  protocol — names, paths, exit codes. No logic.
  rollout  — the file face; takes a path, returns data, prints nothing.
  client   — the live face; speaks JSON-RPC, returns data, prints nothing.
  cli      — flags, rendering, exit codes. The only module that prints or exits.
"""
__version__ = "0.1"
