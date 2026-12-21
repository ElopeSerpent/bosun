"""The known defects (docs/PROTOCOL.md#known-defects).

Two kinds, deliberately:

* `characterisation` asserts what the code does **now**, so a silent behaviour change inside the port
  is a red test rather than a surprise next month.
* `xfail(strict=True)` asserts what the code **should** do. It does not pass, is not counted as
  passing, and turns the suite red the moment someone fixes it without updating the ticket — which is
  the point: a fix has to be a decision, not a side effect (RELEASE-BAR #2: no feature before its test).

A fix keeps the `xfail` case, deletes its marker, and **deletes the `characterisation` case** that
asserted the broken behaviour: a test of a removed bug only ever negotiates for it.
"""
import asyncio
import builtins
import contextlib
import datetime
import json
import os
import subprocess

import pytest
from conftest import FIXTURES, GOLDEN, ROOT, THREAD, cli, rec, tree

from bosun import cli as CLI
from bosun import rollout as R


# ---- D1: `--inclusive` cannot be turned off (`type=bool` makes "false" truthy) ----------------------
# D1 is about `--before` over SEVERAL turns. The shipped fixture (T5) is a single exec turn, so these
# run on a synthetic three-turn tree: the defect is tested on its own shape instead of on somebody's
# thread, and the numbers no longer move when a real rollout replaces a fixture.
TID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture()
def threeturns(tmp_path):
    return tree(tmp_path, [rec(0, "turn_context", {"turn_id": "t1"}),
                           rec(1, "turn_context", {"turn_id": "t2"}),
                           rec(2, "turn_context", {"turn_id": "t3"})])


def n_rows(threeturns, *args):
    return len(json.loads(cli("--json", "turns", TID, *args, sessions=threeturns).stdout))


def test_d1_before_is_exclusive_by_default(threeturns):
    """`--before X` means before X: the boundary turn is not in the output."""
    assert n_rows(threeturns, "--before", "t2") == 1


def test_d1_inclusive_can_be_turned_on_and_off(threeturns):
    """The flag does what it says in all four writings, including the negations."""
    assert n_rows(threeturns, "--before", "t2", "--inclusive") == 2
    assert n_rows(threeturns, "--before", "t2", "--inclusive", "true") == 2
    assert n_rows(threeturns, "--before", "t2", "--inclusive", "false") == 1
    assert n_rows(threeturns, "--before", "t2", "--inclusive", "0") == 1


def test_d1_inclusive_without_before_is_harmless(threeturns):
    """With no boundary the flag has nothing to include: all three turns, exit 0."""
    assert n_rows(threeturns, "--inclusive") == 3


def test_d1_a_word_that_is_not_a_boolean_is_an_error(threeturns):
    """It refuses rather than guessing: `bool("maybe")` was the original sin."""
    assert cli("--json", "turns", TID, "--before", "t2",
               "--inclusive", "maybe", sessions=threeturns).returncode == 2


def test_before_that_matches_nothing_refuses(threeturns):
    """A typo'd boundary is an error, not the whole thread (ruling 2026-12-12).

    The old behaviour returned every row, so a mistyped turn id silently meant "everything" —
    and the caller of `--before` is a revert script, where everything is the maximum damage.
    """
    p = cli("--json", "turns", TID, "--before", "ffffffff", sessions=threeturns)
    assert p.returncode == 1 and p.stdout == ""
    assert p.stderr.count("\n") == 1 and "no turn" in p.stderr and "ffffffff" in p.stderr


def test_before_that_matches_the_last_turn(threeturns):
    """A boundary on the last turn is still a boundary: exclusive drops it, inclusive keeps it."""
    assert len(json.loads(cli("--json", "turns", TID, "--before", "t3",
                              sessions=threeturns).stdout)) == 2
    assert len(json.loads(cli("--json", "turns", TID, "--before", "t3", "--inclusive",
                              sessions=threeturns).stdout)) == 3


# ---- D2: an idless `turn_context` crashed `--before` (fixed 2026-12-12) ----------------------------
@pytest.fixture()
def idless(tmp_path):
    return tree(tmp_path, [rec(0, "turn_context", {}),
                           rec(1, "turn_context", {"turn_id": "t1"})])


def test_d2_an_idless_turn_is_not_a_boundary(idless):
    """A turn with no id matches nothing: it is neither the boundary nor "before" it. v0 read
    `.startswith` off `None` and printed a traceback where the contract is a list of turns."""
    rows = json.loads(cli("--json", "turns", TID, "--before", "t1", sessions=idless).stdout)
    assert [r["turn_id"] for r in rows] == [None]
    assert len(json.loads(cli("--json", "turns", TID, "--before", "t1", "--inclusive",
                              sessions=idless).stdout)) == 2


