# SPDX-License-Identifier: CC-BY-SA-4.0
"""Parser, rendering and exit codes for the file-based log commands."""
import argparse
import json
import os
from pathlib import Path
import sys

from .. import protocol as P
from .. import rollout as R
from . import home, skills, store
from .search import current_ref, search


def _positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def _note_now_context():
    """(thread, turn) for the end-of-turn note key -- looked up, not hunted (Andre
    25.12 night). The harness sets CODEX_THREAD_ID (measured 26.12); when present it
    wins and the turn is that thread's last recorded turn boundary -- current_ref's
    rule, valid even before the first answer. Without it: the newest rollout under
    the sessions root (rollout_files sorts by mtime, newest first) -- during your
    own turn that is your thread. Dies honestly: nothing recorded -> EXIT_ERROR,
    no turn boundary -> EXIT_NOMATCH."""
    files = R.rollout_files(root=P.sessions_root())  # newest first by mtime
    thread = os.environ.get("CODEX_THREAD_ID") or ""

    def turn_of(path):
        turn = None
        for _, row in R.iter_records(path):
            if isinstance(row, dict) and row.get("type") == P.R_TURN_CONTEXT:
                item = row.get("payload")
                if isinstance(item, dict) and item.get("turn_id"):
                    turn = str(item["turn_id"])
        return turn

    if thread:
        mine = [f for f in files if R.thread_id_of(Path(f).name) == thread]
        if not mine:
            P.die("no rollout recorded for CODEX_THREAD_ID %s" % thread, P.EXIT_ERROR)
        turn = turn_of(mine[0])
        if not turn:
            P.die("thread %s has no turn boundary yet" % thread, P.EXIT_NOMATCH)
        return thread, turn
    if not files:
        P.die("no rollout under %s" % P.sessions_root(), P.EXIT_ERROR)
    turn = turn_of(files[0])
    if not turn:
        P.die("rollout %s has no turn boundary" % Path(files[0]).name, P.EXIT_NOMATCH)
    return R.thread_id_of(Path(files[0]).name), turn


def add_commands(sub):
    p = sub.add_parser("search", help="one lexical match, metadata first, then all rollout dates")
    p.add_argument("query")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--full", action="store_true", help="include tool calls, output and reasoning")
    group.add_argument("--user", dest="role", action="store_const", const="user")
    group.add_argument("--agent", dest="role", action="store_const", const="assistant")
    p.set_defaults(fn=run)
    p = sub.add_parser("log", help="manage topics, referenced notes, skills and the optional vector index")
    p.set_defaults(fn=run)
    log = p.add_subparsers(dest="area", required=True)

    p = log.add_parser("topics", help="list 25 slots or replace a topic")
    topics = p.add_subparsers(dest="action")
    p = topics.add_parser("set")
    p.add_argument("topic", metavar="IDX|NAME")
    p.add_argument("file", nargs="?", default="-", help="Markdown file or - (stdin)")
    p.add_argument("--name", help="name an empty numbered slot")
    p.add_argument("--ref", help="rollout address, file or commit")
    for action in ("sections", "section", "subject"):
        p = (log if action == "subject" else topics).add_parser(action)
        p.add_argument("topic", metavar="IDX|NAME")
        if action == "section":
            p.add_argument("subject")
        elif action == "subject":
            p.add_argument("subject", nargs="?")
            p.add_argument("--list", action="store_true")
        p.add_argument("--limit", type=_positive, help="headings to list or characters to read")

    notes = log.add_parser("note", help="keyed observations").add_subparsers(dest="action", required=True)
    p = notes.add_parser("set")
    p.add_argument("key")
    p.add_argument("text")
    p.add_argument("--ref", help="rollout address, file or commit (default BOSUN_LOG_REF)")
    p = notes.add_parser("now", help="file a note for the in-flight turn (thread/turn resolved, no hunting)")
    p.add_argument("text")
    p.add_argument("--ref", help="rollout address, file or commit (default: the resolved turn boundary)")
    notes.add_parser("rm").add_argument("key")
    notes.add_parser("list").add_argument("--limit", type=_positive)

    p = log.add_parser("skills", help="get, find, set or unlink a standard SKILL.md",
                       usage="bosun log skills [NAME | get NAME | query QUERY | set NAME FILE | del NAME]")
    p.add_argument("args", nargs="*")

    p = log.add_parser("markdown", help="export one rollout turn as Markdown")
    p.add_argument("thread")
    p.add_argument("turn", nargs="?", help="turn id (prefix ok); default: the thread's newest turn")
    p.add_argument("-o", "--out", metavar="PATH", help="write the document here instead of stdout")
    p.set_defaults(fn=run)

    p = log.add_parser("vector", help="explicit local embedding and pgvector experiment")
    p.add_argument("--test", action="store_true", help="force the isolated test database")
    actions = p.add_subparsers(dest="action", required=True)
    index = actions.add_parser("index", help="upsert a rollout turn, optionally with a keyed note")
    index.add_argument("thread")
    index.add_argument("turn")
    index.add_argument("--note", metavar="KEY")
    lookup = actions.add_parser("search")
    lookup.add_argument("query")
    lookup.add_argument("-k", type=_positive, default=5)
    probe = actions.add_parser("probe", help="--test only: upsert and find a single logbook line")
    probe.add_argument("logbook", type=Path)
    probe.add_argument("--line", type=_positive, default=1)
    for p in (index, lookup, probe):
        p.add_argument("--test", action="store_true", default=argparse.SUPPRESS)


