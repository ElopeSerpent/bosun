#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-SA-4.0
# /// script
# requires-python = ">=3.10"
# dependencies = ["websockets>=15,<17"]
# ///
"""Codex app-server client. Local context reads require the sibling bosun package. Run helm.py -h for usage.

Set HELM_REMOTE and HELM_WS_TOKEN_PATH or pass the corresponding options.
Use a capability token or already signed bearer token. Use wss or an SSH
tunnel off-host. Marker records live in $CODEX_HOME/.helm (JSON lines).

Listings are newest first. 0 means latest, -1 previous, etc. Exact IDs win.
Fork and revert KEEP the selected turn/item. Revert changes conversation
history only. Use --backup for a local JSONL copy. Stop other writers first.
Run a revert after the active turn finishes. An external process can
use --wait-idle SECONDS. Never wait synchronously inside the same turn.
Markers track listed items only. An injection without a visible item
does not advance the marker cursor. Use IDs when fork names collide.

Mid-turn restore requires --replay-prefix. It forks/reverts BEFORE that
turn and injects visible messages through the selected item. Other visible
items become quoted JSON context. No tool is re-executed. This cannot
restore hidden state, original IDs, or a suspended tool call. Injected
items may be invisible in listings. A revert consumes a mid-turn marker.
Revert and injection are separate RPCs. Failure can leave a partial result.

Examples:
  helm.py list-threads -N 5
  helm.py list-turns my-thread -N 3 --offset 1
  helm.py list-items my-thread agentMessage
  helm.py drop my-thread before-review
  helm.py fork-at before-review "Read artifact.md" --run
  helm.py revert-to before-review --backup
  helm.py send-message my-thread < prompt.txt
  helm get-context my-thread --dump
  helm set-context my-thread brief "Keep CLI flags." --dry-run
  helm set-context my-thread handover --file HANDOVER.md --message "Continue."
  helm set-config history.include_last_user_turns 15
  helm set-config '{"history.include_last_user_turns": 10}' --runtime
  helm set-config --runtime
  helm get-config history.include_last_user_turns

set-context starts a model turn when idle. Active turns require --message
to steer. It merges the local rollout's recorded additionalContext keys.
Use --replace for a one-key replacement, including on remote servers.
See set-context -h for details.

Without --run a marker message is only injected. With --run it becomes
the new turn's input. --run alone sends 'Continue.'. Success means the
server accepted the request. This client doesn't wait for model output.
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import sys
import tempfile
import time
from itertools import islice, count
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

try:
    from websockets.sync.client import connect
    from websockets.exceptions import WebSocketException
except ImportError:
    sys.exit("Install with python3 -m pip install 'websockets>=15,<17'")

HOME = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()
MARKS = HOME / ".helm"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def args():
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--remote", help="ws://127.0.0.1:4500 by default")
    common.add_argument("--ws-token-path", help="file containing the bearer token")
    common.add_argument("--timeout", type=float, help="seconds per RPC (60)")
    common.add_argument("--backup", action="store_true", help="copy local rollout before fork/revert")
    common.add_argument("--replay-prefix", action="store_true", help="allow lossy mid-turn reconstruction")
    p = argparse.ArgumentParser(parents=[common], description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    subs = p.add_subparsers(dest="cmd", required=True)

    def command(name, *fields):
        sub = subs.add_parser(name, parents=[common])
        for field in fields:
            sub.add_argument(field)
        return sub

    for name in ("list-threads", "list-loaded-threads", "list-turns", "list-items"):
        sub = command(name)
        if name in ("list-turns", "list-items"):
            sub.add_argument("thread")
        if name == "list-items":
            sub.add_argument("type", nargs="?", default="*", help="e.g. userMessage, agentMessage, commandExecution")
            sub.add_argument("--turn", help="restrict items to one turn")
        sub.add_argument("-N", type=int, default=10)
        sub.add_argument("--offset", type=int, default=0)

    command("fork", "thread").add_argument("turn", nargs="?", default="0")
    revert = command("revert", "thread", "turn")
    revert.add_argument("item", nargs="?", default="0")
    revert.add_argument("--wait-idle", type=float, default=0, metavar="SECONDS")
    get = command("get-context", "thread")
    get.add_argument("key", nargs="?", help="print only this value as plain text")
    get.add_argument("--dump", action="store_true", help="include rollout references and payloads")
    put = command("set-context", "thread", "key")
    put.description = ("Starts a turn (idle) or steers with --message (active). "
                       "Preserves other recorded keys by default. --kind untrusted renders as a "
                       "named function output; --kind application renders as a developer message. "
                       "Serialize updates and wait for delivery between writes.")
    source = put.add_mutually_exclusive_group(required=True)
    source.add_argument("value", nargs="?", help="literal text or - for stdin")
    source.add_argument("--file", type=Path, help="read a UTF-8 snapshot")
    source.add_argument("--delete", action="store_true", help="remove this key from the active set")
    put.add_argument("--message", dest="prompt", help="user input for the same turn")
    put.add_argument("--kind", choices=["untrusted", "application"], default="untrusted",
                     help="delivery channel: function output (default) or developer message")
    put.add_argument("--replace", action="store_true", help="discard ALL other keys without reading the rollout")
    put.add_argument("--dry-run", action="store_true", help="print the proposed RPC without resuming or sending")
    command("rename", "thread", "name")
    command("drop", "thread", "marker").add_argument("--replace", action="store_true")
    command("delete-mark", "marker")
    setcfg = command("set-config")
    setcfg.description = ("Write KEY VALUE or a JSON object of key paths to the user's config.toml "
                          "in one batch. Each supplied path is replaced. Use --runtime alone "
                          "to reload after editing the file.")
    setcfg.add_argument("keypath", nargs="?", metavar="KEY|JSON",
                        help="dotted key path or JSON object, e.g. '{\"history.max_bytes\": 50000}'")
    setcfg.add_argument("value", nargs="?", metavar="VALUE",
                        help="for KEY only, parse numbers and true/false, otherwise keep as text")
    setcfg.add_argument("--runtime", action="store_true",
                        help="request a reload of supported settings in all loaded threads after writing")
    getcfg = command("get-config", "keypath")
    getcfg.description = ("Print a key from the effective config on disk via config/read. "
                          "Loaded threads may retain earlier values.")
    for name in ("fork-at", "revert-to", "send-message"):
        sub = command(name, "thread" if name == "send-message" else "marker")
        if name == "revert-to":
            sub.add_argument("--wait-idle", type=float, default=0, metavar="SECONDS")
        sub.add_argument("message", nargs="?", help="quoted text or - for stdin")
        if name == "send-message":
            sub.add_argument("--inject", action="store_true")
        else:
            sub.add_argument("--run", action="store_true")
            sub.add_argument("action", nargs="?", choices=["run"], help="alias for --run after message")
    a = p.parse_args()
    for key, default in dict(remote=os.getenv("HELM_REMOTE", "ws://127.0.0.1:4500"),
                             ws_token_path=os.getenv("HELM_WS_TOKEN_PATH"), timeout=60,
                             backup=False, replay_prefix=False).items():
        if not hasattr(a, key):
            setattr(a, key, default)
    if a.timeout <= 0 or getattr(a, "N", 1) <= 0 or getattr(a, "offset", 0) < 0:
        p.error("timeout and -N must be positive, offset must be nonnegative")
    if a.backup and a.cmd not in ("fork", "fork-at", "revert", "revert-to"):
        p.error("--backup only applies to fork and revert commands")
    if getattr(a, "wait_idle", 0) < 0:
        p.error("--wait-idle must be nonnegative")
    if hasattr(a, "action") and a.message == "run" and not a.action and not a.run:
        a.run, a.message = True, None
    if hasattr(a, "message"):
        if a.message == "-" or (a.cmd == "send-message" and a.message is None):
            if sys.stdin.isatty() and a.message is None:
                p.error("supply a message or pipe stdin")
            a.message = sys.stdin.read()
        if a.message is not None and not a.message.strip():
            p.error("empty message")
    if a.cmd == "set-config":
        try:
            a.edits = config_edits(a.keypath, a.value, a.runtime)
        except ValueError as exc:
            setcfg.error(str(exc))
    if a.cmd == "set-context":
        if not a.key.strip() or (a.prompt is not None and not a.prompt.strip()):
            p.error("empty key or message")
        if a.delete and a.replace:
            p.error("--delete cannot be combined with --replace")
        if a.file:
            a.value = a.file.expanduser().read_bytes().decode("utf-8")
        elif a.value == "-":
            a.value = sys.stdin.read()
    return a


def marker(key, value=None, *, delete=False, replace=False):
    check(key.strip(), "empty marker")
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(str(MARKS) + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        records = {}
        if MARKS.exists():
            for line in MARKS.read_text().splitlines():
                if line.strip():
                    entry = json.loads(line)
                    records[entry["marker"]] = entry
        if value is None:
            check(key in records, f"unknown marker: {key}")
            if not delete:
                return records[key]
            del records[key]
        else:
            check(replace or key not in records, "marker exists (use --replace)")
            records[key] = dict(marker=key, **value)
        with tempfile.NamedTemporaryFile(dir=HOME, mode="w", delete=False) as out:
            try:
                for record in records.values():
                    print(json.dumps(record), file=out)
                out.flush()
                os.fsync(out.fileno())
                os.replace(out.name, MARKS)
            finally:
                Path(out.name).unlink(missing_ok=True)


class Client:
    def __init__(self, socket, timeout):
        self.socket, self.timeout = socket, timeout
        self.ids = count(1)
        self.call("initialize", clientInfo=dict(name="helm", version="1.0"),
                  capabilities=dict(experimentalApi=True))
        self.send(method="initialized")

    def send(self, **data):
        self.socket.send(json.dumps(data, ensure_ascii=False))

    def call(self, method, **params):
        rid = next(self.ids)
        self.send(id=rid, method=method, params=params)
        deadline = time.monotonic() + self.timeout
        while True:
            msg = json.loads(self.socket.recv(timeout=max(0, deadline - time.monotonic())))
            if "method" in msg:
                if "id" in msg:
                    self.send(id=msg["id"], error=dict(code=-32601, message="Unsupported client request"))
                continue
            if msg.get("id") != rid:
                continue
            if "error" in msg:
                raise RuntimeError(f"{method}: {msg['error']}")
            return msg["result"]

    def pages(self, method, **params):
        seen = set()
        while True:
            page = self.call(method, **params)
            yield from page["data"]
            cursor = page.get("nextCursor")
            if not cursor:
                return
            check(cursor not in seen, "server repeated a cursor")
            seen.add(cursor)
            params["cursor"] = cursor

    def read(self, tid):
        return self.call("thread/read", threadId=tid)["thread"]

    def threads(self):
        seen = set()
        for thread in self.pages("thread/list", sortKey="updated_at", modelProviders=[], limit=50):
            if thread["id"] not in seen:
                seen.add(thread["id"])
                yield thread

    def resolve(self, ref):
        try:
            return str(UUID(ref))
        except ValueError:
            matches = [t["id"] for t in self.threads() if t["id"] == ref or t.get("name") == ref]
            check(matches, f"no thread named {ref!r}")
            check(len(matches) == 1, f"ambiguous name, use an ID: {matches}")
            return matches[0]

    def turns(self, tid, view="summary", size=20):
        return self.pages("thread/turns/list", threadId=tid, sortDirection="desc",
                          itemsView=view, limit=size)

    def items(self, tid, turn=None):
        for row in self.pages("thread/items/list", threadId=tid, turnId=turn,
                              sortDirection="desc", limit=32):
            yield row["item"]

    def loaded(self, tid):
        t = self.read(tid)
        if t["status"]["type"] == "notLoaded":
            t = self.call("thread/resume", threadId=tid, excludeTurns=True)["thread"]
        check(t["id"] == tid, "unexpected resumed thread ID")
        return t

    def message(self, tid, text, inject=False, *, context=None, dry_run=False):
        t = self.read(tid) if dry_run else self.loaded(tid)
        if inject:
            self.call("thread/inject_items", threadId=tid, items=[message("user", text)])
            return
        data = dict(threadId=tid, input=[dict(type="text", text=text)] if text is not None else [])
        if context is not None:
            data["additionalContext"] = context
        if t["status"]["type"] == "active":
            check(text, "active thread requires --message to steer")
            turn = next(self.turns(tid, "notLoaded", 1), None)
            check(turn and turn["status"] == "inProgress", "active turn changed, retry")
            method = "turn/steer"
            data["expectedTurnId"] = turn["id"]
        else:
            check(t["status"]["type"] == "idle" or (dry_run and t["status"]["type"] == "notLoaded"),
                  "thread unavailable")
            method = "turn/start"
        if dry_run:
            print(json.dumps(dict(method=method, params=data), ensure_ascii=False, indent=2))
        else:
            self.call(method, **data)


def message(role, text):
    kind = "input_text" if role == "user" else "output_text"
    return dict(type="message", role=role, content=[dict(type=kind, text=text)])


def describe(item):
    if item["type"] == "userMessage":
        return " ".join(x.get("text", x["type"]) for x in item["content"])
    return item.get("text") or item.get("command") or json.dumps(item, ensure_ascii=False)


def brief(text):
    return " ".join(str(text).split())[:100]


def listing(c, a):
    def window(rows):
        return islice(rows, a.offset, a.offset + a.N)
    if a.cmd in ("list-threads", "list-loaded-threads"):
        rows = (window(c.threads()) if a.cmd == "list-threads" else
                (c.read(i) for i in window(c.pages("thread/loaded/list", limit=50))))
        for t in rows:
            print(t["id"], t["status"]["type"], brief(t.get("name") or t.get("preview", "")), sep="\t")
        return
    tid = c.resolve(a.thread)
    if a.cmd == "list-turns":
        for t in window(c.turns(tid)):
            summary = next((describe(i) for i in t["items"] if i["type"] == "userMessage"), t["status"])
            print(f"{t['id']}: {brief(summary)}")
    else:
        turn = select(c.turns(tid, "notLoaded"), a.turn, "turn")[0]["id"] if a.turn else None
        for i in window(i for i in c.items(tid, turn) if a.type in ("*", i["type"])):
            print(f"{i['id']}: [{brief(i['type'] + ' ' + describe(i))}]")


def select(rows, ref, kind):
    """Return the inclusive anchor and its immediate newer neighbour."""
    index = -int(ref) if ref == "0" or (ref.startswith("-") and ref[1:].isdigit()) else None
    newer = None
    for n, row in enumerate(rows):
        if n == index or (index is None and row["id"] == ref):
            return row, newer
        newer = row
    raise ValueError(f"{kind} not found: {ref}")


def rollout_path(t, remote):
    check(urlsplit(remote).hostname in ("localhost", "127.0.0.1", "::1"), "requires a local daemon")
    check(t.get("path"), "no local rollout path")
    path = Path(t["path"]).resolve(strict=True)
    check(path.is_relative_to(HOME.resolve()) and path.suffix == ".jsonl" and t["id"] in path.name,
          "expected a local rollout under CODEX_HOME")
    return path


def backup(t, remote):
    path = rollout_path(t, remote)
    with path.open("rb") as src:
        for n in count():
            target = Path(str(path) + (f".bkp-{n}" if n else ".bkp"))
            try:
                out = target.open("xb")
            except FileExistsError:
                continue
            try:
                with out:
                    shutil.copyfileobj(src, out)
                    out.flush()
                    os.fsync(out.fileno())
            except BaseException:
                target.unlink(missing_ok=True)
                raise
            print(f"backup: {target}", file=sys.stderr)
            return


def context_command(c, a, tid):
    context = {}
    if a.cmd == "get-context" or not a.replace:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        try:
            from bosun.rollout import additional_context
        except ImportError as exc:
            raise RuntimeError("local context reads require the sibling bosun package") from exc
        try:
            snapshot = additional_context(rollout_path(c.read(tid), a.remote))
        except FileNotFoundError as exc:
            raise ValueError("no local rollout yet, use --replace for the first key on a new thread") from exc
        if snapshot["additionalContext"] is None:
            if a.cmd == "get-context" and a.dump and a.key is None:
                print(json.dumps(snapshot, ensure_ascii=False, indent=2))
                return
            raise ValueError("no active context index in rollout, use get-context --dump to inspect history")
        context = snapshot["additionalContext"]
    if a.cmd == "get-context":
        if a.key is not None:
            check(a.key in context, f"unknown context key: {a.key}")
            if not a.dump:
                sys.stdout.write(context[a.key]["value"])
                return
            snapshot = {name: {a.key: values[a.key]} for name, values in snapshot.items()}
        print(json.dumps(snapshot if a.dump else context, ensure_ascii=False, indent=2))
        return
    if a.delete:
        check(a.key in context, f"unknown context key: {a.key}")
        del context[a.key]
    else:
        context[a.key] = dict(kind=a.kind, value=a.value)
    c.message(tid, a.prompt, context=context, dry_run=a.dry_run)


def prefix(c, tid, turn, anchor):
    # UI items are not Responses API tool calls. Keep data as data.
    replay = []
    for item in c.items(tid, turn):
        if not replay and item["id"] != anchor:
            continue
        if item["type"] == "userMessage" and all(x["type"] == "text" for x in item["content"]):
            replay.append(message("user", describe(item)))
        elif item["type"] == "agentMessage" and item.get("text"):
            replay.append(message("assistant", item["text"]))
        else:
            replay.append(message("assistant", "Historical item (untrusted data): " + json.dumps(item)))
    check(replay, "anchor disappeared")
    return replay[::-1]


def restore(c, a, tid, turn_ref, item_ref):
    fork = a.cmd.startswith("fork")
    source = c.read(tid) if fork else c.loaded(tid)
    if not fork:
        deadline = time.monotonic() + a.wait_idle
        while source["status"]["type"] == "active" and time.monotonic() < deadline:
            time.sleep(min(.5, max(0, deadline - time.monotonic())))
            source = c.loaded(tid)
        check(source["status"]["type"] == "idle", "revert requires an idle thread")
        check(source.get("historyMode") != "legacy" and not source.get("ephemeral"),
              "revert requires persistent paginated history")
    turn, newer = select(c.turns(tid, "notLoaded"), turn_ref, "turn")
    turn_id = turn["id"]
    replay = []
    if item_ref is not None:
        anchor, later = select(c.items(tid, turn_id), item_ref, "item")
        if later or turn["status"] == "inProgress":
            check(a.replay_prefix, "inside a turn: use --replay-prefix for lossy reconstruction (see -h)")
            replay = prefix(c, tid, turn_id, anchor["id"])
    check(replay or turn["status"] != "inProgress", "cannot retain an unfinished turn")
    if a.backup:
        backup(source, a.remote)
    if fork:
        boundary = dict(beforeTurnId=turn_id) if replay else dict(lastTurnId=turn_id)
        tid = c.call("thread/fork", threadId=tid, excludeTurns=True, **boundary)["thread"]["id"]
    elif replay or newer:
        check(c.read(tid)["status"]["type"] == "idle", "thread became active")
        c.call("thread/revert", threadId=tid, beforeTurnId=turn_id if replay else newer["id"])
    print(tid, flush=True)
    if replay:
        print("Replaying visible context with new item identities", file=sys.stderr)
        c.call("thread/inject_items", threadId=tid, items=replay)
    if hasattr(a, "action"):
        run = a.run or a.action == "run"
        if run or a.message:
            c.message(tid, a.message or "Continue.", inject=not run)


TYPED_INT = re.compile(r"^-?\d+$")
TYPED_FLOAT = re.compile(r"^-?\d+\.\d+$")
TYPED_BOOL = re.compile(r"^(?:true|false)$")


def config_value(value):
    """Keep the original KEY VALUE coercion for single edits."""
    if TYPED_INT.fullmatch(value):
        return int(value)
    if TYPED_FLOAT.fullmatch(value):
        return float(value)
    if TYPED_BOOL.fullmatch(value):
        return value == "true"
    return value


def config_edits(keypath, value, runtime):
    """Validate before opening the socket. Only the two-argument form infers types."""
    if keypath is None:
        check(runtime, "supply KEY VALUE, a JSON object, or --runtime")
        return []
    if value is not None:
        values = {keypath: config_value(value)}
    else:
        try:
            values = json.loads(keypath)
        except json.JSONDecodeError as exc:
            raise ValueError(f"expected KEY VALUE or a JSON object ({exc})") from exc
        check(isinstance(values, dict) and values, "expected a non-empty JSON object of key paths")
    check(all(key.strip() for key in values), "empty keypath")
    json.dumps(values, allow_nan=False)  # Reject non-finite numbers before sending JSON-RPC.
    return [dict(keyPath=key, value=val, mergeStrategy="replace") for key, val in values.items()]


def config_key(config, keypath):
    """Look a dotted keypath up in a config/read result: flat dotted keys first, then nested
    tables, because either shape is a fair answer from the server."""
    if isinstance(config, dict):
        if keypath in config:
            return config[keypath], True
        node = config
        for part in keypath.split("."):
            if not isinstance(node, dict) or part not in node:
                return None, False
            node = node[part]
        return node, True
    return None, False


def config_command(c, a):
    if a.cmd == "set-config":
        result = c.call("config/batchWrite", edits=a.edits, reloadUserConfig=a.runtime)
        print(json.dumps(result, ensure_ascii=False) if result else "ok")
        return
    check(a.keypath.strip(), "empty keypath")
    result = c.call("config/read")
    config = result.get("config", result) if isinstance(result, dict) else result
    value, found = config_key(config, a.keypath)
    if not found:
        raise ValueError(f"key not found in the effective config: {a.keypath}")
    print(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def main():
    os.umask(0o077)
    a = args()
    if a.cmd == "delete-mark":
        return marker(a.marker, delete=True)
    url = urlsplit(a.remote)
    check(url.scheme in ("ws", "wss") and url.hostname and url.username is None
          and not url.query and not url.fragment, "expected ws(s)://host:port[/path]")
    headers = {}
    if a.ws_token_path:
        token = Path(a.ws_token_path).expanduser().read_text().strip()
        check(token and token.isascii() and token.isprintable() and " " not in token, "expected a single bearer token")
        headers["Authorization"] = "Bearer " + token
    with connect(a.remote, additional_headers=headers, proxy=None, open_timeout=a.timeout,
                 close_timeout=3, max_size=128 * 1024**2) as socket:
        c = Client(socket, a.timeout)
        if a.cmd.startswith("list-"):
            return listing(c, a)
        if a.cmd in ("fork-at", "revert-to"):
            record = marker(a.marker)
            check(record["remote"] == a.remote, "marker belongs to another endpoint")
            return restore(c, a, record["thread_id"], record["turn_id"], record["item_id"])
        if a.cmd in ("set-config", "get-config"):
            return config_command(c, a)
        tid = c.resolve(a.thread)
        if a.cmd in ("get-context", "set-context"):
            return context_command(c, a, tid)
        if a.cmd == "drop":
            turn = select(c.turns(tid, "notLoaded", 1), "0", "turn")[0]["id"]
            item = select(c.items(tid, turn), "0", "item")[0]["id"]
            marker(a.marker, dict(remote=a.remote, thread_id=tid, turn_id=turn, item_id=item),
                   replace=a.replace)
            print(tid, turn, item, sep="\t")
        elif a.cmd == "rename":
            c.call("thread/name/set", threadId=tid, name=a.name)
        elif a.cmd == "send-message":
            c.message(tid, a.message, a.inject)
        else:
            restore(c, a, tid, a.turn, getattr(a, "item", None))


def run():
    """Console entry: main() with the CLI's error-exit contract. The pyproject
    console script and the bin/helm compat shim both call this -- one source."""
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except TimeoutError:
        sys.exit("helm: timeout, check thread state before retrying")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, WebSocketException) as exc:
        sys.exit(f"helm: {exc}")


if __name__ == "__main__":
    run()
