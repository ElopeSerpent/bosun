# SPDX-License-Identifier: CC-BY-SA-4.0
"""Markdown export of a single rollout turn: `bosun log markdown THREAD [TURN] [-o PATH]`.

The JSONL interleaves everything a turn does; a reader usually wants one of two
views. This module renders the reading view, deterministically -- no clock, no
randomness, the same rollout always produces the same bytes:

  * every conversation message becomes a section headed by its role
    (`## user`, `## assistant`, ...);
  * reasoning items are included as blockquotes under the assistant role, in
    file order;
  * tool calls (`function_call` / `custom_tool_call`, and their
    `function_call_output` / `custom_tool_call_output`) are lifted out of the
    message flow and grouped into one `## tool calls` section at the end of the
    document, each call paired with its output by `call_id`.

Only the conversation roles render: `user` and `assistant` messages, the set
`search` and `last-user`/`last-agent` already surface. Skipped as context, not
conversation: other roles (`developer`, `system`), harness-injected `user`
records by the `rollout.injected` shape rule, and items whose provenance
metadata says the harness wrote every part (the `log.search.records` rule).
"""
import json
import os
import re

from .. import protocol as P
from .. import rollout as R

TOOL_CALLS = P.TOOL_CALL_ITEMS  # function_call, custom_tool_call
TOOL_OUTPUTS = ("function_call_output", "custom_tool_call_output")


def _turn_of(payload, current):
    """Turn attribution: item metadata first, `turn_context` as the fallback
    (the same two sources `log.search.records` reads)."""
    meta = payload.get("internal_chat_message_metadata_passthrough")
    if isinstance(meta, dict) and meta.get("turn_id"):
        return str(meta["turn_id"])
    return current


def _records(path):
    for position, row in R.iter_records(path):
        if isinstance(row, dict) and isinstance(row.get("payload"), dict):
            yield position, row


def latest_turn(path):
    """The thread's newest turn id, or None."""
    turn = None
    for _, row in _records(path):
        payload = row["payload"]
        if row.get("type") == P.R_TURN_CONTEXT:
            turn = payload.get("turn_id") or turn
        elif row.get("type") == P.R_RESPONSE_ITEM:
            turn = _turn_of(payload, turn) or turn
    return turn


def items(path, turn):
    """(line position, payload) of one turn's response items, in file order.

    `turn` is matched as a prefix, so an abbreviation of what `bosun turns`
    prints works; `None` selects every turn in the file.
    """
    current = None
    for position, row in _records(path):
        payload = row["payload"]
        if row.get("type") == P.R_TURN_CONTEXT:
            current = payload.get("turn_id") or current
            continue
        if row.get("type") != P.R_RESPONSE_ITEM:
            continue
        if not (_turn_of(payload, current) or "").startswith(turn or ""):
            continue
        yield position, payload


def _text(payload):
    """Message or reasoning text: content first, `summary` as the fallback
    (the same extraction `log.search._text` applies)."""
    body = R.text_of(payload)
    if body.strip():
        return body
    summary = payload.get("summary")
    if isinstance(summary, list):
        return R.text_of({"content": summary})
    return ""


def _output(payload):
    out = payload.get("output")
    if isinstance(out, str):
        return out
    if isinstance(out, list):
        return R.text_of({"content": out})
    return "" if out is None else json.dumps(out, ensure_ascii=False)


def _pretty(value):
    """Pretty-printed JSON for a call's `arguments`; anything else verbatim."""
    if isinstance(value, str):
        try:
            return json.dumps(json.loads(value), indent=2, ensure_ascii=False)
        except ValueError:
            return value
    return json.dumps(value, indent=2, ensure_ascii=False) if value is not None else ""


def _harness_only(payload):
    """True when the item's metadata says the harness wrote every content part
    (the provenance rule `log.search.records` applies to user messages)."""
    meta = payload.get("internal_chat_message_metadata_passthrough")
    parts = meta.get("content_item_metadata") if isinstance(meta, dict) else None
    if not isinstance(parts, list) or not parts:
        return False
    origins = [p.get("provenance") for p in parts if isinstance(p, dict)]
    origins = [o for o in origins if isinstance(o, dict)]
    return bool(origins) and all(o.get("type") == "harness" for o in origins)


def _quote(text):
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