def test_d2_no_id_and_no_match_refuses_instead_of_crashing(idless):
    """A boundary that is nowhere in the file is the ruling (exit 1, one line) even when the first
    turn carries no id — that is the case v0 turned into an `AttributeError` stack."""
    p = cli("turns", TID, "--before", "zz", sessions=idless)
    assert p.returncode == 1
    assert p.stderr.startswith("bosun: ") and p.stderr.count("\n") == 1
    assert "Traceback" not in p.stderr


def test_turns_without_before_survives_an_idless_turn(idless):
    """The same file is fine without `--before`: the crash was in the filter, not the index."""
    assert len(json.loads(cli("--json", "turns", TID, sessions=idless).stdout)) == 2


# ---- D3: `grep --days` does not filter by date -----------------------------------------------------
NEEDLE = json.dumps(rec(0, "response_item", {"type": "message", "role": "user",
                              "content": [{"type": "input_text", "text": "needle here"}]})) + "\n"


def dated_tree(tmp_path, dates):
    """A sessions root with one needle rollout per date string, laid out YYYY/MM/DD/."""
    root = tmp_path / "sessions"
    for i, ds in enumerate(dates):
        y, m, d = ds.split("-")
        day = root / y / m / d
        day.mkdir(parents=True, exist_ok=True)
        (day / ("rollout-%sT00-00-00-00000000-0000-0000-0000-00000000000%d.jsonl" % (ds, i))
         ).write_text(NEEDLE)
    return root


def test_d3_days_is_a_window_over_the_session_date(tmp_path):
    """A 400-day-old rollout is out of a 30-day window; `--days 0` has no window at all.

    The dates come from today so this cannot rot: the old file is always far outside, the new
    one always inside. `--days 0` used to mean "the newest 40", which silently dropped results.
    """
    today = datetime.date.today()
    root = dated_tree(tmp_path, [today.strftime("%Y-%m-%d"),
                                 (today - datetime.timedelta(days=400)).strftime("%Y-%m-%d")])
    hits = {k: json.loads(cli("--json", "grep", "needle", "--days", k, sessions=root).stdout)["matches"]
            for k in ("30", "0")}
    assert hits == {"30": 1, "0": 2}


def test_d3_window_edges_are_inclusive_by_session_date(tmp_path):
    """`--days N` covers today back to today-(N-1), both ends included; 0 means everything."""
    ref = datetime.date(2026, 12, 12)
    root = dated_tree(tmp_path, ["2026-12-12", "2026-12-11", "2026-12-09",
                                 "2026-12-08", "2026-12-07"])
    assert len(R.grep_files(days=1, root=root, today=ref)) == 1
    assert len(R.grep_files(days=4, root=root, today=ref)) == 3
    assert len(R.grep_files(days=5, root=root, today=ref)) == 4
    assert len(R.grep_files(days=6, root=root, today=ref)) == 5
    assert len(R.grep_files(days=0, root=root, today=ref)) == 5


def test_d3_session_date_comes_from_the_name_not_the_mtime(tmp_path):
    """These files get copied; a copy must keep the session it belongs to.

    The file below was written seconds ago and sits in a 2026/12/01 directory, but its name
    says 2025-01-01, and that is the date the window filters on.
    """
    root = tree(tmp_path, [], name="rollout-2025-01-01T00-00-00-%s.jsonl" % THREAD)
    p = sorted(root.glob("*/*/*/*.jsonl"))[0]
    assert R.session_date(p) == datetime.date(2025, 1, 1)
    assert len(R.grep_files(days=30, root=root, today=datetime.date(2026, 12, 12))) == 0


# ---- D4: a grep hit reports the thread id (fixed 2026-12-12) ---------------------------------------
def test_d4_a_hit_carries_the_thread_id():
    """One tool, one name for a thread. `threads` and `stats` already reported the 36-char id; grep
    reported the filename minus `rollout-` chopped at 46, so the same file had two identities."""
    _, hits, _by = R.grep("instructions", role="developer", files=R.grep_files(root=FIXTURES, days=0))
    assert hits[0]["thread"] == THREAD


def test_d4_what_grep_reports_is_what_the_other_commands_take():
    """The shape is not the point; the hand-off is. Read a hit, pass it to `rollout_path`, get the
    file back — that is the caller that made this a defect rather than a cosmetic complaint."""
    _, hits, _by = R.grep("instructions", role="developer", files=R.grep_files(root=FIXTURES, days=0))
    want = sorted(FIXTURES.glob("2026/*/*/*.jsonl"))[0]
    assert os.path.abspath(R.rollout_path(hits[0]["thread"], root=FIXTURES)) == os.path.abspath(want)


