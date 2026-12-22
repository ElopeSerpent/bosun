"""cli — flags, rendering, exit codes. The only module that prints or exits.

Ported from v0 (git b426408) command by command: same subcommands, same flag names, same
formats, same exit codes. `--json` is a *global* flag and must come before the subcommand,
because that is where v0 put it on the parser and every caller in the room already types it
that way (`bosun --json threads`). Changing it is a breaking change, not a fix.

`last-user` and `last-agent` (2026-12-16) have no v0 parent: they are the two halves the
codex-room SessionStart hook was hand-cutting out of `tail`, promoted to first-class commands.

Live-face rendering follows v0 except where a defect is named and fixed: on this face
`--json` comes *after* the subcommand (`bosun free --json` — the parser never sees these
commands), and since D5 a flag there is never mistaken for the positional filter.
"""
import argparse
import asyncio
import json
import os
import re
import sys

from . import client as C
from . import protocol as P
from . import rollout as R

LIVE = {"live", "free", "send", "revert", "compact"}

# `--help` prints this line, so it is part of the CLI contract v0 shipped with; the module
# docstring is for readers of the source, not for argparse.
DESCRIPTION = "bosun \u2014 query and steer the running codex app-server and its rollout log."


def _json(obj):
    """The wire form of a result, everywhere: `json.dumps(x)` — separators `, ` / `: `, no key
    sorting, no trailing newline. v0 indented `stats --json` and nothing else (D7); fixed
    2026-12-12, so one reader parses every command."""
    return json.dumps(obj)


# ------------------------------------------------------------------ file face
def cmd_threads(a):
    rows = R.scan_threads(limit=a.limit, snippet=a.snippet)
    if a.json:
        print(_json(rows))
        return 0 if rows else 2
    print("%-38s %-12s %5s %5s %5s %8s  %s" % ("THREAD", "MTIME", "TURN", "TOOLS", "ROLL",
                                              "LAST_TOK", "FIRST PROMPT"))
    for r in rows:
        print("%-38s %-12s %5d %5d %5d %8d  %s" % (r["thread"], r["mtime"], r["turns"],
                                                  r["tool_calls"], r["rolls"],
                                                  r["last_input_tokens"], r["first_prompt"]))
    return 0 if rows else 2


def cmd_turns(a):
    rows = R.turn_index(R.rollout_path(a.thread))
    if a.before:
        # A boundary that matches nothing is refused (ruling, 2026-12-12): the caller of
        # `--before` is a revert script, and for it "the whole thread" is the maximum-damage
        # answer to a typo'd turn id. No boundary => no silent list, one line and exit 1.
        out, found = [], False
        for r in rows:
            # D2 (fixed 2026-12-12): a `turn_context` may carry no `turn_id`. A turn with no id
            # matches nothing — it is not the boundary and it is not "before" it — so it stays in
            # the list. v0 read `.startswith` off `None` and answered with a traceback.
            if (r["turn_id"] or "").startswith(a.before):
                rows, found = (out if a.inclusive is False else out + [r]), True
                break
            out.append(r)
        if not found:
            P.die("no turn in %s matches --before %s (%d turns looked at)"
                  % (a.thread, a.before, len(rows)), P.EXIT_ERROR)
    if a.json:
        print(_json(rows[-a.limit:] if a.limit else rows))
        return 0 if rows else 2
    print("%-40s %5s %5s %9s  %s" % ("TURN_ID", "TOOLS", "MSG", "IN_TOK", "USER"))
    for r in (rows[-a.limit:] if a.limit else rows):
        print("%-40s %5d %5d %9d  %s" % (r["turn_id"], r["tool_calls"], r["agent_msgs"],
                                         r["input_tokens"], P.cap(r["user_prompt"], a.snippet)))
    return 0 if rows else 2