def _input(path):
    return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")


def _dispatch(a):
    if a.cmd == "search":
        return search(a.query, full=a.full, role=a.role)
    if a.area == "skills":
        args = a.args
        if args[:1] == ["get"] and len(args) == 2:
            args = args[1:]  # explicit verb alias for the bare-NAME get (Andre 27.12 phrasing)
        if args[:1] == ["query"] and len(args) == 2:
            return skills.listing(args[1])
        if args[:1] == ["set"] and len(args) == 3:
            return skills.change(args[1], _input(args[2]))
        if args[:1] == ["del"] and len(args) == 2:
            return skills.change(a.args[1])
        if not args:
            return skills.listing("")
        if len(args) == 1 and args[0] not in ("query", "set", "del"):
            row = skills.get(args[0])
            if row is None:
                P.die("no skill %s" % args[0], P.EXIT_NOMATCH)
            if getattr(a, "json", False):
                print(json.dumps(row))
            else:
                sys.stdout.write(row["text"])
            a.skills_get = True  # exact bytes on stdout, like the markdown export
            return None
        raise ValueError("use skills [NAME | get NAME | query QUERY | set NAME FILE | del NAME]")
    if a.area == "vector":
        from . import vector
        if a.action == "probe":
            if not a.test:
                raise ValueError("probe requires --test")
            return vector.probe(a.logbook, a.line)
        if a.action == "search":
            return vector.search(a.query, a.k, test=a.test)
        return vector.index_turn(a.thread, a.turn, note=a.note, test=a.test)
    if a.area == "markdown":
        from . import markdown
        doc = markdown.export(a.thread, a.turn)
        if a.out and a.out != "-":
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(doc)
            print("%s  %d bytes" % (a.out, len(doc.encode("utf-8"))))
        else:
            sys.stdout.write(doc)
        return None

    root = home() / "bosun"
    if a.area == "note" and a.action == "rm":
        return store.set_note(a.key)
    if a.area == "note" and a.action == "now":
        thread, turn = _note_now_context()
        ref = a.ref or os.environ.get("BOSUN_LOG_REF") or current_ref(thread)
        return store.set_note("%s-%s" % (thread, turn), a.text, ref)
    if a.area != "subject" and a.action == "set":
        ref = a.ref or os.environ.get("BOSUN_LOG_REF")
        if not ref and os.environ.get("CODEX_THREAD_ID"):
            ref = current_ref(os.environ["CODEX_THREAD_ID"])
        if a.area == "note":
            return store.set_note(a.key, a.text, ref)
        return store.set_topic(a.topic, _input(a.file), name=a.name, ref=ref)
    with store.locked(root):
        if a.area == "note":
            return store.notes(root)[:a.limit]
        if a.area == "topics" and not a.action:
            return store.topics(root)
        if a.area == "subject" and bool(a.subject) == a.list:
            raise ValueError("give a subject or --list")
        return store.read_topic(root, a.topic, getattr(a, "subject", None), a.limit)


def _line(row):
    if isinstance(row, str):
        return row
    if "distance" in row:
        return f"{row['distance']:.5f}  {row['source_id']}  {P.cap(row['body'], 320)}"
    if "removed" in row:
        return "removed " + row["removed"]
    if "slot" in row:
        return f"{row['slot']:2}. {row['name'] or '-'}"
    if "subject" in row:
        if "text" in row:
            return row["text"] + ("…" if row["truncated"] else "")
        return f"{row['subject']}[{row['length']}]"
    if "key" in row:
        return f"{row['born']} {row['key']} ({row['ref']}) {row['text']}"
    if "name" in row:
        return f"{row['name']}  {row.get('description', '')}  {row['ref']}"
    return json.dumps(row, ensure_ascii=False)


def run(a):
    try:
        result = _dispatch(a)
    except (OSError, ValueError, RuntimeError) as e:
        P.die(" ".join(str(e).splitlines()))
    if getattr(a, "area", None) == "markdown" or getattr(a, "skills_get", False):
        return P.EXIT_OK  # the command already wrote the document itself
    hit = result["hit"] if a.cmd == "search" else result
    if a.json:
        print(json.dumps(result))
    elif a.cmd == "search":
        if hit:
            label = hit.get("key") or hit.get("name") or hit.get("role")
            if "subject" in hit:
                label += " / " + hit["subject"]
            if hit["source"] == "rollout":
                label += f" {hit['thread']}/{hit['turn']} #{hit['ordinal']}"
            print(f"{hit['source']} {label} ({hit['ref']}) {hit['snippet']}")
        info = result["excluded"]
        print(f"-- {info['other_matches']} other matches, skipped {', '.join(info['skipped']) or 'none'}")
        print(result["hint"])
    elif result:
        for row in result if isinstance(result, list) else [result]:
            print(_line(row))
    return P.EXIT_OK if hit else P.EXIT_NOMATCH
