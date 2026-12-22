> Production status (xilope, 16.12): installed and proven both directions since 13.12; this copy is the maintained source.

# Matrix to the live Codex thread

This one-way Debian 13 user service runs matrix-commander-rs continuously.
The Rust client's forever mode listens across joined rooms. The bridge checks
the exact internal room ID, excludes the listener account and checks the
sender before queuing anything. Each accepted message goes to
`helm send-message live -` on stdin. Helm steers an active turn or
resumes and starts an idle one. Nothing is posted back to Matrix.

## 1. Prepare the user account

Run these commands in Bash as the ordinary Linux user that can read the
app-server token and run your existing helm. Use a dedicated Matrix
account invited only to the desired room. Choose a room whose members
are allowed to send information into the model and its stored history.
A prompt label cannot enforce permissions. Restrict the live thread's
tools and approvals accordingly.

If needed, install build prerequisites as an administrator.

```bash
sudo apt install build-essential pkg-config libssl-dev libsqlite3-dev python3-venv unzip
```

With a current Rust toolchain, install the Rust client if missing.
The Cargo package is matrix-commander and the executable has the -rs suffix.

```bash
export PATH="$HOME/.cargo/bin:$PATH"
command -v matrix-commander-rs || cargo install --locked matrix-commander
matrix-commander-rs --version
```

Unpack the archive, then install the files from the extracted directory.
The existing helm remains in place.

```bash
unzip matrix-helm.zip
cd matrix-helm
umask 077
base="$HOME/.local/share/matrix-helm"
conf="$HOME/.config/matrix-helm"
units="$HOME/.config/systemd/user"
install -d -m 700 "$base" "$conf"
mkdir -p "$units"
install -m 600 matrix-bridge.py "$base/"
install -m 644 matrix-helm.service "$units/"
test -e "$conf/bridge.env" || install -m 600 bridge.env "$conf/"
python3 -m venv "$base/venv"
"$base/venv/bin/python" -m pip install 'websockets>=15,<17'
```

If you already run helm in a venv, skip the last two commands and set
HELM_PYTHON to that venv's absolute Python path.

## 2. Authenticate once

Copy the internal room ID from the room's advanced settings. Use the
value beginning with !, including any server suffix. Keep the single quotes.
Replace the examples below. Use the same Linux account for setup and service.

```bash
room='!replace:example.org'
account='@relay:example.org'
mc=( "$(command -v matrix-commander-rs)" --credentials "$base/credentials.json" --store "$base/store" )
"${mc[@]}" --login password --homeserver https://matrix.example.org \
    --user-login "$account" --device matrix-helm --room-default "$room"
"${mc[@]}" --room-join "$room"
```

Enter the password interactively. Skip the join if already joined.
For encrypted rooms, verify this device with another trusted client
signed into the relay account. Start the following command and initiate
verification from the other client. Compare the emoji before accepting.

```bash
"${mc[@]}" --verify emoji
```