def cmd_grep(a):
    total, hits, by_tool = R.grep(a.pattern, regex=a.regex, role=a.role,
                                  files=R.grep_files(thread=a.thread, days=a.days),
                                  max_hits=a.max_hits, snippet=a.snippet, tools=a.tools)
    if a.json:
        out = {"matches": total, "hits": hits}
        if a.tools:
            out["by_tool"] = by_tool
        print(_json(out))
    else:
        for h in hits:
            print("%s %-16s #%-7s %-9s %s" % (h["at"], h["thread"][:16], h["ordinal"],
                                              h.get("role") or h.get("tool"), h["snippet"]))
        print("-- %d match(es)%s%s" % (total, "" if total <= len(hits) else ", %d shown" % len(hits),
                                       "" if not a.tools else "  by_tool=%s" % by_tool))
    return 0 if total else 2


def cmd_tail(a):
    rows = R.turn_index(R.rollout_path(a.thread))
    if not rows:
        P.die("no turns", P.EXIT_NOMATCH)
    if a.json:
        out = _json(rows[-a.n:])
        # D10 (2026-12-12): `--json` used to ignore its budget and print 7 151 bytes under a flag that
        # said 900. That is worse than being big -- the caller believed the cap. One budget, one answer:
        # what fits in `--bytes` goes to stdout; more than that is a document, and a document goes to a
        # file (`--json-file PATH`, or `-` when the filesystem is read-only). A second budget flag was
        # the same quantity twice, so it is gone.
        if a.json_file:
            if a.json_file == "-":
                sys.stdout.write(out + "\n")
                return 0
            with open(a.json_file, "w", encoding="utf-8") as fh:
                fh.write(out)
            print("%s  %d bytes" % (a.json_file, len(out)))
            return 0
        if len(out) > a.bytes:
            P.die("tail --json is %d bytes, over --bytes %d: write it with --json-file PATH "
                  "(or --json-file - for stdout)" % (len(out), a.bytes), P.EXIT_ERROR)
        print(out)
        return 0
    for r in rows[-a.n:]:
        print("turn %s  tools=%d in_tok=%d" % (r["turn_id"], r["tool_calls"], r["input_tokens"]))
        print("  user: %s" % P.cap(r["user_prompt"], a.bytes))
    return 0


def cmd_stats(a):
    out = R.stats(a.thread)
    print(_json(out) if a.json else
          "requests=%d rolls=%d tokens %s->%s (peak %s) tool_calls=%d"
          % (out["requests"], out["rollovers"], out["first_request_tokens"],
             out["last_request_tokens"], out["peak_request_tokens"], out["tool_calls"]))
    return 0


# ------------------------------------------------------------- the two halves
# The rules that say which record is a human and which is the harness. They are here, and not
# beside `grep` in `rollout.py`, because the manifest for this feature named this file and
# `tests/test_last.py` only; the commit message says so, and moving them is the follow-up.
_BLOCK = re.compile(r"<([A-Za-z_][\w.:-]*)((?:\s[^<>]*)?)>.*?</\1\s*>", re.S)
_FLOOR = re.compile(r"^#\s*AGENTS\.md instructions\b")
_WARNING = re.compile(r"^(?:Context is low|A message arrived mid-turn)\b")


def _blocks_only(text):
    """True when the text is nothing but `<tag>…</tag>` blocks — the shape of injected context.

    A message made only of blocks carries keys, not a question; a message that *starts* with prose
    is a human even if a block was appended to it (measured 16.12: 0 of 252 human-shaped messages
    in the 40 newest rollouts end with one, and 21 records in those files are blocks alone).
    """
    s = text.strip()
    if not s.startswith("<"):
        return False
    pos = 0
    while True:
        while pos < len(s) and s[pos].isspace():
            pos += 1
        if pos >= len(s):
            return True
        m = _BLOCK.match(s, pos)
        if not m:
            return False
        pos = m.end()


