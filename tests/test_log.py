# SPDX-License-Identifier: CC-BY-SA-4.0
"""Offline contracts for the log, including a fixed query -> address set."""
import json
import os
import subprocess

import pytest

from conftest import FIXTURES, ROOT, THREAD, TURN_1, golden, rec, tree


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))  # isolate Git identity, signing and hooks
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("CODEX_SESSIONS_DIR", str(FIXTURES))
    for key in ["BOSUN_LOG_REF", "CODEX_THREAD_ID"]:
        monkeypatch.delenv(key, raising=False)

    def invoke(*args, stdin="", rc=0):
        proc = subprocess.run([ROOT / "bin/bosun", "--json", *args], input=stdin,
                              capture_output=True, text=True)
        assert proc.returncode == rc, (proc.stderr, proc.stdout)
        if rc == 1:
            assert proc.stderr.startswith("bosun: ") and proc.stderr.count("\n") == 1
            return proc.stderr
        return json.loads(proc.stdout)
    return invoke


def test_empty_bootstrap_does_not_create_store(run, tmp_path):
    slots = run("log", "topics")
    assert [s["slot"] for s in slots] == list(range(1, 26))
    assert all(s["name"] is None for s in slots)
    assert run("log", "note", "list", rc=2) == []
    miss = run("search", "impossible_zebra_951", rc=2)
    assert miss["hit"] is None and "grep" in miss["hint"]
    assert not (tmp_path / "codex").exists()


@pytest.mark.parametrize("role,query,ordinal", [
    ("--user", "incremental JSONL", 8),
    ("--agent", "behavior test suite", 229),
    ("--full", "checking environment repository", 11),
])
def test_known_addresses(run, role, query, ordinal):
    result = run("search", role, query)
    hit = result["hit"]
    assert (hit["thread"], hit["turn"], hit["ordinal"], hit["line"]) == (
        THREAD, TURN_1, ordinal, ordinal + 1)
    assert hit["source"] == "rollout" and "grep" in result["hint"]
    if role == "--agent":
        assert result == json.loads(golden("search_agent"))


def test_topic_replacement_and_bounded_reads(run, tmp_path):
    raw = "# Matrix\n== Sending messages[99]\nOne\nTwo\n== Other\nHello\n"
    run("log", "topics", "set", "matrix", "-", stdin=raw)
    assert run("log", "topics")[0]["name"] == "matrix"
    headings = run("log", "topics", "sections", "1")
    assert headings == [{"subject": "Sending messages", "length": 7},
                        {"subject": "Other", "length": 5}]
    assert run("log", "subject", "matrix", "--list", "--limit", "1") == headings[:1]
    bounded = run("log", "topics", "section", "matrix", "Sending messages", "--limit", "3")
    assert bounded["text"] == "One" and bounded["truncated"]
    assert run("log", "subject", "1", "other")["text"] == "Hello"
    assert run("search", "matrix Sending")["hit"]["source"] == "subject"
    topic = tmp_path / "new.md"
    topic.write_text("== Instead\nReplacement\n")
    run("log", "topics", "set", "1", topic)
    assert run("log", "subject", "matrix", "Instead")["text"] == "Replacement"
    run("log", "subject", "matrix", "Other", rc=2)
    for invalid in ("0", "26", "../../etc"):
        run("log", "topics", "set", invalid, "-", stdin=raw, rc=1)
    run("log", "topics", "set", "matrix", "-", stdin="== X\na\n== x\nb", rc=1)
    assert run("log", "subject", "matrix", "--list") == [{"subject": "Instead", "length": 11}]


def test_note_set_git_and_role_bypass(run, tmp_path):
    args = ("log", "note", "set", "case")
    assert "--ref" in run(*args, "missing reference", rc=1)
    original = run(*args, "incremental jsonl\n## heading", "--ref", "file:old")
    index = tmp_path / "codex/bosun"
    assert run("log", "note", "list")[0] == original
    hit = run("search", "JSONL Incremental")
    assert hit["hit"]["ref"] == "file:old" and "rollouts" in hit["excluded"]["skipped"]
    assert run("search", "--user", "incremental jsonl")["hit"]["ordinal"] == 8
    changed = run(*args, "fixed", "--ref", "commit:abc")
    assert changed["born"] == original["born"] and changed["ref"] == "commit:abc"
    assert run("log", "note", "list") == [changed]
    assert run(*args, "fixed", "--ref", "commit:abc") == changed   # no commit
    run("log", "note", "rm", "case")
    run("log", "note", "rm", "case", rc=2)
    assert "fixed" not in (index / "notes.md").read_text()
    assert subprocess.check_output(["git", "rev-list", "--count", "HEAD"], cwd=index).strip() == b"3"
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=index)


