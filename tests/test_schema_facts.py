"""Schema over memory (RELEASE-BAR #3): the params companion sends, checked against the generated
JSON Schemas rather than against this author's recollection of the protocol.

Source of truth: `~/work/app-server-schema` — regenerate with
`codex app-server generate-json-schema --out <dir>` and `diff -rq` it. Skipped when the schema tree
is not on this box, so `make check` still runs on a clean one; the absence is then visible as skips,
never as a pass.
"""
import json
import os
import pathlib

import pytest

from companion import protocol as P

SCHEMA = pathlib.Path(os.path.expanduser(P.SCHEMA_DIR))
pytestmark = pytest.mark.skipif(not (SCHEMA / "v2").is_dir(),
                                reason="no generated schema at %s" % SCHEMA)


def load(rel):
    return json.loads((SCHEMA / rel).read_text())


def props(rel):
    d = load(rel)
    return set(d.get("properties", {})), set(d.get("required", []))


# What each client method sends. If a method's params change shape here, the schema test below is the
# thing that says so — before a live call does.
SEND = {
    "v2/ThreadLoadedListParams.json": ("thread/loaded/list", {"limit": 50}),
    "v2/ThreadReadParams.json": ("thread/read", {"threadId": "t", "includeTurns": False}),
    "v2/ThreadRevertParams.json": ("thread/revert", {"threadId": "t", "beforeTurnId": "x"}),
    "v2/TurnStartParams.json": ("turn/start", {"threadId": "t", "input": "hello"}),
}


@pytest.mark.parametrize("rel", sorted(SEND))
def test_params_are_declared_and_complete(rel):
    method, params = SEND[rel]
    declared, required = props(rel)
    assert set(params) <= declared, "%s sends a field %s does not declare" % (method, rel)
    assert required <= set(params), "%s must send %s" % (method, sorted(required - set(params)))


def test_initialize_params_against_v1_schema():
    d = load("v1/InitializeParams.json")
    assert set(d.get("required", [])) <= {"clientInfo", "capabilities"}
    ci = d["definitions"]["ClientInfo"]
    assert set(ci["required"]) <= set(P.CLIENT_INFO), "clientInfo is missing %s" % ci["required"]


def test_thread_status_values_come_from_the_schema():
    """`loaded` is not `running`; the live set is exactly what ThreadStatus's oneOf allows, and
    `active` is the only value that means a turn is in flight."""
    defs = load("v2/ThreadReadResponse.json")["definitions"]["ThreadStatus"]["oneOf"]
    allowed = {v for opt in defs for v in opt["properties"]["type"]["enum"]}
    assert allowed == {"notLoaded", "idle", "systemError", "active"}
    assert P.STATUS_ACTIVE in allowed


def test_thread_read_declares_includeTurns_and_recommends_against_it():
    """companion asks for metadata only; the schema's own text says full hydration is deprecated for
    paginated threads. If that field goes away, this test is the first to know."""
    d = load("v2/ThreadReadParams.json")
    assert "includeTurns" in d["properties"]
    assert "deprecated" in d["properties"]["includeTurns"]["description"].lower()


def test_loaded_list_response_shape_is_what_live_reads():
    d = load("v2/ThreadLoadedListResponse.json")
    assert d["required"] == ["data"]
    assert set(d["properties"]) == {"data", "nextCursor"}


def test_revert_does_not_touch_files_and_says_so():
    """The one-line description is the reason C3 refuses to run without --yes."""
    d = load("v2/ThreadRevertParams.json")
    assert "does not revert local file changes" in d["description"]


def test_schema_tree_is_the_one_the_doc_cites():
    """docs/PROTOCOL.md claims 293 files under v2/ for codex-cli 0.173.0. If the count moves, the doc
    is stale and the numbers in it are unverified."""
    n = len(list((SCHEMA / "v2").glob("*.json")))
    assert n == 293, "%s has %d files; docs/PROTOCOL.md says 293 (regenerate and re-read)" % (SCHEMA, n)
