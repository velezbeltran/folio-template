"""Folio, a single-learner local tutor. Python 3.10+ and Pandoc 3."""
import argparse
import base64
import datetime as dt
import functools
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as HTTPServer

import editions
import book_tools
import goals
import learning
import plots
import skill_memory
import textbook as book
from codex_session import Codex, MODEL, EFFORT
import tutor_tools
from editor import Editor
from mastery import OUTCOMES, overview, assessments

ROOT = Path(__file__).resolve().parent
ANCHOR = book.ID
DEFAULT_REVIEW_SESSIONS = 10


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return path.read_text(encoding="utf-8")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False)


class Fragment(HTMLParser):
    """Allow ordinary book markup, internal links and presentation MathML."""
    tags = set(("p h1 h2 h3 h4 h5 h6 hr strong em s del ins sup sub code pre ul ol li "
                "blockquote br a span div table thead tbody tr td th caption dl dt dd "
                "math semantics annotation mrow mi mn mo mtext mspace ms mfrac msqrt "
                "mroot mstyle merror mpadded mphantom mfenced menclose msub msup msubsup "
                "munder mover munderover mmultiscripts mprescripts none mtable mtr mtd").split())
    math_attrs = set(("display mathvariant stretchy movablelimits accent accentunder "
                      "fence separator width height depth lspace rspace form columnalign "
                      "rowalign columnspacing rowspacing linethickness encoding").split())

    def __init__(self):
        super().__init__()
        self.out = []
        self.display_math = False

    def handle_starttag(self, tag, attrs):
        if tag not in self.tags:
            return
        keep = []
        for name,value in attrs:
            value = value or ""
            if ((tag=="a" and name=="href" and re.fullmatch("#"+ANCHOR,value)) or
                (tag.startswith("h") and name=="id" and re.fullmatch(ANCHOR,value)) or
                ((tag.startswith("m") or tag=="annotation") and name in self.math_attrs) or
                (name=="class" and value in ("math inline","math display"))):
                keep.append(f' {name}="{html.escape(value)}"')
        if tag == "math" and ("display", "block") in attrs:
            self.display_math = True
            self.out.append('<span class="equation">')
        self.out.append(f"<{tag}{''.join(keep)}>")

    def handle_endtag(self, tag):
        if tag in self.tags and tag not in {"br","hr"}:
            self.out.append(f"</{tag}>")
            if tag == "math" and self.display_math:
                self.out.append("</span>")
                self.display_math = False

    def handle_data(self, text):
        self.out.append(html.escape(text,quote=False))


@functools.lru_cache(1)
def math_option():
    flags = subprocess.run(["pandoc","--help"],capture_output=True,encoding="utf-8",check=True).stdout
    return "--math-method=mathml" if "--math-method" in flags else "--mathml"


@functools.lru_cache(256)
def render(markdown):
    fmt = ("markdown+tex_math_single_backslash-raw_html-raw_tex-raw_attribute-bracketed_spans-native_divs-"
           "native_spans-link_attributes-fenced_divs-auto_identifiers-implicit_figures")
    p = subprocess.run(["pandoc", "--sandbox", "-f", fmt, "-t", "html5", math_option(),
                        "--wrap=none"], input=markdown, text=True, encoding="utf-8",
                       capture_output=True, timeout=15, check=True)
    fragment = Fragment()
    fragment.feed(p.stdout)
    fragment.close()
    return "".join(fragment.out)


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
    base = ROOT / "templates" if template else Path(os.environ.get("FOLIO_COURSES", ROOT / "courses"))
    require(not base.resolve().is_relative_to((ROOT / "docs").resolve()), "Keep personal work outside docs/.")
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
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        (folder / "book").mkdir()
        (folder / "history.jsonl").touch()
        if source:
            for item in [original / "course.json", original / "conventions.tex",
                         *sorted((original / "book").glob("*.tex"))]:
                require(not item.is_symlink(), "Keep template files inside their folder.")
                shutil.copyfile(item, folder / item.relative_to(original))
        else:
            meta = dict(title=title, goal=goal, skill_format=2, review_sessions=DEFAULT_REVIEW_SESSIONS, planning=True, outline=[],
                        skills=[dict(id="explain", label="Agree on a skill map", chapter="start", needs=[])])
            (folder / "course.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (folder / "conventions.tex").write_text(
                "Define each new term before using it. State the assumptions behind each example.\n",
                encoding="utf-8")
            (folder / "book" / "01-start.tex").write_text(
                "\\chapter{First principles}\\label{start}\n\nWhat problem does the first idea help us solve?\n",
                encoding="utf-8")
        folder.rename(dest)
    return dest


