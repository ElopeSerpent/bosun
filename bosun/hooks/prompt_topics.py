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
"""
import json
import re
import sys

TOPIC_CAP = 3
SUBJECT_CAP = 12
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


def hook_text(payload):
    """The additionalContext to inject ("" = nothing). Never raises."""
    try:
        prompt = (payload or {}).get("prompt") or ""
        if not prompt.strip():
            return ""
        from bosun.log import home, store
        root = home() / "bosun"
        slots = store.topics(root)  # missing topics.md -> empty slots, fail open
        hits = matched_topics(prompt, slots)[:TOPIC_CAP]
        parts = []
        for name in hits:
            try:
                subs = store.read_topic(root, name, limit=SUBJECT_CAP) or []
            except Exception:
                subs = []
            if subs:
                parts.append("subjects for %s are: %s"
                             % (name, ", ".join(s["subject"] for s in subs)))
        if not parts:
            return ""
        return ("Memory index (bosun log topics) -- your prompt names: %s\n%s\n"
                "read one with: bosun log subject TOPIC \"SUBJECT\" or "
                "bosun log topics section TOPIC" % (", ".join(hits), "\n".join(parts)))
    except Exception:
        return ""


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        payload = {}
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
