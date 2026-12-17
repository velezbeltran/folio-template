"""Choose evidence and request a revision of the two teaching notes."""
import json
from collections import deque

from .codex import Codex
from .instructions import guide


def consolidate(payload, model, effort):
    agent = Codex(guide("reflection/reflection.md"), model, effort)
    try:
        return agent.ask(payload, dict(learner="string", plan="string"))
    finally:
        agent.close()


def context(memory, old):
    events = memory.c.events
    # Include the latest new observations and earlier, cross-topic checks.
    recent = events[-16:]
    evidence = [e for e in events[:-16] if e["outcome"]!="discussion"][-8:]
    selected = evidence + recent
    refs = {e["ref"] for e in selected if e.get("ref")}
    excerpts = deque()
    budget = 30000
    for key in memory.keys():
        if not refs or budget <= 0:
            break
        for row in reversed(memory.rows(key)):
            if row["ref"] in refs:
                refs.remove(row["ref"])
                excerpt = dict(ref=row["ref"], learner=row["learner"][:3000], tutor=row["tutor"][:1200])
                excerpts.appendleft(excerpt)
                budget -= len(json.dumps(excerpt))
                if budget <= 0:
                    break
    focus = {e["skill"] for e in recent} | {k for e in recent for k in e.get("revised_notes", [])}
    return dict(skill_notes={k:memory.c.notebook.note(k)[:1000] for k in sorted(focus)[:8]},
                   objective=memory.c.meta["goal"], preferences=memory.c.preferences("REFLECTION_AGENT"),
                   skills=memory.c.snapshot()["areas"],
                   learner=old["learner"], plan=old["plan"],
                   diagnostic={key:memory.c.diagnostic(key) for key in memory.c.active()},
                   observations=selected, excerpts=list(excerpts))