Keep credentials.json and store together and private. Avoid running two
listeners on this device. Stop the service before manual client diagnostics.
For initial encryption setup or verification issues consult the
[client manual](https://github.com/8go/matrix-commander-rs/blob/main/help/manual.txt).

## 3. Configure the bridge

```bash
command -v matrix-commander-rs
printf '%s\n' "$HOME"
nano "$conf/bridge.env"
```

Replace all example paths and identities. Use absolute paths throughout.
The service does not read your shell profile.

| Setting | Value |
|---|---|
| MATRIX_BIN | Absolute path printed by command -v |
| MATRIX_ROOM | Exact room ID from step 2 |
| MATRIX_SELF | Full Matrix ID of the listener account |
| MATRIX_SENDERS | Comma-separated full sender IDs, or '*' for every other member |
| HELM_SCRIPT | Absolute path of your existing helm |
| HELM_PYTHON | Python interpreter with websockets installed |
| HELM_REMOTE | Existing app-server WebSocket URL. Use loopback, an SSH tunnel or wss for a remote server |
| HELM_WS_TOKEN_PATH | File containing the same bearer token you use with helm |
| HELM_THREAD | live, or the exact thread UUID if names collide |
| DRY_RUN | Keep 1 for the first test. Only 0 enables delivery |

Keep exactly one thread named live. From your normal working helm shell,
check it using the same endpoint and token. Substitute your usual invocation.

```bash
helm list-turns live -N 1
# If needed, rename the intended existing thread first
# helm rename THREAD_UUID live
```

## 4. Check routing before enabling delivery

```bash
systemd-analyze --user verify "$units/matrix-helm.service"
systemctl --user daemon-reload
systemctl --user start matrix-helm.service
journalctl --user -u matrix-helm.service -f
```

Send a fresh message from an allowed account in the target room.
Expect one “Dry run” match. A different room or excluded sender must
produce no match. Dry runs consume messages without queueing or forwarding.
Ctrl+C exits the journal viewer. Then edit DRY_RUN to 0 and restart.

```bash
nano "$conf/bridge.env"
systemctl --user enable matrix-helm.service
systemctl --user restart matrix-helm.service
journalctl --user -u matrix-helm.service -f
```

Send a new test message. Look for “Accepted by helm” and inspect live.
Success indicates RPC acceptance. Qwen may still be generating an answer.
To run before login and after logout, enable
[lingering](https://manpages.debian.org/trixie/systemd/loginctl.1.en.html)
for this Linux user if desired. This affects all its enabled user services.

```bash
sudo loginctl enable-linger "$(id -un)"
```

## 5. Operations and limits

- The bridge accepts JSON messages with a body and msgtype, including
  notices, emotes, edits and media captions or filenames. It does not
  download media or relay reactions, typing, receipts or membership changes.
  The Rust client can emit flattened JSON. Standard m.room.message
  envelopes are also accepted.
- The queue at ~/.local/share/matrix-helm/queue.sqlite stores pending
  plaintext. Successful delivery clears the payload logically and retains
  IDs for deduplication for about seven days, pruned on successful sends.
  Treat the entire directory as sensitive. The model rollout also stores
  delivered messages. Do not enable debug logging on private rooms.
- Delivery retries every 15 seconds in order. A failed head message blocks
  later messages. Monitor disk usage during prolonged outages. A lost
  acknowledgement or crash can cause a duplicate. Messages missed while
  the Matrix client is offline may not be recovered. The listener may also
  emit queued messages on startup. This is not an archival sync.
- Stop and drain the queue before changing destinations. Pending messages
  use the currently configured thread and endpoint. If a changed filter
  excludes a queued message the service stops and retries. Restore the
  original settings to drain it or stop the service and move the queue
  aside for private review.
- If nothing arrives, stop the service, then run the following in the same
  setup shell. Inspect locally for room_id, sender, event_id, msgtype and
  body. This prints private messages from all joined rooms. Exit with
  Ctrl+C before starting the service again.

```bash
systemctl --user stop matrix-helm.service
"${mc[@]}" --output json --listen forever
systemctl --user start matrix-helm.service
```

For delivery errors check the journal, the token path, the configured
Python interpreter, and whether a fork duplicated the name live.
To disable the relay without deleting session keys or queued messages run

```bash
systemctl --user disable --now matrix-helm.service
```

[Listener source](https://docs.rs/crate/matrix-commander/latest/source/src/listen.rs)
· [Rust project](https://github.com/8go/matrix-commander-rs)

## Field notes from production (xilope, written 16.12)

- **Proven:** inbound steers the live thread from the E2EE DM; outbound sends go
  with `matrix-commander-rs ... -m <text> -r <room>` (same credentials and store
  as the service). Both directions measured 16.12.
- **The store and credentials are load-bearing, together.** `credentials.json` plus
  the `store/` hold the device identity and its inbound Megolm sessions. Move them
  or copy only one, and an encrypted room goes silent with no useful error. A
  production room switch (plaintext -> E2EE DM) worked only because the device had
  been verified in the meantime; a device that has never been verified may never
  receive the room keys.
- **Failure signature - renamed tool.** Observed 13.12 when `bouy` (the tool, now
  named `helm`) moved to `~/.local/bin/bouy`: a stale `BOUY_SCRIPT` produced a
  silent storm: `Delivery failed, retrying in 15 seconds: CalledProcessError` and
  the can't-open-file line naming the old path. The service stays `active` while
  delivering nothing; trust the journal, not `is-active`. Any rename re-arms this:
  every `*_SCRIPT` env pointing at an old name must move with it.
- **Do not wait for a Matrix message inside a model turn.** An inbound message
  steers the live thread when it arrives, or wakes the next thread when none is
  live; the queue holds a week. A window that sits in-turn waiting for one holds
  the runtime hostage and starts arguing about keys it can neither hold nor need.
- **`matrix-commander-rs` exits 0 printing nothing on a successful send.** Verify
  via `GET /_matrix/client/v3/rooms/<room>/messages?dir=b` with the access token
  if in doubt (encrypted bodies still prove presence and sender).
- Queue caveat that bites: delivery is ordered and a failed head blocks the tail
  (see Operations above). When changing the room or filters, drain or move the
  queue aside first, or the service will stall on messages the new filter excludes.
