"""client — the live face: JSON-RPC over ws://127.0.0.1:4500. Transport only.

No argparse and no printing here: `cli.py` owns flags, rendering and exit codes, so the
transport can be driven by a fake socket in a test (`tests/test_client.py`) and by a
non-`websockets` consumer later without dragging a terminal with it.

Ported from v0 (git b426408, `_live_main`) with two recorded differences, both in
docs/PROTOCOL.md#known-defects:
  * an error reply rendered as `None: {...}` because v0 read `method` off the *response* frame,
    which does not carry it. The method now comes from the call site.
  * `websockets` is imported inside `AppServer.__aenter__`, so importing this module never fails
    on an interpreter without it (v0 imported it inside `_live_main`, same effect).
"""
import asyncio
import json
import time

from . import protocol as P


class AppServerError(RuntimeError):
    """The server answered with a JSON-RPC error object."""


class AppServer:
    """One JSON-RPC connection to the app-server; use as an async context manager.

    Requests are matched by `id` and every reply wait skips notifications, which is what the
    app-server sends while a turn streams (`item/started`, `turn/...`). One request in flight.
    """

    def __init__(self, uri=P.URI, token_file=P.TOKEN_FILE, open_timeout=10, timeout=30):
        self.uri = uri
        self.token_file = token_file
        self.open_timeout = open_timeout
        self.timeout = timeout
        self.ws = None
        self._id = 0

    async def __aenter__(self):
        import websockets                              # lazy; see module docstring
        with open(self.token_file) as fh:
            tok = fh.read().strip()
        self.ws = await websockets.connect(
            self.uri, open_timeout=self.open_timeout, max_size=None,
            additional_headers={"Authorization": "Bearer " + tok})
        return self

    async def __aexit__(self, *exc):
        if self.ws is not None:
            await self.ws.close()

    async def request(self, method, params=None, timeout=None):
        """Send a request, return its `result` ({} when the server sends none).

        Raises AppServerError on a JSON-RPC error, TimeoutError when the deadline passes.
        """
        msg = {"method": method}
        if params is not None:
            msg["params"] = params
        self._id += 1
        msg["id"] = self._id
        await self.ws.send(json.dumps(msg))
        deadline = time.time() + (self.timeout if timeout is None else timeout)
        while True:
            frame = json.loads(await asyncio.wait_for(self.ws.recv(),
                                                      timeout=max(1, deadline - time.time())))
            if frame.get("id") == msg["id"]:
                if "error" in frame:
                    raise AppServerError("%s -> %s" % (method, frame["error"]))
                return frame.get("result") or {}

    async def notify(self, method, params=None):
        """Send a notification: no id, no reply awaited."""
        msg = {"method": method}
        if params is not None:
            msg["params"] = params
        await self.ws.send(json.dumps(msg))

    async def hello(self):
        """The handshake every connection owes the server before it answers anything else."""
        await self.request(P.M_INITIALIZE, {"clientInfo": P.CLIENT_INFO})
        await self.notify(P.M_INITIALIZED, {})

    async def loaded(self, limit=50):
        """Thread ids the server currently holds. `loaded` is not `running`; read status."""
        r = await self.request(P.M_THREAD_LOADED_LIST, {"limit": limit})
        return r.get("data") or []

    async def status(self, thread_id):
        """status.type for one thread: `active` means a turn is running right now."""
        t = (await self.request(P.M_THREAD_READ,
                                {"threadId": thread_id, "includeTurns": False})).get("thread") or {}
        return t, (t.get("status") or {}).get("type") or "?"

    async def start_turn(self, thread_id, text):
        # `input` is a sequence of UserInput (schema 177). A bare string was never wrong on the
        # wire so much as never exercised: the live face is hermetic-by-design (`make check` opens
        # no socket), the fake server echoed the code's own shape, and `make live-check` - the
        # target that would have caught it - has no test client configured and has never run.
        # First real call, 17.12: "invalid type: string, expected a sequence".
        return await self.request(P.M_TURN_START, {
            "threadId": thread_id,
            "input": [{"type": "text", "text": text}]})

    async def revert(self, thread_id, before_turn_id):
        return await self.request(P.M_THREAD_REVERT,
                                  {"threadId": thread_id, "beforeTurnId": before_turn_id})
