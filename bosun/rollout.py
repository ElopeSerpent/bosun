"""rollout — the file face: read the rollout JSONL, return data, print nothing.

Everything here is deterministic given a file, which is what makes it testable offline
(tests/fixtures). Rendering and exit codes live in `cli.py`.

Behaviour is a port of the single-file v0 (git b426408), not a redesign: the defects are
characterised in tests and listed in docs/PROTOCOL.md#known-defects rather than silently fixed,
because a golden test cannot pin a moving target and a moved target cannot be reviewed.
"""
import datetime
import glob
import json
import os
import re
import shutil
import stat
import tempfile
import time

from . import protocol as P

GLOB = ("*", "*", "*", "rollout-*.jsonl")
_UUID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


def rollout_files(root=None):
    """All rollouts, newest first by mtime."""
    return sorted(glob.glob(os.path.join(root or P.sessions_root(), *GLOB)),
                  key=os.path.getmtime, reverse=True)


def rollout_path(tid, root=None):
    hits = sorted(glob.glob(os.path.join(root or P.sessions_root(), *GLOB[:3],
                                         "rollout-*%s*.jsonl" % tid)))
    if not hits:
        P.die("no rollout for thread %s" % tid, P.EXIT_ERROR)
    return hits[-1]


def thread_id_of(path):
    """`path` may be a str or any os.PathLike; the rest of the module is glob/open-based and takes
    both, so taking both here too (callers in tests and in `support/` hand pathlib paths around)."""
    m = _UUID.search(os.fspath(path))
    return m.group(1) if m else os.path.basename(path)


def iter_records(path, *, strict=False):
    """(ordinal, record) for every parseable line. Unreadable file -> nothing, no crash:
    another uid's rollout is not my error. Use strict=True before read-modify-write."""
    try:
        fh = open(path, encoding="utf-8", errors="strict" if strict else "replace")
    except OSError:
        if strict:
            raise
        return
    with fh:
        for ordinal, line in enumerate(fh):
            try:
                yield ordinal, json.loads(line)
            except ValueError:
                if strict:
                    raise
                continue


def text_of(payload):
    """Text of a record payload: a bare message, or an item wrapped in an event."""
    if isinstance(payload.get("item"), dict):
        payload = payload["item"]
    t = payload.get("text")
    if isinstance(t, str):
        return t
    out = []
    for c in payload.get("content") or []:
        if isinstance(c, dict) and isinstance(c.get("text"), str):
            out.append(c["text"])
    return "\n".join(out)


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


def harness_only(payload):
    """True when a message's metadata says the harness wrote EVERY content part
    (the provenance rule log.search applies to user records and the markdown
    export applies to conversation messages: harness-composed context, not
    conversation). Mixed or absent provenance -> False."""
    meta = payload.get("internal_chat_message_metadata_passthrough")
    kinds = meta.get("content_item_metadata") if isinstance(meta, dict) else None
    if not isinstance(kinds, list) or not kinds:
        return False
    origins = [k.get("provenance") for k in kinds if isinstance(k, dict)]
    origins = [o for o in origins if isinstance(o, dict)]
    return bool(origins) and all(o.get("type") == "harness" for o in origins)


def injected(text):
    """A `role=user` record the harness wrote. Measured 16.12 over the 40 newest rollouts: the
    `AGENTS.md` floor, bare `<environment_context>`, `<turn_aborted>`, `<hook_prompt …>` and the
    world-state `additional_context` keys all arrive as `role=user` records, and after a manual
    `/compact` the low-context warning is what a naive "newest user message" answers with.
    `role=developer` is excluded by the caller and needs no rule here."""
    s = text.strip()
    return (not s or bool(_FLOOR.match(s)) or bool(_WARNING.match(s)) or _blocks_only(s))


def role_of(payload):
    return str(payload.get("role") or payload.get("type") or "").lower()


def _require_context(ok, reason):
    if not ok:
        raise ValueError(reason)


