import json
import os
import stat
from types import SimpleNamespace

import pytest

from bosun import rollout as R


def _write(tmp_path, lines):
    f = tmp_path / "rollout-x.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return f


def test_scan_clean_and_remove(tmp_path):
    bad = {"timestamp": "t1", "ordinal": 1, "type": "event_msg",
           "payload": {"type": "task_complete", "last_agent_message": None,
                       "error": {"message": json.dumps({"error": {"code": 400, "message": "Cannot determine type of 'item'", "type": "invalid_request_error"}}),
                                 "codex_error_info": "other"}}}
    good1 = {"timestamp": "t0", "ordinal": 0, "type": "event_msg", "payload": {"type": "task_started"}}
    good2 = {"timestamp": "t2", "ordinal": 2, "type": "response_item", "payload": {"type": "message"}}
    f = _write(tmp_path, [good1, bad, good2])
    found = R.scan_errors(f)
    assert [i for i, _ in found] == [2]
    ts, ptype, code, msg = R.error_brief(found[0][1])
    assert (ptype, code) == ("task_complete", "400") and "Cannot determine" in msg
    backup, removed, kept = R.clean_errors(f)
    assert removed == 1 and kept == 2
    assert backup is not None and open(backup).read().count("codex_error_info") == 1
    assert R.scan_errors(f) == []
    assert sum(1 for _ in open(f)) == 2


def test_renumber_leaves_contiguous_ordinals(tmp_path):
    lines = []
    for n in range(4):
        lines.append({"timestamp": "t%d" % n, "ordinal": n * 2, "type": "event_msg",
                      "payload": {"type": "x%d" % n, **({"error": {"message": "{}", "codex_error_info": "other"}} if n == 1 else {})}})
    f = tmp_path / "rollout-y.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    assert (removed, kept) == (1, 3)
    ords = [json.loads(l)["ordinal"] for l in open(f) if l.strip()]
    assert ords == [0, 1, 2]


# --- review 22.12 (cgpt, PR #1): regression tests for the findings -------------------

def _err(msg="{}"):
    return {"timestamp": "t1", "ordinal": 0, "type": "event_msg",
            "payload": {"type": "task_complete", "error": {"message": msg}}}


def test_null_error_is_not_an_offender(tmp_path):
    """P1: a producer serialising an absent error as null must not lose successful
    task_complete records to the default cleanup."""
    null_err = {"timestamp": "t0", "ordinal": 0, "type": "event_msg",
                "payload": {"type": "task_complete", "error": None}}
    f = _write(tmp_path, [null_err, _err()])
    assert [i for i, _ in R.scan_errors(f)] == [2]
    backup, removed, kept = R.clean_errors(f)
    assert (removed, kept) == (1, 1)
    assert json.loads(open(f).read())["payload"]["error"] is None


def test_odd_shapes_do_not_crash(tmp_path):
    """P2: JSON scalars, string errors, null and array messages — reporting and even
    --dry-run must survive them."""
    f = tmp_path / "rollout-z.jsonl"
    f.write_text("\n".join([
        "null",
        '"a string"',
        json.dumps({"timestamp": "t1", "payload": {"type": "task_complete", "error": "plain string"}}),
        json.dumps({"timestamp": "t2", "payload": {"type": "task_complete",
                 "error": {"message": None}}}),
        json.dumps({"timestamp": "t3", "payload": {"type": "task_complete",
                 "error": {"message": "[1,2]"}}}),
    ]) + "\n")
    found = R.scan_errors(f)
    assert [i for i, _ in found] == [3, 4, 5]
    for _, rec in found:
        _ts, ptype, _code, msg = R.error_brief(rec)      # must not raise
        assert ptype == "task_complete" and isinstance(msg, str)


