"""The file face as data: what the fixture *contains*, asserted as numbers.

Every expected value here was read off the fixture with `jq`/`python -c` before it was written down
(docs/PROTOCOL.md#rollout-surface) — not copied out of companion's own output. Synthetic micro-trees
cover the branches the fixture has no record for (`custom_tool_call`, a torn line, a missing file).
"""
import json

import pytest
from conftest import FIXTURES, THREAD, TURN_1, cli, rec, tree

from bosun import rollout as R


def fixture_file():
    return sorted(FIXTURES.glob("2026/*/*/*.jsonl"))[0]


# ---- what the fixture is, measured ---------------------------------------------------------------
def test_fixture_shape_is_what_the_doc_claims():
    """If someone re-cut or truncated the fixture, the goldens and every number below are stale.
    This fails first, and says so. `compacted` is deliberately ABSENT: this rollout never rolled over,
    which is what a harness-generated run looks like; the rollover branch is covered by a synthetic
    tree below (`test_rollover_sibling_reports_the_parent_thread`) and by `stats.rollovers == 0`."""
    lines = [json.loads(l) for l in open(fixture_file())]
    assert len(lines) == 233
    types = sorted({d["type"] for d in lines})
    assert types == ["event_msg", "response_item", "session_meta", "token_usage_record",
                     "turn_context", "world_state"]


def test_turn_index_reads_one_turn_and_its_ordinal_range():
    """One `turn_context` at ordinal 6; everything after it is attributed to it, through 232."""
    turns = R.turn_index(fixture_file())
    assert [t["turn_id"] for t in turns] == [TURN_1]
    assert [(t["first_ordinal"], t["last_ordinal"]) for t in turns] == [(6, 232)]


def test_turn_attribution_and_counts():
    """30 `function_call` in the turn; `input_tokens` is the LAST `token_usage_record` of the turn
    (53 277), not the sum of its 30 requests (871 560) and not the peak, which coincide here only
    because the series rises monotonically; 6 assistant messages, and the prompt is the `role=user`
    record at ordinal 8 -- the one AFTER `turn_context`."""
    turns = R.turn_index(fixture_file())
    assert [t["tool_calls"] for t in turns] == [30]
    assert [t["input_tokens"] for t in turns] == [53277]
    assert [t["agent_msgs"] for t in turns] == [6]
    assert turns[0]["cwd"].endswith("/workspace/exercise/repo")   # the run's own checkout, not this room
    assert turns[0]["model"] == "gpt-6.1-sol"
    assert turns[0]["user_prompt"].startswith("Implement the incremental JSONL codec")


def test_scan_thread_counts_and_reports_the_human_prompt():
    row = R.scan_thread(fixture_file())
    assert row["thread"] == THREAD
    assert row["turns"] == 1 and row["tool_calls"] == 30 and row["rolls"] == 0
    assert row["last_input_tokens"] == 53277            # the last token_usage_record, not the peak
    # D9 (fixed 2026-12-12): the human prompt is ordinal 8; the records before it that also carry
    # role=user are the harness's own (`environment_context` at 4, the floor at 5). Attribution follows
    # `turn_index`, so the table shows what was asked and not the markup that arrived before it.
    assert row["first_prompt"].startswith("Implement the incremental JSONL codec")


def test_stats_counts_requests_tools_and_the_request_series():
    st = R.stats(THREAD, fixture_file())
    assert st["requests"] == 30                       # one token_usage_record per request
    assert st["rollovers"] == 0                       # no `compacted` record in this rollout
    assert st["first_request_tokens"] == 11284
    assert st["peak_request_tokens"] == 53277
    assert st["last_request_tokens"] == 53277
    assert st["tool_calls"] == 30 and st["by_tool"] == {"exec_command": 30}
    assert st["span"] == ["2026-12-12T04:20:07.497Z", "2026-12-12T04:31:19.991Z"]


def test_grep_hits_message_records_only_and_reports_the_ordinal():
    """`payload.type == "message"` only: the fixture holds 67 `item_completed` events with
    the same text, and a grep that walked them would report dozens of hits for one message."""
    files = R.grep_files(root=FIXTURES, days=0)
    total, hits, _by = R.grep("Decoder", files=files)
    assert total == 1 and hits[0]["ordinal"] == 8 and hits[0]["role"] == "user"
    total, hits, _by = R.grep("instructions", role="developer", files=files)
    assert total == 1 and hits[0]["ordinal"] == 2
    assert R.grep("instructions", role="user", files=files)[0] == 0     # role filter bites


