"""Fictional evidence and mock study turns shared by the test suites."""
import datetime as dt

DAY = dt.date(2026, 10, 1)


def reply(task="Example", **changes):
    result = dict(skill="normal", focus="normal", outcome="independent", task=task,
                  reply="Would you like an example?", evidence="Justified by orthogonality.",
                  insight="Explain orthogonality.", resume="Try varying a coordinate.",
                  level=4, recall=False, edge=False, teach=False, review=False, phase="practice")
    return {**result, **changes}


def change(action, key="normal", **kwargs):
    return {**dict(action=action, id=key, area="", label="", chapter="", target=0, points=0,
                   needs=[], reason="The comparison clarifies the main idea."), **kwargs}


def staged(latex="", summary="", key=None):
    def edit(payload,writer,workshop):
        if latex:
            name = key or payload.get("key") or next(iter(workshop.original))
            workshop.call("read_chapter",dict(chapter=name))
            workshop.call("write_chapter",dict(chapter=name, latex=latex))
        return dict(summary=summary)
    return edit


def turn(session, text="Would you like an example?", *actions):
    """Exercise real course tool handlers before a mock free-text final message."""
    def respond(payload):
        for name, args in actions:
            session.tutor.handler(name, args)
        return text
    return respond


def evidence(task="Find the projection", **overrides):
    return ("update_skill", dict(skill="normal", evidence=task + " by orthogonality.") | overrides)


def event(task, day=0, **kwargs):
    return dict(reply(task, **kwargs), date=(DAY + dt.timedelta(days=day)).isoformat())
