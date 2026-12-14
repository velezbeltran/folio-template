"""Validate explicit tutor decisions. Recording a check never requests a change."""
from copy import deepcopy
import re

from mastery import progress
from textbook import ID

UPDATES = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["course", "add", "revise", "archive", "restore", "score"]},
            "id": {"type": "string"},
            "area": {"type": "string"},
            "label": {"type": "string"},
            "chapter": {"type": "string"},
            "needs": {"type": "array", "items": {"type": "string"}},
            "target": {"type": "integer"},
            "points": {"type": "integer"},
            "reason": {"type": "string"},
        },
        "required": ["action", "id", "area", "label", "chapter", "needs", "target", "points", "reason"],
        "additionalProperties": False,
    },
}

INSTRUCTIONS = """
Change scores when demonstrated work warrants it. Use score with existing ID, new points
0–5 and a specific evidence-based reason. The observed level alone changes no score.
Consult inspect_learning to check prior work. Never reset a diagnostic for lack of checks.
Treat a missed review as a reason to reassess. Lower only on evidence or correction.
A request to review earns no points. With review_goals=true consider the whole plan.
Only revise the map on request or for a genuine recurring gap or sustained new interest.
Use add or revise with area, observable label, existing chapter, prerequisite IDs in needs,
target 4 or 5 and a stable lowercase hyphenated ID. New ability means new ID.
Use course with label or archive only on explicit request. Restore with the old ID.
Give one specific reason per change. Use "", 0, [] in unused fields. Leave all updates
empty on opening. Folio confirms saves. Never claim success ahead of confirmation.
"""


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clean(value, name, limit):
    check(isinstance(value, str) and 0 < len(value.strip()) <= limit, f"Invalid {name}.")
    return " ".join(value.split())


def plan(course, event, updates, today, validate, deferred=None):
    """Prepare the entire batch against a copy before touching the working course."""
    meta = deepcopy(course.meta)
    skills = {s["id"]: s for s in meta["skills"]}
    changes, ratings, touched = [], {}, set()
    default = meta.get("target", 4)
    for item in updates:
        check(isinstance(item, dict) and set(item) == set(UPDATES["items"]["required"]),
              "Incomplete goal update.")
        action, key = item["action"], item["id"]
        check(action in UPDATES["items"]["properties"]["action"]["enum"], "Unknown goal action.")
        reason = clean(item["reason"], "goal change reason", 500)
        if action == "course":
            key = ""
        else:
            check(isinstance(key, str) and re.fullmatch(ID, key) and len(key) <= 80, "Invalid skill ID.")
        token = (key, action == "score")
        check(token not in touched, "Repeated change to the same goal.")
        touched.add(token)
        old = skills.get(key)
        if action == "course":
            label = clean(item["label"], "course objective", 600)
            before, after = meta["goal"], label
            meta["goal"] = label
            title = "Course goal"
        elif action in ("add", "revise"):
            check((old is None) == (action == "add"), "Expected a new ID for add or an existing ID for revise.")
            label = clean(item["label"], "goal label", 240)
            needs, chapter, target = item["needs"], item["chapter"], item["target"]
            check(isinstance(needs, list) and all(isinstance(n, str) for n in needs)
                  and len(set(needs)) == len(needs), "Invalid prerequisites.")
            check(isinstance(chapter, str) and chapter in course.titles, "Use an existing book chapter.")
            check(type(target) is int and target in (4, 5), "Target must be 4 or 5.")
            new = dict(old or {}, id=key, label=label, chapter=chapter, needs=needs, target=target)
            area = item["area"] or (old or {}).get("area")
            if area:
                new["area"] = clean(area, "skill name", 140)
            if old is None:
                meta["skills"].append(new)
                title, before, after = "Added goal", "", (f"{area} · " if area else "") + f"{label} · target {target}/5"
            else:
                meta["skills"][meta["skills"].index(old)] = new
                title = "Revised goal"
                def describe(s):
                    parts = [s["label"], f"target {s.get('target', default)}/5"]
                    if s.get("area"):
                        parts.insert(0, s["area"])
                    if old["chapter"] != chapter:
                        parts.append(course.titles[s["chapter"]])
                    if old["needs"] != needs:
                        parts.append("requires " + (", ".join(s["needs"]) or "no prerequisites"))
                    return " · ".join(parts)
                before, after = describe(old), describe(new)
            skills[key] = new
        elif action in ("archive", "restore"):
            check(old is not None, "Unknown goal.")
            inactive = action == "archive"
            check(bool(old.get("archived")) != inactive, "The goal already has that status.")
            old["archived"] = inactive
            title, before, after = ("Archived goal" if inactive else "Restored goal"), "", old["label"]
        else:
            check(key in course.skills and not old.get("archived"), "Score an existing active goal.")
            check(old.get("modality") not in ("speech", "listening"), "Cannot assess audio from text.")
            points = item["points"]
            check(type(points) is int and 0 <= points <= 5, "Invalid mastery score.")
            stats = progress(key, [*course.events, event], today, initial=course.initial_scores.get(key, 0))
            previous = stats["level"]
            if points > previous and points > stats["supported"]:
                message = "The requested score needs more independent evidence."
                if deferred is None:
                    raise ValueError(message)
                deferred.append(f"{old['label']} · Score unchanged. {message}")
                continue
            if previous == points:
                continue
            ratings[key] = points
            title = old["label"]
            before = f"{previous}/5" if previous else "Unassessed"
            after = f"{points}/5" if points else "Unassessed"
        if before != after:
            changes.append(dict(action=action, id=key, title=title, before=before, after=after, reason=reason))
    validate(meta, course.titles)
    check(all(not skills[k].get("archived") for k in ratings), "Cannot score an archived goal.")
    return meta, ratings, changes
