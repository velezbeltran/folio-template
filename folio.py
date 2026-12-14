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

import goals
import learning
import textbook as book
from codex_session import Codex, MODEL, EFFORT, schema
from editor import Editor
from mastery import OUTCOMES, overview

ROOT = Path(__file__).resolve().parent
ANCHOR = book.ID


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
    require(all(type(x) is int and x in (4, 5) for x in
                [course.get("target", 4), *(s.get("target", 4) for s in skills.values())]),
            "Mastery targets must be 4 or 5.")
    active = [s for s in skills.values() if not s.get("archived")]
    require(active, "Keep at least one active goal.")
    require(len({s["label"].strip().casefold() for s in active}) == len(active),
            "Keep active goals distinct.")
    for item in skills.values():
        if "area" in item:
            goals.clean(item["area"], "skill name", 140)
    done = set()
    def visit(key, visiting):
        require(key in skills, f"Missing prerequisite {key}")
        require(key not in visiting, f"Cyclic prerequisite {key}")
        if key in done:
            return
        require(skills[key]["chapter"] in titles, f"Missing chapter for {key}")
        for req in skills[key]["needs"]:
            visit(req, visiting | {key})
            require(skills[key].get("archived") or not skills[req].get("archived"),
                    "Revise dependent goals before archiving a prerequisite.")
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
            meta = dict(title=title, goal=goal, target=4, edit_every=4, planning=True, outline=[],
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
        self.notation, self.paths, self.sources = book.load(self.root, migrate=migrate and not template)
        self.titles = book.index(self.sources)
        self.skills = validate(self.meta, self.titles)
        self.log = self.root / "history.jsonl"
        self.events = []
        self.prior = {}
        prior = self.root / "prior.json"
        if not template and prior.exists():
            require(not prior.is_symlink(), "Use a regular prior.json file.")
            self.prior = json.loads(read(prior))
            require(self.prior.get("focus") in self.skills and self.prior.get("resume"),
                    "Include a valid starting skill and a handoff in prior.json.")
            for key, item in self.prior.get("scores", {}).items():
                require(key in self.skills and type(item["level"]) is int and 0 <= item["level"] <= 5
                        and item["evidence"].strip(), "Check the starting diagnostic.")
        self.initial_scores = {k: item["level"] for k, item in self.prior.get("scores", {}).items()}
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
        """Allow an existing course to acquire groups without rewriting live records."""
        meta = json.loads(read(self.config))
        path = self.root / "skill-map.json"
        if path.exists():
            require(not path.is_symlink(), "Use a regular skill-map.json file.")
            by_id = {s["id"]: s for s in meta["skills"]}
            seen = set()
            for area, keys in json.loads(read(path)).items():
                for key in keys:
                    require(key in by_id and key not in seen, "Check IDs in skill-map.json.")
                    by_id[key].setdefault("area", area)
                    seen.add(key)
        return meta

    def load_history(self, path):
        for number, line in enumerate(read(path).splitlines(), 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                require(event["skill"] in self.skills and event["outcome"] in OUTCOMES,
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
        report = overview(self.skills, self.events, today, self.meta.get("target", 4), self.initial_scores)
        if self.prior and report["mastery"]["stage"] == "practice":
            if not any(e.get("ratings") for e in self.events) and not any(
                    s["checks"] for s in report["stats"].values()):
                focus = self.events[-1].get("next_focus") if self.events else None
                if focus not in report["stats"]:
                    focus = self.prior["focus"]
                if focus in report["stats"]:
                    report.update(pick=focus, why="Continue from the handoff and prior diagnostic.")
        updates = [dict(date=e["date"], changes=e["changes"]) for e in self.events if e.get("changes")]
        return dict(meta=self.meta, today=today.isoformat(), prior=self.prior, updates=updates[-20:],
                    chapters=[dict(id=k, title=v) for k, v in self.titles.items()],
                    resume=self.events[-1]["resume"] if self.events else self.prior.get("resume", ""), **report)

    def brief(self, skill):
        state = self.snapshot()
        related = [skill] + self.skills[skill]["needs"]
        recent = [e for e in self.events if e["skill"] in related]
        checks = [e for e in recent if e["outcome"] != "discussion"]
        # Include reasoning across the map even when today's chapter is on another branch.
        latest = {}
        for k, stat in state["stats"].items():
            if stat["checks"]:
                e = stat["checks"][-1]
                latest[k] = {field: e.get(field) for field in
                             ("date", "task", "outcome", "evidence", "level", "recall", "review")}
        chapter = self.skills[skill]["chapter"]
        return dict(title=self.meta["title"], goal=self.meta["goal"], outline=self.meta["outline"][:20],
                    project_instructions=self.project_instructions, latest_by_criterion=latest,
                    current_chapter=dict(id=chapter, title=self.titles[chapter]),
                    areas=state["areas"], new_project=not self.events and not self.prior,
                    conventions=self.notation[:3500], focus=skill, suggestion=state["pick"],
                    rationale=state["why"], mastery=state["mastery"],
                    chapters=state["chapters"], recent_updates=state["updates"][-3:],
                    archived=[s for s in self.skills.values() if s.get("archived")],
                    skills=[dict(s, points=state["stats"][k]["level"], target=state["stats"][k]["target"],
                                 due=state["stats"][k]["review"],
                                 demonstrations=state["stats"][k]["demonstrations"],
                                 recall=state["stats"][k]["recalled"],
                                 increase_limit=max(state["stats"][k]["level"], state["stats"][k]["supported"])) for k, s in self.active().items()],
                    last_handoff=state["resume"], prior=self.prior, evidence=checks[-6:], recent=recent[-3:],
                    chapter_text=self.sources[chapter][:12500],
                    date=state["today"])

    def record(self, answer, *, review_goals=False, deferred=None):
        require(not self.template and not self.log.is_symlink(), "Use a personal course and regular log.")
        key = answer["skill"]
        require(key in self.active() and answer["outcome"] in OUTCOMES, "Invalid assessment.")
        require(answer["resume"].strip() and 0 <= answer["level"] <= 5, "Incomplete assessment.")
        if answer.get("outcome") != "independent":
            answer.update(recall=False, teach=False, edge=False)
        if review_goals or self.skills[key].get("modality") in ("speech", "listening"):
            answer["outcome"] = "discussion"
        if answer["outcome"] == "discussion":
            answer.update(level=0, task="", evidence="", recall=False, edge=False, teach=False, review=False,
                          phase="practice")
        else:
            require(answer["task"].strip() and answer["evidence"].strip(), "Missing evidence.")
        state = self.snapshot()["mastery"]
        if (answer["phase"] != state["stage"] or
                (answer["phase"] == "final" and key not in state["remaining"])):
            answer["phase"] = "practice"
        e = {k: v[:650] if isinstance(v, str) else v for k, v in answer.items()
             if k not in ("reply", "focus", "goal_updates")}
        today = dt.date.today()
        e.update(date=today.isoformat(), ratings={}, changes=[], review_goals=review_goals)
        proposed = answer.get("goal_updates", [])
        meta = self.meta
        if proposed:
            self.check_disk(self.sources)
            meta, e["ratings"], e["changes"] = goals.plan(self, e, proposed, today, validate, deferred)
        skills = validate(meta, self.titles)
        active = [k for k, s in skills.items() if not s.get("archived")]
        e["next_focus"] = answer["focus"] if answer["focus"] in active else active[0]
        new_pdf = None
        if meta["goal"] != self.meta["goal"]:
            new_pdf = book.compile_pdf(self.root.name, meta, self.notation, self.sources)
        if meta != self.meta:
            self.check_disk(self.sources)
            previous = self.config.read_bytes()
            book.atomic(self.config, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        try:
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
            if meta != self.meta:
                book.atomic(self.config, previous)
            raise
        self.events.append(e)
        self.meta, self.skills = meta, skills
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
    mastery = state["mastery"]
    current = dict(focus=focus, date=state["today"], opening=opening, review_goals=review, learner=text)
    fresh = opening or tutor.thread is None or tutor.compacted or review
    tutor.compacted = False
    book_revision = session.editor.status()["revision"]
    version = (focus, notes["revision"], c.project_instructions, book_revision,
               len(state["updates"]), state["today"])
    old = session.sent
    if fresh or old is None or old[2] != c.project_instructions:
        current["project_instructions"] = c.project_instructions
    if fresh or old is None or old[1] != notes["revision"]:
        current.update(learner_notes=notes["learner"], priorities=notes["plan"],
                       recent_observations=notes["updates"])
    if fresh or old is None or old[3] != book_revision:
        current.update(chapters=c.titles, conventions=c.notation[:3500])
    if fresh or old != version or session.receipt:
        keys = [focus, *c.skills[focus]["needs"]]
        current.update(current_chapter=dict(id=chapter, title=c.titles[chapter]),
                       mastery={k:mastery[k] for k in ("points","maximum","assessed","goals","total","stage")},
                       relevant=[dict(c.skills[k], points=state["stats"][k]["level"],
                           target=state["stats"][k]["target"],
                           prior=c.prior.get("scores",{}).get(k),
                           recent=state["stats"][k]["checks"][-2:]) for k in keys],
                       due=[k for k,v in state["stats"].items() if v["review"]])
        if mastery["stage"]=="final":
            current["remaining"] = mastery["remaining"]
    if fresh or old is None or session.receipt:
        current.update(title=c.meta["title"], goal=c.meta["goal"], areas=state["areas"],
                       last_handoff=state["resume"], new_project=not c.events and not c.prior)
        if not notes["learner"]:
            current["starting_summary"] = c.prior.get("summary","")
        if not notes["plan"] and c.prior:
            current["unfinished"] = c.prior.get("resume","")
    if session.receipt:
        current["last_update"] = session.receipt
    if review:
        current.update(session.tools.call("inspect_learning", {"criterion":""}))
        current.update(prior=c.prior, checks_by_goal={
            k: [{field:e.get(field) for field in ("ref","problem","task","date","evidence","outcome","level","recall","edge","teach")}
                for e in stat["checks"][-4:]] for k,stat in state["stats"].items() if stat["checks"]})
    session.sent = version
    return current


TEACH = read(ROOT/"TUTOR.md") + """
## Folio interface
For mode plan return reply and a proposed criteria list or [] for discussion. Work back
from the learner's objective to broad transferable areas and distinct observable criteria.
Ask a focused clarification only if needed. Use stable lowercase hyphenated IDs, targets
4 or 5, and real prerequisites. New projects begin with a short diagnostic, one question
at a time after approval. Do not rediagnose a returning learner.

In study, reply naturally. Set focus to the next criterion ID. Preserve the next step or
unfinished argument in resume. Optional approach describes the teaching objective only.
On an explicit book request call request_book_edit for one chapter. Keep insight empty
unless you see an editorial improvement. The editor alone revises the manuscript.

Use checks=[] for discussion, opening, help requests, supplied solutions, book requests,
self-reports and skill reviews. For demonstrated work include one check on the actual
criterion. Record the learner's reasoning and help given. Give the problem a stable short
lowercase hyphenated ID. Reuse it for all retries and rephrasings. Inspect earlier evidence
when unsure. Independent means unaided, assisted means with help, missed means a clear
failure. Use recall only for uncued retrieval, edge for a justified changed assumption,
teach for a first-principles explanation connecting concepts, review for delayed retesting.
Set phase to practice unless performing the current final or integration assessment.
Use goal_updates=[] by default. Make justified changes explicitly and explain them.
""" + goals.INSTRUCTIONS


def fields(course):
    check = schema(dict(skill=list(course.active()), problem="string",
                        outcome=OUTCOMES[:3], task="string", evidence="string", level="integer",
                        recall="boolean", edge="boolean", teach="boolean", review="boolean",
                        phase=["practice","final","integration"]))
    return dict(reply="string", focus=list(course.active()), resume="string", approach="string",
                insight="string", checks=dict(type="array", items=check),
                goal_updates=goals.UPDATES)


class Session:
    def __init__(self, course, model=MODEL, effort=EFFORT, interval=None):
        self.c = course
        self.focus = self.resume_focus()
        self.chat = []
        self.conversation = []
        self.generation = secrets.token_hex(10)
        self.tutor = Codex(TEACH,model,effort,course=course.root)
        self.sent = self.receipt = None
        self.memory = learning.Memory(course)
        self.warning = ""
        self.proposal = None
        every = course.meta.get("edit_every", 4) if interval is None else interval
        require(type(every) is int and every >= 0, "Choose a nonnegative editor interval.")
        self.editor = Editor(course, model, effort, every)

        self.tools = learning.CourseTools(self.memory, self.editor.lock)
        self.tutor.tools = learning.TOOLS
        self.tutor.handler = self.tools.call

    def archive(self, *args):
        try:
            self.memory.store(*args)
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
        return dict(notes, learner_html=render(notes["learner"]) if notes["learner"] else "",
                    plan_html=render(notes["plan"]) if notes["plan"] else "")

    def view(self):
        return dict(mode="live", memory=self.memory_view(), warning=self.warning, state=self.c.snapshot(), version=self.generation, plan=self.proposal,
                    project_instructions=self.c.project_instructions,
                    focus=self.focus, messages=self.chat, book=self.editor.status(),
                    model=self.tutor.model, effort=self.tutor.effort,
                    models=self.tutor.models, speed=self.tutor.speed)

    def plan(self, text):
        c = self.c
        fields = dict(id="string", area="string", label="string", target="integer",
                      needs={"type": "array", "items": {"type": "string"}})
        answer = self.tutor.ask(dict(mode="plan", title=c.meta["title"], goal=c.meta["goal"],
                                    project_instructions=c.project_instructions,
                                    proposal=self.proposal, learner=text),
                                dict(reply="string", criteria={"type": "array", "items": schema(fields)}))
        require(answer["reply"].strip(), "Missing plan introduction.")
        items = answer["criteria"]
        if items:
            require(len(items) <= 80, "Choose a smaller first branch.")
            skills = []
            for item in items:
                require(isinstance(item, dict) and set(item) == set(fields)
                        and isinstance(item["needs"], list)
                        and all(isinstance(k, str) for k in item["needs"]), "Invalid criterion.")
                skills.append(dict(item, chapter="start", id=goals.clean(item["id"], "ID", 80),
                                   label=goals.clean(item["label"], "criterion", 240),
                                   area=goals.clean(item["area"], "skill name", 140)))
            validate(dict(c.meta, skills=skills), c.titles)
        reply = render(answer["reply"])
        if items:
            self.proposal = skills
        if text:
            self.chat.append(["You", render(text)])
        self.chat.append(["Tutor", reply])
        self.archive(text,answer["reply"],"planning")

    def approve(self):
        c = self.c
        require(self.proposal and not c.events and not c.prior, "Review a new map first.")
        c.check_disk(c.sources)
        require(not c.log.read_text().strip(), "The course already has study evidence.")
        meta = dict(c.meta, skills=self.proposal, outline=list(dict.fromkeys(x["area"] for x in self.proposal)))
        del meta["planning"]
        skills = validate(meta, c.titles)
        book.atomic(c.config, json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        c.meta, c.skills = meta, skills
        self.proposal = None
        self.focus = self.resume_focus()
        self.chat.clear()
        self.tutor.close()

    def converse(self, text, opening=False, review_goals=False, redirect=False):
        require(opening or 0 < len(text) <= 6000, "Please send 1 to 6,000 characters.")
        self.tools.start(not (opening or review_goals or redirect))
        with self.editor.lock:
            payload = context(self, opening, review_goals, text)
        started = time.monotonic()
        response = self.tutor.ask(payload, fields(self.c))
        self.receipt = None
        self.editor.model = self.tutor.model
        require(response["reply"].strip() and response["focus"] in self.c.active(), "Invalid reply.")
        request_chapter = self.tools.chapter or response.pop("book_chapter", "")
        approach = response.pop("approach", "")
        details = dict(seconds=round(time.monotonic() - started), activity=self.tutor.activity,
                       approach=render(approach[:500]) if approach.strip() else "")
        if request_chapter and not (opening or review_goals or redirect):
            self.request_edit(request_chapter, text)
            return
        reply = render(response["reply"])
        changes = []
        if not opening:
            learner = render(text)
            if "checks" in response:
                checks = response.pop("checks")
                require(isinstance(checks, list) and len(checks) <= 1, "Assess one problem at a time.")
                check = checks[0] if checks and not (review_goals or redirect) else {}
                if check:
                    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", check.get("problem", "")),
                            "Use a short, stable problem ID.")
                response.update(dict(dict(skill=self.focus, outcome="discussion", level=0, phase="practice",
                    task="", evidence="", recall=False, teach=False, edge=False, review=False), **check))
            ref = learning.new_id()
            response.update(ref=ref, note=self.tools.note, priority=self.tools.priority)
            with self.editor.lock:
                deferred = []
                event, pdf = self.c.record(response, review_goals=review_goals, deferred=deferred)
                if deferred:
                    details["deferred"] = " ".join(deferred)
                if pdf is not None:
                    self.editor.refresh_goal(pdf)
            changes = event["changes"]
            if changes or details.get("deferred"):
                self.receipt = dict(saved=changes, deferred=details.get("deferred",""))
            self.focus = event["next_focus"]
            self.chat.append(["You", learner])
            self.archive(text,response["reply"],"review" if review_goals else "study",event["skill"],ref)
            self.memory.reflect(self.tutor.model, self.tutor.effort, "tutor" if self.tools.reflect else "interval")
        else:
            self.focus = response["focus"]
            self.archive("",response["reply"],"opening",self.focus)
        message = ["Tutor", reply, changes if changes or review_goals else None, details]
        self.chat.append(message)
        self.chat = self.chat[-81:]
        if not review_goals:
            # Bound the recent exchange buffer supplied to the book editor.
            self.conversation.append(dict(learner=text, tutor=response["reply"][:9000],
                                          skill=response.get("skill", self.focus)))
            self.conversation = self.conversation[-12:]
            while len(self.conversation) > 1 and sum(len(x["tutor"]) + len(x["learner"])
                                                     for x in self.conversation) > 40000:
                self.conversation.pop(0)
        if not opening and not review_goals:
            self.editor.schedule(response["skill"], conversation=self.conversation)

    def request_edit(self, chapter, text):
        require(isinstance(chapter, str) and chapter in self.c.titles, "Choose a chapter to edit.")
        require(isinstance(text, str) and 0 < len(text.strip()) <= 6000, "Describe the requested edit.")
        learner = render(text)
        self.editor.schedule(self.focus, manual=True, chapter=chapter, request=text,
                             conversation=self.conversation)
        notice = "Requested a draft for “" + self.c.titles[chapter] + "”. You can keep studying."
        self.archive(text, notice, "editor", self.focus)
        self.chat.extend([["You", learner], ["Book editor", "<p>" + html.escape(notice) + "</p>"]])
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
                                if row["kind"] == "source" else render(row["tutor"]))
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
            self.tutor.configure(data.get("model"), data.get("effort"), data.get("speed"))
            self.editor.model, self.editor.effort = self.tutor.model, self.tutor.effort
            self.generation = secrets.token_hex(10)
            return self.view()
        if action == "status":
            return dict(book=self.editor.status(),memory=self.memory_view())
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
            self.converse("Review my broad skills, mastery criteria, targets and evidence. Update what needs changing "
                          "and explain your decision.", review_goals=True)
        elif action == "focus":
            key = data["skill"]
            require(key in self.c.active(), "Unknown topic.")
            self.focus = key
            self.converse("I'd like to explore this instead. " + self.c.skills[key]["label"] + ".", redirect=True)
        elif action == "edit":
            self.request_edit(data.get("chapter"), data.get("text"))
        elif action == "propose":
            self.editor.schedule(self.focus, manual=True, conversation=self.conversation)
        elif action in ("accept", "discard", "undo"):
            self.editor.decide(action, data["revision"])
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


def page(data):
    # Escape the JSON script delimiter even in literal learner input.
    payload = encode(data).replace("<","\\u003c").replace(">","\\u003e")
    return read(ROOT/"ui.html").replace("/*CSS*/",read(ROOT/"style.css").replace("/*FONT*/", math_font())).replace("/*APP*/",read(ROOT/"app.js")).replace("/*DATA*/",payload)


def reader_html(pdf, token):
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
        selected = " selected" if match and match[1] == "1" else ""
        options.append(f"<option{selected}>{html.escape(label)}</option>")
        # Reserve the A4 page height before the browser starts lazy loading.
        images.append(f'<img width="1273" height="1800" loading="lazy" src="page-{i}.png" '
                      f'alt="{html.escape(label)}" aria-describedby="text-{i}">'
                      f'<span hidden id="text-{i}">{html.escape(text)}</span>')
    return (read(ROOT / "reader.html").replace("NONCE", token)
            .replace("<!--OPTIONS-->", "".join(options)).replace("<!--PAGES-->", "".join(images)))


def serve(course, open_browser=False, **options):
    session = Session(course, **options)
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
                    pdf = session.editor.pdf(page_route[1] == "draft")
                    if page_route[2] == "read":
                        return self.reply(reader_html(pdf, token), 200, "text/html")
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
            webbrowser.open("http://" + host + "/" + token)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with turns:
                session.tutor.close()
            if session.editor.worker:
                session.editor.worker.join()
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
                choices=choices, book=dict(interval=4, busy=False, revision="sample", message=""))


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
            cmd.add_argument("--edit-every", type=int, help="Learner turns per book review, 0 for manual only")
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
                  effort=args.effort, interval=args.edit_every, open_browser=args.open)
            return
        template = args.template or not local.exists()
        course = Course(args.course, template=template)
        state = course.snapshot()
        if args.command == "brief":
            print(json.dumps(course.brief(state["pick"]), ensure_ascii=False, indent=2))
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
