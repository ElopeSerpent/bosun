# SPDX-License-Identifier: CC-BY-SA-4.0
"""`bosun log note now`: the end-of-turn note resolves its thread/turn itself --
CODEX_THREAD_ID when the harness sets it (measured 26.12), else the newest rollout.
Andre 25.12 night: the id hunt at turn end must not become a distraction, and the
key stays the concept's <thread_id>-<turn_id> so notes remain addressable."""
import json
import os

from conftest import cli, rec

T1 = "00000000-0000-0000-0000-0000000000a1"
T2 = "00000000-0000-0000-0000-0000000000b2"


def _mk(root, name, turn, mtime):
    d = root / "2026" / "12" / "25"
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(json.dumps(rec(0, "turn_context", {"turn_id": turn})) + "\n")
    os.utime(p, (mtime, mtime))
    return p


def _store(home):
    return (home / "bosun" / "notes.md").read_text(encoding="utf-8")


def test_now_resolves_from_codex_thread_id(tmp_path, monkeypatch):
    sessions = tmp_path / "sessions"
    _mk(sessions, "rollout-2026-12-25T00-00-00-%s.jsonl" % T1, "turn-OLD", 100)
    _mk(sessions, "rollout-2026-12-25T00-00-01-%s.jsonl" % T2, "turn-NEW", 200)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("CODEX_THREAD_ID", T1)
    proc = cli("log", "note", "now", "the turn note", "--ref", "r1", sessions=sessions)
    assert proc.returncode == 0, proc.stderr
    stored = _store(home)
    assert ("%s-turn-OLD" % T1) in stored
    assert "the turn note" in stored


def test_now_falls_back_to_the_newest_rollout(tmp_path, monkeypatch):
    sessions = tmp_path / "sessions"
    _mk(sessions, "rollout-2026-12-25T00-00-00-%s.jsonl" % T1, "turn-OLD", 100)
    _mk(sessions, "rollout-2026-12-25T00-00-01-%s.jsonl" % T2, "turn-NEW", 200)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    proc = cli("log", "note", "now", "newest wins", sessions=sessions)
    assert proc.returncode == 0, proc.stderr
    assert ("%s-turn-NEW" % T2) in _store(home)


def test_now_without_any_rollout_dies_honestly(tmp_path, monkeypatch):
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    proc = cli("log", "note", "now", "x", sessions=sessions)
    assert proc.stderr.startswith("bosun: "), proc.stderr
    assert proc.returncode != 0
