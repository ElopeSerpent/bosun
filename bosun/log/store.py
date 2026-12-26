# SPDX-License-Identifier: CC-BY-SA-4.0
"""Set-only notes and topic slots. One Git commit per change, under CODEX_HOME/bosun."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from . import home

SLOTS = 25
_HEADING = re.compile(r"^(?:==|##)[ \t]+(.+?)(?:[ \t]*\[\d+\])?[ \t]*$", re.M)


def name_of(value):
    if not re.fullmatch(r"[\w][\w.-]{0,127}", value):
        raise ValueError(f"invalid name: {value!r}")
    return value


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def locked(directory, *, write=False):
    import fcntl

    if write:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not directory.exists():
        yield
        return
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield
    finally:
        os.close(fd)


def replace(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with f:
            f.write(text)
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def _git(root, *args):
    # A caller inside a Git hook can have another worktree and index exported.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = subprocess.run(["git", *args], cwd=root, env=env, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(f"git {args[0]}: {p.stderr.strip()}")
    return p.stdout


def _path(root, name):
    path = root / name
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"refusing linked log path: {path}")
    return path


def _push_remote(root):
    """T3 (Andre 26.12): when BOSUN_LOG_REMOTE is set, every store commit is pushed
    there -- the offsite mirror of the memory, so the store's git history lives beyond
    this box. Fail-open: a push that cannot land warns on stderr but never breaks,
    rolls back, or retries the write that produced it."""
    remote = os.environ.get("BOSUN_LOG_REMOTE", "").strip()
    if not remote:
        return
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        cur = subprocess.run(["git", "branch", "--show-current"], cwd=root, env=env,
                             text=True, capture_output=True, timeout=30)
        name = cur.stdout.strip() if cur.returncode == 0 else ""
        if not name:
            raise RuntimeError("no current branch to push")
        p = subprocess.run(["git", "push", "-q", remote, "HEAD:refs/heads/" + name],
                           cwd=root, env=env, text=True, capture_output=True, timeout=120)
        if p.returncode:
            raise RuntimeError(p.stderr.strip()[:200] or "push failed")
    except Exception as e:
        print("bosun: warning: push to %s failed: %s" % (remote, e), file=sys.stderr)


def commit(root, message, changes):
    """Public form of _commit: write the files, git-commit them, and T3-push when
    BOSUN_LOG_REMOTE is set. Same guards: uncommitted-edit check, symlink refusal,
    rollback on failure."""
    return _commit(root, message, changes)


def remove(root, relpath, message):
    """Delete one store file, prune its now-empty directory, and commit the deletion
    -- git-visible and T3-pushed like every other store change. Returns whether a
    file was actually there to remove."""
    path = _path(root, relpath)
    existed = path.exists()
    if existed:
        path.unlink()
        parent = path.parent
        if parent != root and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    _git(root, "add", "-A", "--", relpath)
    if existed:
        _git(root, "commit", "-q", "--only", "-m", message, "--", relpath)
        _push_remote(root)
    return existed


def _commit(root, message, changes):
    if (root / ".git").is_symlink():
        raise ValueError("refusing linked .git directory")
    if not (root / ".git").exists():
        _git(root, "init", "-q")
        keys = _git(root, "config", "--name-only", "--list").splitlines()
        for key, default in (("user.name", "Bosun"), ("user.email", "bosun@localhost")):
            if key not in keys:
                _git(root, "config", key, default)
    paths = [_path(root, name) for name in changes]
    if _git(root, "status", "--porcelain", "--untracked-files=all", "--ignored", "--", *changes):
        raise ValueError("uncommitted log edits: review them before replacing these files")
    old = {p: p.read_text(encoding="utf-8") if p.exists() else None for p in paths}
    try:
        for path, text in zip(paths, changes.values()):
            replace(path, text)
        _git(root, "add", "--", *changes)
        _git(root, "commit", "-q", "--only", "-m", message, "--", *changes)
    except BaseException:
        for path, text in old.items():
            if text is None:
                path.unlink(missing_ok=True)
            else:
                replace(path, text)
        _git(root, "reset", "-q", "--", *changes)
        raise
    # a successful commit mirrors offsite; a failed push never rolls the write back
    _push_remote(root)


def _comment(fields):
    return "<!-- " + json.dumps(fields).replace(">", r"\u003e") + " -->"


def _metadata(line):
    if not line.startswith("<!-- ") or not line.endswith(" -->"):
        raise ValueError("invalid log metadata")
    fields = json.loads(line[5:-4])
    if (not isinstance(fields, dict) or set(fields) not in ({"ref", "updated"}, {"ref", "updated", "born"})
            or not isinstance(fields["updated"], str)
            or not isinstance(fields["ref"], (str, type(None)))):
        raise ValueError("invalid log fields")
    return fields


def notes(root):
    path = _path(root, "notes.md")
    if not path.exists():
        return []
    parts = path.read_text(encoding="utf-8").split("\n## ")
    if parts[0].strip() != "# Notes":
        raise ValueError("invalid notes.md header")
    rows, seen = [], set()
    for part in parts[1:]:
        key, metadata, body = part.split("\n", 2)
        lines = body.rstrip("\n").split("\n")
        if not all(s.startswith("> ") for s in lines):
            raise ValueError(f"invalid note body: {key}")
        fields = _metadata(metadata)
        if not fields.get("born") or not fields["ref"] or key in seen:
            raise ValueError(f"invalid or duplicate note: {key}")
        seen.add(key)
        rows.append(dict(key=name_of(key), text="\n".join(s[2:] for s in lines), **fields))
    return rows


def set_note(key, text=None, ref=None):
    """None removes a key. Newest edit first, preserving the original born date."""
    name_of(key)
    root = home() / "bosun"
    if text is not None and (not text.strip() or not ref or not ref.strip()):
        raise ValueError("a note needs text and --ref (or BOSUN_LOG_REF)")
    if text is not None:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    with locked(root, write=text is not None or root.exists()):
        rows = {r["key"]: r for r in notes(root)}
        prev = rows.pop(key, None)
        if text is None and not prev:
            return None
        current = []
        if text is not None:
            if prev and (prev["text"], prev["ref"]) == (text, ref):
                return prev
            now = _now()
            current = [dict(key=key, born=prev["born"] if prev else now[:10],
                            updated=now, ref=ref, text=text)]
        out = ["# Notes\n"]
        for row in current + list(rows.values()):
            meta = _comment({k: row[k] for k in ("born", "updated", "ref")})
            body = "\n".join("> " + s for s in row["text"].split("\n"))
            out.append(f"\n## {row['key']}\n{meta}\n{body}\n")
        action = "set" if current else "rm"
        _commit(root, f"note {action} {key}", {"notes.md": "".join(out)})
        return current[0] if current else {"removed": key}


def topics(root):
    path = _path(root, "topics.md")
    slots = [dict(slot=i, name=None) for i in range(1, SLOTS + 1)]
    if not path.exists():
        return slots
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) != SLOTS + 2 or lines[:2] != ["# Topics", ""]:
        raise ValueError("invalid topics.md index")
    for row, line in zip(slots, lines[2:]):
        prefix = f"{row['slot']}. "
        if not line.startswith(prefix):
            raise ValueError("bad topic slot")
        if line != prefix + "-":
            name, metadata = line[len(prefix):].split(" ", 1)
            row.update(name=name_of(name), **_metadata(metadata))
    return slots


def _slot(rows, key):
    if key.isdecimal():
        if not 1 <= int(key) <= SLOTS:
            raise ValueError(f"topic slot must be in 1..{SLOTS}")
        return rows[int(key) - 1]
    name_of(key)
    return next((r for r in rows if (r["name"] or "").casefold() == key.casefold()), None)


def sections(text):
    """Heading counts are derived from the current body, even if an old [N] was pasted."""
    found = list(_HEADING.finditer(text))
    if not found:
        raise ValueError("topic needs at least one '== Subject' heading")
    seen = set()
    for i, match in enumerate(found):
        name = match[1].strip()
        if not name or name.casefold() in seen:
            raise ValueError(f"empty or duplicate subject: {name}")
        seen.add(name.casefold())
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        body = text[match.end():end].strip("\n")
        yield dict(subject=name, length=len(body), text=body)


def topic_path(root, name):
    return _path(root, f"topics/{name_of(name)}.md")


def read_topic(root, key, subject=None, limit=None):
    row = _slot(topics(root), key)
    if not row or not row["name"]:
        return None
    parts = sections(topic_path(root, row["name"]).read_text(encoding="utf-8"))
    if subject is None:
        return [dict(subject=r["subject"], length=r["length"]) for r in parts][:limit]
    for part in parts:
        if part["subject"].casefold() == subject.casefold():
            cap = limit or 2000
            return dict(part, text=part["text"][:cap], truncated=part["length"] > cap)
    return None


def set_topic(key, text, *, name=None, ref=None):
    list(sections(text))  # validate all headings before taking the write lock
    root = home() / "bosun"
    with locked(root, write=True):
        rows = topics(root)
        row = _slot(rows, key)
        if row is None:
            row = next((r for r in rows if not r["name"]), None)
            if row is None:
                raise ValueError("all topic slots are occupied")
        if name and (not key.isdecimal() or row["name"] and row["name"] != name):
            raise ValueError("--name is only for an empty numbered slot")
        name = row["name"] or name_of(name or (f"topic-{int(key)}" if key.isdecimal() else key))
        if name.isdecimal() or _slot(rows, name) not in (None, row):
            raise ValueError("topic name must be unique and non-numeric")
        filename = f"topics/{name}.md"
        path = _path(root, filename)
        if row["name"] and path.read_text(encoding="utf-8") == text and row["ref"] == ref:
            return row
        row.update(name=name, updated=_now(), ref=ref)
        index = "# Topics\n\n"
        for r in rows:
            label = "-"
            if r["name"]:
                label = r["name"] + " " + _comment(dict(updated=r["updated"], ref=r["ref"]))
            index += f"{r['slot']}. {label}\n"
        _commit(root, f"topic {row['slot']} {name}", {filename: text, "topics.md": index})
        return row
