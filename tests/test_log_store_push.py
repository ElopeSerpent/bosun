# SPDX-License-Identifier: CC-BY-SA-4.0
"""T3 (Andre 26.12): when BOSUN_LOG_REMOTE is set, every store commit is pushed there --
the offsite mirror of the memory. Fail-open: a push that cannot land warns on stderr but
never breaks (or rolls back) the write that produced it."""
import subprocess

from bosun.log import store


def _init_bare(path):
    subprocess.run(["git", "init", "-q", "--bare", str(path)], check=True)
    return str(path)


def test_commit_pushes_to_the_remote(tmp_path, monkeypatch):
    remote = _init_bare(tmp_path / "remote.git")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("BOSUN_LOG_REMOTE", remote)
    store.set_note("k1", "text one", ref="r")
    out = subprocess.run(["git", "-C", remote, "log", "--oneline"],
                         capture_output=True, text=True)
    assert "note set k1" in out.stdout, out.stdout + out.stderr
    store.set_note("k2", "text two", ref="r")
    out2 = subprocess.run(["git", "-C", remote, "log", "--oneline"],
                          capture_output=True, text=True)
    assert "note set k2" in out2.stdout, out2.stdout + out2.stderr


def test_push_failure_is_fail_open_and_visible(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("BOSUN_LOG_REMOTE", str(tmp_path / "nowhere.git"))
    row = store.set_note("k1", "text", ref="r")  # must not raise
    assert row and row["key"] == "k1"
    err = capsys.readouterr().err
    assert "warning" in err, err
    assert not (tmp_path / "nowhere.git").exists()


def test_no_remote_configured_means_no_push(tmp_path, monkeypatch):
    remote_dir = tmp_path / "remote.git"
    remote = _init_bare(remote_dir)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("BOSUN_LOG_REMOTE", raising=False)
    store.set_note("k1", "text", ref="r")
    out = subprocess.run(["git", "-C", remote, "log", "--oneline"],
                         capture_output=True, text=True)
    assert out.stdout.strip() == "", "an unconfigured remote must stay untouched"
