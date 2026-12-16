"""`last-user` / `last-agent`: which record is a human, and which end survives the cap.

One synthetic two-turn rollout — a harness tree, not the shipped fixture, because the fixture holds
one turn and no injected `role=user` block after its `turn_context` (docs/PROTOCOL.md#the-shipped-
fixture). Everything the 16.12 measurement found in real rollouts is here: the `AGENTS.md` floor with
an `environment_context` appended, a bare `<environment_context>`, a `<turn_aborted>`, a
`<hook_prompt …>`, a `/compact` low-context warning, reasoning items and tool output.

Two properties, one test: the filter picks the human and the answer and nothing else, and `--bytes`
cuts the OLDEST end.
"""
import json

from conftest import cli, rec, tree

TID = "00000000-0000-0000-0000-000000000001"

FLOOR = ("# AGENTS.md instructions for /tmp/x\n\n<INSTRUCTIONS>\nDo the thing.\n</INSTRUCTIONS>\n"
         "<environment_context>\n  <cwd>/tmp/x</cwd>\n</environment_context>")
ENV = "<environment_context>\n  <cwd>/tmp/x</cwd>\n</environment_context>"
ABORT = "<turn_aborted>\nThe user interrupted the previous turn on purpose.\n</turn_aborted>"
HOOK = ('<hook_prompt hook_run_id="stop:4:/x/hooks.json">Your last message announced a next '
        "action but contained no tool call.</hook_prompt>")
ASK1 = "first real question, from before"
ASK2 = "second real question, the newest human one"
ANS1 = "the first answer"
ANS2 = "the second answer, which is the newest thing I said"


def msg(role, text):
    return {"type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}


def lines():
    return [
        rec(0, "session_meta", {"session_id": TID}),
        rec(1, "turn_context", {"turn_id": "01a00000-0000-0000-0000-000000000001"}),
        rec(2, "response_item", msg("developer", "<skills_instructions>\n## Skills\n</skills_instructions>")),
        rec(3, "response_item", msg("user", FLOOR)),
        rec(4, "response_item", msg("user", ENV)),
        rec(5, "response_item", msg("user", ASK1)),
        rec(6, "response_item", {"type": "reasoning", "summary": [{"text": "thinking about turn one"}]}),
        rec(7, "response_item", msg("assistant", ANS1)),
        rec(8, "response_item", {"type": "function_call", "name": "exec_command", "arguments": "{}"}),
        rec(9, "response_item", {"type": "function_call_output", "output": "tool output, not an answer"}),
        rec(10, "turn_context", {"turn_id": "01a00000-0000-0000-0000-000000000002"}),
        rec(11, "response_item", msg("user", ABORT)),
        rec(12, "response_item", msg("user", HOOK)),
        rec(13, "response_item", msg("developer", "Context is low: 29260 tokens left, and this fires once per window only.")),
        rec(14, "response_item", msg("user", ASK2)),
        rec(15, "response_item", msg("assistant", ANS2)),
    ]


def head(out):
    return out.split("\n", 1)[0]


def body(out):
    return out.split("\n", 1)[1].rstrip("\n")


def test_last_filters_the_harness_and_caps_from_the_end(tmp_path):
    root = tree(tmp_path, lines())

    # --- role filtering -----------------------------------------------------
    p = cli("last-user", TID, sessions=root)
    assert p.returncode == 0, p.stderr
    assert body(p.stdout) == ASK2, p.stdout            # not the floor, not ENV, not ABORT, not HOOK
    p = cli("last-agent", TID, sessions=root)
    assert p.returncode == 0, p.stderr
    assert body(p.stdout) == ANS2
    for junk in ("thinking about turn one", "tool output", "announced a next", ANS1, ASK1,
                 "Context is low", "environment_context"):
        assert junk not in p.stdout, p.stdout

    # the header is the contract: "<thread-id>  <shown> of <total> bytes", and `--json` carries
    # the same two numbers as one value (HACKING.md: `--json` on everything).
    assert head(p.stdout) == "%s  %d of %d bytes" % (TID, len(ANS2.encode()), len(ANS2.encode()))
    j = json.loads(cli("--json", "last-agent", TID, sessions=root).stdout)
    assert j["role"] == "agent" and j["text"] == ANS2
    assert j["shown"] == j["total"] == len(ANS2.encode())

    # --- end-capping: the newest bytes survive, the oldest are cut ----------
    p = cli("last-agent", TID, "--bytes", "12", sessions=root)
    assert p.returncode == 0, p.stderr
    assert body(p.stdout) == ANS2[-12:], p.stdout
    assert head(p.stdout) == "%s  12 of %d bytes" % (TID, len(ANS2.encode()))

    p = cli("last-user", TID, "--bytes", "9", sessions=root)
    assert body(p.stdout) == ASK2[-9:], p.stdout

    # a byte budget is bytes, not characters: 4 is exactly the emoji, 3 is its tail halves and
    # goes whole rather than printing a fragment.
    root2 = tree(tmp_path, lines()[:-1] + [rec(15, "response_item", msg("assistant", "ok 🚢"))])
    p = cli("last-agent", TID, "--bytes", "4", sessions=root2)
    assert p.returncode == 0, p.stderr
    assert body(p.stdout) == "🚢", repr(p.stdout)
    p = cli("last-agent", TID, "--bytes", "3", sessions=root2)
    assert p.returncode == 0, p.stderr
    assert body(p.stdout) == "", repr(p.stdout)

    # nothing of that role at all is NOMATCH (2), not an empty success
    root3 = tree(tmp_path, [rec(0, "turn_context", {"turn_id": "t1"}),
                            rec(1, "response_item", msg("user", ENV)),
                            rec(2, "response_item", msg("user", ABORT)),
                            rec(3, "response_item", msg("user", FLOOR))])
    assert cli("last-user", TID, sessions=root3).returncode == 2