def test_skills_metadata_only_and_linked_update(run, tmp_path):
    body = "---\nname: routing\ndescription: >-\n  Handle merged\n  topics\n---\nsecret-unique-4711\n"
    run("log", "skills", "set", "routing", "-", stdin=body)
    path = tmp_path / "codex/skills/routing/SKILL.md"
    assert run("log", "skills", "query", "merged topics")[0]["name"] == "routing"
    assert run("search", "merged topics")["hit"]["source"] == "skill"
    run("search", "secret-unique-4711", rc=2)
    linked = tmp_path / "linked"
    os.link(path, linked)
    run("log", "skills", "set", "routing", "-", stdin=body.replace("merged", "split"))
    assert "split" in linked.read_text() and path.samefile(linked)
    neighbor = path.with_name("helper.sh")
    neighbor.touch()
    run("log", "skills", "del", "routing")
    assert not path.exists() and neighbor.exists()
    run("log", "skills", "set", "../escape", "-", stdin=body, rc=1)
    path.symlink_to(linked)
    run("log", "skills", "set", "routing", "-", stdin=body, rc=1)
    assert "split" in linked.read_text()


def test_windows_physical_lines_role_and_deep_search(run, tmp_path, monkeypatch):
    def item(n, **kwargs):
        return rec(n, "response_item", kwargs)
    messages = [rec(0, "turn_context", {"turn_id": "a"}), "{torn",
                item(33, type="message", role="user", text="Target Straße"),
                item(34, type="message", role="user", text="<x>Target Straße</x>"),
                item(35, type="message", role="developer", text="Target Straße"),
                item(36, type="function_call_output", output="tool only text"),
                rec(37, "event_msg", {"type": "item_completed", "item": messages_echo()}),
                item(38, type="message", role="user", text="Target Straße",
                     internal_chat_message_metadata_passthrough={
                         "content_item_metadata": [{"provenance": {"type": "harness"}}]})]
    sessions = tree(tmp_path, messages, THREAD)
    newer = item(11, type="message", text="Target Straße")
    newer["timestamp"] = "2026-12-01T04:30:00+01:00"
    tree(tmp_path, [rec(0, "turn_context", {"turn_id": "b"}), newer],
         name=f"rollout-{THREAD}_other.jsonl")
    monkeypatch.setenv("CODEX_SESSIONS_DIR", str(sessions))
    result = run("search", "STRASSE target")
    assert result["hit"]["turn"] == "b" and result["excluded"]["other_matches"] == 1
    assert run("search", "--user", "STRASSE")["hit"]["line"] == 3
    run("search", "only text", rc=2)
    assert run("search", "--full", "only text")["hit"]["ordinal"] == 36


def messages_echo():
    return {"type": "message", "role": "user", "text": "Target Straße"}


def test_dirty_store_and_failed_commit_are_safe(run, tmp_path):
    root = tmp_path / "codex/bosun"
    cmd = ("log", "note", "set", "case", "--ref", "file:test")
    original = run(*cmd, "first\rline\r\nnext")
    assert run("log", "note", "list") == [original]
    path = root / "notes.md"
    before = path.read_bytes()
    hook = root / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o700)
    assert "git commit" in run(*cmd, "rejected", rc=1)
    assert path.read_bytes() == before
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=root)
    hook.unlink()
    path.write_bytes(before.replace(b"first", b"manual"))
    assert "uncommitted" in run(*cmd, "would overwrite", rc=1)
    assert "manual" in path.read_text()


def test_ref_from_active_thread_and_multiline_topic_ref(run, monkeypatch):
    monkeypatch.setenv("CODEX_THREAD_ID", THREAD)
    note = run("log", "note", "set", "codec", "Keep a line number.")
    assert note["ref"].startswith(f"{THREAD}/{TURN_1}/")
    args = ("log", "topics", "set", "2", "-", "--name", "coding", "--ref", "a\u2028b")
    row = run(*args, stdin="== Lesson\nRead the tests")
    assert run(*args, stdin="== Lesson\nRead the tests") == row
    assert run("log", "topics")[1] == row


def test_bad_records_and_tied_windows(run, tmp_path, monkeypatch):
    def item(n):
        return rec(n, "response_item", {"type": "message", "role": "user", "text": "same words"})
    bad = [dict(item(3), metadata=1), dict(item(4), payload={"type": "message", "content": 7}),
           dict(item(5), metadata={"additional_context_tool_output": True}), dict(item(6), timestamp=3)]
    sessions = tree(tmp_path, [*bad, item(7)], name=f"rollout-{THREAD}_a.jsonl")
    tree(tmp_path, [item(7)], name=f"rollout-{THREAD}_b.jsonl")
    monkeypatch.setenv("CODEX_SESSIONS_DIR", str(sessions))
    first = run("search", "same words")
    assert first["matches"] == 3 and first["hit"]["ref"].endswith("_b.jsonl:1")
    for path in sessions.rglob("*_a.jsonl"):
        os.utime(path, (9999999999, 9999999999))
    assert run("search", "same words") == first


def test_slot_capacity_and_unrelated_index_entries(tmp_path, monkeypatch):
    from bosun.log import store

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(store, "SLOTS", 2)
    root = tmp_path / "bosun"
    store.set_topic("one", "== Old\nfirst")
    (root / "unrelated").write_text("do not commit")
    subprocess.run(["git", "add", "unrelated"], cwd=root, check=True)
    store.set_topic("two", "== Title\nsecond")
    with pytest.raises(ValueError, match="occupied"):
        store.set_topic("three", "== Title\nthird")
    store.set_topic("ONE", "== New\nnew")
    assert [row["name"] for row in store.topics(root)] == ["one", "two"]
    assert subprocess.check_output(["git", "diff", "--cached", "--name-only"], cwd=root) == b"unrelated\n"