def _context_entry(key, item):
    if item["type"] == "function_call_output":
        name = item.get("name")
        _require_context(item.get("namespace") == "agent" and isinstance(item.get("output"), str),
                         f"unsupported context output for {key}")
        entry = dict(kind="untrusted", value=item["output"])
        derived = "".join(ch for ch in key.replace(" ", "_")
                          if ch.isascii() and (ch.isalnum() or ch == "_"))[:128] or "untrusted_content"
        if name and name != derived:
            entry["name"] = name
        return entry
    _require_context(item["type"] == "message" and item["role"] in ("developer", "user")
                     and len(item["content"]) == 1, f"unsupported context message for {key}")
    trusted = item["role"] == "developer"
    tag = key if trusted else "external_" + key
    text = text_of(item)
    start, end = f"<{tag}>", f"</{tag}>"
    _require_context(text.startswith(start) and text.endswith(end), f"incomplete context for {key}")
    return dict(kind="application" if trusted else "untrusted", value=text[len(start):-len(end)])


def additional_context(path):
    """Resolve the current source map using world-state merge patches and item IDs.

    Old response items can outlive a removed key. Older servers without an
    index can only provide historical evidence, never a safe merge base.
    """
    refs, items = {}, {}
    indexed = False
    for _, row in iter_records(path, strict=True):
        payload = row.get("payload") or {}
        if row["type"] == P.R_WORLD_STATE:
            state = payload["state"]
            if payload["full"]:
                refs.clear()
            if "additional_context" in state:
                indexed = True
                patch = state["additional_context"]
                if patch is None:
                    refs.clear()
                else:
                    for key, ref in patch.items():
                        if ref is None:
                            refs.pop(key, None)
                        else:
                            refs[key] = ref
        elif row["type"] == P.R_COMPACTED:
            # A checkpoint may contain the only copy of a carried item.
            history = payload.get("replacement_history") or []
            metadata = payload.get("replacement_history_metadata") or []
            carried = {}
            for n, item in enumerate(history):
                meta = metadata[n] if n < len(metadata) else None
                if item.get("id") and (item["id"] in items or _context_candidate(item, meta)):
                    carried[item["id"]] = item
            items = carried
        elif row["type"] == P.R_RESPONSE_ITEM and _context_candidate(payload, row.get("metadata")):
            items[payload["id"]] = payload
    if not indexed and items:
        return dict(additionalContext=None, additional_context=None, historical_items=list(items.values()))
    active = {}
    for key, (_, item_id) in refs.items():
        _require_context(item_id in items, f"missing context item {item_id} for {key}")
        active[key] = items[item_id]
    return dict(additionalContext={key: _context_entry(key, item) for key, item in active.items()},
                additional_context=refs, response_items=active)


def _context_candidate(item, metadata=None):
    if (metadata or {}).get("additional_context_tool_output"):
        return True
    meta = item.get("internal_chat_message_metadata_passthrough") or {}
    return any(str(k).startswith("additional_content.") for k in meta.get("content_item_kinds") or [])


def turn_index(path):
    """Turns as ordinal ranges between `turn_context` records.

    Attribution is positional: everything after a `turn_context` belongs to that turn. Measured
    on a live rollout -- see docs/PROTOCOL.md#turn-attribution for why `token_usage_record` also
    carries `turn_id` and what that will let us do instead.
    """
    turns, cur = [], None
    for ordinal, d in iter_records(path):
        pl = d.get("payload") or {}
        t = d.get("type")
        if t == P.R_TURN_CONTEXT:
            cur = {"turn_id": pl.get("turn_id"), "first_ordinal": ordinal, "last_ordinal": ordinal,
                   "cwd": pl.get("cwd"), "model": pl.get("model"),
                   "tool_calls": 0, "agent_msgs": 0, "user_prompt": "", "input_tokens": 0}
            turns.append(cur)
            continue
        if cur is None:
            continue
        cur["last_ordinal"] = ordinal
        pt = pl.get("type")
        if pt in P.TOOL_CALL_ITEMS:
            cur["tool_calls"] += 1
        elif pt == "message":
            role = pl.get("role")
            if role == "user" and not cur["user_prompt"]:
                cur["user_prompt"] = text_of(pl)
            elif role in (None, "assistant"):
                cur["agent_msgs"] += 1
        elif t == P.R_TOKEN_USAGE:
            u = (pl.get("usage") or {}).get("input_tokens")
            if u:
                cur["input_tokens"] = u
    return turns


