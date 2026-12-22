import json

from bosun import rollout as R


def _write(tmp_path, lines):
    f = tmp_path / "rollout-x.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return f


def test_scan_clean_and_remove(tmp_path):
    bad = {"timestamp": "t1", "ordinal": 1, "type": "event_msg",
           "payload": {"type": "task_complete", "last_agent_message": None,
                       "error": {"message": json.dumps({"error": {"code": 400, "message": "Cannot determine type of 'item'", "type": "invalid_request_error"}}),
                                 "codex_error_info": "other"}}}
    good1 = {"timestamp": "t0", "ordinal": 0, "type": "event_msg", "payload": {"type": "task_started"}}
    good2 = {"timestamp": "t2", "ordinal": 2, "type": "response_item", "payload": {"type": "message"}}
    f = _write(tmp_path, [good1, bad, good2])
    found = R.scan_errors(f)
    assert [i for i, _ in found] == [2]
    ts, ptype, code, msg = R.error_brief(found[0][1])
    assert (ptype, code) == ("task_complete", "400") and "Cannot determine" in msg
    backup, removed, kept = R.clean_errors(f)
    assert removed == 1 and kept == 2
    assert backup is not None and open(backup).read().count("codex_error_info") == 1
    assert R.scan_errors(f) == []
    assert sum(1 for _ in open(f)) == 2


def test_renumber_leaves_contiguous_ordinals(tmp_path):
    lines = []
    for n in range(4):
        lines.append({"timestamp": "t%d" % n, "ordinal": n * 2, "type": "event_msg",
                      "payload": {"type": "x%d" % n, **({"error": {"message": "{}", "codex_error_info": "other"}} if n == 1 else {})}})
    f = tmp_path / "rollout-y.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    assert (removed, kept) == (1, 3)
    ords = [json.loads(l)["ordinal"] for l in open(f) if l.strip()]
    assert ords == [0, 1, 2]
