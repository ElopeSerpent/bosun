"""The transport, against a fake socket. No port, no server, no inference.

:4500 is where the live runtime runs, so nothing in this repo opens a socket: the fake answers with
the frames in docs/PROTOCOL.md#app-server-surface and the tests assert what goes out as well as what
comes back. A wire bug here is a bug against my own runtime, which is why the outbound params are
checked and not just the parsing.
"""
import asyncio
import json

import pytest

from bosun import client as C


class Sock:
    """A websocket stand-in: records what was sent, replays `replies` on recv()."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []
        self.closed = False

    async def send(self, frame):
        self.sent.append(json.loads(frame))

    async def recv(self):
        if not self.replies:
            raise asyncio.TimeoutError()
        r = self.replies.pop(0)
        if asyncio.iscoroutine(r):
            r = await r
        return json.dumps(r)

    async def close(self):
        self.closed = True


def srv(sock):
    s = C.AppServer()
    s.ws = sock
    return s


def test_request_matches_by_id_and_returns_result():
    sock = Sock([{"id": 1, "result": {"data": ["a", "b"]}}])
    s = srv(sock)
    assert asyncio.run(s.request("thread/loaded/list", {"limit": 50})) == {"data": ["a", "b"]}
    assert sock.sent == [{"method": "thread/loaded/list", "params": {"limit": 50}, "id": 1}]


def test_notifications_in_the_stream_are_skipped_not_matched():
    """While a turn streams the server pushes id-less frames; a reply can arrive behind any number."""
    sock = Sock([{"method": "item/started", "params": {}},
                 {"method": "thread/status/changed", "params": {}},
                 {"id": 1, "result": {"thread": {"status": {"type": "idle"}}}}])
    t, status = asyncio.run(srv(sock).status("t1"))
    assert status == "idle" and t["status"]["type"] == "idle"


def test_ids_increment_across_requests():
    sock = Sock([{"id": 1, "result": {"data": []}}, {"id": 2, "result": {"thread": {}}}])
    s = srv(sock)
    asyncio.run(s.loaded())
    asyncio.run(s.status("t"))
    assert [f["id"] for f in sock.sent] == [1, 2]


def test_missing_result_is_an_empty_dict_not_None():
    sock = Sock([{"id": 1}])                                  # a reply with no result at all
    assert asyncio.run(srv(sock).request("x")) == {}


def test_error_reply_names_the_method_and_raises():
    """v0 read `method` off the response frame, which does not carry it, and printed `None: {...}`."""
    sock = Sock([{"id": 1, "error": {"code": -32601, "message": "unknown method"}}])
    with pytest.raises(C.AppServerError) as e:
        asyncio.run(srv(sock).request("thread/loaded/list"))
    assert str(e.value).startswith("thread/loaded/list -> ")


def test_deadline_is_enforced_when_no_reply_comes():
    sock = Sock([])                                            # recv raises TimeoutError
    s = srv(sock)
    s.timeout = 0.05
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(s.request("thread/read", {"threadId": "t"}))


def test_notify_sends_no_id_and_awaits_nothing():
    sock = Sock([])
    asyncio.run(srv(sock).notify("initialized", {}))
    assert sock.sent == [{"method": "initialized", "params": {}}]


def test_hello_is_initialize_then_initialized():
    sock = Sock([{"id": 1, "result": {"codexHome": "/x", "platformFamily": "unix",
                                     "platformOs": "linux", "userAgent": "u"}}])
    s = srv(sock)
    asyncio.run(s.hello())
    assert [f["method"] for f in sock.sent] == ["initialize", "initialized"]
    assert sock.sent[0]["params"]["clientInfo"] == {"name": "bosun", "title": "elope",
                                                    "version": "0.1"}
    assert "id" not in sock.sent[1]


def test_revert_and_start_turn_send_the_schema_params():
    sock = Sock([{"id": 1, "result": {}}, {"id": 2, "result": {}}])
    s = srv(sock)
    asyncio.run(s.revert("t9", "turn7"))
    asyncio.run(s.start_turn("t9", "hello"))
    assert sock.sent[0]["params"] == {"threadId": "t9", "beforeTurnId": "turn7"}
    assert sock.sent[1]["params"] == {"threadId": "t9",
                                          "input": [{"type": "text", "text": "hello"}]}


def test_importing_the_client_needs_no_websockets():
    """The read face runs on a hook with system python; a top-level `import websockets` there
    would take the whole package down. (This interpreter has no websockets — that is the test.)"""
    import subprocess
    import sys
    q = subprocess.run([sys.executable, "-c", "import bosun.client; print('ok')"],
                       capture_output=True, text=True, cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    assert q.returncode == 0 and q.stdout.strip() == "ok"