def scan_thread(path, snippet=70):
    """One row of `threads`: counts a rollover-aware reader wants without opening the file twice.

    `first_prompt` is what the human typed. A real rollout writes its harness blocks as `role=user`
    **before** the prompt (`environment_context`, the `AGENTS.md` floor), so the first such record is
    markup, not a question -- D9. Attribution follows `turn_index`: only a user message that comes
    **after** the first `turn_context` counts. Measured on 12.12 rollouts, that is the human prompt in
    every file that has a turn (01a267bc ordinal 10, 01a2689c ordinal 10). A file with no
    `turn_context` at all, or with no user message after it (a rolled window carries the floor and
    nothing else), falls back to the first user message: a column that is never blank beats a correct
    blank.
    """
    turns = tools = rollovers = 0
    last_tokens = 0
    first = ""       # first user message after the first `turn_context`
    first_any = ""   # first user message anywhere -- the fallback
    for _, d in iter_records(path):
        t, pl = d.get("type"), d.get("payload") or {}
        if t == P.R_TOKEN_USAGE:
            last_tokens = ((pl.get("usage") or {}).get("input_tokens") or 0)
        elif t == P.R_TURN_CONTEXT:
            turns += 1
        elif t == P.R_COMPACTED:
            rollovers += 1
        elif pl.get("type") in P.TOOL_CALL_ITEMS:
            tools += 1
        elif pl.get("type") == "message" and pl.get("role") == "user":
            txt = text_of(pl)
            if not first_any:
                first_any = txt
            if not first and turns:
                first = txt
    first = first or first_any
    return {"thread": thread_id_of(path),
            "mtime": time.strftime("%m-%d %H:%M", time.localtime(os.path.getmtime(path))),
            "turns": turns, "tool_calls": tools, "rolls": rollovers,
            "last_input_tokens": last_tokens, "first_prompt": P.cap(first, snippet)}


def scan_threads(limit=15, snippet=70, root=None):
    return [scan_thread(p, snippet) for p in rollout_files(root)[:limit]]


_DATE_IN_NAME = re.compile(r"rollout-(\d{4})-(\d{2})-(\d{2})T")


def session_date(path):
    """The date a rollout belongs to: from its filename, falling back to its mtime.

    The filename wins because these files get copied — a restored or archived rollout keeps its
    session date in the name, while its mtime becomes the minute it was copied.
    """
    name = os.path.basename(os.fspath(path))
    m = _DATE_IN_NAME.search(name)
    if m:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return datetime.date.fromtimestamp(os.path.getmtime(os.fspath(path)))


def grep_files(thread=None, days=5, root=None, today=None):
    """Which files a grep walks.

    `days` is a window over the session date (D3, fixed 2026-12-12): the default covers the last
    five days counting back from today, and `--days 0` means no window at all. v0 used the same
    argument as a file-count switch — non-zero meant *everything*, zero meant *the newest 40* — so
    `--days 1` and `--days 999` answered the same question and `--days 0` threw away results.
    `today` is a seam for tests, not a knob for callers.
    """
    if thread:
        return [rollout_path(thread, root)]
    files = rollout_files(root)
    if not days or days <= 0:
        return files
    ref = today or datetime.date.today()
    first = ref - datetime.timedelta(days=days - 1)      # --days 1 is today alone
    return [p for p in files if first <= session_date(p) <= ref]


