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