def _fence(text, lang=""):
    """A fence one character longer than the longest backtick run in `text`, so
    the block survives whatever the tool output happened to contain."""
    run = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, run + 1)
    return "%s%s\n%s\n%s" % (fence, lang, text, fence)


def render(rows, *, thread=None, turn=None, source=None):
    """Render (position, payload) rows of one turn into a Markdown document.
    Pure: the result always ends in exactly one newline, and never varies
    between runs over the same input."""
    counts = {}
    calls = {}  # call key -> {"name", "arguments", "call_id", "output"}, first-seen order
    blocks = []
    last = None  # index into `blocks` of the trailing assistant block, or None

    def tool_entry(payload, position):
        key = payload.get("call_id") or "#line%d" % position
        entry = calls.setdefault(key, {"name": None, "arguments": None,
                                        "call_id": None, "output": None})
        return entry

    for position, payload in rows:
        kind = payload.get("type")
        counts[kind] = counts.get(kind, 0) + 1
        if kind == "message":
            role = str(payload.get("role") or "").lower()
            if role not in ("user", "assistant"):
                continue  # developer/system context is harness material, not conversation
            text = _text(payload)
            if not text.strip() or R.injected(text) or _harness_only(payload):
                continue
            blocks.append("## %s\n\n%s" % (role, text.strip()))
            last = len(blocks) - 1 if role == "assistant" else None
        elif kind == "reasoning":
            text = _text(payload)
            if not text.strip():
                continue
            if last is None:
                blocks.append("## assistant\n\n" + _quote(text.strip()))
                last = len(blocks) - 1
            else:
                blocks[last] += "\n\n" + _quote(text.strip())
        elif kind in TOOL_CALLS:
            entry = tool_entry(payload, position)
            entry["name"] = payload.get("name") or ""
            entry["arguments"] = payload.get("arguments")
            entry["call_id"] = payload.get("call_id")
        elif kind in TOOL_OUTPUTS:
            tool_entry(payload, position)["output"] = _output(payload)

    head = ["# Turn %s" % (turn or "?")]
    meta = []
    if thread:
        meta.append("- thread: %s" % thread)
    if source:
        meta.append("- rollout: %s" % source)
    kinds = ("message", "reasoning") + TOOL_CALLS + TOOL_OUTPUTS
    tally = ", ".join("%d %s" % (counts[k], k) for k in kinds if counts.get(k))
    meta.append("- items: %d response items (%s)" % (sum(counts.values()), tally or "none"))
    blocks.insert(0, "\n".join(head + [""] + meta))

    for i, entry in enumerate(calls.values(), 1):
        label = entry.get("name") or "unnamed"
        if entry.get("call_id"):
            label += " (%s)" % entry["call_id"]
        parts = ["### %d. %s" % (i, label)]
        args = _pretty(entry.get("arguments"))
        if args:
            parts.append(_fence(args, "json"))
        if entry.get("output") is None:
            parts.append("_no output recorded_")
        else:
            parts.append(_fence(entry["output"], "text"))
        blocks.append("\n\n".join(parts))

    if calls:
        # The section heading itself: inserted before the first tool entry so the
        # grouped calls stay one dedicated block, never interleaved with messages.
        blocks.insert(len(blocks) - len(calls), "## tool calls")
    return "\n\n".join(blocks) + "\n"


def export(thread, turn=None):
    """Resolve a thread and (optionally) a turn-id prefix -- default: the
    thread's newest turn -- and return the rendered Markdown document.
    Nothing to export exits 2, the no-match code (PROTOCOL.md#exit-codes)."""
    path = R.rollout_path(thread)
    if not turn:
        turn = latest_turn(path)
    if not turn:
        P.die("no turns in %s" % os.path.basename(path), P.EXIT_NOMATCH)
    rows = list(items(path, turn))
    if not rows:
        P.die("no response items in turn %s of %s" % (turn, os.path.basename(path)),
              P.EXIT_NOMATCH)
    # The title names the full turn id, never the prefix the caller typed: the
    # first item that carries one is, by construction of items(), a match.
    for _, payload in rows:
        full = _turn_of(payload, None)
        if full:
            turn = full
            break
    return render(rows, thread=R.thread_id_of(path), turn=turn,
                  source=os.path.basename(path))