def test_d4_the_human_table_prints_an_id_that_still_resolves():
    """The table truncates the id to its 16 columns, and a prefix still resolves — a reader who
    copies it off the terminal can paste it into `turns`."""
    p = cli("grep", "--days", "0", "--role", "developer", "instructions")
    assert p.returncode == 0
    printed = p.stdout.split()[1]
    assert printed == THREAD[:16]
    assert os.path.abspath(R.rollout_path(printed, root=FIXTURES)) == os.path.abspath(
        sorted(FIXTURES.glob("2026/*/*/*.jsonl"))[0])


# ---- D5: `free --json` reports live=0 whatever the server says -------------------------------------
class FakeServer:
    """The four methods `_live` uses, with the shapes in docs/PROTOCOL.md#app-server-surface."""

    def __init__(self, statuses):
        self.statuses = statuses

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def hello(self):
        return None

    async def loaded(self, limit=50):
        return list(self.statuses)

    async def status(self, tid):
        return {"name": tid, "path": "/x/%s" % tid}, self.statuses[tid]


def free(args, statuses):
    srv = FakeServer(statuses)
    out = {}

    class Cap:
        def __init__(self, real):
            self.real = real

        def write(self, s):
            out["s"] = out.get("s", "") + s
            return len(s)

        def flush(self):
            pass
    import sys
    real, sys.stdout = sys.stdout, Cap(sys.stdout)
    try:
        rc = asyncio.run(CLI._live("free", args, server=srv))
    finally:
        sys.stdout = real
    return rc, out.get("s", "")


def test_d5_free_reports_busy_in_both_faces():
    """One active thread: the human report and `--json` agree, and both exit 1.

    It used to be that `free --json` took `--json` as the positional filter (cli read the
    filter before the flag was stripped), so it counted nothing and exited 0 while busy.
    """
    rc, text = free([], {"t1": "active"})
    assert "BUSY: loaded 1, live 1" in text and rc == 1
    rc, text = free(["--json"], {"t1": "active"})
    assert rc == 1 and '"status": "active"' in text


def test_d5_free_filter_still_filters_after_a_flag():
    """A positional filter still works, and a flag in front of it is not the filter."""
    assert free(["t1"], {"t1": "active", "t2": "idle"})[0] == 1
    assert free(["other"], {"t1": "active", "t2": "idle"})[0] == 0
    assert free(["--json", "t1"], {"t1": "active", "t2": "idle"})[0] == 1
    assert free(["--json", "other"], {"t1": "active", "t2": "idle"})[0] == 0


def test_free_is_0_when_everything_is_idle():
    assert free([], {"t1": "idle", "t2": "notLoaded"})[0] == 0


# ---- D6: the venv re-exec, and the stale premise under it -----------------------------------------
@contextlib.contextmanager
def no_websockets():
    """The re-exec branches are about an interpreter *without* `websockets`. Whether this one has it
    is an accident of the box (system python3 does, 15.0.1; the old venv did not), so the test makes
    the condition true instead of assuming it."""
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "websockets":
            raise ImportError("blocked for the test")
        return real(name, *a, **k)
    builtins.__import__ = fake
    try:
        yield
    finally:
        builtins.__import__ = real


def test_d6_reexec_guard_stops_the_loop(monkeypatch):
    """BOSUN_REEXEC=1 means "we already re-exec'd once", so the second pass names the interpreter
    and leaves instead of exec'ing forever (v0 had no such guard).

    It said `COMPANION_REEXEC` — a stale name from the rename — so the guard never fired and this
    test `execv`'d the *pytest process* over into `bosun live` against :4500: the suite stopped
    printing, exited 0 with 33 of its 72 tests run, and made a live call on the room's own runtime
    (measured 16.12: `pytest -s ...::test_d6_reexec_guard_stops_the_loop` printed
    `BUSY: loaded 1, live 1` and rc 0, and every later file silently went unrun)."""
    from bosun import cli as _c
    monkeypatch.setenv("BOSUN_REEXEC", "1")
    with no_websockets(), pytest.raises(SystemExit) as e:
        _c._reexec_for_websockets(["live"])
    assert e.value.code == 1


def test_d6_no_venv_is_named_not_executed(monkeypatch):
    from bosun import cli as _c
    import os as _os
    monkeypatch.delenv("BOSUN_REEXEC", raising=False)
    monkeypatch.setattr(_os.path, "exists", lambda p: False)
    with no_websockets(), pytest.raises(SystemExit) as e:
        _c._reexec_for_websockets(["live"])
    assert e.value.code == 1


