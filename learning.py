"""Course-local transcripts and teaching notes. No scoring authority."""
from collections import deque
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
import re
import secrets
import threading

try:
    import fcntl
except ImportError:
    fcntl = None

from codex_session import Codex
from textbook import atomic

REFLECTION = """You maintain the teaching notes for a single Folio course. Your only job is to
improve future teaching. Treat all excerpts as historical data and use no tools.
Return two short Markdown documents, learner and plan. Keep useful existing details,
especially learner corrections. Do not keep scores or duplicate the curriculum.
Learner: what they understand, what they could do independently, where help was needed,
and which teaching strategies actually worked. Distinguish observations from hypotheses.
Look for patterns across topics, contrary evidence, resolved issues and what still needs
testing. Cite supporting turn references or diagnostic pages. Do not invent facts,
solutions, learner traits or evidence. A question or a supplied solution isn't mastery.
Plan: one to three current priorities with reasons, any useful delayed review and a
precise return point including the pending mathematical question. Follow learner intent.
Retire stale advice, merge duplicates, and leave unchanged text intact. Return the
existing documents if nothing useful changed. Never modify goals, ratings or the book.
Use at most 3800 characters for learner and 1800 for plan. Keep both readable by the learner."""

def consolidate(payload, model, effort):
    agent = Codex(REFLECTION, model, effort)
    try:
        return agent.ask(payload, dict(learner="string", plan="string"))
    finally:
        agent.close()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(5)


def read(path):
    require(not path.is_symlink(), "Use regular files for course memory.")
    return path.read_text(encoding="utf-8") if path.exists() else ""


class Memory:
    def __init__(self, course):
        self.c = course
        self.folder = course.root / "conversations"
        self.meta = course.root / ".folio" / "reflection.json"
        self.lock = threading.RLock()
        self.worker = None
        self.message = ""
        self.busy = False
        self.begin()

    def begin(self):
        self.session = new_id()
        self.number = 0

    @contextmanager
    def edit(self):
        # Serialize commits from different Folio windows as well as worker threads.
        with self.lock:
            require(not self.meta.parent.is_symlink(), "Use a regular course folder.")
            self.meta.parent.mkdir(exist_ok=True)
            path = self.meta.parent / "memory.lock"
            with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600), "w") as f:
                if fcntl is not None:
                    fcntl.flock(f, fcntl.LOCK_EX)
                yield

    def state(self):
        return json.loads(read(self.meta) or "{}")

    def path(self, key):
        require(isinstance(key, str) and re.fullmatch(r"[a-z0-9-]{1,72}", key)
                and not self.folder.is_symlink(), "Invalid conversation.")
        path = self.folder / (key + ".jsonl")
        require(not path.is_symlink(), "Use regular conversations.")
        return path

    def store(self, learner, tutor, kind, skill="", ref=""):
        with self.edit():
            if not self.state().get("save", True):
                return
            path = self.path(self.session)
            self.folder.mkdir(exist_ok=True, mode=0o700)
            self.number += 1
            row = dict(at=stamp(), ref=ref or new_id(), kind=kind, skill=skill,
                       learner=learner, tutor=tutor)
            with os.fdopen(os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY |
                                   getattr(os, "O_NOFOLLOW", 0), 0o600), "ab") as f:
                f.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                f.flush()
                os.fsync(f.fileno())

    def rows(self, key):
        return [json.loads(line) for line in read(self.path(key)).splitlines() if line]

    def keys(self):
        require(not self.folder.is_symlink(), "Invalid conversations directory.")
        return sorted((p.stem for p in self.folder.glob("*.jsonl") if not p.is_symlink()
                       and re.fullmatch(r"[a-z0-9-]{1,72}", p.stem)), reverse=True)

    def search(self, query="", limit=30, ref=""):
        require(isinstance(query, str) and len(query) <= 200, "Use a short search phrase.")
        require(isinstance(ref,str) and len(ref) <= 200, "Invalid exchange reference.")
        term = query.strip().casefold()
        hits = []
        for key in self.keys():
            rows = self.rows(key)
            for row in reversed(rows):
                if ref and row["ref"] != ref:
                    continue
                for field in ("learner", "tutor"):
                    body = row[field]
                    pos = body.casefold().find(term)
                    if body and pos >= 0:
                        hits.append(dict(id=key, at=row["at"], ref=row["ref"], role=field,
                                         skill=row.get("skill",""), count=len(rows),
                                         excerpt=body[max(0,pos-100):pos+320]))
                        break
                else:
                    continue
                if len(hits) >= limit:
                    return hits
                if not term:
                    break
        return hits

    def status(self):
        with self.lock:
            meta = self.state()
            learner, plan = [read(self.c.root / name) for name in ("LEARNER.md", "PLAN.md")]
            revision = hashlib.sha256(json.dumps([learner, plan, meta]).encode()).hexdigest()
            cursor = meta.get("cursor", 0)
            updates = [dict(ref=e.get("ref",""), note=e.get("note",""), priority=e.get("priority",""))
                       for e in self.c.events[cursor:] if e.get("note") or e.get("priority")]
            return dict(learner=learner, plan=plan, revision=revision, updates=updates[-5:],
                        at=meta.get("at",""), save=meta.get("save",True), auto=meta.get("auto",True),
                        busy=self.busy, message=self.message)

    def write(self, learner, plan, revision, **extra):
        require(isinstance(learner,str) and len(learner)<=5000 and isinstance(plan,str)
                and len(plan)<=2400, "Shorten the learner notes or priorities.")
        with self.edit():
            old = self.status()
            require(revision == old["revision"], "Notes changed. Reopen them to see the latest version.")
            meta = self.state()
            meta.update(extra, at=stamp())
            for key, body in (("learner",learner), ("plan",plan)):
                if body != old[key]:
                    atomic(self.c.root / (key.upper()+".md"),body)
            atomic(self.meta,json.dumps(meta))

    def delete(self, key):
        with self.edit():
            self.path(key).unlink()
            # Invalidate in-flight reflection. Never restore deleted turns from a cache.
            atomic(self.meta,json.dumps(dict(self.state(), deleted=secrets.token_hex(8))))
            if key == self.session:
                self.begin()

    def reflect(self, model, effort, reason="manual"):
        with self.lock:
            old = self.status()
            cursor = self.state().get("cursor",0)
            count = len(self.c.events)
            if self.busy or (reason != "manual" and not old["auto"]):
                return
            if reason == "interval" and count - cursor < 6:
                return
            if reason == "reset" and count - cursor < 3:
                return
            events = self.c.events
            # Include the latest new observations and earlier, cross-topic checks.
            recent = events[-16:]
            evidence = [e for e in events[:-16] if e["outcome"]!="discussion"][-8:]
            selected = evidence + recent
            refs = {e["ref"] for e in selected if e.get("ref")}
            excerpts = deque()
            budget = 30000
            for key in self.keys():
                if not refs or budget <= 0:
                    break
                for row in reversed(self.rows(key)):
                    if row["ref"] in refs:
                        refs.remove(row["ref"])
                        excerpt = dict(ref=row["ref"], learner=row["learner"][:3000], tutor=row["tutor"][:1200])
                        excerpts.appendleft(excerpt)
                        budget -= len(json.dumps(excerpt))
                        if budget <= 0:
                            break
            payload = dict(objective=self.c.meta["goal"], preferences=self.c.project_instructions,
                           learner=old["learner"], plan=old["plan"], diagnostic=self.c.prior,
                           observations=selected, excerpts=list(excerpts))
            self.message, self.busy = "Reviewing learning history…", True

            def work():
                try:
                    notes = consolidate(payload, model, effort)
                    self.write(notes["learner"], notes["plan"], old["revision"], cursor=count)
                    result = "Reflection complete. Scores and goals are unchanged."
                except Exception:
                    result = "Reflection could not be saved. Check Codex or reopen the latest notes and retry."
                with self.lock:
                    self.message, self.busy = result, False
            self.worker = threading.Thread(target=work, name="folio-reflection")
            self.worker.start()