def test_renumber_advances_only_on_assigned(tmp_path):
    """P2: a torn line between ordinal-bearing records consumes no ordinal and survives
    byte-identical — the contiguous sequence stays contiguous."""
    good0 = {"timestamp": "t0", "ordinal": 0, "type": "event_msg", "payload": {"type": "a"}}
    good2 = {"timestamp": "t2", "ordinal": 2, "type": "event_msg", "payload": {"type": "b"}}
    torn = '{"torn": '
    f = tmp_path / "rollout-w.jsonl"
    f.write_bytes("\n".join([json.dumps(good0), json.dumps(_err()), torn,
                              json.dumps(good2)]).encode() + b"\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    assert (removed, kept) == (1, 3)
    lines = f.read_bytes().decode().splitlines()
    assert lines[1] == torn                              # untouched, not U+FFFD-replaced
    assert [json.loads(l)["ordinal"] for l in (lines[0], lines[2])] == [0, 1]


def test_undecodable_bytes_survive(tmp_path):
    """P2: surviving lines are raw bytes — a truncated multibyte char must not become
    U+FFFD when another record is removed."""
    good0 = {"timestamp": "t0", "ordinal": 0, "type": "event_msg", "payload": {"type": "a"}}
    f = tmp_path / "rollout-v.jsonl"
    torn_bytes = b'{"half": "\xc3\xa4'                 # truncated multibyte char
    f.write_bytes(json.dumps(good0).encode() + b"\n" + json.dumps(_err()).encode()
                  + b"\n" + torn_bytes + b"\n")
    backup, removed, kept = R.clean_errors(f)
    assert (removed, kept) == (1, 2)
    assert torn_bytes in f.read_bytes()
    assert open(backup, "rb").read().count(b"task_complete") == 1


def test_permissions_survive_cleaning(tmp_path):
    """P1: cleaning a 0600 rollout must not install umask permissions on it."""
    f = tmp_path / "rollout-u.jsonl"
    f.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")
    os.chmod(f, 0o600)
    R.clean_errors(f)
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600


def test_backups_are_not_thread_files(tmp_path):
    """P1: the .bkp backup must not shadow the cleaned file in thread lookups, or
    tail/stats/grep read the uncleaned backup after doctor ran."""
    tid = "00000000-0000-0000-0000-000000000001"
    d = tmp_path / "2026" / "12" / "22"
    d.mkdir(parents=True)
    name = "rollout-2026-12-22T00-00-00-%s.jsonl" % tid
    (d / name).write_text("{}\n")
    (d / (name + ".bkp-20261222T000000Z")).write_text("{}\n")
    assert R.rollout_path(tid, root=tmp_path) == str(d / name)


def test_concurrent_change_aborts(tmp_path, monkeypatch):
    """P1: a source that changes while doctor reads it (runtime appending) aborts with
    the file untouched — os.replace must not silently discard the append."""
    f = tmp_path / "rollout-t.jsonl"
    before = json.dumps(_err()) + "\n"
    f.write_text(before)
    real_stat = os.stat
    calls = []

    def fake_stat(p, *a, **k):
        st = real_stat(p)
        calls.append(1)
        if len(calls) == 1:
            return st
        return SimpleNamespace(st_size=st.st_size + 1, st_mtime_ns=st.st_mtime_ns + 10 ** 6,
                           st_dev=st.st_dev, st_ino=st.st_ino,
                           st_ctime_ns=st.st_ctime_ns)

    monkeypatch.setattr(R.os, "stat", fake_stat)
    with pytest.raises(RuntimeError):
        R.clean_errors(f)
    assert f.read_text() == before                       # untouched, no backup taken


# --- review 22.12 round 2 (cgpt re-review of the fixed branch): regressions ----------

def test_cr_line_does_not_shift_deletions(tmp_path):
    """P1: one line shape for scan and removal — a lone CR must not split a line in
    the scanner only, or cleanup deletes the record next door."""
    good = json.dumps({"timestamp": "t2", "ordinal": 1, "type": "event_msg",
                       "payload": {"type": "b"}}).encode()
    f = tmp_path / "rollout-cr.jsonl"
    f.write_bytes(b'{}\r \n' + json.dumps(_err()).encode() + b"\n" + good + b"\n")
    assert [i for i, _ in R.scan_errors(f)] == [2]        # LF-split: the CR line is one
    backup, removed, kept = R.clean_errors(f)
    assert (removed, kept) == (1, 2)
    data = f.read_bytes()
    assert b"task_complete" not in data and good + b"\n" in data


def test_invalid_utf8_is_torn_not_deleted(tmp_path):
    """P2: strict decode — a raw 0xff line is torn (reported, preserved), never an
    offender that replacement-decoding would make parseable and doctor would delete."""
    bad_utf8 = b'{"payload": {"type": "task_complete", "error": {"message": "\xff"}}}\n'
    f = tmp_path / "rollout-ff.jsonl"
    f.write_bytes(json.dumps(_err()).encode() + b"\n" + bad_utf8)
    assert R.count_torn(f) == 1
    assert [i for i, _ in R.scan_errors(f)] == [1]        # only the real error
    backup, removed, kept = R.clean_errors(f)
    assert bad_utf8 in f.read_bytes()                     # byte-identical survivor


def test_symlink_target_is_cleaned(tmp_path):
    """P2: a symlink path cleans its target; os.replace must not sever the link."""
    real = tmp_path / "rollout-real.jsonl"
    real.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")
    link = tmp_path / "rollout-link.jsonl"
    link.symlink_to(real)
    backup, removed, kept = R.clean_errors(str(link))
    assert removed == 1 and R.scan_errors(real) == []
    assert link.is_symlink() and link.resolve() == real.resolve()
    assert backup.startswith(str(real))


def test_predictable_tmp_not_clobbered(tmp_path):
    """P1: staging uses a unique mkstemp file — a pre-existing .doctor-tmp path is
    not truncated, and two concurrent doctors cannot share an inode."""
    f = tmp_path / "rollout-t2.jsonl"
    f.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")
    squat = tmp_path / (f.name + ".doctor-tmp")
    squat.write_text("do not clobber")
    R.clean_errors(f)
    assert squat.read_text() == "do not clobber"
    assert R.scan_errors(f) == []


def test_change_during_staging_aborts(tmp_path, monkeypatch):
    """P1: the second gate — a source that changes while the replacement is staged
    aborts before os.replace; the rollout is untouched, the backup kept, no tmp left."""
    f = tmp_path / "rollout-t3.jsonl"
    before = json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n"
    f.write_text(before)
    real_stat = os.stat
    calls = []

    def fake_stat(p, *a, **k):
        st = real_stat(p)
        calls.append(1)
        if len(calls) <= 2:                    # st0 + first gate: unchanged
            return st
        return SimpleNamespace(st_size=st.st_size + 1, st_mtime_ns=st.st_mtime_ns + 10 ** 6,
                           st_dev=st.st_dev, st_ino=st.st_ino,
                           st_ctime_ns=st.st_ctime_ns)

    monkeypatch.setattr(R.os, "stat", fake_stat)
    with pytest.raises(RuntimeError):
        R.clean_errors(f)
    assert f.read_text() == before
    assert not list(tmp_path.glob(".doctor-*"))           # staging file removed
    backups = list(tmp_path.glob("*.bkp-*"))
    assert len(backups) == 1 and backups[0].read_text() == before


# --- review 22.12 round 3 (cgpt re-review of round-2 code): regressions ---------------

def test_append_between_scan_and_clean_aborts(tmp_path, monkeypatch):
    """P1 (CLI flow): an error record appended between the report scan and the cleanup
    must abort the cleanup — it was never reported, so it must not be removed."""
    import contextlib
    import io
    from bosun import cli as C
    f = tmp_path / "rollout-r3.jsonl"
    f.write_text(json.dumps(_err()) + "\n")
    real_scan = R.scan_errors
    appended = []

    def scan_then_append(path):
        found = real_scan(path)
        if not appended:
            appended.append(1)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"timestamp": "t9", "ordinal": 1, "type": "event_msg",
                                     "payload": {"type": "task_complete",
                                                 "error": {"message": "{}"}}}) + "\n")
        return found

    monkeypatch.setattr(R, "scan_errors", scan_then_append)
    a = SimpleNamespace(rollout=str(f), dry_run=False, renumber=False, json=False)
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        rc = C.cmd_doctor(a)
    assert rc == 1
    lines = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    assert len(lines) == 2 and all(l["payload"].get("error") for l in lines)
    assert not list(tmp_path.glob("*.bkp-*"))          # aborted before any staging


