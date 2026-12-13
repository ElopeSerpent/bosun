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
<skill bouy>call bouy drop before you expect more then 20k input. you return to that same marker anytime by invoking the bouy revert-to tool with the id of your marker, a summary of an artifact and a filepath to the artifact.</skill>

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
