"""A small map of broad abilities. Earlier rubrics remain available as source material."""
import hashlib
import json
import re
from copy import deepcopy

from folio._util import require
from folio.memory.conversations import read
from folio.textbook.compilation import ID, atomic

LIMIT = 3000


def broad_map(meta, path):
    """Project older grouped courses onto one stable ID per skill without editing the originals."""
    if meta.get("skill_format") == 2:
        return meta
    rows = meta["skills"]
    by_id = {s["id"]: s for s in rows}
    require(len(by_id) == len(rows), "Repeated skill ID.")
    if path.exists() or path.is_symlink():
        seen = set()
        for name, ids in json.loads(read(path)).items():
            for key in ids:
                require(key in by_id and key not in seen, "Check IDs in skill-map.json.")
                by_id[key].setdefault("area", name)
                seen.add(key)
    groups = {}
    for s in rows:
        # Keep individually archived goals available for recovery.
        group = ("group", s["area"]) if s.get("area") and not s.get("archived") else ("single", s["id"])
        groups.setdefault(group, []).append(s)
    if not any(t == "group" for t, name in groups):
        return meta
    skills = []
    for (kind, name), entries in groups.items():
        skill = deepcopy(entries[0])
        skill.pop("area", None)
        if kind == "group":
            skill.pop("description", None)
            skill.update(label=name, sources=entries)
        # Edges between individual examples can become cycles when grouped.
        # Preserve their context in sources, never use them to lock a lesson.
        skill["needs"] = []
        skills.append(skill)
    return dict(meta, skills=skills, skill_format=2)


def aliases(skills):
    mapping = {k:k for k in skills}
    for key, item in skills.items():
        for source in item.get("sources", []):
            old = source["id"]
            require(mapping.setdefault(old, key) == key, "A historical ID already belongs to another skill.")
    return mapping


def historical(event, skills, mapping):
    """Redirect references but never turn a narrow rating into a broad judgment."""
    if event.get("skill_format") == 2 or not any(s.get("sources") for s in skills.values()):
        return event
    def redirect(item):
        old = item["skill"]
        key = mapping.get(old, old)
        if key in skills and skills[key].get("sources"):
            item.update(skill=key, source_id=old)
    redirect(event)
    for item in event.get("additional_checks", []):
        redirect(item)
    focus = event.get("next_focus")
    if focus:
        event["next_focus"] = mapping.get(focus, focus)
    event["ratings"] = {k:v for k,v in event.get("ratings", {}).items()
                        if k in skills and not skills[k].get("sources")}
    event["changes"] = [c for c in event.get("changes", ())
                        if c.get("action") != "score" or c.get("id") in event["ratings"]]
    return event


def revision(text):
    return hashlib.sha256(text.encode()).hexdigest()


def validate_note(text):
    require(isinstance(text, str) and len(text) <= LIMIT and "\x00" not in text,
            f"Use up to {LIMIT} characters for a skill note.")
    return text.strip()


class Notebook:
    """Markdown is the source of truth for current notes. History owns rating changes."""
    def __init__(self, course):
        self.c = course
        self.initial = {}
        if not course.template:
            self.check()
            self.initial = json.loads(read(self.root / "initial.json") or "{}")
            for key, source in self.initial.items():
                require(key in course.skills and type(source.get("level")) is int and
                        0 <= source["level"] <= 5 and isinstance(source.get("evidence"), str)
                        and source["evidence"].strip(), "Check the broad assessment in skills/initial.json.")

    @property
    def root(self):
        return self.c.storage.directory("tutor") / "skills"

    def check(self):
        require(not self.root.is_symlink(), "Keep skill notes inside the private course.")

    def path(self, key):
        self.check()
        require(isinstance(key, str) and re.fullmatch(ID, key) and key in self.c.skills,
                "Choose an existing skill.")
        return self.root / (key + ".md")

    def note(self, key):
        return "" if self.c.template else validate_note(read(self.path(key)))

    def replace(self, updates):
        """Called under the course memory lock. Validate the whole batch before writing."""
        require(not self.c.template, "Edit a personal course.")
        previous = {}
        for key, (text, expected) in updates.items():
            require(key in self.c.active(), "Choose an active skill.")
            validate_note(text)
            path = self.path(key)
            before = read(path)
            require(revision(before.strip()) == expected, "Skill notes changed. Reopen them before saving.")
            previous[path] = before if path.exists() else None
        if updates:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            for key, (text, _) in updates.items():
                atomic(self.path(key), text.strip() + "\n")
        except Exception:
            self.restore(previous)
            raise
        return previous

    @staticmethod
    def restore(previous):
        for path, old in previous.items():
            if old is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, old)