def test_nan_constant_is_torn_not_deleted(tmp_path):
    """P2: NaN/Infinity are Python-legal, JSON-illegal — such a line is torn
    (reported, preserved), never an offender."""
    nan_line = b'{"timestamp":"t1","payload":{"type":"task_complete","error":NaN}}\n'
    f = tmp_path / "rollout-nan.jsonl"
    f.write_bytes(json.dumps(_err()).encode() + b"\n" + nan_line)
    assert R.count_torn(f) == 1
    assert [i for i, _ in R.scan_errors(f)] == [1]
    backup, removed, kept = R.clean_errors(f)
    assert nan_line in f.read_bytes()


def test_renumber_preserves_odd_number_bytes(tmp_path):
    """P2: renumbering edits only the ordinal token — 1e400 must not become Infinity
    on the way, and an ambiguous (nested-duplicate) ordinal line passes through."""
    odd = b'{"timestamp":"t0","ordinal":7,"value":1e400,"payload":{"type":"a"}}'
    amb = b'{"timestamp":"t1","ordinal":3,"nested":{"ordinal":9},"payload":{"type":"b"}}'
    f = tmp_path / "rollout-f3.jsonl"
    f.write_bytes(json.dumps(_err()).encode() + b"\n" + odd + b"\n" + amb + b"\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    data = f.read_bytes()
    assert b'"value":1e400' in data                    # not Infinity
    assert b'"ordinal":0' in data                      # 7 -> 0
    # the structural matcher renumbers the TOP-LEVEL ordinal even when a nested one
    # exists (round 4), and leaves the nested 9 alone
    assert b'"ordinal":1,"nested":{"ordinal":9}' in data


def test_foreign_ownership_aborts_before_replace(tmp_path, monkeypatch):
    """P2: when uid/gid cannot be kept (doctor as another account), abort before
    replace — no half-made backup, rollout untouched."""
    f = tmp_path / "rollout-own.jsonl"
    f.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")

    def deny(p, uid, gid, *a, **k):
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(R.os, "chown", deny)
    with pytest.raises(RuntimeError):
        R.clean_errors(f)
    assert R.scan_errors(f) != []                      # untouched: the error is still there
    assert not list(tmp_path.glob(".doctor-*"))
    assert not list(tmp_path.glob("*.bkp-*"))          # partial backup removed


# --- review 22.12 round 4 (cgpt re-review of round-3 code): regressions ---------------

def test_nested_ordinal_not_touched_and_full_token_matched(tmp_path):
    """P1: renumbering edits the COMPLETE token of the TOP-LEVEL ordinal — a nested
    "ordinal" is never a candidate, 7.5 becomes 0 whole (not 0.5), a top-level null
    passes the line through."""
    nested = b'{"timestamp":"t0","ordinal":null,"payload":{"ordinal":123,"type":"a"}}'
    sevenfive = b'{"timestamp":"t1","ordinal":7.5,"payload":{"type":"b"}}'
    f = tmp_path / "rollout-o4.jsonl"
    f.write_bytes(json.dumps(_err()).encode() + b"\n" + nested + b"\n" + sevenfive + b"\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    data = f.read_bytes()
    assert b'"ordinal":123' in data                 # nested: untouched
    assert b'"ordinal":null' in data                # top-level null: line passed through
    assert b'"ordinal":0,"payload"' in data         # 7.5 -> 0, complete token
    assert b"0.5" not in data


def test_vertical_tab_line_is_torn(tmp_path):
    """P2: \\x0b is not JSON whitespace — a line padded with it is torn, reported and
    preserved, never an offender."""
    vt = b'\x0b{"payload":{"type":"task_complete","error":{"message":"x"}}}\n'
    f = tmp_path / "rollout-vt.jsonl"
    f.write_bytes(vt + json.dumps(_err()).encode() + b"\n")
    assert R.count_torn(f) == 1
    assert [i for i, _ in R.scan_errors(f)] == [2]
    backup, removed, kept = R.clean_errors(f)
    assert (removed, kept) == (1, 1)
    assert vt in f.read_bytes()                     # torn line preserved byte-identical


def test_deep_nesting_does_not_abort(tmp_path):
    """P2: a line too deep for the JSON decoder is unprocessable — torn, preserved,
    and the rest of the cleanup still runs."""
    deep = b'{"payload":' + b"[" * 50000 + b"]" * 50000 + b"}\n"   # > the decoder's limit
    f = tmp_path / "rollout-deep.jsonl"
    f.write_bytes(deep + json.dumps(_err()).encode() + b"\n")
    assert R.count_torn(f) == 1
    assert [i for i, _ in R.scan_errors(f)] == [2]
    backup, removed, kept = R.clean_errors(f)
    assert (removed, kept) == (1, 1)
    assert deep in f.read_bytes()


def test_surrogate_message_stays_printable(tmp_path):
    """P2: a lone surrogate in an error message (legal JSON escape) must not crash
    printing after the cleanup — error_brief returns UTF-8-encodable text."""
    rec = {"timestamp": "t1", "payload": {"type": "task_complete",
           "error": {"message": json.dumps({"error": {"code": 1, "message": "\ud800boom"}})}}}
    _ts, _ptype, _code, msg = R.error_brief(rec)
    msg.encode("utf-8")                             # would raise on a raw lone surrogate
    assert "boom" in msg


def test_change_key_includes_identity(tmp_path):
    """P2: the guard key must notice a same-size/same-mtime replacement (rename)."""
    a = tmp_path / "a.jsonl"
    a.write_text("x" * 100)
    b = tmp_path / "b.jsonl"
    b.write_text("y" * 100)
    os.utime(b, ns=(os.stat(a).st_atime_ns, os.stat(a).st_mtime_ns))
    assert R.source_key(a) != R.source_key(b)       # different inodes, same size+mtime


# --- review 22.12 round 5 (cgpt re-review of round-4 code): regressions ---------------

def test_nested_first_ordinal_still_renumbered(tmp_path):
    """P2: a nested "ordinal" BEFORE the top-level one must not stop the search —
    renumbering may not depend on object member order."""
    line = b'{"payload":{"ordinal":9,"type":"a"},"timestamp":"t1","ordinal":7}'
    f = tmp_path / "rollout-n5.jsonl"
    f.write_bytes(json.dumps(_err()).encode() + b"\n" + line + b"\n")
    backup, removed, kept = R.clean_errors(f, renumber=True)
    data = f.read_bytes()
    assert b'"ordinal":0}' in data                   # top-level 7 -> 0
    assert b'"ordinal":9' in data                    # nested: untouched


def test_all_report_fields_printable(tmp_path):
    """P2: ts/ptype/code carry whatever the record holds — a lone surrogate in any
    of them must not crash printing after the cleanup."""
    rec = {"timestamp": "\ud800t", "payload": {"type": "task_complete",
           "error": {"message": "boom"}}}
    for v in R.error_brief(rec):
        if isinstance(v, str):
            v.encode("utf-8")                        # would raise on a raw lone surrogate


def test_failed_backup_copy_leaves_nothing(tmp_path, monkeypatch):
    """P2: a copy failure (ENOSPC) must not leave a half backup under a normal
    .bkp- name — the backup is complete-or-absent."""
    f = tmp_path / "rollout-b5.jsonl"
    f.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")
    before = f.read_text()

    def boom(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(R.shutil, "copyfileobj", boom)
    with pytest.raises(OSError):
        R.clean_errors(f)
    assert f.read_text() == before                   # rollout untouched
    assert not list(tmp_path.glob("*.bkp-*"))        # no half backup


def test_mode_applied_after_ownership(tmp_path, monkeypatch):
    """P2: ownership is established while the file is still 0600; the source's mode
    is only applied after — no group-readable window under the wrong group."""
    f = tmp_path / "rollout-m5.jsonl"
    f.write_text(json.dumps(_err()) + "\n" + json.dumps({"ok": 1}) + "\n")
    src_mode = stat.S_IMODE(os.stat(f).st_mode)
    real_chown = os.chown
    modes_at_chown = []

    def spy_chown(p, uid, gid, *a, **k):
        modes_at_chown.append(stat.S_IMODE(os.stat(p).st_mode))
        return real_chown(p, uid, gid, *a, **k)

    monkeypatch.setattr(os, "chown", spy_chown)
    backup, removed, kept = R.clean_errors(f)
    assert modes_at_chown and all(m == 0o600 for m in modes_at_chown)
    assert stat.S_IMODE(os.stat(f).st_mode) == src_mode      # mode still preserved
    assert stat.S_IMODE(os.stat(backup).st_mode) == src_mode