class Course:
    def __init__(self, name, *, template=False, migrate=False):
        self.root = course_path(name, template=template)
        self.template = template
        require((self.root / "course.json").is_file(), f"Unknown course: {name}. Run python3 folio.py new {name}.")
        require(not (self.root / "book").is_symlink(), "Keep chapters inside the course directory.")
        self.config = self.root / "course.json"
        require(not self.config.is_symlink(), "Use a regular course.json file.")
        self.instructions_path = self.root / "PROJECT_INSTRUCTIONS.md"
        self.project_instructions = "" if template else self.read_instructions()
        self.meta = self.read_config()
        if not template:
            editions.recover(self.root)
        self.notation, self.paths, self.sources = book.load(self.root, migrate=migrate and not template)
        self.titles = book.index(self.sources)
        self.skills = validate(self.meta, self.titles)
        self.aliases = skill_memory.aliases(self.skills)
        self.notebook = skill_memory.Notebook(self)
        self.log = self.root / "history.jsonl"
        self.events = []
        self.prior = {}
        prior = self.root / "prior.json"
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
        book.atomic(self.instructions_path, text)
        self.project_instructions = text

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
    version = (focus, notes["context_id"], c.project_instructions, book_revision,
               len(state["updates"]), state["today"], page["revision"])
    old = session.sent
    if fresh or old != version or session.receipt:
        current.update(focus=focus, date=state["today"], opening=opening, review_goals=review)
    if fresh or old is None or old[2] != c.project_instructions:
        current["project_instructions"] = c.project_instructions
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


TEACH = read(ROOT/"TUTOR.md") + """
## Folio

Your answer goes directly to the learner. Course context is reference data, refreshed
when it changes. An opening asks you to start the conversation. A new course begins
with a short diagnostic after approval. For a skill review consider the whole map
and existing evidence. Use tools for changes. They stage actions for the end of the
turn. Give recent corrections and the latest exchange priority over older notes.
The map in Folio is authoritative. Prior exercise lists only give background. Use the chapter index to look up the actual text.
"""

PLAN = """Help the learner decide what they want to master. Use the objective and
project instructions. Agree on a handful of broad abilities a person would want to
retain. Describe what fluent, independent use looks like for each. Leave individual
exercises and prerequisite details for lessons. Clarify only what matters. When ready use propose_curriculum
to preview the full map. The learner can request revisions before approving it.
Answer conversationally. Leave diagnosis and assessment for the study session."""