def grep(pattern, regex=False, role=None, files=None, max_hits=25, snippet=160, tools=False):
    """Message text by default (`response_item`/`payload.type == "message"`), not `item_completed`
    AgentMessage/UserMessage -- see docs/PROTOCOL.md#two-vocabularies-one-file.

    With `tools=True` the search moves to tool-call records (`payload.type in TOOL_CALL_ITEMS`),
    matched against `name + " " + arguments` -- the command text, where file paths and documents
    are actually named -- and every match is counted into `by_tool`, so a caller can ask "how many
    tool calls ever touched X" (the statistic `stats` gives for one thread) from one scan. Returns
    `(total, hits, by_tool)`; `by_tool` is `{}` in message mode. Hit key order is load-bearing:
    the message-mode golden is a byte comparison, so `role` keeps its old slot."""
    pat = re.compile(pattern if regex else re.escape(pattern), re.I)
    hits, total, by_tool = [], 0, {}
    for p in files or []:
        # D4 (fixed 2026-12-12): this used to be the filename minus `rollout-`, chopped at 46 —
        # a name, not an id, and a different answer from the one `threads` and `stats` give for
        # the same file. `thread_id_of` is the one rule for what a thread id is.
        tid = thread_id_of(p)
        for ordinal, d in iter_records(p):
            pl = d.get("payload") or {}
            if tools:
                if pl.get("type") not in P.TOOL_CALL_ITEMS:
                    continue
                name = pl.get("name") or "custom"
                args = pl.get("arguments")
                if args is None:
                    args = pl.get("input")
                if not isinstance(args, str):
                    args = json.dumps(args) if args is not None else ""
                blob = name + " " + args
                turn = ((pl.get("internal_chat_message_metadata_passthrough") or {}).get("turn_id")
                        or pl.get("turn_id"))
            else:
                if pl.get("type") != "message":
                    continue
                r = role_of(pl)
                if role and role != r:
                    continue
                name, blob, turn = r, text_of(pl), pl.get("turn_id")
            m = pat.search(blob)
            if not m:
                continue
            total += 1
            if tools:
                by_tool[name] = by_tool.get(name, 0) + 1
            if len(hits) < max_hits:
                s = max(0, m.start() - 40)
                who = "tool" if tools else "role"
                hits.append({"thread": tid, "ordinal": ordinal, "turn_id": turn,
                             who: name, "at": d.get("timestamp", "")[11:16],
                             "snippet": P.cap(blob[s:], snippet)})
    return total, hits, by_tool


def stats(tid, path=None):
    path = path or rollout_path(tid)
    reqs, tokens, tools, rolls, first_ts, last_ts = 0, [], {}, 0, None, None
    for _, d in iter_records(path):
        t, pl = d.get("type"), d.get("payload") or {}
        if d.get("timestamp"):
            first_ts = first_ts or d["timestamp"]
            last_ts = d["timestamp"]
        if t == P.R_TOKEN_USAGE:
            u = pl.get("usage") or {}
            if u.get("input_tokens"):
                tokens.append(u["input_tokens"])
            reqs += 1
        elif t == P.R_COMPACTED:
            rolls += 1
        elif pl.get("type") in P.TOOL_CALL_ITEMS:
            nm = pl.get("name") or "custom"
            tools[nm] = tools.get(nm, 0) + 1
    return {"thread": tid, "requests": reqs, "rollovers": rolls,
            "first_request_tokens": tokens[0] if tokens else 0,
            "peak_request_tokens": max(tokens) if tokens else 0,
            "last_request_tokens": tokens[-1] if tokens else 0,
            "tool_calls": sum(tools.values()), "by_tool": tools,
            "span": [first_ts, last_ts]}


def _iter_lines(path):
    """(lineno, raw_bytes) — the ONE line shape scanning, counting and removal share:
    binary, split on LF only. Text mode's universal newlines also split a lone CR, so
    a scan in text mode and a removal in binary mode disagree about which line number
    holds what, and cleanup can delete the record next door (review 22.12 round 2)."""
    with open(path, "rb") as fh:
        for i, raw in enumerate(fh, 1):
            yield i, raw


