It should enable me to:
- list-threads -N <number_last>
- list-turns by <thread_id_or_name>  -N <limit> --offset X for cursor offset. returns "turn_id: summary"
- list-items by <thread_id_or_name> <type_as_string> -N <limit> --offset X  returns: "item_id: [data(max 100 chars)]"
- fork by <thread_id_or_name> and <turn>. turn by default 0 (last), by positive id, or by negative number previous turns.
- revert by <thread_id_or_name> <turn_id> <item_id> | automatically resumes if required, if turn_id = 0 moves only to item_id or takes negative values to move the cursor back
- list-loaded-threads -N <limit> returns one line per loaded thread.
- send-message --inject <thread_id_or_name>  | if loaded and thread turn in_flight send steer. if not loaded resume and turn start. if --inject use inject-message
- rename thread <thread_id_or_name> <new_name>

All return zero on success and nonzero on error.
Default local accept min. --remote --ws-token-path

And the stateful commands:

(CODEX_HOME have a file .threaderrc)
- drop <thread_id_or_name> <marker_str> writes the last turn_id and item_id and thread_id
- revert-to <marker_str> optional: <messag_to_inject> run reverts the marked thread, turn, item triple prints reverted thead_id, injects message, runs the thread if 
- fork-at <marker_str> optional: <messag_to_inject> run forks a new thread from a marked thread, turn, item triple. prints reverted thread_id, runs the thread if run is given.
- delete-mark; deletes a marker line 
Bonus but not hard requirement: --backup If thread is local for fork and revert saves the rollout log before the revert or fork as a copy in the rollouts dir with .bkp .bkp-1 etc.


Idea behind it:
<skill helm>call helm drop before you expect more then 20k input. you return to that same marker anytime by invoking the helm revert-to tool with the id of your marker, a summary of an artifact and a filepath to the artifact.</skill>

An agent has a nice context, full of useful tool kowledge and project knowledge, but then the inevitable prompt of dread arrives:
- Monkey: Hey look at this github issue does it apply here?: github url.
Agent: <thinking>Grmpf grpmf grmpf now I have to read github... ok let me do that, but first</thinking>
<tool_call mark-thread stupid-monkey-github-question>
- Agent: *rolleyes* Hold my beer *work through megabytes of data* 
- Agent: 
- <tool_call "No we dont even use that tool." > artifact.md>
- <tool_call exec sleep 5; stabf revert-to stupid-monkey-github-question>
|stop|

in the thread
- Agent has a nice context, full of useful tool kowledge and project knowledge. 
- Monkey: Hey look at this github issue does it apply here: github url.
- Agent: <thinking>Grmpf grpmf grmpf now I have to read github... ok here let me do that </thinking>
- <message user:steer "stabf: monkeys are stupid but here is the result file:///path/artifact.md">
- Agent: Good news we don't even use that project. Its called Banana and not Babana.
- Agent: Can I now continue my work?

Fork works similar but that way the history of the work is also saved in rollout.

## User configuration

After editing the server's `config.toml`, run `helm set-config --runtime` to
request a reload across all loaded threads. This sends an empty batch.
To save changes and request the same reload in one call, supply a JSON object
of dotted key paths or a single key and value.

```sh
helm set-config --runtime
helm set-config '{"history.max_bytes": 50000, "history.persistence": "save-all"}' --runtime
helm set-config history.max_bytes 50000
helm get-config history.max_bytes
```

Edits persist with or without `--runtime`. Each path is replaced, so use a
dotted path to change one field without replacing its whole table. JSON keeps
value types, including quoted numbers as strings. A JSON `null` clears the
specified key. The two-argument form converts integers, decimals and lowercase
`true` or `false`, keeping everything else as text.

The server decides which settings can change in a loaded thread. For example,
model and reasoning effort defaults stay fixed. `get-config` reads the effective
configuration on disk. Check the thread itself to confirm a runtime change.

## Additional context

[Open the captured JSON](helm-context-dump.json) to compare a Helm request preview, rollout records and the model-facing Responses input. These excerpts come from two isolated Codex 0.177.4 app-server runs using a local mock model. Only the relevant items and world-state changes are included.

Run the repository's `bin/helm` (a compat shim — the code is `bosun.helm` in the
package; `make install` puts a `helm` console script on PATH). The read and preview
commands below do not start a turn.

```sh
bin/helm get-context my-thread --dump
bin/helm get-context my-thread handover
bin/helm set-context my-thread handover --file HANDOVER.md --dry-run
```

**Writing starts a model turn on an idle thread**, even with no user message. On an active thread use `--message` to steer. There is no separate context mutation RPC. A successful write means the server accepted the request. Wait for delivery before another update because the read and write are separate operations.

```sh
bin/helm set-context my-thread brief "Keep CLI flags."
bin/helm set-context my-thread handover --file HANDOVER.md --message "Continue."
printf '%s' "Run tests." | bin/helm set-context my-thread handover -
bin/helm set-context my-thread brief --delete
```

Each write supplies the **whole** `additionalContext` map. If `brief` is active, adding `handover` sends both keys. The rollout records just the change in a partial `world_state`. Each key maps to a fingerprint and a response item ID. The ID links to the actual text. With `features.untrusted_as_tool_output` enabled, the model sees a named `agent` function output — and on llama.cpp's `/v1/responses` that item (`call_id: null`, `additional_context.rs:60-72`) is rejected on the following request: `400 "Cannot determine type of 'item'"` (measured 14.12). Use `--kind application`, or run with the feature off. With it disabled the model sees a user message such as `<external_handover>Run tests.</external_handover>`. Deleting `brief` removes its active reference. In the dump it still appears in that request and disappears after the next token-budget reset.

- `get-context` returns the reconstructed map as JSON. With a key it prints the recorded text verbatim. `--dump` shows the references and matching rollout payloads. Treat the dump as sensitive.
- `set-context` takes a literal, stdin, or a UTF-8 file snapshot. Default `--kind untrusted`; `--kind application` renders as a developer message instead of a function output. Codex may truncate large values. Editing the file later has no effect until the next write.
- `--replace` sends only the given key and drops all other active keys. Use it for the first write before a rollout exists, or for an intentional replacement on a remote server.
- There is no getter RPC. Reads and merges use Bosun's local rollout reader with the path from `thread/read` under `CODEX_HOME` on a loopback endpoint. They reflect persisted state and can lag pending input. On Codex 0.173.0 we observed recorded items without an active index. In that case `get-context --dump` reports historical evidence with `additionalContext: null`, and automatic merging is unavailable.