class Session:
    def __init__(self, course, model=MODEL, effort=EFFORT, interval=None, sessions=None):
        self.c = course
        self.focus = self.resume_focus()
        self.chat = []
        self.conversation = []
        self.generation = secrets.token_hex(10)
        planning = course.meta.get("planning")
        self.tutor = Codex(PLAN if planning else TEACH, model, effort, course=course.root)
        self.sent = self.receipt = None
        self.memory = learning.Memory(course)
        self.warning = ""
        self.proposal = None
        # Explicit exchange intervals remain available for older launchers.
        every = interval if interval is not None else sessions
        if every is None:
            every = 0 if course.meta.get("edit_every")==0 else course.meta.get("review_sessions",DEFAULT_REVIEW_SESSIONS)
        require(type(every) is int and every >= 0, "Choose a nonnegative editor interval.")
        self.editor = Editor(course, model, effort, every, memory=self.memory,
                             unit="exchanges" if interval is not None else "sessions")

        self.tools = tutor_tools.CourseTools(self.memory, self.editor, self.prepare_map)
        self.tutor.tools = tutor_tools.PLANNING if planning else tutor_tools.TOOLS
        self.tutor.handler = self.tools.call

    def archive(self, *args, figures=None):
        try:
            self.memory.store(*args, plots=figures)
        except (OSError,ValueError):
            self.warning = "This exchange could not be archived. Check the private conversations folder."

    def resume_focus(self):
        if self.c.events:
            key = self.c.events[-1].get("next_focus")
            if key in self.c.active():
                return key
        return self.c.snapshot()["pick"]

    def memory_view(self):
        notes = self.memory.status()
        for item in notes["updates"]:
            for field in ("note", "priority"):
                if item[field]:
                    item[field+"_html"] = render(item[field])
        return dict(notes, learner_html=render(notes["learner"]) if notes["learner"] else "",
                    plan_html=render(notes["plan"]) if notes["plan"] else "")

    def book_view(self, limit=60):
        with self.editor.lock:
            status = self.editor.status()
            status["dialogue"] = [dict(role=m["role"],html=render(m["text"]),at=m["at"])
                                  for m in self.editor.messages[-limit:]]
            status["older"] = max(0,len(self.editor.messages)-limit)
            status["shelf"] = [dict(id=v["id"],summary=v["summary"],
                                    stale=(v["draft"] or v["offer"])["base"]!=self.editor.digest())
                               for v in self.editor.shelf]
            if status["offer"]:
                status["offer"] = dict(status["offer"],html=render(status["offer"]["summary"]))
            if status["proposal"]:
                item = status["proposal"]
                status["proposal"] = dict(item,html=render(item["summary"]))
            return status

    def view(self):
        state = self.c.snapshot()
        for stat in state["stats"].values():
            stat["notes_html"] = render(stat["notes"]) if stat["notes"] else ""
            reason = (stat["judgment"] or {}).get("reason") or (stat["initial"] or {}).get("evidence", "")
            stat["reason_html"] = render(reason) if reason else ""
        book_state = self.book_view()
        return dict(mode="live", memory=self.memory_view(), warning=self.warning, state=state, version=self.generation, plan=self.proposal,
                    project_instructions=self.c.project_instructions,
                    focus=self.focus, messages=self.chat, book=book_state,
                    model=self.tutor.model if self.tutor.model!="auto" else book_state["model"],
                    effort=self.tutor.effort, models=self.tutor.models or book_state["models"], speed=self.tutor.speed)

    def prepare_map(self, items):
        require(0 < len(items) <= 80, "Propose a small map of broad skills.")
        skills = [dict(chapter="start", needs=[], id=goals.clean(item["id"], "ID", 80),
                       label=goals.clean(item["label"], "skill name", 240),
                       description=goals.clean(item["description"], "mastery description", 800))
                  for item in items]
        validate(dict(self.c.meta, skills=skills), self.c.titles)
        return skills

    def plan(self, text):
        c = self.c
        self.tools.start("planning", self.focus)
        answer = self.tutor.ask(dict(mode="plan", title=c.meta["title"], goal=c.meta["goal"],
                                     project_instructions=c.project_instructions,
                                     proposal=self.proposal, learner=text))
        reply = render(answer)
        if self.tools.proposal:
            self.proposal = self.tools.proposal
        if text:
            self.chat.append(["You", render(text)])
        self.chat.append(["Tutor", reply])
        self.archive(text, answer, "planning")

    def approve(self):
        c = self.c
        require(self.proposal and not c.events and not c.prior, "Review a new map first.")
        c.check_disk(c.sources)
        require(not c.log.read_text().strip(), "The course already has study evidence.")
        meta = dict(c.meta, skills=self.proposal, outline=[x["label"] for x in self.proposal])
        del meta["planning"]
        skills = validate(meta, c.titles)
        book.atomic(c.config, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        c.meta, c.skills = meta, skills
        c.aliases = skill_memory.aliases(skills)
        self.proposal = None
        self.focus = self.resume_focus()
        self.chat.clear()
        self.tutor.close()
        self.tutor.instructions = TEACH
        self.tutor.tools = tutor_tools.TOOLS

    def converse(self, text, opening=False, review_goals=False, redirect=False):
        require(opening or 0 < len(text) <= 6000, "Please send 1 to 6,000 characters.")
        mode = "opening" if opening else "review" if review_goals else "redirect" if redirect else "study"
        self.tools.start(mode, self.focus)
        with self.editor.lock:
            payload = context(self, opening, review_goals, text)
        if redirect:
            payload["redirect"] = True
        started = time.monotonic()
        answer = self.tutor.ask(payload)
        self.editor.model, self.editor.effort = self.tutor.model, self.tutor.effort
        reply = plots.insert(render(answer), self.tools.plots)
        details = dict(seconds=round(time.monotonic() - started), activity=self.tutor.activity)
        changes = []
        self.receipt = None
        if self.tools.chapter:
            self.request_edit(self.tools.chapter, text, answer, self.tools.insight, details)
            return
        if opening:
            self.archive("", answer, "opening", self.focus, figures=self.tools.plots)
        else:
            learner = render(text)
            ref = learning.new_id()
            record = dict(self.tools.event(), ref=ref, transcript=self.memory.session, redirect=redirect)
            with self.editor.lock, self.memory.edit():
                event, pdf = self.c.record(record, review_goals=review_goals, pages=self.tools.pages)
                if pdf is not None:
                    self.editor.refresh_goal(pdf)
            changes = event["changes"]
            if changes or self.tools.pages or self.tools.checks:
                self.receipt = dict(saved=changes, notes=list(self.tools.pages), evidence=list(self.tools.checks))
            if self.tools.note or self.tools.priority or self.tools.pages or self.tools.checks:
                details["memory"] = True
            if mode == "study":
                details["ref"] = ref
            self.focus = event["next_focus"]
            self.chat.append(["You", learner])
            self.archive(text, answer, "review" if review_goals else "study", event["skill"], ref, figures=self.tools.plots)
            self.memory.reflect(self.tutor.model, self.tutor.effort, "tutor" if self.tools.reflect else "interval")
        self.chat.append(["Tutor", reply, changes if changes or review_goals else None, details])
        self.chat = self.chat[-81:]
        if mode == "study":
            # Bound the recent exchange buffer supplied to the book editor.
            self.conversation.append(dict(ref=ref, learner=text, tutor=answer[:9000], skill=event["skill"],
                                          plots=book_tools.figures(self.tools.plots)))
            self.conversation = self.conversation[-12:]
            while len(self.conversation) > 1 and sum(len(x["tutor"]) + len(x["learner"])
                                                     for x in self.conversation) > 40000:
                self.conversation.pop(0)
            self.editor.schedule(event["skill"], conversation=self.conversation)

    def request_edit(self, chapter, text, answer="", suggestion="", details=None):
        require(isinstance(chapter, str) and (chapter == "*" or chapter in self.c.titles), "Choose a chapter to edit.")
        require(isinstance(text, str) and 0 < len(text.strip()) <= 6000, "Describe the requested edit.")
        learner = render(text)
        self.editor.schedule(self.focus, manual=True, chapter=chapter, request=text,
                             conversation=self.conversation, suggestion=suggestion)
        notice = ("Requested a draft for the whole book." if chapter=="*" else
                  "Requested a draft starting with “" + self.c.titles[chapter] + "”.") + " You can keep studying."
        figures = self.tools.plots if answer else []
        # Editor conversations are kept apart from assessment evidence.
        self.chat.append(["You", learner])
        if answer:
            self.chat.append(["Tutor", plots.insert(render(answer), figures), None, details])
        self.chat.append(["Book editor", "<p>" + html.escape(notice) + "</p>"])
        self.chat = self.chat[-81:]

    def run(self, data):
        require(data.get("version") == self.generation, "Study state changed. Refresh the page.")
        action = data["action"]
        self.warning = ""
        if action == "history":
            return dict(matches=self.memory.search(data.get("query",""),80,data.get("ref","")))
        if action == "transcript":
            rows = self.memory.rows(data.get("id"))
            for row in rows:
                row["learner"] = render(row["learner"]) if row["learner"] else ""
                row["tutor"] = ("<pre>"+html.escape(row["tutor"])+"</pre>"
                                if row["kind"] == "source" else plots.insert(render(row["tutor"]), row.pop("plots", [])))
            return dict(rows=rows)
        if action == "forget":
            require(data.get("confirm") is True,"Confirm transcript deletion.")
            self.memory.delete(data.get("id"))
            self.tutor.close()
            self.chat.clear()
            self.conversation.clear()
            self.memory.begin()
            self.generation = secrets.token_hex(10)
            return self.view()
        if action == "skill-note":
            key = data.get("skill")
            require(isinstance(key, str) and key in self.c.active(), "Choose an active skill.")
            text = skill_memory.validate_note(data.get("notes"))
            with self.editor.lock, self.memory.edit():
                self.c.notebook.replace({key:(text, data.get("revision"))})
            self.receipt = self.receipt or {}
            self.receipt.setdefault("learner_corrections", {})[key] = text
            self.generation = secrets.token_hex(10)
            return self.view()
        if action == "notes":
            require(type(data.get("save")) is bool and type(data.get("auto")) is bool, "Invalid memory preferences.")
            self.memory.write(data.get("learner"),data.get("plan"),data.get("memory_revision"),
                              save=data["save"],auto=data["auto"])
            self.memory.message = "Notes saved. The tutor will see them on the next turn."
            self.generation = secrets.token_hex(10)
            return self.view()
        if action == "reflect":
            self.memory.reflect(self.tutor.model,self.tutor.effort)
            return self.view()
        if action == "configure":
            if not self.tutor.models:
                self.tutor.models = self.editor.status()["models"]
            self.tutor.configure(data.get("model"), data.get("effort"), data.get("speed"))
            self.editor.model, self.editor.effort = self.tutor.model, self.tutor.effort
            self.editor.speed = self.tutor.speed
            self.generation = secrets.token_hex(10)
            return self.view()
        if action == "status":
            return dict(book=self.book_view(),memory=self.memory_view())
        if action == "editor-history":
            limit = data.get("limit")
            require(type(limit) is int and limit > 0, "Choose the number of messages.")
            return dict(book=self.book_view(limit))
        if action == "instructions":
            self.c.save_instructions(data.get("text"))
            self.generation = secrets.token_hex(10)
            return dict(version=self.generation, project_instructions=self.c.project_instructions)
        if self.c.meta.get("planning"):
            if action == "approve":
                self.approve()
            elif action == "start":
                if not self.chat:
                    self.plan("")
            elif action == "turn":
                text = data["text"].strip()
                require(0 < len(text) <= 6000, "Please send 1 to 6,000 characters.")
                self.plan(text)
            else:
                raise ValueError("Agree on the skill map before studying.")
        elif action == "start":
            if not self.chat:
                self.converse("", opening=True)
        elif action == "turn":
            self.converse(data["text"].strip())
        elif action == "goals":
            self.converse("Review my broad skills and the work I have shown. Revise any notes or judgments that need it "
                          "and explain your decision.", review_goals=True)
        elif action == "focus":
            key = data["skill"]
            require(key in self.c.active(), "Unknown topic.")
            self.focus = key
            self.converse("I'd like to explore this instead. " + self.c.skills[key]["label"] + ".", redirect=True)
        elif action == "edit":
            self.request_edit(data.get("chapter"), data.get("text"))
        elif action in ("propose","editor-chat","preview-plan","apply-plan"):
            mode = {"propose":"review","editor-chat":"discuss","preview-plan":"preview","apply-plan":"implement"}[action]
            revision = data.get("revision")
            self.editor.check_revision(revision)
            if action in ("preview-plan","apply-plan"):
                require(self.editor.offer and not self.editor.pending,"No current recommendation.")
            request = data.get("text","").strip() if mode=="discuss" else ""
            if mode=="discuss":
                require(request,"Enter a message for the editor.")
            conversation = self.conversation if mode=="review" else []
            if mode=="discuss" and data.get("ref"):
                ref = data["ref"]
                row = next((r for r in self.conversation if r["ref"]==ref),None)
                if not row:
                    hits = self.memory.search(ref=ref)
                    require(hits,"The referenced study exchange is unavailable.")
                    row = next(x for x in self.memory.rows(hits[0]["id"]) if x["ref"]==ref)
                conversation = [row]
            self.editor.schedule(self.focus, manual=True, mode=mode, revision=revision, request=request,
                                 chapter=data.get("chapter") or "*", conversation=conversation)
        elif action=="editor-cadence":
            self.editor.configure(data["revision"],data["unit"],data["interval"])
        elif action == "retry-book":
            self.editor.schedule(self.focus,conversation=self.conversation,retry=True)
        elif action == "compare-book":
            return dict(diff=self.editor.compare(data.get("ref")))
        elif action == "editions":
            offset = data.get("offset",0)
            require(type(offset) is int and offset>=0, "Invalid offset.")
            return dict(versions=self.editor.history.versions(offset=offset))
        elif action in ("accept", "discard", "undo", "approve-book", "restore", "dismiss", "defer", "reopen"):
            self.editor.decide(action, data["revision"], data.get("ref"))
            if action in ("accept","discard","defer","dismiss"):
                self.editor.schedule(self.focus, conversation=self.conversation)
        elif action == "reset":
            self.memory.reflect(self.tutor.model,self.tutor.effort,"reset")
            self.memory.begin()
            self.tutor.close()
            self.chat.clear()
            self.conversation.clear()
            self.focus = self.resume_focus()
        else:
            raise ValueError("Unknown action")
        self.generation = secrets.token_hex(10)
        return self.view()



@functools.lru_cache(1)
def math_font():
    """Embed the local TeX font even when the browser cannot see TeX Live."""
    for directory in dict.fromkeys(os.get_exec_path()):
        lookup = shutil.which("kpsewhich", path=directory)
        if not lookup:
            continue
        try:
            out = subprocess.run([lookup, "latinmodern-math.otf"], capture_output=True, text=True,
                                 timeout=5, check=True)
            font = Path(out.stdout.strip()).read_bytes()
            if font.startswith(b"OTTO"):
                return "url(data:font/otf;base64," + base64.b64encode(font).decode("ascii") + ")"
        except (OSError, subprocess.SubprocessError):
            continue
    return 'local("Latin Modern Math")'


@functools.lru_cache(1)
def math_assets():
    """Keep the standalone demo and study page offline, under the same CSP."""
    base = ROOT / "vendor" / "katex"
    def inline(match):
        font = base / "fonts" / match[1]
        return "src:url(data:font/woff2;base64," + base64.b64encode(font.read_bytes()).decode() + ') format("woff2")'
    css = re.sub(r"src:url\(fonts/([a-zA-Z0-9_-]+\.woff2)\)[^}]+", inline, read(base/"katex.min.css"))
    return css, read(base/"katex.min.js")


def page(data):
    # Escape the JSON script delimiter even in literal learner input.
    payload = encode(data).replace("<","\\u003c").replace(">","\\u003e")
    katex_css, katex_js = math_assets()
    css = katex_css + "\n" + read(ROOT/"style.css").replace("/*FONT*/", math_font())
    script = katex_js + ";\n" + read(ROOT/"math.js") + "\n" + read(ROOT/"app.js")
    return read(ROOT/"ui.html").replace("/*CSS*/", css).replace("/*APP*/", script).replace("/*DATA*/", payload)


def reader_html(pdf, token, changed=()):
    # Use the actual typeset pages even when embedded PDF viewers are unavailable.
    text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf,
                          stdout=subprocess.PIPE, timeout=15, check=True).stdout.decode()
    pages = text.removesuffix("\f").split("\f")
    options, images = [], []
    for i, page_text in enumerate(pages, 1):
        text = page_text.strip()
        match = re.match(r"Chapter (\d+)\s*\n\s*([^\n]+(?:\n[^\n]+)*)", text)
        label = f"Page {i}"
        if match:
            label += " · " + " ".join(match[2].split())[:100]
        elif text.startswith(("Contents\n", "Preface\n")):
            label += " · " + text.splitlines()[0]
        if i in changed:
            label += " · Changes"
        start = i == changed[0] if changed else match and match[1] == "1"
        selected = " selected" if start else ""
        options.append(f"<option{selected}>{html.escape(label)}</option>")
        # Reserve the A4 page height before the browser starts lazy loading.
        images.append(f'<img width="1273" height="1800" loading="lazy" src="page-{i}.png" '
                      f'alt="{html.escape(label)}" aria-describedby="text-{i}">'
                      f'<span hidden id="text-{i}">{html.escape(text)}</span>')
    return (read(ROOT / "reader.html").replace("NONCE", token)
            .replace("/*CHANGED*/[]", json.dumps(changed))
            .replace("<!--OPTIONS-->", "".join(options)).replace("<!--PAGES-->", "".join(images)))


