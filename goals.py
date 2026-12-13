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
You decide when to change goals and scores. There is no periodic goal update.
Return goal_updates=[] by default, always on opening, and whenever the learner only asks
what their goals are, explores a tangent, or asks you to defer changes.
Act when the learner asks you to update goals or when you identify a concrete need during
study (a recurring gap, a new sustained objective, or convincing evidence of a new level).
For review_goals=true review the whole plan using the evidence provided. Treat the button
request as discussion. Never invent evidence. If nothing should change, explain why briefly.
If the intended change is ambiguous, ask one question instead of guessing.

When changing goals say clearly in reply what you're changing and why, in the learner's
language. Do not claim it has been saved. Folio appends confirmation and the exact changes
only after persistence. Give a specific one-sentence reason per update. No generic praise.
All fields are required. Use "", 0 and [] for unused fields.
- course: label is the revised course objective. Change the overall direction only on request.
- add: give a new lowercase hyphenated id, an area (broad transferable skill), a label
  (one observable criterion for mastery of that skill), an existing chapter ID,
  prerequisite IDs in needs (possibly []), and target 4 or 5. New skills start unassessed.
  Reuse an area's exact name to add a criterion to it. A new name creates a new skill.
- revise: same fields as add, retaining the existing ID and the same underlying ability.
  To rename a broad skill revise all of its criteria together. Keep area unchanged otherwise.
  Preserve prerequisites, chapter and target unless deliberately changing them.
  If the ability is different, use a new ID. Never transfer evidence between abilities.
- archive or restore: supply the ID. Archive only on request. Revisit dependent goals
  in the same batch if necessary. Keep at least one active goal.
- score: supply the existing skill ID, the new points (0 to 5) and a reason grounded in
  evidence. The per-turn level is only an observation. Use score explicitly to change points.
  Consider a score whenever a new demonstration or failed review warrants one. For an
  increase require two distinct tasks at that level including unaided recall. A hint caps
  a task at 3. For 4 require two independent solutions with evidence of intuition,
  reconstruction and transfer. For 5 also require teaching from first principles, connections
  and a justified prediction about an edge case. Check the reasoning before awarding points. Lower scores only for demonstrated difficulty or a correction.
  Diagnostic scores are already included in points. Never add them again or reset them
  for lack of new attempts. Never award points for the request itself.
Use existing active IDs for the current turn's skill and focus. No more than one edit and
one score per skill. Choose a different existing focus if archiving the current one.
"""


def check(condition, message):
    if not condition:
        raise ValueError(message)


def clean(value, name, limit):
    check(isinstance(value, str) and 0 < len(value.strip()) <= limit, f"Invalid {name}.")
    return " ".join(value.split())


def plan(course, event, updates, today, validate):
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
            if points > previous:
                check(points <= stats["supported"], "The requested score needs more independent evidence.")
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
