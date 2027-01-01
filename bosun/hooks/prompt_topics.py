# SPDX-License-Identifier: CC-BY-SA-4.0
"""Generic UserPromptSubmit hook: inject topic vocabulary when the prompt names a topic.

The memory-concept shape: the store index ($CODEX_HOME/bosun, via bosun.log.store)
is the vocabulary surface; when a prompt word matches a topic name, the subject
listing for that topic joins the model context before the turn starts --
retrieval by vocabulary, not by carrying files. Bounded because stdout is the
harness's model-context channel with its own spill limit: at most TOPIC_CAP
topics x SUBJECT_CAP subjects, names only. Topic names match as whole words
(prompt tokens are alphanumeric runs; a name carrying separators is read through
`bosun log topics`, not through word matching).

Fail-open: no payload, no prompt, no store, no topics, no match, any error ->
print nothing, exit 0. A hook that cannot read the index must not hold up a
turn, and an empty store is the clean floor (zero-memory bootstrap), not an
error.

Output semantics (docs/hooks.md): the envelope's additionalContext lands as a
developer-role item at the head of the request -- instruction-shaped vocabulary,
one persisted item per firing; there is no user-role channel for this event.

Dedup: identical injects land once per thread (inject_dedup ledger -- the hash is
logged with the thread id), so a repeated matching prompt stays silent.

Steering (Andre 01.01): a prompt landing while a turn is already working -- a
steer -- injects nothing. Every steer re-fires this hook, and each differently-
worded steer matched different vocabulary and grew a fresh developer block the
dedup ledger (identical text only) could not catch. The steer text itself is
admitted as a user message; the skip consumes no dedup slot, so a later
identical prompt still injects.
"""
import json
import os
import re
import sys

TOPIC_CAP = 3
SUBJECT_CAP = 12
NOTE_CAP = 8
EXCERPT = 160
_TOKEN = re.compile(r"[A-Za-z0-9_]+")


def matched_topics(prompt, slots):
    """Topic names (original case) whose casefolded name is a token of `prompt`,
    in prompt order, deduplicated."""
    names = {}
    for s in slots:
        if s.get("name"):
            names[s["name"].casefold()] = s["name"]
    hits, seen = [], set()
    for tok in _TOKEN.findall(prompt or ""):
        name = names.get(tok.casefold())
        if name and name not in seen:
            seen.add(name)
            hits.append(name)
    return hits


def note_hits(prompt, root, limit=NOTE_CAP):
    """Lexical note search over the store (Andre 26.12: "Is there an interface to
    search over notes, too? if so please include that in the hook"). The interface is
    store.notes; the ranking is deterministic and stable: distinct matched prompt
    tokens desc, then updated desc."""
    toks = set(_TOKEN.findall(prompt or ""))
    if not toks:
        return []
    from bosun.log import store  # lazy: the module imports nothing heavy at top
    try:
        rows = store.notes(root)
    except Exception:
        return []
    rows = sorted(rows, key=lambda r: str(r.get("updated", "")), reverse=True)
    scored = []
    for r in rows:
        hay = ("%s %s" % (r.get("key", ""), r.get("text", ""))).casefold()
        score = sum(1 for t in toks if t in hay)
        if score:
            scored.append((score, r))
    scored.sort(key=lambda x: -x[0])  # stable: equal scores keep the updated-desc order
    return scored[:limit]


def hook_text(payload):
    """The additionalContext to inject ("" = nothing). Never raises. Generous by
    design (Andre 26.12: "Better too much at first and trim later" -- the window is
    underused): topic vocabulary on match AND lexical note hits, one deduped unit."""
    try:
        prompt = (payload or {}).get("prompt") or ""
        if not prompt.strip():
            return ""
        from bosun.log import home, store
        root = home() / "bosun"
        blocks = []
        slots = store.topics(root)  # missing topics.md -> empty slots, fail open
        hits = matched_topics(prompt, slots)[:TOPIC_CAP]
        topic_lines = []
        for name in hits:
            try:
                subs = store.read_topic(root, name, limit=SUBJECT_CAP) or []
            except Exception:
                subs = []
            if subs:
                topic_lines.append("subjects for %s are: %s"
                                   % (name, ", ".join(s["subject"] for s in subs)))
        if topic_lines:
            blocks.append("Memory index (bosun log topics) -- your prompt names: %s\n%s\n"
                          "read one with: bosun log subject TOPIC \"SUBJECT\" or "
                          "bosun log topics section TOPIC"
                          % (", ".join(hits), "\n".join(topic_lines)))
        note_rows = note_hits(prompt, root)
        if note_rows:
            blocks.append("Matching notes (lexical search over the store):\n" + "\n".join(
                "- %s: %s" % (r.get("key"), " ".join((r.get("text") or "").split())[:EXCERPT])
                for _, r in note_rows))
        return "\n\n".join(blocks)
    except Exception:
        return ""


def steering(payload):
    """True when the prompt lands while a turn is already working: model-produced
    items after the last `task_started` in the rollout. The twin of codex-room's
    support/codex-hooks/preuserprompt work_in_flight -- same rule on purpose, both
    hooks fire on the same event and must agree on what a steer is. Bounded tail
    read; never raises; no rollout means no steer signal."""
    path = (payload or {}).get("transcript_path") or ""
    if not path:
        return False
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 262144))
            lines = fh.read().decode("utf-8", "replace").splitlines()[1:]
    except OSError:
        return False
    calls = 0
    seen_model = False
    for line in lines:
        try:
            pl = (json.loads(line) or {}).get("payload") or {}
        except ValueError:
            continue
        kind = pl.get("type") if isinstance(pl, dict) else None
        if kind == "task_started":
            calls, seen_model = 0, False
        elif kind in ("function_call", "custom_tool_call"):
            calls += 1
            seen_model = True
        elif kind in ("reasoning", "web_search_call", "mcp_tool_call"):
            seen_model = True
        elif kind == "message" and pl.get("role") == "assistant":
            seen_model = True
    return calls > 0 and seen_model


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}
    if steering(payload):
        return 0  # no injection mid-turn (Andre 01.01); no dedup slot consumed
    ctx = hook_text(payload)
    if not ctx:
        return 0
    # inject-once-per-thread (Andre 25.12 night design, concept section 4): a repeated
    # matching prompt must not re-inject the same listing turn after turn. The ledger
    # lives with the store's CODEX_HOME (bosun/hooks/inject_dedup.py).
    from bosun.hooks import inject_dedup
    thread = inject_dedup.thread_of(payload)
    if inject_dedup.seen(thread, ctx):
        return 0
    inject_dedup.record(thread, ctx)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": ctx}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
