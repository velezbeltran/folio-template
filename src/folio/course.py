"""Create and validate courses and commit evidence, goals and assessments."""
import datetime as dt
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import config
from ._util import encode, read, require
from .agents.instructions import preferences
from .assessment import goals
from .assessment.mastery import OUTCOMES, assessments, overview
from .config import DEFAULT_REVIEW_SESSIONS
from .memory import skills as skill_memory
from .memory.paths import SCHEMA, CoursePaths
from .textbook import compilation as book
from .textbook import editions

ANCHOR = book.ID

def validate(course, titles):
    skills = {s["id"]:s for s in course["skills"]}
    require(skills and len(skills) == len(course["skills"]), "Empty or repeated skill ID")
    require(all(re.fullmatch(ANCHOR, k) for k in skills), "Use lowercase skill IDs with hyphens.")
    skill_memory.aliases(skills)
    active = [s for s in skills.values() if not s.get("archived")]
    require(active, "Keep at least one active goal.")
    require(len({s["label"].strip().casefold() for s in active}) == len(active),
            "Keep active goals distinct.")
    for item in skills.values():
        goals.clean(item["label"], "skill name", 240)
        if "description" in item:
            goals.clean(item["description"], "mastery description", 800)
    done = set()
    def visit(key, visiting):
        require(key in skills, f"Missing prerequisite {key}")
        require(key not in visiting, f"Cyclic prerequisite {key}")
        if key in done:
            return
        require(skills[key]["chapter"] in titles, f"Missing chapter for {key}")
        for req in skills[key].get("needs", []):
            visit(req, visiting | {key})
        done.add(key)
    for key in skills:
        visit(key, set())
    return skills


def course_path(name, *, template=False):
    require(re.fullmatch(ANCHOR, name), "Use a lowercase course name with hyphens.")
    base = config.ASSETS / "templates" if template else config.courses()
    require(not base.resolve().is_relative_to((config.ASSETS / "docs").resolve()), "Keep personal work outside docs/.")
    path = base / name
    require(not base.is_symlink() and not path.is_symlink(), "Use a regular course directory.")
    return path


