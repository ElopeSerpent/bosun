"""Packaging: pyproject validity + entry points resolve + module invocations work.
Offline by construction (issue #6 "Install properly": the package must be pip-able and
the install must be real). The network half -- a clean venv + `pip install .` -- is
`make check-install`, deliberately not part of the offline gate."""
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_pyproject_is_valid_and_complete():
    d = tomllib.loads((ROOT / "pyproject.toml").read_text())
    p = d["project"]
    assert p["name"] == "bosun"
    assert p["requires-python"] == ">=3.10"
    assert any("websockets" in dep for dep in p["dependencies"])
    assert p["scripts"]["bosun"] == "bosun.cli:main"
    assert p["scripts"]["helm"] == "bosun.helm:run"
    assert d["tool"]["setuptools"]["dynamic"]["version"]["attr"] == "bosun.__init__.__version__"


def test_entry_points_resolve():
    from bosun.cli import main as bosun_main
    from bosun.helm import run as helm_run
    assert callable(bosun_main) and callable(helm_run)


def test_module_invocations_work():
    for mod in ("bosun", "bosun.helm"):
        r = subprocess.run([sys.executable, "-m", mod, "--help"],
                           capture_output=True, cwd=str(ROOT))
        assert r.returncode == 0, (mod, r.stderr[:200])


def test_version_single_sourced():
    import bosun
    d = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert d["project"].get("version") is None  # dynamic -- never a second source of truth
    assert bosun.__version__
