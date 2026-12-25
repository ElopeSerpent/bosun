# SPDX-License-Identifier: CC-BY-SA-4.0
"""Deterministic lexical lookup. The vector experiment never participates implicitly."""
from datetime import datetime, timezone
from pathlib import Path

from .. import protocol as P
from .. import rollout as R
from . import home, sessions, skills, store


def _text(payload, full):
    kind = payload.get("type")
    if kind == "message":
        role = payload.get("role") or "assistant"
        if role in ("assistant", "user"):
            body = R.text_of(payload)
            if role != "user" or not R.injected(body):
                return role, body
    elif full:
        if kind == "reasoning":
            summary = payload.get("summary")
            return kind, R.text_of(payload) or (R.text_of({"content": summary})
                                                if isinstance(summary, list) else "")
        if kind in P.TOOL_CALL_ITEMS:
            return kind, "%s %s" % (payload.get("name", ""),
                                    payload.get("arguments") or payload.get("input") or "")
        if kind in ("function_call_output", "custom_tool_call_output"):
            out = payload.get("output")
            if isinstance(out, (str, list)):
                return kind, out if isinstance(out, str) else R.text_of({"content": out})
    return None, ""


def records(*, full=False, thread=None, turn=None):
    """Stream original response items across windows. Ordinals can differ from line numbers."""
    for filename in sorted(R.rollout_files(root=sessions())):
        path = Path(filename)
        tid = R.thread_id_of(path.name)
        if thread is not None and tid != thread:
            continue
        current = None
        for position, row in R.iter_records(path):
            if not isinstance(row, dict) or not isinstance(row.get("payload"), dict):
                continue
            payload = row["payload"]
            if row.get("type") == P.R_TURN_CONTEXT:
                current = payload.get("turn_id")
            if row.get("type") != P.R_RESPONSE_ITEM:
                continue
            metadata = row.get("metadata") or {}
            meta = payload.get("internal_chat_message_metadata_passthrough") or {}
            if (not isinstance(metadata, dict) or not isinstance(meta, dict)
                    or not isinstance(meta.get("content_item_kinds") or [], list)
                    or R._context_candidate(payload, metadata)):
                continue
            turn_id = meta.get("turn_id") or current
            if turn is not None and turn_id != turn:
                continue
            if not isinstance(payload.get("content") or [], list):
                continue
            kinds = meta.get("content_item_metadata")
            if payload.get("role") == "user" and isinstance(kinds, list) and kinds:
                origins = [k.get("provenance") for k in kinds if isinstance(k, dict)]
                if origins and all(isinstance(o, dict) and o.get("type") == "harness" for o in origins):
                    continue
            role, text = _text(payload, full)
            if not text.strip():
                continue
            ordinal = row.get("ordinal")
            if not isinstance(ordinal, int):
                ordinal = position
            item = payload.get("id") or f"{path.name}#{ordinal}"
            yield dict(source="rollout", source_id=f"{tid}/{turn_id}/{item}", thread=tid,
                       turn=turn_id, ordinal=ordinal, line=position + 1, role=role,
                       updated=row.get("timestamp"), ref=f"{path.name}:{position + 1}", body=text)


def current_ref(thread):
    """Use the last recorded turn boundary, even before the first answer."""
    for path in sorted(R.rollout_files(root=sessions()), reverse=True):
        if R.thread_id_of(Path(path).name) != thread:
            continue
        ref = None
        for position, row in R.iter_records(path):
            if isinstance(row, dict) and row.get("type") == P.R_TURN_CONTEXT:
                item = row.get("payload")
                turn = item.get("turn_id") if isinstance(item, dict) else None
                ordinal = row.get("ordinal", position)
                ref = f"{thread}/{turn}/{ordinal} ({Path(path).name}:{position + 1})" if turn else None
        return ref
    return None


def _entries():
    root = home() / "bosun"
    with store.locked(root):
        for note in store.notes(root):
            yield dict(source="note", key=note["key"], updated=note["updated"],
                       ref=note["ref"], body=note["text"])
        for row in store.topics(root):
            if not row["name"]:
                continue
            path = store.topic_path(root, row["name"])
            base = dict(name=row["name"], slot=row["slot"], updated=row["updated"],
                        ref=row["ref"] or str(path))
            yield dict(base, source="topic", body=row["name"])
            for part in store.sections(path.read_text(encoding="utf-8")):
                yield dict(base, source="subject", subject=part["subject"], body=part["text"])
    for skill in skills.listing():
        yield dict(source="skill", name=skill["name"], ref=skill["ref"], body=skill["description"])


def _rank(row):
    # Compare instants, including offsets and fractional seconds. Missing dates sort last.
    try:
        stamp = datetime.fromisoformat(str(row.get("updated") or "").replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
    except ValueError:
        stamp = datetime.min.replace(tzinfo=timezone.utc)
    priority = {"note": 4, "topic": 3, "subject": 2, "skill": 1, "rollout": 0}
    return (stamp, priority[row["source"]], row.get("ordinal", 0), row["ref"],
            row.get("subject", ""), row.get("key", ""))


def _best(rows, words, role=None):
    best, count = None, 0
    for row in rows:
        if role and row["role"] != role:
            continue
        text = row["body"]
        if row["source"] != "rollout":
            text = " ".join(row.get(k, "") for k in ("key", "name", "subject", "body"))
        text = text.casefold()
        if all(word in text for word in words):
            count += 1
            if best is None or _rank(row) > _rank(best):
                best = row
    if best:
        body = best.pop("body")
        offset = max(0, body.casefold().find(words[0]) - 70)
        best["snippet"] = ("…" if offset else "") + P.cap(body[offset:], 320)
    return best, count


def search(query, *, role=None, full=False):
    words = query.casefold().split()
    if not words:
        raise ValueError("empty search query")
    skipped = []
    if role:
        hit, count = None, 0
        skipped.extend(("metadata", "assistant" if role == "user" else "user"))
    else:
        hit, count = _best(_entries(), words)
    if hit:
        skipped.append("rollouts")
    else:
        if not full:
            skipped.extend(("tools", "reasoning"))
        hit, count = _best(records(full=full), words, role)
    return dict(hit=hit, matches=count, excluded=dict(other_matches=max(0, count - 1), skipped=skipped),
                hint="Use bosun grep --days 0 PATTERN for all message hits, --tools for calls.")
