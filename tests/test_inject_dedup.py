# SPDX-License-Identifier: CC-BY-SA-4.0
"""The inject-once-per-thread dedup (Andre 25.12 night design): hash each inject, log
the hash with the thread id, inject only when this thread has not already carried it.
Real ledger files in tmp -- no mocks; the ledger IS the behavior."""
import os

from bosun.hooks import inject_dedup

T1 = "thread-one"
T2 = "thread-two"


def test_record_then_seen_roundtrip(tmp_path):
    log = tmp_path / "inject.log"
    assert inject_dedup.seen(T1, "the listing", path=log) is False
    inject_dedup.record(T1, "the listing", path=log)
    assert inject_dedup.seen(T1, "the listing", path=log) is True
    assert log.read_text().strip() == "%s %s" % (T1, inject_dedup._digest("the listing"))


def test_dedup_is_per_thread(tmp_path):
    log = tmp_path / "inject.log"
    inject_dedup.record(T1, "the listing", path=log)
    assert inject_dedup.seen(T2, "the listing", path=log) is False


def test_missing_ledger_fails_open_to_injecting(tmp_path):
    assert inject_dedup.seen(T1, "x", path=tmp_path / "nope" / "inject.log") is False


def test_default_ledger_follows_codex_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.delenv("BOSUN_INJECT_LOG", raising=False)
    assert inject_dedup._ledger_path() == tmp_path / "bosun" / "inject.log"


def test_env_override_wins(tmp_path, monkeypatch):
    override = tmp_path / "custom.log"
    monkeypatch.setenv("BOSUN_INJECT_LOG", str(override))
    assert inject_dedup._ledger_path() == override


def test_thread_of_prefers_the_harness_env(monkeypatch):
    monkeypatch.setenv("CODEX_THREAD_ID", "01a2aee3-0039-7701-9328-a67c16c067c7")
    assert inject_dedup.thread_of({"transcript_path": "/x/rollout-2026-12-25T00-00-00-01a2bbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb.jsonl"}) \
        == "01a2aee3-0039-7701-9328-a67c16c067c7"
    monkeypatch.delenv("CODEX_THREAD_ID")
    assert inject_dedup.thread_of({"transcript_path": "/x/rollout-2026-12-25T00-00-00-01a2bbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb.jsonl"}) \
        == "01a2bbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    assert inject_dedup.thread_of({}) == "unknown"