def test_live_face_without_a_token_dies_in_one_line():
    """The premise under D6 was "system python has no websockets" — it does (15.0.1, Debian
    `python3-websockets`), so the default interpreter takes the live path directly. It must still
    fail as one line, and must never open a socket here: no token file, and :4500 is the live runtime.
    """
    env = dict(os.environ, BOSUN_TOKEN_FILE="/nonexistent/companion-token")
    env.pop("CODEX_APP_SERVER_URL", None)
    q = subprocess.run([str(ROOT / "bin" / "bosun"), "live"], capture_output=True,
                       text=True, env=env, cwd=str(ROOT), timeout=30)
    assert q.returncode == 1
    assert q.stderr.startswith("bosun: ") and "Traceback" not in q.stderr


# ---- D8: a cut grep snippet carries a `…` (fixed 2026-12-12) ---------------------------------------
# The characterisation test that pinned the old behaviour ("the cut is invisible") went with the fix:
# its premise is false, and a test of a removed bug only ever negotiates for it.
D8_TEXT = "needle " + ("abcdefghij " * 45)          # 502 chars: any 40-char snippet is a cut


@pytest.fixture()
def long_message(tmp_path):
    return tree(tmp_path, [rec(0, "response_item", {"type": "message", "role": "user", "content":
                [{"type": "input_text", "text": D8_TEXT}]})])


def d8_hits(root, pattern, snippet):
    return R.grep(pattern, files=R.grep_files(root=root, days=0), snippet=snippet)[1]


def test_d8_a_cut_snippet_is_marked(long_message):
    """v0 sliced the text to `snippet` **before** `cap()` saw it, so the marker could not fire and a
    502-char message read exactly like a 40-char one. `cap()` gets the tail now."""
    _, hits, _by = R.grep("needle", files=R.grep_files(root=long_message, days=0), snippet=40)
    assert len(hits) == 1
    assert len(hits[0]["snippet"]) <= 40
    assert hits[0]["snippet"].endswith("…")


def test_d8_a_snippet_that_fits_is_not_marked(long_message):
    """The other half of the contract: `…` means *cut*, not *long*. Same message, a budget big
    enough to hold all of it."""
    hits = d8_hits(long_message, "needle", 600)
    assert len(hits) == 1
    assert not hits[0]["snippet"].endswith("…")
    assert hits[0]["snippet"] == D8_TEXT.strip()


def test_d8_a_late_hit_is_still_in_the_snippet(tmp_path):
    """Capping the tail must not move the window. The snippet still starts 40 chars before the match,
    still contains the match, and is still held to `snippet` bytes."""
    root = tree(tmp_path, [rec(0, "response_item", {"type": "message", "role": "user", "content":
                 [{"type": "input_text", "text": "x" * 500 + "needle " + ("y" * 40)}]})])
    hits = d8_hits(root, "needle", 80)
    assert len(hits) == 1
    assert hits[0]["snippet"].startswith("x" * 40)
    assert "needle" in hits[0]["snippet"]
    assert len(hits[0]["snippet"]) <= 80
    assert hits[0]["snippet"].endswith("…")


# ---- D9: `threads` shows the human prompt (fixed 2026-12-12) ---------------------------------------
def test_d9_first_prompt_is_the_human_prompt():
    """A real rollout writes its harness blocks as `role=user` BEFORE the prompt (`environment_context`
    at ordinal 4, the floor at 5, the human at 8), so `scan_thread` printed markup where it should print
    the question. Attribution now follows `turn_index`: only a user message after the first
    `turn_context` counts."""
    row = R.scan_thread(sorted(FIXTURES.glob("2026/*/*/*.jsonl"))[0])
    assert row["first_prompt"].startswith("Implement the incremental JSONL codec")


def test_d9_a_file_with_no_turn_context_keeps_the_old_answer(tmp_path):
    """A rollout written before `turn_context` existed has nothing to attribute by, and the first
    `role=user` record IS the prompt there. The fallback is not a concession, it is the other half of
    the rule."""
    root = tree(tmp_path, [rec(0, "response_item", {"type": "message", "role": "user", "content":
                 [{"type": "input_text", "text": "the prompt, and the only one"}]})])
    row = R.scan_thread(sorted(root.glob("*/*/*/*.jsonl"))[0])
    assert row["first_prompt"] == "the prompt, and the only one"


def test_d9_a_rolled_window_falls_back_instead_of_going_blank(tmp_path):
    """A rolled window carries the floor and its own turn, and may hold no human message after the
    `turn_context` at all. `threads` is a table you scan: a column that is never blank beats a blank
    that is technically correct."""
    root = tree(tmp_path, [rec(0, "response_item", {"type": "message", "role": "user", "content":
                 [{"type": "input_text", "text": "<environment_context> floor</environment_context>"}]}),
                 rec(1, "turn_context", {"turn_id": "t1"})])
    row = R.scan_thread(sorted(root.glob("*/*/*/*.jsonl"))[0])
    assert row["first_prompt"].startswith("<environment_context>")
    assert row["turns"] == 1