def scan_errors(path):
    """(lineno, record) for every JSONL record whose payload carries a real `error`.

    The shape that motivated this (a rollout from 21.12): event_msg / task_complete with
    last_agent_message null and payload.error = {"message": "<nested JSON with code 400>",
    "codex_error_info": ...} — a turn that died mid-flight, recorded, poisoning every
    window that reads the file afterwards.

    Review 22.12 (cgpt, PR #1): the `error` value must be truthy — a producer that
    serialises an absent optional error as `"error": null` is not an offender and must
    not be deleted. Records that parse to a JSON scalar (not an object) are skipped,
    not crashes. Lines that do not decode strictly are skipped too: they are torn,
    reported by count_torn, and never removable (round 2 — replacement-decoding could
    turn an invalid-UTF-8 line into parseable JSON and doctor would delete it).
    """
    out = []
    for i, raw in _iter_lines(path):
        s = raw.strip(b" \t\r\n")              # JSON whitespace only: \x0b is data, not
        if not s:                               # padding (round 4) — such a line is torn
            continue
        try:
            text = s.decode("utf-8")            # strict: invalid UTF-8 is torn, not data
        except UnicodeDecodeError:
            continue
        try:
            rec = _strict_json(text)
        except (ValueError, RecursionError):    # deep nesting: unprocessable, not fatal
            continue
        if not isinstance(rec, dict):
            continue
        pl = rec.get("payload")
        if isinstance(pl, dict) and pl.get("error"):
            out.append((i, rec))
    return out


def error_brief(rec):
    """(timestamp, payload_type, code, message) for reporting; never raises, whatever
    shape the record or its error field has (review 22.12: scalar records, string
    errors, null or non-object nested JSON fall back to a printable raw message)."""
    pl = rec.get("payload") if isinstance(rec, dict) else None
    if not isinstance(pl, dict):
        pl = {}
    err = pl.get("error")
    raw = err.get("message", "") if isinstance(err, dict) else err
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raw = json.dumps(raw, ensure_ascii=False, default=repr)
    code, msg = "", ""
    try:
        inner = json.loads(raw)
    except (ValueError, RecursionError):
        inner = None
    if isinstance(inner, dict) and isinstance(inner.get("error"), dict):
        inner_err = inner["error"]
        code, msg = str(inner_err.get("code", "")), str(inner_err.get("message", ""))
    else:
        msg = raw
    ts = rec.get("timestamp", "") if isinstance(rec, dict) else ""
    # printable before anything is modified: a lone surrogate (\ud800 is a legal JSON
    # escape) in ANY rendered field would raise UnicodeEncodeError on print AFTER the
    # cleanup ran and the backup path would go unreported (review 22.12 rounds 4-5)
    def _printable(v):
        if not isinstance(v, str):
            return v
        return v.encode("utf-8", "backslashreplace").decode("utf-8")
    return _printable(ts), _printable(pl.get("type", "")), _printable(code), _printable(msg[:120])