def serve(course, open_browser=False, review_book=False, **options):
    session = Session(course, **options)
    if review_book and not course.meta.get("planning") and not (
            session.editor.pending or session.editor.offer or session.editor.failure):
        session.editor.schedule(session.focus, manual=True, mode="review")
    token = secrets.token_urlsafe()
    # Allow the PDF and activity indicator to load during a long Codex turn.
    turns = threading.Lock()
    render_slots = threading.BoundedSemaphore(2)
    can_render = bool(shutil.which("pdftotext") and shutil.which("pdftoppm"))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def reply(self,body,status=200,typ="application/json"):
            pdf = typ == "application/pdf"
            binary = pdf or typ == "image/png"
            if not binary:
                body = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", typ if binary else typ + "; charset=utf-8")
            if pdf:
                self.send_header("Content-Disposition", 'inline; filename="' + course.root.name + '.pdf"')
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            policy = ("frame-ancestors 'self'" if pdf else
                      "default-src 'none'; script-src 'nonce-"+token+"'; style-src 'unsafe-inline'; "
                      "font-src data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if typ == "text/html" and self.path.partition("?")[0].endswith("/read"):
                policy = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
                          "script-src 'nonce-"+token+"'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.reply("{}", 404)
            route = self.path.partition("?")[0]
            page_route = re.fullmatch(rf"/{token}/(book|draft)\.pdf/(read|page-([1-9][0-9]{{0,4}})\.png)", route)
            if page_route and can_render:
                try:
                    preview = page_route[1] == "draft"
                    with session.editor.lock:
                        pdf = session.editor.pdf(preview)
                        changed = session.editor.pending["display"]["pages"] if preview else session.editor.pages
                    if page_route[2] == "read":
                        return self.reply(reader_html(pdf, token, changed), 200, "text/html")
                    number = page_route[3]
                    with render_slots:
                        png = subprocess.run(["pdftoppm", "-png", "-scale-to", "1800", "-singlefile",
                                              "-f", number, "-l", number, "-"], input=pdf,
                                             stdout=subprocess.PIPE, timeout=20, check=True).stdout
                    require(png.startswith(b"\x89PNG"), "Page unavailable")
                    return self.reply(png, 200, "image/png")
                except (OSError, ValueError, subprocess.SubprocessError):
                    return self.reply("Page unavailable. Use Open PDF to view the file.", 422, "text/plain")
            if route in (f"/{token}/book.pdf", f"/{token}/draft.pdf"):
                try:
                    return self.reply(session.editor.pdf(route.endswith("/draft.pdf")), 200, "application/pdf")
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    return self.reply(str(exc), 422, "text/plain")
            if route != "/" + token:
                return self.reply("{}", 404)
            with turns:
                doc = page(dict(session.view(), renderPages=can_render))
            self.reply(doc.replace("<script>",'<script nonce="'+token+'">',1),200,"text/html")

        def do_POST(self):
            if (self.headers.get("Origin") != "http://"+host or self.headers.get("Host") != host
                or self.path != "/"+token or self.headers.get("Content-Type")!="application/json"):
                return self.reply("{}",403)
            try:
                n = int(self.headers["Content-Length"])
                require(0<n<=48000,"Invalid request size")
                data = json.loads(self.rfile.read(n))
                if data.get("action") == "activity":
                    response = dict(activity=session.tutor.activity)
                else:
                    with turns:
                        response = session.run(data)
            except Exception as exc:
                message = str(exc) if isinstance(exc,ValueError) else "Could not finish. Check Codex and Pandoc, then retry."
                return self.reply(encode({"error":message}),400)
            self.reply(encode(response))
    with HTTPServer(("127.0.0.1",0),Handler) as srv:
        host = "127.0.0.1:"+str(srv.server_port)
        print("Open http://"+host+"/"+token+" in one tab. Stop with Ctrl+C.",flush=True)
        if open_browser:
            import webbrowser
            webbrowser.open("http://" + host + "/" + token + ("#book" if review_book else ""))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with turns:
                session.tutor.close()
            if session.editor.worker:
                session.editor.worker.join()
            session.editor.close()
            if session.memory.worker:
                session.memory.worker.join()


def demo():
    # The offline walkthrough must never load a learner's working copy or history.
    c = Course("least-squares", template=True)
    c.load_history(ROOT / "tour" / "least-squares.jsonl")
    day = dt.date(2026, 11, 1)
    initial = c.snapshot(day)
    hello = render("Last time, one fitted vector seemed to imply one set of coefficients. "
                   "We could test that idea with two predictors that point in the same direction. "
                   "Would you like to try an example, or talk through the intuition first?")
    choices = {}
    for key, text, reply in [
        ("example", "Let's try an example.", r"Take $x\ne0$ and $X=[x,2x]$. If the fitted vector is $2x$, which pairs of coefficients produce it?"),
        ("intuition", "I'd like to start with the geometry.", r"Imagine walking along the same line in steps of length one or two. A destination fixes how far you travel. Does it tell you how many steps of each length you took?")]:
        choices[key] = [["You", render(text)], ["Tutor", render(reply)]]
    return dict(mode="demo", state=initial, focus="kernel", messages=[["Tutor", hello]],
                choices=choices, book=dict(interval=DEFAULT_REVIEW_SESSIONS, busy=False, revision="sample", message=""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Build the offline walkthrough under dist/demo/")
    new = commands.add_parser("new", help="Create a personal course with an empty history")
    new.add_argument("course")
    new.add_argument("--from", dest="source", help="Copy a subject from templates/")
    new.add_argument("--title")
    new.add_argument("--goal")
    for action, help_text in [
        ("study", "Start the local Codex tutor"),
        ("book", "Compile the LaTeX textbook to PDF"),
        ("check", "Check the course, prerequisites, links and equations"),
        ("brief", "Print the context for the next lesson"),
    ]:
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument("course", nargs="?", default="least-squares")
        if action == "study":
            cmd.add_argument("--open", action="store_true", help="Open the local study page in the browser")
            cmd.add_argument("--model", default=MODEL)
            cmd.add_argument("--effort", default=EFFORT, choices=["low", "medium", "high", "xhigh"])
            cadence = cmd.add_mutually_exclusive_group()
            cadence.add_argument("--edit-every", type=int, help="Initial exchange interval, 0 for manual only")
            cadence.add_argument("--review-sessions", type=int, help="Initial session interval, default 10")
            cmd.add_argument("--review-book", action="store_true",help="Invite an editorial review on launch")
        else:
            cmd.add_argument("--template", action="store_true", help="Use the published template")
    args = parser.parse_args()
    try:
        if args.command == "new":
            print(new_course(args.course, source=args.source, title=args.title, goal=args.goal))
            print(f"Start with python3 folio.py study {args.course}")
            return
        if args.command in ("demo", "study") and not shutil.which("pandoc"):
            parser.error("Install Pandoc 3 to render Folio courses.")
        if args.command == "demo":
            path = ROOT / "dist" / "demo" / "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            book.export(course_path("least-squares", template=True), path.parent / "least-squares.pdf")
            path.write_text(page(demo()), encoding="utf-8")
            print(path)
            return
        local = course_path(args.course)
        if args.command == "study":
            if not shutil.which(os.environ.get("FOLIO_CODEX") or "codex"):
                parser.error("Install and sign into Codex CLI before starting a live session.")
            if not local.exists() and course_path(args.course, template=True).is_dir():
                print("Created a personal copy in", new_course(args.course, source=args.course))
            serve(Course(args.course, migrate=True), model=args.model,
                  effort=args.effort, interval=args.edit_every, sessions=args.review_sessions,
                  review_book=args.review_book, open_browser=args.open)
            return
        template = args.template or not local.exists()
        course = Course(args.course, template=template)
        state = course.snapshot()
        if args.command == "brief":
            session = Session(course)
            print(json.dumps(context(session, True, False, ""), ensure_ascii=False, indent=2))
        elif args.command == "book":
            target = ROOT / "dist" / (args.course + ".pdf") if template else course.root / "book.pdf"
            print(book.export(course.root, target))
        else:
            book.compile_pdf(course.root.name, course.meta, course.notation, course.sources)
            print("Checked", course.root, "·", len(course.titles), "chapters and", len(course.events), "records.")
            print("Suggested focus:", course.skills[state["pick"]]["label"])
            print(state["why"], state["resume"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
