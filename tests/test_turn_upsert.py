# SPDX-License-Identifier: CC-BY-SA-4.0
"""The turn-upsert hook parses the REAL rollout shape and nothing else.

Measured 25.12 against live rollouts: a conversation message is
row {"type": "response_item", "payload": {"type": "message", "id": ..., "role": ...,
"content": [{"text": ...}], "internal_chat_message_metadata_passthrough": {"turn_id": ...}}}.
The previous parser matched a nested envelope (payload.type == "response_item" plus
payload.item) that no rollout on this box ever carried, so every production Stop
reported "no trailing records" and the memory layer never wrote a row. These
fixtures hold the measured shape; the expectations are the memory-concept contract:
raw user+assistant messages of the finished turn, harness-injected context skipped.
"""
import json

from bosun.hooks import turn_upsert

TS = "2026-12-25T20:00:00.000Z"


def _row(ordinal, typ, payload):
    return {"timestamp": TS, "ordinal": ordinal, "type": typ, "payload": payload}


def _msg(ordinal, role, text, turn=None, mid=None):
    payload = {
        "type": "message",
        "id": mid or ("msg_%d" % ordinal),
        "role": role,
        "content": [{"type": "input_text", "text": text}],
    }
    if turn:
        payload["internal_chat_message_metadata_passthrough"] = {"turn_id": turn}
    return _row(ordinal, "response_item", payload)


def _turn_context(ordinal, turn):
    return _row(ordinal, "turn_context", {"turn_id": turn})


def _write(tmp_path, rows, name="rollout-2026-12-25T20-00-00-t.jsonl"):
    path = tmp_path / name
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def test_extracts_real_shape_messages_of_the_newest_turn(tmp_path):
    rows = [
        _row(0, "session_meta", {"id": "thread-x"}),
        _turn_context(1, "turn-A"),
        _msg(2, "user", "first turn question", "turn-A"),
        _msg(3, "assistant", "first turn answer", "turn-A"),
        _row(4, "response_item", {"type": "reasoning", "text": "thinking"}),
        _row(5, "response_item", {"type": "function_call", "name": "exec", "arguments": "{}"}),
        _turn_context(6, "turn-B"),
        _msg(7, "user", "<environment_context>\n<cwd>/x</cwd>\n</environment_context>", "turn-B"),
        _msg(8, "user", "second turn question", "turn-B"),
        _msg(9, "assistant", "second turn answer", "turn-B"),
    ]
    recs = turn_upsert._trailing_records(_write(tmp_path, rows))
    assert [(r["role"], r["body"]) for r in recs] == [
        ("user", "second turn question"),
        ("assistant", "second turn answer"),
    ]
    assert recs[0]["source_id"] == "msg_8"  # stable record id, not a content hash


def test_without_turn_ids_the_last_messages_come_in_order(tmp_path):
    rows = [
        _msg(0, "user", "old 1"),
        _msg(1, "assistant", "old 2"),
        _msg(2, "user", "new 1"),
    ]
    recs = turn_upsert._trailing_records(_write(tmp_path, rows))
    assert [r["body"] for r in recs] == ["old 1", "old 2", "new 1"]


def test_limit_keeps_the_newest_end(tmp_path):
    rows = [_turn_context(0, "t")]
    for i in range(1, 13):
        rows.append(_msg(i, "user" if i % 2 else "assistant", "msg %d" % i, "t"))
    recs = turn_upsert._trailing_records(_write(tmp_path, rows), limit=8)
    assert len(recs) == 8
    assert recs[-1]["body"] == "msg 12"


def test_missing_or_empty_file_is_fail_open(tmp_path):
    assert turn_upsert._trailing_records(str(tmp_path / "nope.jsonl")) == []
    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    assert turn_upsert._trailing_records(str(empty)) == []


def test_upsert_from_payload_stubs_only_the_database(tmp_path, monkeypatch):
    from bosun.log import vector
    seen = {}

    def fake_upsert(lines, *, test):
        seen["lines"] = lines
        seen["test"] = test

    monkeypatch.setattr(vector, "upsert_turn", fake_upsert)
    monkeypatch.setenv("BOSUN_TEST", "1")
    rows = [_turn_context(0, "t"), _msg(1, "user", "hi", "t"), _msg(2, "assistant", "ho", "t")]
    rep = turn_upsert.upsert_from_payload({"transcript_path": _write(tmp_path, rows)})
    assert rep == {"ok": True, "messages": 2, "error": None}
    assert [line["body"] for line in seen["lines"]] == ["hi", "ho"]
    assert seen["test"] is True


def test_harness_provenance_records_are_skipped(tmp_path):
    def msg_with_provenance(ordinal, text, prov_types):
        return _row(ordinal, "response_item", {
            "type": "message", "id": "m%d" % ordinal, "role": "user",
            "content": [{"type": "input_text", "text": text}],
            "internal_chat_message_metadata_passthrough": {
                "turn_id": "t",
                "content_item_metadata": [{"provenance": {"type": p}} for p in prov_types],
            },
        })

    rows = [
        _turn_context(0, "t"),
        msg_with_provenance(1, "harness-composed user record", ["harness", "harness"]),
        msg_with_provenance(2, "a real human message", ["harness", "user"]),
    ]
    recs = turn_upsert._trailing_records(_write(tmp_path, rows))
    assert [r["body"] for r in recs] == ["a real human message"]
