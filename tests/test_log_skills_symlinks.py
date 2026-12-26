# SPDX-License-Identifier: CC-BY-SA-4.0
"""Option D (Andre 26.12, PR#34 tracker): skill FILES live in the store
($CODEX_HOME/bosun/skills/<name>/SKILL.md -- git-versioned, T3-pushed) and the skills
root holds a per-skill SYMLINK into it -- the root stays a real shared directory for
default codex's builtins and other installations (nothing writes back into bosun), and
links are made with the python symlink API (windows-compatible wherever os.symlink is).
Relative targets survive a CODEX_HOME move. Legacy real directories are handled
honestly: set converts one that holds nothing but SKILL.md and refuses one with
neighbors; del keeps the old unlink-only behavior for them."""
import os
import subprocess

from conftest import cli

BODY = "---\nname: routing\ndescription: handle merged topics\n---\nsecret-unique-4711\n"


def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path / "codex"


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root)] + list(args),
                          capture_output=True, text=True)


def _seed_body(tmp_path):
    f = tmp_path / "body.md"
    f.write_text(BODY, encoding="utf-8")
    return str(f)


def test_set_stores_the_file_and_links_it_relatively(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    proc = cli("log", "skills", "set", "routing", _seed_body(tmp_path))
    assert proc.returncode == 0, proc.stderr
    store_file = home / "bosun" / "skills" / "routing" / "SKILL.md"
    link = home / "skills" / "routing"
    assert store_file.is_file() and store_file.read_text(encoding="utf-8") == BODY
    assert link.is_symlink()
    assert os.readlink(str(link)) == os.path.relpath(store_file.parent, link.parent)
    assert ".." in os.readlink(str(link))          # relative: survives a CODEX_HOME move
    assert (link / "SKILL.md").is_file()           # and resolves through
    assert "skill set routing" in _git(home / "bosun", "log", "--oneline").stdout


def test_set_repoints_an_existing_link(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (home / "skills").mkdir(parents=True, exist_ok=True)
    (home / "skills" / "routing").symlink_to(elsewhere, target_is_directory=True)
    proc = cli("log", "skills", "set", "routing", _seed_body(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert (home / "skills" / "routing").is_symlink()
    assert os.readlink(str(home / "skills" / "routing")) == os.path.relpath(
        home / "bosun" / "skills" / "routing", home / "skills")


def test_set_converts_legacy_dir_and_refuses_one_with_neighbors(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    legacy = home / "skills" / "routing"
    legacy.mkdir(parents=True)
    (legacy / "SKILL.md").write_text(BODY, encoding="utf-8")
    proc = cli("log", "skills", "set", "routing", _seed_body(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert legacy.is_symlink()
    assert (legacy / "SKILL.md").read_text(encoding="utf-8") == BODY  # resolves to the store
    with_neigh = home / "skills" / "other"
    with_neigh.mkdir(parents=True)
    other_body = BODY.replace("name: routing", "name: other")
    (with_neigh / "SKILL.md").write_text(other_body, encoding="utf-8")
    (with_neigh / "helper.sh").touch()
    other_file = tmp_path / "other.md"
    other_file.write_text(other_body, encoding="utf-8")
    bad = cli("log", "skills", "set", "other", str(other_file))
    assert bad.returncode == 1, (bad.returncode, bad.stderr)
    assert "adjacent files" in bad.stderr
    assert (with_neigh / "helper.sh").exists()  # the neighbor is untouched


def test_del_removes_link_and_store_file_with_a_commit(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    assert cli("log", "skills", "set", "routing", _seed_body(tmp_path)).returncode == 0
    proc = cli("log", "skills", "del", "routing")
    assert proc.returncode == 0, proc.stderr
    assert not (home / "skills" / "routing").exists()
    assert not (home / "bosun" / "skills" / "routing").exists()
    log = _git(home / "bosun", "log", "--oneline").stdout
    assert "skill set routing" in log and "skill del routing" in log


def test_del_legacy_keeps_neighbors(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    legacy = home / "skills" / "routing"
    legacy.mkdir(parents=True)
    (legacy / "SKILL.md").write_text(BODY, encoding="utf-8")
    (legacy / "helper.sh").touch()
    proc = cli("log", "skills", "del", "routing")
    assert proc.returncode == 0, proc.stderr
    assert not (legacy / "SKILL.md").exists()
    assert (legacy / "helper.sh").exists()  # never recursively delete scripts or neighbors


def test_get_and_query_work_through_links(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    assert cli("log", "skills", "set", "routing", _seed_body(tmp_path)).returncode == 0
    got = cli("log", "skills", "routing")
    assert got.returncode == 0 and got.stdout == BODY
    found = cli("--json", "log", "skills", "query", "merged")
    assert found.returncode == 0 and found.stdout.count('"routing"') >= 1