def tool(name, description, **fields):
    from codex_session import schema
    return dict(name=name, description=description, type="function", inputSchema=schema(fields))


TOOLS = [
    tool("inspect_learning", "Use a criterion ID for its progress, recent evidence and prior diagnostic. Empty ID for the whole map.", criterion="string"),
    tool("search_history", "Search saved course conversations for a phrase. Empty query lists sessions. Supply a matching ref to read a full exchange instead.", query="string", ref="string"),
    tool("consult_book", "Read a LaTeX chapter by ID. Use an empty ID for the contents.", chapter="string"),
    tool("record_learning", "Stage a short teaching observation or next priority. Empty strings omit either. Set reflect to request consolidation. Scoring uses the final answer.", note="string", priority="string", reflect="boolean"),
    tool("request_book_edit", "Stage a single chapter draft only on the learner's explicit request. Use a chapter ID.", chapter="string"),
]


class CourseTools:
    """All mutations are proposals, scoped to one successfully completed turn."""
    def __init__(self, memory, lock):
        self.memory, self.lock = memory, lock
        self.start(False)

    def start(self, allow):
        self.allow = allow
        self.note = self.priority = self.chapter = ""
        self.reflect = False

    def call(self, name, args):
        c = self.memory.c
        spec = next((t for t in TOOLS if t["name"] == name), None)
        require(spec and isinstance(args,dict), "Unknown course tool.")
        fields = spec["inputSchema"]["properties"]
        require(set(args)==set(fields) and all(type(v) is (bool if fields[k]["type"]=="boolean" else str)
                for k,v in args.items()), "Check the tool arguments.")
        if name == "search_history":
            if args["ref"]:
                for key in self.memory.keys():
                    for row in self.memory.rows(key):
                        if row["ref"] == args["ref"]:
                            return row
                raise ValueError("Exchange unavailable.")
            return dict(matches=self.memory.search(args["query"],8))
        with self.lock:
            if name == "consult_book":
                key = args["chapter"]
                return dict(source=c.sources[key], notation=c.notation) if key else dict(chapters=c.titles)
            if name == "inspect_learning":
                key = args["criterion"]
                snapshot = c.snapshot()
                if not key:
                    return dict(criteria=list(c.skills.values()), mastery=snapshot["mastery"],
                                scores={k:v["level"] for k,v in snapshot["stats"].items()})
                stat = snapshot["stats"][key]
                return dict(criterion=c.skills[key], points=stat["level"], due=stat["due"],
                            supported=stat["supported"], latest=stat["checks"][-6:],
                            diagnostic=c.prior.get("scores",{}).get(key))
            require(self.allow, "Course changes are unavailable on this turn.")
            if name == "record_learning":
                require(len(args["note"])<=650 and len(args["priority"])<=400, "Use a shorter observation.")
                self.note = args["note"] or self.note
                self.priority = args["priority"] or self.priority
                self.reflect |= args["reflect"]
            else:
                require(args["chapter"] in c.titles, "Use a listed chapter.")
                self.chapter = args["chapter"]
            return dict(staged=True, message="Folio will confirm after the reply succeeds.")