def new_course(name, *, source=None, title=None, goal=None):
    """Create a personal course without ever copying a learner's history."""
    dest = course_path(name)
    require(not dest.exists(), f"{name} already exists. Choose a different name.")
    if source:
        require(not (title or goal), "Edit the copied course.json to change the title or goal.")
        original = course_path(source, template=True)
        require((original / "course.json").is_file(), f"Unknown template: {source}")
    else:
        title = title or name.replace("-", " ").title()
        goal = goal or f"Explain a central idea in {title} and use it in a new example."
        require(title.strip() and goal.strip(), "Supply a title and a goal.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        (folder / "book").mkdir()
        CoursePaths(folder, SCHEMA).create()
        if source:
            require(not (original / "course.json").is_symlink(), "Keep template files inside their folder.")
            meta = json.loads(read(original / "course.json"))
            for item in [original / "conventions.tex",
                         *sorted((original / "book").glob("*.tex"))]:
                require(not item.is_symlink(), "Keep template files inside their folder.")
                shutil.copyfile(item, folder / item.relative_to(original))
        else:
            meta = dict(title=title, goal=goal, skill_format=2, review_sessions=DEFAULT_REVIEW_SESSIONS, planning=True, outline=[],
                        skills=[dict(id="explain", label="Agree on a skill map", chapter="start", needs=[])])
            (folder / "conventions.tex").write_text(
                "Define each new term before using it. State the assumptions behind each example.\n",
                encoding="utf-8")
            (folder / "book" / "01-start.tex").write_text(
                "\\chapter{First principles}\\label{start}\n\nWhat problem does the first idea help us solve?\n",
                encoding="utf-8")
        meta["schema_version"] = SCHEMA
        (folder / "course.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        folder.rename(dest)
    return dest


class Course:
    def __init__(self, name, *, template=False, migrate=False):
        self.root = course_path(name, template=template)
        self.template = template
        require((self.root / "course.json").is_file(), f"Unknown course: {name}. Run folio new {name}.")
        require(not (self.root / "book").is_symlink(), "Keep chapters inside the course directory.")
        self.config = self.root / "course.json"
        require(not self.config.is_symlink(), "Use a regular course.json file.")
        self.instructions_path = self.root / "PROJECT_INSTRUCTIONS.md"
        self.project_instructions = "" if template else self.read_instructions()
        self.meta = self.read_config()
        self.storage = CoursePaths(self.root, self.meta.get("schema_version", 1))
        if not template:
            self.storage.check()
            editions.recover(self.root)
        self.notation, self.paths, self.sources = book.load(self.root, migrate=migrate and not template)
        self.titles = book.index(self.sources)
        self.skills = validate(self.meta, self.titles)
        self.aliases = skill_memory.aliases(self.skills)
        self.notebook = skill_memory.Notebook(self)
        self.log = self.storage.directory("shared") / "history.jsonl"
        self.events = []
        self.prior = {}
        prior = self.storage.directory("shared") / "prior.json"
        if not template and prior.exists():
            require(not prior.is_symlink(), "Use a regular prior.json file.")
            self.prior = json.loads(read(prior))
            require(self.prior.get("focus") in self.aliases and self.prior.get("resume"),
                    "Include a valid starting skill and a handoff in prior.json.")
            for key, item in self.prior.get("scores", {}).items():
                require(key in self.aliases and type(item["level"]) is int and 0 <= item["level"] <= 5
                        and item["evidence"].strip(), "Check the starting diagnostic.")
        # Previous small assessments describe particular examples only.
        self.initial = {k:v for k,v in self.prior.get("scores", {}).items()
                        if k in self.skills and not self.skills[k].get("sources")}
        self.initial.update(self.notebook.initial)
        self.initial_scores = {k:v["level"] for k,v in self.initial.items()}
        if not template and self.log.exists():
            require(not self.log.is_symlink(), "Use a regular history file.")
            self.load_history(self.log)

    def read_instructions(self):
        path = self.instructions_path
        require(not path.is_symlink() and (not path.exists() or path.is_file()),
                "Use a regular PROJECT_INSTRUCTIONS.md inside this course.")
        return read(path) if path.exists() else ""

    def save_instructions(self, text):
        require(not self.template, "Templates cannot be edited during study.")
        require(isinstance(text, str) and len(text) <= 6000 and "\x00" not in text,
                "Use up to 6,000 characters of teaching instructions.")
        require(self.read_instructions() == self.project_instructions,
                "Project instructions changed on disk. Restart Folio before editing them.")
        preferences(text, "TUTOR_AGENT")  # Validate headings before saving.
        book.atomic(self.instructions_path, text)
        self.project_instructions = text

    def preferences(self, role):
        return preferences(self.project_instructions, role)

    def read_config(self):
        return skill_memory.broad_map(json.loads(read(self.config)), self.root / "skill-map.json")

    def diagnostic(self, key):
        return [dict(id=k, evidence=item["evidence"]) for k,item in self.prior.get("scores", {}).items()
                if self.aliases.get(k) == key]

    def load_history(self, path):
        for number, line in enumerate(read(path).splitlines(), 1):
            if not line.strip():
                continue
            try:
                event = skill_memory.historical(json.loads(line), self.skills, self.aliases)
                require(all(a["skill"] in self.skills and a["outcome"] in OUTCOMES for a in assessments(event)),
                        "Unknown skill or result.")
                dt.date.fromisoformat(event["date"])
                require(all(isinstance(event[k], str) for k in ("resume", "task", "evidence", "insight")),
                        "Invalid study record.")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Check {path.name}, line {number}. {exc}") from exc
            self.events.append(event)

    def active(self):
        return {k: s for k, s in self.skills.items() if not s.get("archived")}

    def snapshot(self, today=None):
        today = today or dt.date.today()
        report = overview(self.skills, self.events, today, initial=self.initial_scores)
        focus = self.aliases.get(self.prior.get("focus"))
        if focus in self.active() and not self.events:
            report.update(pick=focus, why="Continue from the starting assessment.")
        for key, stat in report["stats"].items():
            note = self.notebook.note(key)
            stat.update(notes=note, revision=skill_memory.revision(note),
                        initial=self.initial.get(key), diagnostic=self.diagnostic(key))
        updates = [dict(date=e["date"], changes=e["changes"]) for e in self.events if e.get("changes")]
        return dict(meta=self.meta, today=today.isoformat(), prior=self.prior, updates=updates[-20:],
                    chapters=[dict(id=k, title=v) for k, v in self.titles.items()],
                    resume=next((e["resume"] for e in reversed(self.events) if e["resume"]),
                                self.prior.get("resume", "")), **report)

    def brief(self, skill):
        """Expanded CLI reference for one skill."""
        state = self.snapshot()
        chapter = self.skills[skill]["chapter"]
        return dict(title=self.meta["title"], goal=self.meta["goal"], areas=state["areas"],
                    current_chapter=dict(id=chapter, title=self.titles[chapter]),
                    focus=skill, skill=state["stats"][skill], mastery=state["mastery"],
                    archived=[s for s in self.skills.values() if s.get("archived")],
                    chapter_text=self.sources[chapter], last_handoff=state["resume"])

    def prepare(self, answer, *, review_goals=False):
        """Validate a turn against current evidence without writing anything."""
        self.storage.directory("shared")
        require(not self.template and not self.log.is_symlink(), "Use a personal course and regular log.")
        seen = set()

        def checked(item):
            key = item["skill"]
            require(key in self.active() and key not in seen and item["outcome"] in OUTCOMES,
                    "Use a distinct active skill for each observation.")
            seen.add(key)
            a = {k: v[:900] if isinstance(v, str) else v for k, v in item.items()
                 if k in ("skill","outcome","task","evidence","problem")}
            if review_goals or self.skills[key].get("modality") in ("speech", "listening"):
                a["outcome"] = "discussion"
            if a["outcome"] == "discussion":
                a.update(task="", evidence="")
            else:
                require(a["evidence"].strip(), "Missing evidence.")
            return a

        # Keep one event per exchange so secondary evidence cannot advance timers.
        e = checked(answer)
        if answer.get("additional_checks"):
            e["additional_checks"] = [checked(a) for a in answer["additional_checks"]]
        for name in ("ref", "transcript", "note", "priority", "resume", "insight", "book_topic"):
            if name in answer:
                e[name] = answer[name][:650]
        today = dt.date.today()
        e.update(date=today.isoformat(), study_time=int(time.time()), skill_format=2, ratings={}, changes=[], review_goals=review_goals)
        if answer.get("redirect"):
            e["redirect"] = True
        proposed = answer.get("goal_updates", [])
        meta = self.meta
        if proposed:
            meta, e["ratings"], e["changes"] = goals.plan(self, e, proposed, today, validate)
        skills = validate(meta, self.titles)
        active = [k for k, s in skills.items() if not s.get("archived")]
        e["next_focus"] = answer["focus"] if answer["focus"] in active else active[0]
        return e, meta, skills

    def record(self, answer, *, review_goals=False, pages=None):
        if answer.get("goal_updates"):
            self.check_disk(self.sources)
        e, meta, skills = self.prepare(answer, review_goals=review_goals)
        new_pdf = None
        if meta["goal"] != self.meta["goal"]:
            new_pdf = book.compile_pdf(self.root.name, meta, self.notation, self.sources)
        pages = pages or {}
        require(all(not skills[k].get("archived") for k in pages), "Cannot edit an archived skill.")
        if pages:
            e["revised_notes"] = list(pages)
        if meta != self.meta:
            self.check_disk(self.sources)
            previous = self.config.read_bytes()
        old_pages = self.notebook.replace(pages)
        wrote_config = False
        try:
            if meta != self.meta:
                book.atomic(self.config, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
                wrote_config = True
            with self.log.open("ab+") as out:
                size = out.tell()
                try:
                    if size:
                        out.seek(-1, os.SEEK_END)
                        if out.read(1) != b"\n":
                            out.write(b"\n")
                    out.write((encode(e)+"\n").encode("utf-8"))
                    out.flush()
                    os.fsync(out.fileno())
                except Exception:
                    out.truncate(size)
                    raise
        except Exception:
            self.notebook.restore(old_pages)
            if wrote_config:
                book.atomic(self.config, previous)
            raise
        self.events.append(e)
        self.meta, self.skills = meta, skills
        self.aliases = skill_memory.aliases(skills)
        return e, new_pdf

    def check_disk(self, expected):
        require(not self.template, "Templates cannot be edited during study.")
        require(not self.config.is_symlink(), "Use a regular course.json file.")
        notes, paths, sources = book.load(self.root)
        require(notes == self.notation and self.paths == paths and self.sources == sources == expected
                and self.read_config() == self.meta,
                "The manuscript changed on disk. Restart Folio to load your edits.")

    def replace(self, key, text, expected):
        self.check_disk(expected)
        titles = book.index({**expected, key: text})
        book.atomic(self.paths[key], text)
        self.sources[key] = text
        self.titles = titles
