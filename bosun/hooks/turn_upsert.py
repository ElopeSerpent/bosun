"""Generic turn-end upsert: the reusable piece a host Stop hook pulls in and extends.
No room rules, no box specifics. Reads a Stop-hook payload (transcript_path, session_id),
takes the finished turn's raw user+assistant messages, and upserts them via
bosun.log.vector (env-configured db/embed; vector optional). Fail-open: never raises
into the caller."""
from __future__ import annotations
import hashlib, json, os

from .. import protocol as P
from .. import rollout as R


def _turn_of(payload, current):
    """Turn attribution: item metadata first, `turn_context` as the fallback
    (the same two sources markdown and log.search read)."""
    meta = payload.get("internal_chat_message_metadata_passthrough")
    if isinstance(meta, dict) and meta.get("turn_id"):
        return str(meta["turn_id"])
    return current


def _trailing_records(transcript_path, limit=8):
    """Raw user/assistant message records of the newest turn, in file order.

    Real rollout shape (measured 25.12 against live rollouts): a message is
    row.type == "response_item" with payload.type == "message" and role/content
    inline; the turn is attributed via the item metadata or `turn_context`.
    Harness-injected user records (floor, environment_context, ...) are skipped
    by the rules search and the markdown export already apply. A missing or
    unreadable file yields [] (fail-open). When no turn id appears anywhere, the
    last `limit` messages are returned instead, so old or minimal rollouts still
    upsert something honest.
    """
    current = None
    newest = None
    by_turn = {}
    unattributed = []
    for _, row in R.iter_records(transcript_path):
        if not isinstance(row, dict):
            continue
        payload = row.get("payload")
        if not isinstance(payload, dict):
            continue
        rtype = row.get("type")
        if rtype == P.R_TURN_CONTEXT:
            tid = payload.get("turn_id")
            current = tid or current
            newest = str(tid) if tid else newest
            continue
        if rtype != P.R_RESPONSE_ITEM:
            continue
        newest = _turn_of(payload, newest) or newest
        if payload.get("type") != "message":
            continue
        role = str(payload.get("role") or "").lower()
        if role not in ("user", "assistant"):
            continue
        text = R.text_of(payload)
        if not text.strip() or R.injected(text) or R.harness_only(payload):
            continue
        rec = {"role": role,
               "source_id": payload.get("id") or hashlib.sha1(text.encode()).hexdigest()[:16],
               "body": text.strip()}
        turn = _turn_of(payload, current)
        if turn is None:
            unattributed.append(rec)
        else:
            by_turn.setdefault(str(turn), []).append(rec)
    if newest is not None:
        return by_turn.get(str(newest), [])[-limit:]
    return unattributed[-limit:]


def upsert_from_payload(payload, *, test=None):
    """Upsert a finished turn's raw messages. Returns a report dict. Never raises."""
    rep = {"ok": False, "messages": 0, "error": None}
    if test is None:
        test = os.environ.get("BOSUN_TEST", "0") not in ("0", "", "false")
    try:
        recs = _trailing_records(payload.get("transcript_path", ""))
        rep["messages"] = len(recs)
        if not recs:
            rep["error"] = "no trailing records"
            return rep
        from bosun.log import vector
        vector.upsert_turn(recs, test=test)
        rep["ok"] = True
    except Exception as e:
        rep["error"] = "%s: %s" % (type(e).__name__, e)
    return rep


if __name__ == "__main__":
    print(json.dumps(upsert_from_payload(json.load(__import__("sys").stdin))))
