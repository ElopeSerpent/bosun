# SPDX-License-Identifier: CC-BY-SA-4.0
"""The two generic host hooks: contract tests, real store, no mocks except the DB boundary.

stop_turn: stdin payload -> turn_upsert report on stderr, stdout silent, exit 0,
never raises. prompt_topics: prompt -> bounded topic/subject injection per the
memory-concept (the vocabulary surface), fail-open to silence. The prompt-topics
tests run against a real set-only store in a tmp CODEX_HOME -- set_topic and
read_topic are the production code path, not a stand-in.
"""
import io
import json
import sys


def test_stop_turn_writes_report_to_stderr_and_keeps_stdout_silent(monkeypatch, capsys):
    from bosun.hooks import stop_turn, turn_upsert
    monkeypatch.setattr(turn_upsert, "upsert_from_payload",
                        lambda p: {"ok": True, "messages": 2, "error": None})
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"transcript_path": "/x.jsonl"})))
    rc = stop_turn.main()
    out = capsys.readouterr()
    assert rc == 0
    assert out.out == ""
    assert json.loads(out.err) == {"ok": True, "messages": 2, "error": None}


def test_stop_turn_fail_open_when_the_library_raises(monkeypatch):
    from bosun.hooks import stop_turn, turn_upsert
    def boom(p):
        raise RuntimeError("db down")
    monkeypatch.setattr(turn_upsert, "upsert_from_payload", boom)
    rep = stop_turn.hook_main({"transcript_path": "/x.jsonl"})
    assert rep["ok"] is False
    assert "db down" in rep["error"]


def test_stop_turn_bad_stdin_is_not_a_crash(monkeypatch, capsys):
    from bosun.hooks import stop_turn
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    rc = stop_turn.main()
    out = capsys.readouterr()
    assert rc == 0 and out.out == ""
    assert json.loads(out.err)["ok"] is False  # no transcript -> no records, fail open


def test_prompt_topics_injects_matched_subjects_from_the_real_store(tmp_path, monkeypatch):
    from bosun.hooks import prompt_topics
    from bosun.log import store
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    store.set_topic("matrix", "== Sending\nbody one\n== Receiving\nbody two\n")
    ctx = prompt_topics.hook_text({"prompt": "check the matrix room sending flow"})
    assert "subjects for matrix are: Sending, Receiving" in ctx


def test_prompt_topics_is_silent_without_store_or_match(tmp_path, monkeypatch):
    from bosun.hooks import prompt_topics
    from bosun.log import store
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert prompt_topics.hook_text({"prompt": "matrix sending"}) == ""  # no store yet
    store.set_topic("matrix", "== Sending\nbody one\n")
    assert prompt_topics.hook_text({"prompt": "tell me about tokenia"}) == ""  # no match
    assert prompt_topics.hook_text({"prompt": ""}) == ""
    assert prompt_topics.hook_text({}) == ""


def test_prompt_topics_main_emits_the_user_prompt_submit_envelope(tmp_path, monkeypatch, capsys):
    from bosun.hooks import prompt_topics
    from bosun.log import store
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    store.set_topic("matrix", "== Sending\nbody one\n")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"prompt": "matrix sending"})))
    rc = prompt_topics.main()
    out = capsys.readouterr()
    assert rc == 0
    env = json.loads(out.out)
    assert env["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert "subjects for matrix are: Sending" in env["hookSpecificOutput"]["additionalContext"]


def test_prompt_topics_dedup_per_thread(tmp_path, monkeypatch, capsys):
    """Andre 25.12 night: hash each inject, log it with the thread id, inject only
    when this thread has not already carried it -- the every-matrix-message spiral
    must not re-inject the same listing turn after turn."""
    from bosun.hooks import prompt_topics
    from bosun.log import store
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_THREAD_ID", "dedup-test-thread")
    monkeypatch.delenv("BOSUN_INJECT_LOG", raising=False)
    store.set_topic("matrix", "== Sending\nbody one\n")
    payload = json.dumps({"prompt": "matrix sending"})
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert prompt_topics.main() == 0
    first = capsys.readouterr().out
    assert first.strip(), "the first inject must land"
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert prompt_topics.main() == 0
    assert capsys.readouterr().out == "", "same thread, same listing: silent"
    # a different listing is still new information and still injects
    store.set_topic("matrix", "== Sending\nbody one\n== Receiving\nbody two\n")
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert prompt_topics.main() == 0
    assert capsys.readouterr().out.strip(), "a changed listing injects again"
