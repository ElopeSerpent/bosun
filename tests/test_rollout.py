"""The file face as data: what the fixture *contains*, asserted as numbers.

Every expected value here was read off the fixture with `jq`/`python -c` before it was written down
(docs/PROTOCOL.md#rollout-surface) — not copied out of companion's own output. Synthetic micro-trees
cover the branches the fixture has no record for (`custom_tool_call`, a torn line, a missing file).
"""
import json

import pytest
from conftest import FIXTURES, THREAD, TURN_1, TURN_2, TURN_3, cli, rec, tree

from companion import rollout as R


def fixture_file():
    return sorted(FIXTURES.glob("2026/*/*/*.jsonl"))[0]


# ---- what the fixture is, measured ---------------------------------------------------------------
def test_fixture_shape_is_what_the_doc_claims():
    """If someone re-redacts or truncates the fixture, the goldens and every number below are stale.
    This fails first, and says so."""
    lines = [json.loads(l) for l in open(fixture_file())]
    assert len(lines) == 25
    types = sorted({d["type"] for d in lines})
    assert types == ["compacted", "event_msg", "response_item", "session_meta", "token_usage_record",
                     "turn_context", "world_state"]


def test_turn_index_reads_the_three_turns_in_order():
    turns = R.turn_index(fixture_file())
    assert [t["turn_id"] for t in turns] == [TURN_1, TURN_2, TURN_3]
    assert [(t["first_ordinal"], t["last_ordinal"]) for t in turns] == [(4, 15), (16, 19), (20, 24)]


def test_turn_attribution_and_counts():
    """Turn 1 holds both function_calls (ordinals 10, 11) and the 15 923-token usage record (12).
    Turns 2 and 3 hold one user message and one usage record each and no tool call."""
    turns = R.turn_index(fixture_file())
    assert [t["tool_calls"] for t in turns] == [2, 0, 0]
    assert [t["input_tokens"] for t in turns] == [15923, 59896, 72502]
    assert [t["agent_msgs"] for t in turns] == [0, 0, 0]        # the fixture has no assistant message
    assert turns[0]["cwd"] == "/home/elope/codex-room"
    assert turns[0]["model"] == "qwen3.8-flash-next"
    assert turns[0]["user_prompt"].startswith("Ok new thread")


def test_scan_thread_counts_a_rollover_and_the_last_request():
    row = R.scan_thread(fixture_file())
    assert row["thread"] == THREAD
    assert row["turns"] == 3 and row["tool_calls"] == 2 and row["rolls"] == 1
    assert row["last_input_tokens"] == 72502            # the last token_usage_record, not the peak
    assert row["first_prompt"].startswith("Ok new thread")


def test_stats_counts_requests_tools_and_the_request_series():
    st = R.stats(THREAD, fixture_file())
    assert st["requests"] == 3                        # three token_usage_record
    assert st["rollovers"] == 1
    assert st["first_request_tokens"] == 15923
    assert st["peak_request_tokens"] == 72502
    assert st["last_request_tokens"] == 72502
    assert st["tool_calls"] == 2 and st["by_tool"] == {"exec_command": 2}
    assert st["span"] == ["2026-12-07T14:37:18.666Z", "2026-12-07T17:30:21.586Z"]


def test_grep_hits_message_records_only_and_reports_the_ordinal():
    files = R.grep_files(root=FIXTURES)
    total, hits = R.grep("sudo", files=files)
    assert total == 1 and hits[0]["ordinal"] == 17 and hits[0]["role"] == "user"
    total, hits = R.grep("instructions", role="developer", files=files)
    assert total == 1 and hits[0]["ordinal"] == 1
    assert R.grep("instructions", role="user", files=files)[0] == 0     # role filter bites


def test_snippets_are_capped_and_never_wrap():
    _, hits = R.grep(".", files=R.grep_files(root=FIXTURES), max_hits=99, snippet=40)
    assert hits and all(len(h["snippet"]) <= 40 for h in hits)


# ---- branches the fixture has no record for ------------------------------------------------------
def test_custom_tool_call_counts_as_a_tool_call(tmp_path):
    """`custom_tool_call` is in TOOL_CALL_ITEMS and the fixture holds none of it (2 in 12 real
    rollouts), so the branch would otherwise be untested."""
    root = tree(tmp_path, [
        rec(0, "turn_context", {"turn_id": "t1"}),
        rec(1, "response_item", {"type": "function_call", "name": "exec_command"}),
        rec(2, "response_item", {"type": "custom_tool_call", "name": "mcp__x__y"}),
    ])
    p = cli("--json", "turns", "00000000-0000-0000-0000-000000000001", sessions=root)
    assert p.returncode == 0
    assert json.loads(p.stdout)[0]["tool_calls"] == 2


def test_torn_lines_are_skipped_not_fatal(tmp_path):
    root = tree(tmp_path, ['{"ordinal": 0, "type": "turn_context", "payload": {"turn_id": "t1"}}',
                           '{"trunc',                                        # torn write
                           '',
                           rec(3, "response_item", {"type": "function_call", "name": "exec"})])
    p = cli("--json", "turns", "00000000-0000-0000-0000-000000000001", sessions=root)
    assert p.returncode == 0
    assert json.loads(p.stdout)[0]["tool_calls"] == 1


def test_records_before_the_first_turn_context_belong_to_no_turn(tmp_path):
    root = tree(tmp_path, [rec(0, "response_item", {"type": "function_call", "name": "exec"}),
                           rec(1, "turn_context", {"turn_id": "t1"})])
    p = cli("--json", "turns", "00000000-0000-0000-0000-000000000001", sessions=root)
    assert json.loads(p.stdout)[0]["tool_calls"] == 0


def test_unreadable_rollout_is_not_my_error(tmp_path):
    root = tree(tmp_path, [rec(0, "turn_context", {"turn_id": "t1"})])
    f = sorted(root.glob("*/*/*/*.jsonl"))[0]
    f.chmod(0o000)
    try:                                                     # root, or a box with ACLs, reads anyway
        with f.open():
            pytest.skip("this user can read a mode-000 file")
    except OSError:
        pass
    assert list(R.iter_records(f)) == []                     # yields nothing, raises nothing


def test_rollover_sibling_reports_the_parent_thread(tmp_path):
    """Two files, one thread: `<thread>` and `<thread>_<window>`. `thread_id_of` takes the first uuid,
    so `threads` shows the thread twice and `rollout_path` returns the newest by name."""
    tid = "00000000-0000-0000-0000-000000000001"
    root = tree(tmp_path, [rec(0, "turn_context", {"turn_id": "t1"})], tid=tid)
    d = sorted(root.glob("*/*/*"))[0]
    sib = d / ("rollout-2026-12-01T00-00-01-%s_%s.jsonl" % (tid, "00000000-0000-0000-0000-000000000009"))
    sib.write_text(json.dumps(rec(0, "turn_context", {"turn_id": "t2"})) + "\n")
    rows = json.loads(cli("--json", "threads", sessions=root).stdout)
    assert [r["thread"] for r in rows] == [tid, tid]
    assert R.rollout_path(tid, root) == str(sib)
