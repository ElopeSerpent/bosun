"""Offline context checks using the real helm parser and a recording RPC transport."""
import io
import json
import runpy
import sys
from pathlib import Path

import pytest

from bosun.rollout import additional_context

HELM = Path(__file__).resolve().parents[1] / "bin" / "helm"


def world(patch, full=False):
    return dict(type="world_state", payload=dict(full=full, state={"additional_context": patch}))


def output(key, value):
    return dict(type="response_item", metadata=dict(additional_context_tool_output=True),
                payload=dict(type="function_call_output", id="fco_" + key, namespace="agent",
                             name=key, output=value))


def write(path, *rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_merge_patches_and_checkpoint(tmp_path):
    path = tmp_path / "r"
    item = output("brief", "Keep CLI flags.")
    rows = [dict(type="compacted", payload=dict(replacement_history=[item["payload"]],
                                                replacement_history_metadata=[item["metadata"]])),
            world({"brief": ["hash", "fco_brief"]}, full=True),
            output("handover", "Run tests."), world({"handover": ["hash2", "fco_handover"]}),
            world({"brief": None})]
    write(path, *rows)
    assert additional_context(path)["additionalContext"] == {
        "handover": {"kind": "untrusted", "value": "Run tests."}}
    for reset in [world(None), world({}, full=True)]:
        write(path, *rows, reset)
        assert additional_context(path)["additionalContext"] == {}


@pytest.mark.parametrize("role,tag,kind", [("user", "external_note", "untrusted"),
                                           ("developer", "note", "application")])
def test_wrapped_messages(tmp_path, role, tag, kind):
    item = dict(type="message", role=role, id="msg_1",
                content=[dict(type="input_text", text=f"<{tag}>x\n</{tag}>")],
                internal_chat_message_metadata_passthrough=dict(content_item_kinds=["additional_content.note"]))
    path = tmp_path / "r"
    write(path, dict(type="response_item", payload=item), world({"note": ["hash", "msg_1"]}))
    assert additional_context(path)["additionalContext"]["note"] == dict(kind=kind, value="x\n")


def test_unknown_or_incomplete_state(tmp_path):
    path = tmp_path / "r"
    write(path, output("note", "old"))
    assert additional_context(path)["additionalContext"] is None
    write(path, world({"note": ["hash", "missing"]}))
    with pytest.raises(ValueError, match="missing context item"):
        additional_context(path)
    path.write_text('{"type":')
    with pytest.raises(json.JSONDecodeError):
        additional_context(path)


def test_cli_merge_preview_and_steer(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    b = runpy.run_path(str(HELM))
    path = tmp_path / "rollout-tid.jsonl"
    write(path, output("brief", "original"), world({"brief": ["hash", "fco_brief"]}))
    thread = dict(path=str(path), id="tid", status=dict(type="idle"))
    client = object.__new__(b["Client"])
    client.read = lambda tid: thread
    calls = []
    client.call = lambda method, **params: calls.append((method, params))
    client.turns = lambda *args: iter([dict(id="turn", status="inProgress")])

    def invoke(cmd, *args):
        monkeypatch.setattr(sys, "argv", ["helm", cmd, "tid", *args])
        b["context_command"](client, b["args"](), "tid")
        return capsys.readouterr().out

    assert invoke("get-context", "brief") == "original"
    assert json.loads(invoke("get-context", "--dump"))["response_items"]["brief"]["id"] == "fco_brief"
    note = tmp_path / "note"
    note.write_bytes("☃\r\n".encode())
    preview = json.loads(invoke("set-context", "handover", "--file", str(note), "--dry-run"))
    assert preview["params"]["additionalContext"] == {
        "brief": dict(kind="untrusted", value="original"),
        "handover": dict(kind="untrusted", value="☃\r\n")}
    preview = json.loads(invoke("set-context", "meta", "--kind", "application", "why", "--dry-run"))
    assert preview["params"]["additionalContext"]["meta"] == dict(kind="application", value="why")
    assert not calls
    invoke("set-context", "brief", "--delete")
    assert calls.pop() == ("turn/start", dict(threadId="tid", input=[], additionalContext={}))
    thread["status"]["type"] = "active"
    with pytest.raises(ValueError, match="--message"):
        invoke("set-context", "brief", "changed")
    monkeypatch.setattr(sys, "stdin", io.StringIO("next"))
    invoke("set-context", "note", "-", "--replace", "--message", "Continue.")
    assert calls.pop() == ("turn/steer", dict(threadId="tid", expectedTurnId="turn",
                                             input=[dict(type="text", text="Continue.")],
                                             additionalContext={"note": dict(kind="untrusted", value="next")}))
    client.message("tid", "Unrelated")
    assert "additionalContext" not in calls.pop()[1]
