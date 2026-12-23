"""Exercise helm's config parser and RPCs without connecting to a server."""
import json
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

# Load without caching another test's CODEX_HOME in the imported module.
helm = runpy.run_module("bosun.helm")


def test_checkout_shim_runs_set_config_help():
    shim = Path(__file__).resolve().parents[1] / "bin" / "helm"
    result = subprocess.run([sys.executable, shim, "set-config", "--help"],
                            check=True, capture_output=True, text=True)
    assert "--runtime" in result.stdout


@pytest.mark.parametrize("args, values, runtime", [
    (["--runtime"], {}, True),
    (["history.include_last_user_turns", "15"], {"history.include_last_user_turns": 15}, False),
    (["key", "-1.5", "--runtime"], {"key": -1.5}, True),
    (["key", "false"], {"key": False}, False),
    (["key", "null"], {"key": "null"}, False),
    (['{"history.include_last_user_turns": 10, "other": "15"}', "--runtime"],
     {"history.include_last_user_turns": 10, "other": "15"}, True),
    (['{"items": ["a", "b"], "table": {"enabled": true}, "clear": null}'],
     {"items": ["a", "b"], "table": {"enabled": True}, "clear": None}, False),
])
def test_set_config_sends_one_batch(monkeypatch, capsys, args, values, runtime):
    monkeypatch.setattr(sys, "argv", ["helm", "set-config", *args])
    client = Mock()
    client.call.return_value = {"status": "ok", "version": "v1"}
    helm["config_command"](client, helm["args"]())
    edits = [dict(keyPath=k, value=v, mergeStrategy="replace") for k, v in values.items()]
    client.call.assert_called_once_with("config/batchWrite", edits=edits, reloadUserConfig=runtime)
    assert json.loads(capsys.readouterr().out) == client.call.return_value


@pytest.mark.parametrize("args", [
    [], ["key"], ["key", "--runtime"], ["", "value"], ["{}"], ["[]", "--runtime"],
    ['{"key":', "--runtime"], ['{" ": 1}'], ['{"key": NaN}'], ["key", "1", "extra"],
])
def test_invalid_set_config_is_a_usage_error(monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["helm", "set-config", *args])
    with pytest.raises(SystemExit) as exc:
        helm["args"]()
    assert exc.value.code == 2


def test_get_config_still_reads_effective_value(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["helm", "get-config", "history.include_last_user_turns"])
    client = Mock()
    client.call.return_value = {"config": {"history": {"include_last_user_turns": 10}}}
    helm["config_command"](client, helm["args"]())
    client.call.assert_called_once_with("config/read")
    assert capsys.readouterr().out == "10\n"
