"""Assemble the opening brief and incremental context for the tutor."""

def context(session, opening, review, text):
    """The live tutor gets a short opening, changes and a pointer to deeper records."""
    c, focus, tutor = session.c, session.focus, session.tutor
    state = c.snapshot()
    chapter = c.skills[focus]["chapter"]
    notes = session.memory.status()
    page = state["stats"][focus]
    current = dict(learner=text)
    fresh = opening or tutor.thread is None or tutor.compacted or review
    tutor.compacted = False
    book_status = session.editor.status()
    book_revision = (book_status["revision"], book_status["message"])
    teaching = c.preferences("TUTOR_AGENT")
    version = (focus, notes["context_id"], teaching, book_revision,
               len(state["updates"]), state["today"], page["revision"])
    old = session.sent
    if fresh or old != version or session.receipt:
        current.update(focus=focus, date=state["today"], opening=opening, review_goals=review)
    if fresh or old is None or old[2] != teaching:
        current["project_instructions"] = teaching
    if fresh or old is None or old[1] != notes["context_id"]:
        current.update(learner_notes=notes["learner"], priorities=notes["plan"],
                       recent_observations=notes["updates"])
    if fresh or old is None or old[3] != book_revision:
        current.update(chapters=c.titles, conventions=c.notation[:3500])
        if book_status["message"] and not book_status["busy"]:
            current["book_update"] = book_status["message"][:400]
    if fresh or old != version or session.receipt:
        current.update(current_chapter=dict(id=chapter, title=c.titles[chapter]),
                       current_skill=dict(id=focus, name=c.skills[focus]["label"],
                                          description=c.skills[focus].get("description",""),
                                          notes=page["notes"], judgment=page["judgment"] or page["initial"],
                                          recent=page["checks"][-2:]))
        if not page["notes"] and not page["initial"]:
            current["current_skill"]["diagnostic"] = page["diagnostic"][:3]
    if fresh or old is None or session.receipt:
        current.update(title=c.meta["title"], goal=c.meta["goal"], areas=state["areas"],
                       last_handoff=state["resume"], new_project=not c.events and not c.prior)
        if notes["plan_edit"]:
            current["last_handoff"] = next((e["resume"] for e in reversed(c.events[notes["plan_edit"]:])
                                             if e["resume"]), "")
        if not notes["learner"]:
            current["starting_summary"] = c.prior.get("summary","")
        if not notes["plan"] and c.prior and not notes["plan_edit"]:
            current["unfinished"] = c.prior.get("resume","")
    if fresh and not review and notes["save"]:
        # An unstructured reply need not supply a handoff. Retain the last actual
        # exchange in that case, without duplicating the transcript in the study log.
        last = next((e for e in reversed(c.events) if not e.get("review_goals")), None)
        if last and last.get("transcript") and not last.get("resume"):
            excerpt = session.memory.exchange_tail(last)
            if excerpt:
                current["latest_exchange"] = excerpt
    if session.receipt:
        current["last_update"] = session.receipt
    if review:
        # A review has a wider view, while the bulk of the archive stays on demand.
        current["review"] = {k:dict(notes=p["notes"][:600], judgment=p["judgment"] or p["initial"],
                                    observations=p["checks"][-2:], diagnostic=p["diagnostic"][:2])
                             for k,p in state["stats"].items()}
    session.sent = version
    return current