def _injected(text):
    """A `role=user` record the harness wrote. Measured 16.12 over the 40 newest rollouts: the
    `AGENTS.md` floor, bare `<environment_context>`, `<turn_aborted>`, `<hook_prompt …>` and the
    world-state `additional_context` keys all arrive as `role=user` records, and after a manual
    `/compact` the low-context warning is what a naive "newest user message" answers with.
    `role=developer` is excluded by the caller and needs no rule here."""
    s = text.strip()
    return (not s or bool(_FLOOR.match(s)) or bool(_WARNING.match(s)) or _blocks_only(s))


def last_text(path, role):
    """Newest message of one role, or None. Roles follow `turn_index`: `role=user` is the human,
    `role` absent-or-`assistant` is the agent, and only `payload.type == "message"` counts — so
    reasoning, tool output and the `item_completed` echo of both are out by construction
    (docs/PROTOCOL.md#two-vocabularies-one-file)."""
    found = ""
    for _, d in R.iter_records(path):
        pl = d.get("payload") or {}
        if pl.get("type") != "message":
            continue
        r = pl.get("role")
        if role == "agent":
            if r in (None, "assistant"):
                found = R.text_of(pl)
        elif r == "user":
            t = R.text_of(pl)
            if not _injected(t):
                found = t
    return found or None


def _end_cap(text, n):
    """The LAST `n` bytes of `text`; the oldest end is cut, never the newest.

    Bytes, not characters, because that is what the budget says and what the caller pays. A cut
    that lands inside a multi-byte character drops the fragment rather than print half a glyph.
    """
    raw = text.encode("utf-8")
    if n is None or n <= 0 or len(raw) <= n:
        return text
    return raw[-n:].decode("utf-8", "ignore")


def cmd_last(a):
    path = R.rollout_path(a.thread)
    text = last_text(path, a.role)
    if text is None:
        P.die("no %s message in thread %s" % (a.role, R.thread_id_of(path)), P.EXIT_NOMATCH)
    body = _end_cap(text, a.bytes)
    shown, total = len(body.encode("utf-8")), len(text.encode("utf-8"))
    if a.json:                       # HACKING.md: `--json` on everything, one value, no decoration
        print(_json({"thread": R.thread_id_of(path), "role": a.role, "shown": shown,
                     "total": total, "text": body}))
        return 0
    print("%s  %d of %d bytes" % (R.thread_id_of(path), shown, total))
    print(body)
    return 0


# ------------------------------------------------------------------ live face
async def _live(cmd, args, server=None):
    """One connection, one command. Rendering here so the transport stays print-free.

    `server` is injected by tests (a fake with the same four methods); it is never a second client.
    A `--json` after the subcommand is a flag, never the filter (D5).
    """
    ctx = server if server is not None else C.AppServer()
    async with ctx as srv:
        await srv.hello()

        if cmd in ("live", "free"):
            # D5: the filter is the first *positional* argument. Reading args[0] swallowed a
            # leading `--json`, so `free --json` filtered on the literal "--json", counted
            # nothing, and exited 0 while the server was busy.
            filt = next((a for a in args if not a.startswith("-")), "")
            rows = []
            for tid in await srv.loaded():
                t, st = await srv.status(tid)
                label = t.get("name") or (t.get("path") or "").rsplit("/", 1)[-1] or tid[:8]
                rows.append({"thread": tid, "status": st, "name": P.cap(label, 60)})
            live = sum(1 for r in rows if r["status"] == P.STATUS_ACTIVE
                       and (not filt or filt.lower() in r["name"].lower()))
            print(_json(rows) if "--json" in args else
                  "\n".join("%-9s %s" % (r["status"], r["name"]) for r in rows) +
                  "\n%s: loaded %d, live %d" % ("BUSY" if live else "FREE", len(rows), live))
            return 1 if (cmd == "free" and live) else 0

        if cmd == "send":
            # Same name resolution as `compact` (16.12): senders type names, not uuids.
            tid = args[0]
            if len(tid) != 36:
                ids = await srv.loaded()
                for t in ids:
                    if ((await srv.status(t))[0] or {}).get("name", "").lower() == tid.lower():
                        tid = t
                        break
                else:
                    P.die("no loaded thread named %s" % args[0], P.EXIT_NOMATCH)
            print(_json(await srv.start_turn(tid, args[1])))
            return 0

        if cmd == "revert":
            print(_json(await srv.revert(args[0], args[1])))
            return 0

        if cmd == "compact":
            # Accepts a thread NAME as well as an id (`compact assistant`): the loop types
            # names, and one id-keyed call would force a lookup by hand every time.
            tid = args[0]
            if len(tid) != 36:
                ids = await srv.loaded()          # await inside a genexp makes it an ASYNC
                for t in ids:                     # generator, and next() cannot drive that
                    if ((await srv.status(t))[0] or {}).get("name", "").lower() == tid.lower():
                        tid = t
                        break
                if not tid:
                    P.die("no loaded thread named %s" % tid, P.EXIT_NOMATCH)
            # Refuse an ACTIVE thread: compaction belongs at the end of a turn, not into a
            # running generation (the same instant prompt-intent protects). Exit 2 = refused.
            _t, st = await srv.status(tid)
            if st == P.STATUS_ACTIVE:
                print("refused: thread %s is active" % args[0])
                return P.EXIT_NOMATCH
            print(_json(await srv.request("thread/compact/start", {"threadId": tid})))
            return 0

        P.die("live command not implemented: %s" % cmd, P.EXIT_ERROR)


