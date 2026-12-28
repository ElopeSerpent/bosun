# SPDX-License-Identifier: CC-BY-SA-4.0
"""Only SKILL.md front matter is searchable. The store owns the files (option D);
the skills root holds a per-skill symlink into it."""
import os
import re
import sys

from . import home
from .store import commit, locked, name_of, remove


def _fields(lines):
    """Read the two scalar fields, including indented block descriptions."""
    fields = {}
    if next(lines, "").strip() == "---":
        key = None
        for line in lines:
            if line.strip() == "---":
                return fields
            if line.startswith((" ", "\t")) and key:
                fields[key] = (fields[key] + " " + line.strip()).strip()
                continue
            match = re.match(r"^(name|description):\s*(.*)", line)
            key = match[1] if match else None
            if key:
                value = match[2].strip()
                fields[key] = "" if value in ("|", ">", "|-", ">-") else value.strip("\"'")
    return {}




def _pipe_guard():
    """28.12: skill reads must not be truncated. When the caller pipes our
    stdout (head, less, a pager), say so on stderr -- the truncation then shows
    up in the transcript instead of silently eating the tail of a skill."""
    if not sys.stdout.isatty():
        print("bosun: stdout is a pipe -- read skills in full; redirect to a "
              "file instead of head/pager", file=sys.stderr)

def listing(query=""):
    words = query.casefold().split()
    matches = []
    for path in sorted((home() / "skills").glob("*/SKILL.md")):
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8") as f:
                fields = _fields(f)
        except (OSError, UnicodeError):
            continue
        name = fields.get("name") or path.parent.name
        desc = fields.get("description", "")
        if all(word in f"{name} {desc}".casefold() for word in words):
            matches.append(dict(name=name, description=desc, ref=str(path)))
    return sorted(matches, key=lambda r: (r["name"].casefold() != query.casefold(),
                                          -sum(w in r["name"].casefold() for w in words),
                                          r["name"].casefold()))


def get(name):
    _pipe_guard()
    """The read the interface was missing (issue #4, Andre 26.12): a bare NAME
    gets the skill. Symlinked entries resolve through is_file(), like listing."""
    path = home() / "skills" / name_of(name) / "SKILL.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    fields = _fields(iter(text.splitlines()))
    return dict(name=fields.get("name") or path.parent.name, path=str(path), text=text)


def change(name, text=None):
    """Set or delete a skill -- option D (Andre 26.12): the FILE lives in the store
    ($CODEX_HOME/bosun/skills/<name>/SKILL.md: git-versioned, T3-pushed with every
    commit) and the skills root holds a per-skill SYMLINK into it. The root stays a
    real shared directory -- default codex's builtin skills and other installations
    keep their place and nothing writes back into bosun -- while each bosun skill is
    a link made with the python symlink API (Path.symlink_to: windows-compatible
    wherever os.symlink is permitted). Relative targets survive a CODEX_HOME move.
    Legacy real directories are handled honestly: set converts one that holds nothing
    but SKILL.md and refuses one with neighbors; del keeps the old unlink-only
    behavior for them. Store files are replaced atomically (the set-only contract),
    so a hardlinked copy of one detaches on set -- the link layer, not the file, is
    what stays in sync. Every failure below is retry-safe: set is idempotent."""
    name = name_of(name)
    skills_root = home() / "skills"
    store_root = home() / "bosun"
    store_file = store_root / "skills" / name / "SKILL.md"
    link = skills_root / name
    if text is not None:
        fields = _fields(iter(text.splitlines()))
        if fields.get("name") != name or not fields.get("description"):
            raise ValueError("SKILL.md needs front matter with matching name and description")
        if link.is_dir() and not link.is_symlink():
            leftovers = sorted(p.name for p in link.iterdir() if p.name != "SKILL.md")
            if leftovers:
                raise ValueError(
                    "legacy skill directory %s has adjacent files (%s) -- "
                    "move them or del it first" % (name, ", ".join(leftovers)))
    roots = sorted([skills_root, store_root], key=str)
    with locked(roots[0], write=True), locked(roots[1], write=True):
        if text is None:  # DEL
            if link.is_symlink():
                link.unlink()
                remove(store_root, "skills/%s/SKILL.md" % name, "skill del %s" % name)
                return dict(removed=name)
            path = link / "SKILL.md"  # legacy real directory: old behavior
            if not path.exists():
                return None
            path.unlink()  # never recursively delete scripts or adjacent files
            return dict(removed=name)
        # SET: the store write first (versioned + pushed), then the link layer
        commit(store_root, "skill set %s" % name,
               {"skills/%s/SKILL.md" % name: text})
        if link.is_symlink() or link.is_file():
            link.unlink()
        elif link.is_dir():
            sk = link / "SKILL.md"
            if sk.exists():
                sk.unlink()
            link.rmdir()
        link.symlink_to(os.path.relpath(store_file.parent, link.parent),
                        target_is_directory=True)
        return dict(name=name, ref=str(store_file), link=str(link))
