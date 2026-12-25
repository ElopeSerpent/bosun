# SPDX-License-Identifier: CC-BY-SA-4.0
"""The markdown export contract: role headings, reasoning blockquotes, one grouped tool section.

Run through the real entry point over the fixture tree, like every other read-face test:
the document bytes are the contract. The fixture turn is pinned in conftest (233 records,
one turn, 30 tool calls); nothing here is hand-cut.
"""
import re

from conftest import THREAD, TURN_1, cli


def test_export_writes_markdown_file(tmp_path):
    out = tmp_path / "turn.md"
    proc = cli("log", "markdown", THREAD, TURN_1, "-o", str(out))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "%s  %d bytes\n" % (out, out.stat().st_size)
    doc = out.read_text(encoding="utf-8")
    # the document identifies the turn and its sources
    assert doc.startswith("# Turn %s\n\n- thread: %s\n- rollout: rollout-" % (TURN_1, THREAD))
    assert "- items: 100 response items (10 message, 30 reasoning, 30 function_call, " \
           "30 function_call_output)" in doc
    # (1) every message's role becomes a heading
    assert "\n## user\n" in doc and "\n## assistant\n" in doc
    # (2) reasoning is included, as blockquotes under the assistant role
    assert "\n> Let's start by checking the environment and the repository.\n" in doc
    # (3) tool calls are one dedicated section: after the messages, never interleaved,
    # and every call of the turn is in it, paired with its output
    head, sep, tail = doc.partition("\n## tool calls\n")
    assert sep and "## user" not in tail and "## assistant" not in tail
    assert len(re.findall(r"(?m)^### \d+\. ", tail)) == 30
    assert tail.count('"cmd"') == 30 and tail.count("```text") >= 30
    # harness-written context is not conversation: the export is the turn itself
    assert "environment_context" not in doc and "skills_instructions" not in doc
    assert "Implement the incremental JSONL codec" in doc


def test_stdout_and_turn_prefix():
    proc = cli("log", "markdown", THREAD, TURN_1[:8])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("# Turn %s\n" % TURN_1)
    assert "\n## tool calls\n" in proc.stdout


def test_default_turn_is_the_newest():
    proc = cli("log", "markdown", THREAD)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("# Turn %s\n" % TURN_1)


def test_no_match_codes():
    miss = cli("log", "markdown", "00000000-0000-0000-0000-000000000009")
    assert miss.returncode == 1 and miss.stderr.startswith("bosun: ")   # no such rollout
    empty = cli("log", "markdown", THREAD, "00000000")
    assert empty.returncode == 2 and empty.stderr.startswith("bosun: ")  # turn matches nothing