def _live_main(argv):
    try:
        sys.exit(asyncio.run(_live(argv[0], argv[1:])))
    except Exception as e:                       # one line, machine-readable
        P.die("%s: %s" % (type(e).__name__, e), P.EXIT_ERROR)


def _reexec_for_websockets(argv):
    """The live face needs `websockets`; system python does not have it (11.12).

    BOSUN_REEXEC stops the loop v0 had: with a venv that exists but is broken, v0 exec'd
    itself forever (docs/PROTOCOL.md#known-defects, D6).
    """
    try:
        import websockets                                    # noqa: F401
        return
    except ImportError:
        pass
    if os.environ.get("BOSUN_REEXEC"):
        P.die("websockets missing in %s" % sys.executable)
    if os.path.exists(P.VENV_PY):
        os.environ["BOSUN_REEXEC"] = "1"
        os.environ["PYTHONPATH"] = os.pathsep.join(
            [p for p in (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         os.environ.get("PYTHONPATH")) if p])
        os.execv(P.VENV_PY, [P.VENV_PY, "-m", "bosun"] + argv)
    P.die("websockets missing and no venv at %s" % P.VENV_PY)


def _bool(text):
    """Parse a truthy/falsy word instead of `bool(<string>)`, which is true for "false"."""
    v = str(text).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    raise argparse.ArgumentTypeError("expected true/false, got %r" % (text,))


