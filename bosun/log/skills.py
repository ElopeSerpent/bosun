# SPDX-License-Identifier: CC-BY-SA-4.0
"""Only SKILL.md front matter is searchable. The standard directory owns the files."""
import re

from . import home
from .store import locked, name_of, replace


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
    """The read the interface was missing (issue #4, Andre 26.12): a bare NAME
    gets the skill. Symlinked entries resolve through is_file(), like listing."""
    path = home() / "skills" / name_of(name) / "SKILL.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    fields = _fields(iter(text.splitlines()))
    return dict(name=fields.get("name") or path.parent.name, path=str(path), text=text)


def change(name, text=None):
    root = home() / "skills"
    path = root / name_of(name) / "SKILL.md"
    if text is not None:
        fields = _fields(iter(text.splitlines()))
        if fields.get("name") != name or not fields.get("description"):
            raise ValueError("SKILL.md needs front matter with matching name and description")
    with locked(root, write=text is not None or root.exists()):
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError("refusing linked skill path")
        if text is None:
            if not path.exists():
                return None
            path.unlink()  # never recursively delete scripts or adjacent files
            return dict(removed=name)
        if path.exists() and path.stat().st_nlink > 1:
            # A rename would disconnect an existing hard-linked checkout.
            data = text.encode("utf-8")
            with path.open("r+b") as f:
                previous = f.read()
                try:
                    f.seek(0)
                    f.write(data)
                    f.truncate()
                    f.flush()
                except OSError:
                    f.seek(0)
                    f.write(previous)
                    f.truncate()
                    raise
        else:
            replace(path, text)
        return dict(name=name, ref=str(path))
