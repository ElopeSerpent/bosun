"""Generic turn-end upsert: the reusable piece a host hook pulls in and extends.
No room rules, no box specifics. Reads a Stop-hook payload (transcript_path, session_id),
takes the turn's trailing raw message records, and upserts them via bosun.log.vector
(env-configured db/embed; vector optional). Fail-open: never raises into the caller."""
from __future__ import annotations
import hashlib, json, os

def _trailing_records(transcript_path, limit=8):
    recs = []
    try:
        with open(transcript_path, errors="replace") as fh:
            tail = fh.readlines()[-400:]
    except OSError:
        return recs
    for line in tail:
        try:
            row = json.loads(line)
        except Exception:
            continue
        pl = row.get("payload") or {}
        if pl.get("type") != "response_item":
            continue
        it = pl.get("item") or {}
        if it.get("type") != "message":
            continue
        role = it.get("role") or "assistant"
        if role not in ("user", "assistant", "logbook"):
            continue
        txt = "".join(c.get("text", "") for c in (it.get("content") or []) if isinstance(c, dict))
        if not txt.strip():
            continue
        sid = it.get("id") or hashlib.sha1(txt.encode()).hexdigest()[:16]
        recs.append({"role": role, "source_id": sid, "body": txt})
    return recs[-limit:]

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
