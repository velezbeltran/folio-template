"""Replay the learning log. A point is an ability level, never an attendance reward."""
import datetime as dt

LEVELS = ("Unassessed", "Recognize", "Follow an argument", "Solve with help",
          "Explain, reconstruct and apply independently", "Teach, connect and test the limits")
INTERVALS = (1, 7, 30, 90)
OUTCOMES = ["independent", "assisted", "missed", "discussion"]


def assessments(event):
    """Project one logged exchange onto the criteria it actually tested."""
    yield event
    for other in event.get("additional_checks", ()):
        yield {**event, **other}


def progress(skill, events, today, target=4, initial=0):
    checks, dates, demonstrations = [], [], {}
    # A diagnostic sets the starting level. It does not invent attempts or recall.
    level = peak = initial
    supported = 0
    aliases = {}
    repair = False
    last = due = None
    for event in events:
        # Older records were scored automatically. New records carry an explicit
        # ratings map, including an empty map for turns that only log evidence.
        legacy = "ratings" not in event
        decision = event.get("ratings", {}).get(skill)
        if event["skill"] != skill and event.get("additional_checks"):
            event = next((e for e in assessments(event) if e["skill"] == skill), event)
        if event["skill"] != skill or event["outcome"] == "discussion":
            if decision is not None:
                level = decision
                peak = max(peak, level)
            continue
        outcome = event["outcome"]
        last = dt.date.fromisoformat(event["date"])
        review = event.get("review") or (due and last >= due) or event.get("phase") in ("final", "integration")
        task = " ".join(event["task"].casefold().split()).rstrip(".?!")
        before = level
        if outcome == "missed":
            # Preserve modern evidence. Require a fresh unaided success after a miss.
            repair = True
            supported = 0
            if legacy:
                demonstrations.clear()
                aliases.clear()
            if legacy and review:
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
            if outcome == "independent" and strength >= max(1,min(4,level)):
                repair = False
            for candidate in range(1, 5):
                support = [e for score, e in demonstrations.values() if score >= candidate]
                solo = [e for e in support if e["outcome"] == "independent"]
                if repair or len(support) < 2 or not any(e.get("recall") for e in solo):
                    break
                supported = max(supported, candidate)
                if candidate == 4 and any(e.get("edge") for e in solo) and any(e.get("teach") for e in solo):
                    supported = 5
            if legacy:
                level = max(level, supported)
        if decision is not None:
            level = decision
        if outcome == "independent" and event.get("level", 4) >= 4:
            if not dates or last > dates[-1]:
                dates.append(last)
        else:
            dates.clear()
        due = last + dt.timedelta(days=INTERVALS[min(max(len(dates) - 1, 0), 3)])
        peak = max(peak, level)
        checks.append(dict(event, earned=level, change=level-before))
    return dict(level=level, supported=supported, target=target, status=LEVELS[level] if level else
                ("Building evidence" if checks else "Unassessed"), best=peak,
                last=last and last.isoformat(), due=due and due.isoformat(),
                ready=level >= target, review=bool(due and due <= today), checks=checks,
                repair=repair, demonstrations=len(demonstrations),
                recalled=any(e.get("recall") and e["outcome"] == "independent"
                             for _, e in demonstrations.values()))


def overview(skills, events, today, target, initial=None):
    initial = initial or {}
    skills = {k: v for k, v in skills.items() if not v.get("archived")}
    stats = {k: progress(k, events, today, v.get("target", target), initial.get(k, 0))
             for k, v in skills.items()}
    assessed = {k for k, s in stats.items() if s["level"] > 0}
    points = sum(s["level"] for s in stats.values())
    met = {k for k in stats if stats[k]["ready"]}
    # A failed final check reopens the assessment. A mixed problem comes last.
    passed, integrated = set(), False
    if len(met) == len(skills):
        for e in events:
            if any(change["action"] in ("add", "restore", "course", "archive", "revise")
                   for change in e.get("changes", [])):
                passed.clear()
                integrated = False
                continue
            work = [a for a in assessments(e) if a["skill"] in skills and a["outcome"] != "discussion"]
            if any(a["outcome"] == "missed" or (a.get("phase") in ("final", "integration")
                                              and a["outcome"] != "independent") for a in work):
                passed.clear()
                integrated = False
                continue
            for item in work:
                if item.get("level", 0) < 4:
                    continue
                if item.get("phase") == "final":
                    passed.add(item["skill"])
                elif item.get("phase") == "integration" and len(passed) == len(skills):
                    integrated = True
    remaining = [k for k in skills if k not in passed]
    stage = ("practice" if len(met) < len(skills) else "final" if remaining else
             "integration" if not integrated else "complete")
    summary = dict(points=points, maximum=len(assessed)*5, assessed=len(assessed),
                   goals=len(met), total=len(skills),
                   target=target, stage=stage, remaining=remaining, rubric=LEVELS)
    eligible = [k for k in skills if all(stats[i]["ready"] for i in skills[k]["needs"])]
    repair = [k for k in eligible if stats[k]["checks"] and not stats[k]["ready"]
              and stats[k]["checks"][-1]["outcome"] in ("missed", "assisted")]
    due = [k for k in eligible if stats[k]["review"]]
    fresh = [k for k in eligible if not stats[k]["ready"]]
    if stage == "final":
        pick, reason = remaining[0], "All goals reached. Offer a fresh mixed assessment, one question at a time."
    elif stage == "integration":
        pick, reason = eligible[-1], "Offer a problem that combines the skills you have demonstrated."
    elif repair:
        pick, reason = repair[0], "A different example could clarify the last sticking point."
    elif due:
        pick, reason = min(due, key=lambda k: stats[k]["due"]), "A short recall check is due."
    elif fresh:
        pick, reason = fresh[0], "Explore the next idea and find out what already feels familiar."
    else:
        pick, reason = eligible[0], "The mixed assessment is complete. Review or choose a new direction."
    # Report the weakest assessed level and coverage. Every criterion still has to meet its target.
    groups = {}
    for key, skill in skills.items():
        name = skill.get("area") or skill.get("label", key)
        groups.setdefault(name, []).append(key)
    areas = [dict(name=name, criteria=ids, assessed=sum(k in assessed for k in ids),
                  level=min((stats[k]["level"] for k in ids if k in assessed), default=0),
                  met=sum(k in met for k in ids), ready=all(k in met for k in ids))
             for name, ids in groups.items()]
    return dict(stats=stats, areas=areas, mastery=summary, pick=pick, why=reason)
