"""Shared fixtures: the fixture rollout tree, and the two ways to address them.

Nothing here imports the package: the read face is tested through the real entry point
(`bin/companion`, a subprocess) because exit codes and stdout formatting are the contract.
"""
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))                       # so tests can `import companion.rollout`
FIXTURES = ROOT / "tests" / "fixtures" / "sessions"
GOLDEN = ROOT / "tests" / "golden"

# The fixture: one redacted real rollout, 25 records. Numbers in the tests come from `jq` on this
# file (docs/PROTOCOL.md#rollout-surface), not from what companion prints.
THREAD = "01a250ef-7ebb-7990-a7b6-18f93cd84cc0"
TURN_1 = "01a250f2-7b52-7963-8034-22031ff42605"
TURN_2 = "01a25106-34c1-7272-8958-64721eb917dc"
TURN_3 = "01a25127-e472-7fe0-af76-531175bdfec1"


def cli(*args, sessions=FIXTURES, home=None):
    """Run the real entry point over the fixture tree. Returns CompletedProcess."""
    env = dict(os.environ)
    env.pop("COMPANION_REEXEC", None)
    if sessions is not None:
        env["CODEX_SESSIONS_DIR"] = str(sessions)
    return subprocess.run([str(ROOT / "bin" / "companion")] + [str(a) for a in args],
                          capture_output=True, text=True, env=env, cwd=str(ROOT))


def tree(tmp_path, lines, tid="00000000-0000-0000-0000-000000000001", name=None):
    """A one-file sessions tree laid out YYYY/MM/DD/, holding `lines` (list of dicts or raw str).
    Returns the sessions root, for `cli(..., sessions=...)`."""
    d = tmp_path / "sessions" / "2026" / "12" / "01"
    d.mkdir(parents=True, exist_ok=True)
    body = "".join((l if isinstance(l, str) else json.dumps(l)).rstrip("\n") + "\n" for l in lines)
    (d / (name or ("rollout-2026-12-01T00-00-00-%s.jsonl" % tid))).write_text(body)
    return tmp_path / "sessions"


def rec(ordinal, typ, payload, ts="2026-12-01T00:00:00.000Z"):
    return {"timestamp": ts, "ordinal": ordinal, "type": typ, "payload": payload}


def norm_mtime(text):
    """`mtime` in `threads` is the file's mtime; git does not store mtimes, so a golden that held a
    real one would go red on the next clone. Both sides become <MTIME>."""
    import re
    return re.sub(r'"mtime": "[^"]*"', '"mtime": "<MTIME>"', text)


def golden(name):
    return (GOLDEN / (name + ".json")).read_text().strip()


def json_of(proc):
    return json.loads(proc.stdout)
