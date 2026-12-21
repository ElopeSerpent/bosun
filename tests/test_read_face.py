"""The read face, against goldens generated from the pinned v0 (tests/golden.sh).

These are the four commands the release bar names (#2) plus `tail`. stdout and exit code are the
contract; a golden is byte-compared after normalizing the one field git cannot store (mtime).
"""
import json
import pathlib

from conftest import THREAD, cli, golden, norm_mtime


def test_threads_matches_golden():
    p = cli("--json", "threads")
    assert p.returncode == 0
    assert norm_mtime(p.stdout).strip() == golden("threads")


def test_turns_matches_golden():
    p = cli("--json", "turns", THREAD)
    assert p.returncode == 0
    assert p.stdout.strip() == golden("turns")


def test_grep_matches_golden():
    # --days 0: the golden is a date-independent contract, and the fixture tree has one
# session whose date will leave any default window eventually.
    p = cli("--json", "grep", "--days", "0", "--role", "developer", "instructions")
    assert p.returncode == 0
    assert p.stdout.strip() == golden("grep")


def test_stats_matches_golden():
    p = cli("--json", "stats", THREAD)
    assert p.returncode == 0
    assert p.stdout.strip() == golden("stats")


def test_tail_matches_golden():
    p = cli("--json", "tail", THREAD, "-n", "2", "--json-file", "-")
    assert p.returncode == 0
    assert p.stdout.strip() == golden("tail")


def test_threads_table_header_and_row():
    p = cli("threads")
    lines = p.stdout.rstrip("\n").split("\n")
    assert lines[0].startswith("THREAD")
    assert len(lines) == 2                      # one rollout in the fixture tree
    assert p.returncode == 0


def test_no_match_exits_2():
    assert cli("--json", "grep", "nomatch_zzzq").returncode == 2
    assert json.loads(cli("--json", "grep", "nomatch_zzzq").stdout) == {"matches": 0, "hits": []}


def test_unknown_thread_exits_1_with_one_line():
    p = cli("stats", "00000000-0000-0000-0000-000000000000")
    assert p.returncode == 1
    assert p.stderr.startswith("bosun: no rollout for thread ")
    assert p.stderr.count("\n") == 1


def test_empty_sessions_dir_exits_2(tmp_path):
    assert cli("--json", "threads", sessions=tmp_path).returncode == 2


def test_json_is_a_global_flag_and_goes_before_the_subcommand():
    """v0 put `--json` on the top-level parser, so `threads --json` is an argparse usage error and
    argparse exits 2. Ugly, but callers and hooks already type the working order."""
    assert cli("threads", "--json").returncode == 2


def test_one_json_shape_for_every_command():
    """D7 was: `stats --json` printed indented and nothing else did. Fixed 2026-12-12 — one reader,
    one shape. If someone re-indents a command, this is the test that says so."""
    for args in (["--json", "stats", THREAD], ["--json", "threads"],
                 ["--json", "turns", THREAD], ["--json", "grep", "Decoder"]):
        out = cli(*args).stdout.strip()
        assert "\n" not in out, "%s prints multi-line JSON" % " ".join(args)


def test_grep_tools_matches_golden():
    # --tools has no v0 parent (v0 grep searches message text only), so its golden is the package's,
    # like stats/tail/grep/threads. It pins the tool-call scope, by_tool, and the hit's tool/turn_id.
    p = cli("--json", "grep", "--tools", "--days", "0", "rev-parse")
    assert p.returncode == 0
    assert p.stdout.strip() == golden("grep_tools")
