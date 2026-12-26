# SPDX-License-Identifier: CC-BY-SA-4.0
"""Issue #4 (Andre 26.12): the skills interface grows the read it was missing --
`bosun log skills NAME` GETS a skill; search moves behind the explicit `query` verb.
Usage: [NAME | query QUERY | set NAME FILE | del NAME]. Tested through the real
entry point, raw and --json."""
import json

from conftest import cli

BODY = "---\nname: routing\ndescription: >-\n  Handle merged\n  topics\n---\nsecret-unique-4711\n"


def _seed(tmp_path, monkeypatch, name="routing", body=BODY):
    root = tmp_path / "codex" / "skills" / name
    root.mkdir(parents=True, exist_ok=True)
    (root / "SKILL.md").write_text(body, encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("HOME", str(tmp_path))
    return root / "SKILL.md"


def test_get_prints_the_skill_raw(tmp_path, monkeypatch):
    path = _seed(tmp_path, monkeypatch)
    proc = cli("log", "skills", "routing")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == path.read_text(encoding="utf-8")


def test_get_json_shape(tmp_path, monkeypatch):
    path = _seed(tmp_path, monkeypatch)
    proc = cli("--json", "log", "skills", "routing")
    assert proc.returncode == 0, proc.stderr
    row = json.loads(proc.stdout)
    assert row["name"] == "routing" and row["text"] == path.read_text(encoding="utf-8")
    assert row["path"].endswith("skills/routing/SKILL.md")


def test_get_missing_dies_nomatch(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    proc = cli("log", "skills", "nosuch-skill")
    assert proc.returncode == 2, (proc.returncode, proc.stderr)
    assert proc.stderr.startswith("bosun: ") and proc.stderr.count("\n") == 1


def test_query_verb_lists_and_bare_still_lists_all(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    _seed(tmp_path, monkeypatch, name="other",
          body="---\nname: other\ndescription: unrelated things\n---\nx\n")
    proc = cli("--json", "log", "skills", "query", "merged topics")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)[0]["name"] == "routing"
    everything = cli("--json", "log", "skills")
    assert everything.returncode == 0, everything.stderr
    assert len(json.loads(everything.stdout)) == 2


def test_a_bare_verb_alone_is_a_usage_error(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    proc = cli("log", "skills", "query")
    assert proc.returncode == 1, (proc.returncode, proc.stderr)
    assert proc.stderr.startswith("bosun: use skills [NAME | query QUERY | set NAME FILE | del NAME]")