def count_torn(path):
    """Lines that are not valid JSON — torn writes, invalid UTF-8 and non-JSON
    constants (NaN/Infinity) included. Reported, never removed. Round 2: the decode is
    strict, so a line with a raw 0xff inside it counts as torn instead of silently
    parsing through replacement characters. Round 3: same for NaN constants."""
    n = 0
    for _i, raw in _iter_lines(path):
        s = raw.strip(b" \t\r\n")              # JSON whitespace only (round 4)
        if not s:
            continue
        try:
            _strict_json(s.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            n += 1                              # torn: unparsable, undecodable, too deep
    return n


def _st_key(st):
    """Change-detection key: content length, mtime, AND identity (dev, inode, ctime) —
    size+mtime alone miss a same-length replacement installed by rename after a
    copy2 (review 22.12 round 4); the inode changes, the key must too."""
    return (st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino, st.st_ctime_ns)


def source_key(path):
    """The change-detection key of a rollout: (size, mtime_ns). Capture before the
    report scan, hand it to clean_errors as `expect` — cleanup must then refuse a
    source that changed since the records were reported (review 22.12 round 3: an
    error appended between scan and cleanup would otherwise be removed unreported)."""
    return _st_key(os.stat(path))


def _reject_constant(name):
    raise ValueError("non-JSON constant: %s" % name)


def _strict_json(text):
    """json.loads that rejects NaN/Infinity/-Infinity: Python-legal, JSON-illegal.
    A line carrying them is torn — reported and preserved, never removed or
    rewritten (review 22.12 round 3). Measured 22.12 over 64k real rollout lines:
    zero genuine constant lines, so strictness costs nothing on live data."""
    return json.loads(text, parse_constant=_reject_constant)


def _refuse_if_changed(path, st0, note):
    if _st_key(os.stat(path)) != _st_key(st0):
        raise RuntimeError("rollout changed while doctor worked (%s) — bounce the "
                           "runtime and rerun" % note)


def _chown_or_die(p, st0, what):
    """Keep a cleaned/backup rollout owned by the account that owns it: mode bits
    alone let a different account's doctor install a replacement the runtime can no
    longer reopen (review 22.12 round 3). Same-uid and root succeed; anything else
    aborts before replace rather than handing the runtime a locked file."""
    try:
        os.chown(p, st0.st_uid, st0.st_gid)
    except OSError as e:
        raise RuntimeError("cannot keep %s owned by uid %d gid %d (%s) — run doctor as "
                           "the rollout's owner or as root" % (what, st0.st_uid, st0.st_gid, e))


def _make_backup(path, st0):
    """Exclusive backup for the pre-cleanup state. O_CREAT|O_EXCL so a same-second
    cleanup cannot overwrite the previous backup, created 0600 so a private rollout's
    copy is never world-readable mid-copy (shutil.copy2 copies first and chmods after
    — a 0600 file had a 0644 window), then mode+mtime set to the source's
    (review 22.12 round 2)."""
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    base = str(path) + ".bkp-" + stamp
    for n in range(100):
        cand = base if n == 0 else "%s-%d" % (base, n)
        try:
            fd = os.open(cand, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "wb") as dst, open(path, "rb") as src:
                shutil.copyfileobj(src, dst)
            # ownership first, mode after: a 0640 source must not sit at its group
            # mode under the wrong group while chown is still pending, and a failed
            # copy (ENOSPC) must not leave a half backup under a normal .bkp- name
            # (review 22.12 round 5)
            _chown_or_die(cand, st0, "the backup")
            os.chmod(cand, stat.S_IMODE(st0.st_mode))
            os.utime(cand, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        except BaseException:
            try:
                os.unlink(cand)
            except OSError:
                pass
            raise
        return cand
    raise RuntimeError("cannot create a unique backup for %s" % path)


_ORD_KEY = re.compile(rb'"ordinal"\s*:')
_ORD_VAL = re.compile(rb'(\s*:\s*)(-?(?:0|[1-9]\d*|\d*\.\d+)(?:[eE][+-]?\d+)?)(?=\s*[,}])')


def _ordinal_span(raw):
    """(start, end) of the COMPLETE numeric token belonging to the top-level "ordinal"
    key, or None. Depth-aware on purpose (review 22.12 round 4): a flat regex cannot
    tell a top-level key from a nested one — `"payload":{"ordinal":123}` was fair game
    for it — and it half-matched `7.5` to `0.5`. This walks the line with string and
    escape awareness, accepts a key only at depth 1, and rejects the whole line (None)
    when the value is not one complete number token: null, nested-only, or ambiguous
    all pass through untouched."""
    depth = 0
    in_str = False
    esc = False
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if in_str:
            if esc:
                esc = False
            elif c == 0x5c:
                esc = True
            elif c == 0x22:
                in_str = False
        elif c == 0x22:
            if _ORD_KEY.match(raw, i):
                if depth == 1:
                    m = _ORD_VAL.match(raw, i + 9)
                    return (m.start(2), m.end(2)) if m else None
                # a nested "ordinal" is payload data: skip its string and keep
                # looking for the top-level key — member order must not decide
                # whether renumbering works (review 22.12 round 5)
            in_str = True
        elif c in b"{[":
            depth += 1
        elif c in b"}]":
            depth -= 1
        i += 1
    return None


def _replace_ordinal(raw, new_n):
    """Replace the ordinal token in the raw line, every other byte as written. Full
    re-serialization through Python can turn 1e400 into Infinity and round
    high-precision decimals (review 22.12 round 3); surgery cannot, and the span
    lookup is structural, not pattern-luck (round 4). None = pass the line through."""
    span = _ordinal_span(raw)
    if span is None:
        return None
    return raw[:span[0]] + str(new_n).encode() + raw[span[1]:]


def clean_errors(path, renumber=False, expect=None):
    """Back the file up, then remove the offending records from it. (backup, removed, kept)

    renumber=True renumbers the surviving records' `ordinal` to 0..N-1, leaving a contiguous
    sequence — the shape the 21.12 medal rollout was left in by a manual cleanup that the
    runtime then resumed from for hours without complaint. Deletion alone leaves a gap in
    the ordinal sequence; contiguity is the only resume-safety claim we can evidence. The
    counter advances only when an ordinal is actually assigned: blank, torn and
    ordinal-less lines pass through and consume no number.

    Review 22.12 (cgpt, PR #1) and its round 2, the guarantees:
    - one line shape everywhere (_iter_lines: binary, LF-split), so scan and removal
      cannot disagree about what line number N is;
    - surviving lines are raw bytes end to end: a torn line doctor promises to keep is
      never mutated (no errors="replace" round-trip, no U+FFFD), and invalid UTF-8 is
      torn, never removable;
    - the replacement carries the original file's permissions (a 0600 rollout does not
      become 0644 under a 022 umask);
    - the staging file is unique (mkstemp, O_EXCL, 0600) and removed on failure — a
      predictable .doctor-tmp could be truncated or shared by two concurrent doctors;
    - the source is revalidated twice (before staging and again immediately before
      os.replace): a runtime appending mid-cleanup aborts the cleanup instead of having
      its records silently replaced away. Stopping the writer stays the contract — the
      gates shrink the window, they do not close the last instant, and a runtime holding
      an open fd writes to the replaced inode even when both gates pass; the command
      help and the README carry the precondition, not just the post-cleanup advice;
    - a symlink path cleans its TARGET, never the link itself (os.replace would
      otherwise sever the link and report success);
    - `expect` (from source_key + a scan_errors pass) ties the cleanup to the records
      that were actually reported — a source that changed since then aborts instead
      of silently removing an unreported append;
    - renumbering edits only the ordinal token, so unrelated payload bytes (numbers
      included) survive as written, and both the replacement and the backup keep the
      source's uid/gid where permitted, aborting before replace otherwise.
    """
    path = os.path.realpath(path)
    st0 = os.stat(path)
    bad = scan_errors(path)
    if expect is not None:
        exp_key, exp_bad = expect
        if _st_key(st0) != exp_key or {i for i, _ in bad} != set(exp_bad):
            raise RuntimeError("rollout changed since the doctor scan — bounce the "
                               "runtime and rerun")
    if not bad:
        return None, 0, sum(1 for _ in _iter_lines(path))
    badlines = {i for i, _ in bad}
    kept = [raw for i, raw in _iter_lines(path) if i not in badlines]
    if renumber:
        out = []
        n = 0
        for raw in kept:
            try:
                rec = _strict_json(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                out.append(raw)
                continue
            if isinstance(rec, dict) and "ordinal" in rec:
                replaced = _replace_ordinal(raw, n)
                if replaced is None:
                    out.append(raw)          # ambiguous: preserved as written
                    continue
                n += 1
                out.append(replaced)
            else:
                out.append(raw)
        kept = out
    _refuse_if_changed(path, st0, "before staging: no backup taken, file untouched")
    backup = _make_backup(path, st0)
    fd, tmp = tempfile.mkstemp(prefix=".doctor-", suffix=".tmp",
                               dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "wb") as dst:
            dst.writelines(kept)
        # ownership first, mode after (round 5): the staging file is created 0600
        # and must not pick up the source's group mode under the wrong group
        _chown_or_die(tmp, st0, "the replacement")
        os.chmod(tmp, stat.S_IMODE(st0.st_mode))
        # second gate: the source must still be what it was when staged; an append
        # during backup/staging aborts here, before os.replace can lose it
        if _st_key(os.stat(path)) != _st_key(st0):
            os.unlink(tmp)
            raise RuntimeError("rollout changed during staging — replacement skipped, "
                               "rollout untouched, backup kept at %s: bounce the runtime "
                               "and rerun" % backup)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return backup, len(bad), len(kept)
