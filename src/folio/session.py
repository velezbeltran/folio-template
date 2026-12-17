"""Coordinate the tutor, editor, study records and browser actions."""
import html
import json
import secrets
import time

from ._util import require
from .agents.codex import EFFORT, MODEL, Codex
from .agents.editor import Editor
from .agents.instructions import guide
from .agents.tutor import context
from .assessment import goals
from .config import DEFAULT_REVIEW_SESSIONS
from .course import validate
from .memory import skills as skill_memory
from .memory.conversations import new_id
from .memory.learner import Memory
from .rendering import render
from .textbook import compilation as book
from .tools import editor as book_tools
from .tools import plots
from .tools import tutor as tutor_tools


class Session:
    def __init__(self, course, model=MODEL, effort=EFFORT, interval=None, sessions=None):
        self.c = course
        self.focus = self.resume_focus()
        self.chat = []
        self.conversation = []
        self.generation = secrets.token_hex(10)
        planning = course.meta.get("planning")
        self.tutor = Codex(guide("tutor/curriculum.md" if planning else "tutor/tutor.md"),
                           model, effort, course=course.root)
        self.sent = self.receipt = None
        self.memory = Memory(course)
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
                                     project_instructions=c.preferences("TUTOR_AGENT"),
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
        self.tutor.instructions = guide("tutor/tutor.md")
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
            ref = new_id()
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