def cmd_doctor(a):
    from . import rollout as R
    path = a.rollout
    if not os.path.isfile(path):
        print("doctor: no such file: %s" % path, file=sys.stderr)
        return 2
    key0 = R.source_key(path)          # before the report scan: cleanup must match it
    bad = R.scan_errors(path)
    torn = R.count_torn(path)
    briefs = [(i,) + R.error_brief(rec) for i, rec in bad]
    cleaned = None
    if bad and not a.dry_run:
        try:
            cleaned = R.clean_errors(path, renumber=a.renumber,
                                     expect=(key0, [i for i, _ in bad]))
        except RuntimeError as e:      # source changed mid-cleanup: nothing was written
            print("doctor: %s" % e, file=sys.stderr)
            return 1
    if a.json:                         # HACKING.md: `--json` on everything, one value
        out = {"path": path, "torn": torn,
               "errors": [{"line": i, "timestamp": ts, "type": ptype, "code": code, "message": msg}
                          for i, ts, ptype, code, msg in briefs]}
        if not bad:
            out["clean"] = True
        elif a.dry_run:
            out["dry_run"] = True
        if cleaned:
            out.update({"backup": cleaned[0], "removed": cleaned[1], "kept": cleaned[2],
                        "renumbered": bool(a.renumber)})
        print(_json(out))
        return 0
    if torn:
        print("doctor: %s: torn lines: %d (unparsable, reported not removed)" % (path, torn))
    if not bad:
        print("doctor: %s: no error records" % path)
        return 0
    for i, ts, ptype, code, msg in briefs:
        print("doctor: line %d ts=%s payload=%s code=%s msg=%s" % (i, ts, ptype, code, msg))
    if a.dry_run:
        print("doctor: %d offending record(s), file untouched (--dry-run)" % len(bad))
        return 0
    backup, removed, kept = cleaned
    print("doctor: backed up to %s; removed %d record(s); %d line(s) remain%s"
          % (backup, removed, kept, " (ordinals renumbered)" if a.renumber else ""))
    print("doctor: bounce the runtime before a cleaned rollout is re-read")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="bosun", description=DESCRIPTION)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("threads"); p.add_argument("--limit", type=int, default=15)
    p.add_argument("--snippet", type=int, default=70); p.set_defaults(fn=cmd_threads)
    p = sub.add_parser("turns"); p.add_argument("thread"); p.add_argument("--limit", type=int, default=0)
    p.add_argument("--before", default=None)
    # D1: `type=bool` made every string truthy, so `--inclusive false` meant True and the flag
    # could not turn itself off. It is now a real boolean: bare `--inclusive` turns it on,
    # `--inclusive false` (or 0/no/off) turns it off, and the default is OFF, which is what
    # "--before X" reads as: everything strictly before X.
    p.add_argument("--inclusive", default=False, nargs="?", const=True, type=_bool)
    p.add_argument("--snippet", type=int, default=90); p.set_defaults(fn=cmd_turns)
    p = sub.add_parser("grep"); p.add_argument("pattern"); p.add_argument("--thread")
    p.add_argument("--role"); p.add_argument("--regex", action="store_true")
    p.add_argument("--days", type=int, default=5); p.add_argument("--max-hits", type=int, default=25)
    p.add_argument("--snippet", type=int, default=160)
    p.add_argument("--tools", action="store_true",
                   help="search tool-call records (name + arguments) instead of message text; "
                        "the JSON then carries by_tool, a count of every match per tool name")
    p.set_defaults(fn=cmd_grep)
    p = sub.add_parser("tail"); p.add_argument("thread"); p.add_argument("-n", type=int, default=2)
    p.add_argument("--bytes", type=int, default=900)
    p.add_argument("--json-file", metavar="PATH")
    p.set_defaults(fn=cmd_tail)
    for name, role in (("last-user", "user"), ("last-agent", "agent")):
        p = sub.add_parser(name, help="the newest %s message, end-capped" %
                           ("human" if role == "user" else "answer"))
        p.add_argument("thread")
        p.add_argument("--bytes", type=int, default=P.DEFAULT_MAX_BYTES,
                       help="cap, counted from the END so the newest text survives (default %d)"
                            % P.DEFAULT_MAX_BYTES)
        p.set_defaults(fn=cmd_last, role=role)
    p = sub.add_parser("stats"); p.add_argument("thread"); p.set_defaults(fn=cmd_stats)
    p = sub.add_parser("doctor", help="scan a rollout for error records, back it up, remove them — stop the runtime first: a writer holding the file open defeats even the guards"); p.add_argument("rollout"); p.add_argument("--dry-run", action="store_true"); p.add_argument("--renumber", action="store_true", help="renumber surviving ordinals 0..N-1 (contiguous = the shape the runtime provably resumed from)"); p.set_defaults(fn=cmd_doctor)
    return ap


def main():
    argv = sys.argv[1:]
    if argv and argv[0] in LIVE:
        _reexec_for_websockets(argv)
        _live_main(argv)
    a = build_parser().parse_args(argv)
    sys.exit(a.fn(a) or 0)
