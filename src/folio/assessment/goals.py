"""Validate explicit map changes and judgments. The tutor decides what the work shows."""
import re
from copy import deepcopy

from folio.assessment.mastery import progress
from folio.textbook.compilation import ID

ACTIONS = ("course", "add", "revise", "archive", "restore", "score")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clean(value, name, limit):
    check(isinstance(value, str) and 0 < len(value.strip()) <= limit, f"Invalid {name}.")
    return " ".join(value.split())


def plan(course, event, updates, today, validate):
    """Prepare a complete batch before writing anything."""
    meta = deepcopy(course.meta)
    skills = {s["id"]: s for s in meta["skills"]}
    changes, ratings, touched = [], {}, set()
    for item in updates:
        action, key = item["action"], item.get("id", "")
        check(action in ACTIONS, "Unknown goal action.")
        reason = clean(item["reason"], "reason for the change", 900)
        if action == "course":
            key = ""
        else:
            check(isinstance(key, str) and re.fullmatch(ID, key) and len(key) <= 80, "Invalid skill ID.")
        token = (key, action == "score")
        check(token not in touched, "Repeated change to the same skill.")
        touched.add(token)
        old = skills.get(key)
        if action == "course":
            label = clean(item["label"], "course objective", 600)
            before, after = meta["goal"], label
            meta["goal"] = label
            title = "Course goal"
        elif action in ("add", "revise"):
            check((old is None) == (action == "add"), "Add a new ID or revise an existing ID.")
            check(old or key not in course.aliases, "This ID identifies earlier work. Choose another ID.")
            new = dict(old or {}, id=key)
            new.update({k:item[k] for k in ("chapter", "label", "description", "needs") if k in item})
            new["label"] = clean(new.get("label"), "skill name", 240)
            if "description" in new:
                new["description"] = clean(new["description"], "mastery description", 800)
            check(new.get("chapter") in course.titles, "Use an existing book chapter.")
            new.setdefault("needs", [])
            def describe(s):
                return " · ".join(filter(None, (s["label"], s.get("description"),
                    course.titles[s["chapter"]] if old and old["chapter"] != new["chapter"] else "")))
            if old:
                meta["skills"][meta["skills"].index(old)] = new
                title, before = "Revised skill", describe(old)
            else:
                meta["skills"].append(new)
                title, before = "Added skill", ""
            after = describe(new)
            skills[key] = new
        elif action in ("archive", "restore"):
            check(old, "Unknown skill.")
            inactive = action == "archive"
            check(bool(old.get("archived")) != inactive, "This skill already has that status.")
            old["archived"] = inactive
            title, before, after = ("Archived skill" if inactive else "Restored skill"), "", old["label"]
        else:
            check(key in course.active() and not old.get("archived"), "Score an existing active skill.")
            check(old.get("modality") not in ("speech", "listening"), "Cannot assess audio from text.")
            points = item["points"]
            check(type(points) is int and 0 <= points <= 5, "Use a level from 0 to 5.")
            stats = progress(key, course.events, today, initial=course.initial_scores.get(key, 0))
            previous = stats["level"]
            if previous == points:
                continue
            ratings[key] = points
            title = old["label"]
            before = f"{previous}/5" if previous else "Unassessed"
            after = f"{points}/5" if points else "Unassessed"
        if before != after:
            changes.append(dict(action=action, id=key, title=title, before=before, after=after, reason=reason))
    validate(meta, course.titles)
    check(all(not skills[k].get("archived") for k in ratings), "Cannot score an archived skill.")
    return meta, ratings, changes
