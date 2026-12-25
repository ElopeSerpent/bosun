# SPDX-License-Identifier: CC-BY-SA-4.0
"""Generic Stop hook: upsert the finished turn's raw messages, then get out of the way.

The host-side wrapper the turn_upsert library was built for: reads the Stop-hook
payload from stdin, calls turn_upsert.upsert_from_payload, and keeps the turn
moving -- stdout stays empty (Stop output is not model context), the report goes
to stderr where the host's log keeps it, and the exit is 0 whatever happened.
Fail-open: a memory write that cannot complete must never hold up or block a
turn. Everything host-specific stays out: the db/embed config arrives through the
environment the installing host provides (BOSUN_TEST, PG*, BOSUN_*) -- see
docs/hooks.md for the install pattern.
"""
import json
import sys


def hook_main(payload):
    """Never raises: any failure comes back as the report dict."""
    try:
        from bosun.hooks.turn_upsert import upsert_from_payload
        return upsert_from_payload(payload if isinstance(payload, dict) else {})
    except Exception as e:  # belt: upsert_from_payload already fails open
        return {"ok": False, "messages": 0, "error": "%s: %s" % (type(e).__name__, e)}


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}
    rep = hook_main(payload)
    print(json.dumps(rep), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
