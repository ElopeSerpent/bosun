"""`compact` (16.12): refuses an active thread, and when idle sends exactly one
thread/compact/start with the threadId. One test, fake server, no port."""
import asyncio

from bosun import cli


class FakeServer:
    def __init__(self, status):
        self._status = status
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def hello(self):
        return {}

    async def loaded(self, limit=50):
        return ["01a27bef-faf0-7d73-b417-a844e6869bbc"]

    async def status(self, tid):
        return ({"name": "assistant"}, self._status)

    async def request(self, method, params=None):
        self.requests.append((method, params))
        return {}


def test_compact_refuses_active_and_sends_when_idle(tmp_path, capsys):
    tid = "01a27bef-faf0-7d73-b417-a844e6869bbc"

    active = FakeServer("active")
    rc = asyncio.run(cli._live("compact", [tid], server=active))
    out = capsys.readouterr().out
    assert rc == 2 and "refused" in out and active.requests == []

    idle = FakeServer("idle")
    rc = asyncio.run(cli._live("compact", [tid], server=idle))
    assert rc == 0
    assert idle.requests == [("thread/compact/start", {"threadId": tid})]


def test_compact_resolves_thread_by_name():
    idle = FakeServer("idle")
    rc = asyncio.run(cli._live("compact", ["assistant"], server=idle))
    assert rc == 0
    tid = "01a27bef-faf0-7d73-b417-a844e6869bbc"
    assert idle.requests == [("thread/compact/start", {"threadId": tid})]
