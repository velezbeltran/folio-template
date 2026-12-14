"""Replay the learning log. A point is an ability level, never an attendance reward."""
import datetime as dt

LEVELS = ("Unassessed", "Introduced", "Developing", "With guidance", "Independent", "Mastered")
INTERVALS = (1, 7, 30, 90)
OUTCOMES = ["independent", "assisted", "missed", "observed", "discussion"]


def assessments(event):
    """Project one logged exchange onto the skills it touched."""
    yield event
    for other in event.get("additional_checks", ()):
        yield {**event, **other}


def legacy_level(skill, events):
    """Replay ONLY early logs that predate explicit tutor decisions."""
    dates, demonstrations, aliases = [], {}, {}
    level = supported = 0
    due = None
    for event in events:
        if "ratings" in event or event["skill"] != skill or event["outcome"] == "discussion":
            continue
        outcome = event["outcome"]
        last = dt.date.fromisoformat(event["date"])
        review = event.get("review") or (due and last >= due) or event.get("phase") in ("final", "integration")
        task = " ".join(event["task"].casefold().split()).rstrip(".?!")
        if outcome == "missed":
            supported = 0
            demonstrations.clear()
            aliases.clear()
            if review:
                level = max(0, level - 1)
        elif task and event["evidence"].strip():
            # Old logs lack recall evidence. Keep them without inventing a successful recall.
            cap = 3 if outcome == "assisted" else 4
            strength = min(cap, event.get("level", cap))
            problem = " ".join(event.get("problem","").casefold().split()) or task
            key = aliases.get(problem, aliases.get(task, problem))
            aliases[problem] = aliases[task] = key
            # A later independent solution can replace a hinted attempt. Retries
            # remain a single problem even when the task description changes.
            prior_strength, prior = demonstrations.get(key, (0, {}))
            if strength >= prior_strength:
                best = event
                if strength == prior_strength and event["outcome"] == prior.get("outcome"):
                    best = dict(event, **{k: bool(event.get(k) or prior.get(k))
                                          for k in ("recall","edge","teach")})
                demonstrations[key] = (strength, best)
            for candidate in range(1, 5):
                support = [e for score, e in demonstrations.values() if score >= candidate]
                solo = [e for e in support if e["outcome"] == "independent"]
                if len(support) < 2 or not any(e.get("recall") for e in solo):
                    break
                supported = max(supported, candidate)
                if candidate == 4 and any(e.get("edge") for e in solo) and any(e.get("teach") for e in solo):
                    supported = 5
            level = max(level, supported)
        if outcome == "independent" and event.get("level", 4) >= 4:
            if not dates or last > dates[-1]:
                dates.append(last)
        else:
            dates.clear()
        due = last + dt.timedelta(days=INTERVALS[min(max(len(dates) - 1, 0), 3)])
    return level


def progress(skill, events, today, initial=0):
    """One current judgment per skill. Evidence never implicitly changes that judgment."""
    level = initial or legacy_level(skill, events)
    checks, judgments = [], []
    for event in events:
        before = level
        if skill in event.get("ratings", {}):
            level = event["ratings"][skill]
            reason = next((x["reason"] for x in event.get("changes", ())
                           if x["action"] == "score" and x["id"] == skill), "")
            judgments.append(dict(level=level, reason=reason, date=event["date"], ref=event.get("ref","")))
        for e in assessments(event):
            if e["skill"] == skill and e["outcome"] != "discussion":
                item = {k:e[k] for k in ("ref","date","outcome","task","evidence","source_id","problem") if k in e}
                checks.append(dict(item, earned=level, change=level-before))
    return dict(level=level, status=LEVELS[level], ready=level == 5, checks=checks,
                judgment=judgments[-1] if judgments else None, judgments=judgments)


def overview(skills, events, today, initial=None):
    initial = initial or {}
    active = {k:s for k,s in skills.items() if not s.get("archived")}
    stats = {k: progress(k, events, today, initial=initial.get(k,0)) for k in active}
    areas = [dict(id=k, name=s["label"], level=stats[k]["level"], ready=stats[k]["ready"])
             for k,s in active.items()]
    assessed = sum(bool(s["level"]) for s in stats.values())
    summary = dict(points=sum(s["level"] for s in stats.values()), maximum=assessed*5,
                   assessed=assessed, goals=sum(s["ready"] for s in stats.values()),
                   total=len(active), rubric=LEVELS)
    pick = next((e["next_focus"] for e in reversed(events) if e.get("next_focus") in active), None)
    return dict(stats=stats, areas=areas, mastery=summary, pick=pick or next(iter(active)),
                why="Continue from the last focus." if pick else "Choose a starting point together.")