def test_grep_tools_scopes_to_tool_calls_and_counts():
    """`--tools` searches tool-call `name + arguments` (not message text) and counts every match
    into `by_tool`. Numbers read off the fixture with jq/python -c before being written down
    (docs/RELEASE-BAR.md #3): 30 function_call|exec_command; 'workspace' in arguments 13, the name
    'exec_command' 30, 'rev-parse' 1 (ordinal 14), a miss 0. Message mode returns by_tool == {}."""
    files = R.grep_files(root=FIXTURES, days=0)
    total, hits, by_tool = R.grep("workspace", files=files, tools=True)
    assert total == 13 and by_tool == {"exec_command": 13} and len(hits) == 13
    assert all(h["tool"] == "exec_command" and "role" not in h for h in hits)
    assert all(h["turn_id"] == TURN_1 for h in hits)
    total, _, by_tool = R.grep("exec_command", files=files, tools=True)   # matches the NAME
    assert total == 30 and by_tool == {"exec_command": 30}
    total, hits, by_tool = R.grep("rev-parse", files=files, tools=True)
    assert total == 1 and by_tool == {"exec_command": 1} and hits[0]["ordinal"] == 14
    total, hits, by_tool = R.grep("nomatch_zzzq", files=files, tools=True)
    assert total == 0 and by_tool == {} and hits == []
    mt, mh, mb = R.grep("instructions", role="developer", files=files)    # message mode unchanged
    assert mb == {} and mt == 1 and mh[0]["role"] == "developer"


def test_snippets_are_capped_and_never_wrap():
    _, hits, _by = R.grep(".", files=R.grep_files(root=FIXTURES, days=0), max_hits=99, snippet=40)
    assert hits and all(len(h["snippet"]) <= 40 for h in hits)


# ---- `tail`: the bound and the byte budget the JSON path ignores ------------------------------------
def test_tail_bounds_by_number_of_turns(tmp_path):
    """The fixture is one turn, so `tail -n 2` is byte-identical to `turns` there (the goldens are the
    same 7 151 bytes) and proves nothing about `-n`. Pinned where the shape exists."""
    root = tree(tmp_path, [rec(0, "turn_context", {"turn_id": "t1"}),
                           rec(1, "turn_context", {"turn_id": "t2"}),
                           rec(2, "turn_context", {"turn_id": "t3"})])
    out = json.loads(cli("--json", "tail", "00000000-0000-0000-0000-000000000001", "-n", "2",
                         sessions=root).stdout)
    assert [t["turn_id"] for t in out] == ["t2", "t3"]


def test_tail_json_refuses_when_it_is_over_budget_and_names_the_way_out():
    """D10, fixed 2026-12-12. The bug was not size, it was believing a budget nothing enforced: the
    fixture's document is 7 151 bytes and `--bytes` said 900. Over budget is one line, exit 1, and it
    says what to do instead -- a document that big is a file, not a stdout read."""
    p = cli("--json", "tail", THREAD, "-n", "1")
    assert p.returncode == 1
    assert p.stderr.startswith("bosun: tail --json is ") and p.stderr.count("\n") == 1
    assert "--json-file" in p.stderr


def test_tail_json_file_writes_and_reports_one_line(tmp_path):
    """The document goes to a file; stdout stays bounded, which is the whole point."""
    out = tmp_path / "tail.json"
    p = cli("--json", "tail", THREAD, "-n", "1", "--json-file", str(out))
    assert p.returncode == 0
    body = out.read_text()
    assert p.stdout.count("\n") == 1 and str(out) in p.stdout
    assert ("%d bytes" % len(body)) in p.stdout      # the line reports the size it wrote, no magic number
    assert json.loads(body)[0]["turn_id"] == TURN_1


def test_tail_json_file_dash_streams_to_stdout(tmp_path):
    """`-` is the read-only-filesystem answer: the document on stdout, no budget in the way."""
    p = cli("--json", "tail", THREAD, "-n", "1", "--json-file", "-")
    assert p.returncode == 0
    assert json.loads(p.stdout)[0]["turn_id"] == TURN_1


def test_tail_json_prints_within_its_budget():
    p = cli("--json", "tail", THREAD, "-n", "1", "--bytes", "9000")
    assert p.returncode == 0
    assert json.loads(p.stdout)[0]["turn_id"] == TURN_1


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
