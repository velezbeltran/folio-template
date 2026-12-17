"""One continuing editorial conversation per course. Drafts never have direct access to the live manuscript."""
import difflib
import json
import subprocess
import threading
import time
from uuid import uuid4

from folio._util import require
from folio.agents.codex import Codex
from folio.agents.instructions import guide
from folio.textbook import compilation as book
from folio.textbook import editions, editorial
from folio.tools import editor as book_tools


def instructions():
    return guide("editor/editor.md", "editor/book_guide.md")


def draft(payload, writer, workshop):
    writer.tools, writer.handler = editorial.TOOLS, workshop.call
    writer.turn_timeout = 900
    return writer.ask(payload)


def entry(role, text):
    return dict(role=role, text=text, at=int(time.time()))


def changed(old, new):
    keys = list(dict.fromkeys([*old, *new]))
    common = old.keys() & new.keys()
    order = [k for k in old if k in common] != [k for k in new if k in common]
    return {k:old.get(k) for k in keys if old.get(k) != new.get(k) or order}


def diff(before, after):
    parts = []
    if list(before) != list(after):
        parts.append("Previous order: " + ", ".join(before) + "\nNew order: " + ", ".join(after) + "\n")
    for key in changed(before, after):
        parts.extend(difflib.unified_diff(before.get(key,"").splitlines(True),
                                         after.get(key,"").splitlines(True), "Before "+key, "After "+key))
    return "".join(parts)


def baseline(sources, state):
    approved = {**sources, **state.get("baseline",{})}
    keys = dict.fromkeys([*state.get("order",[]), *approved])
    return {k:approved[k] for k in keys if approved.get(k) is not None}


def error_message(exc):
    if isinstance(exc, ValueError):
        return str(exc)[:600]
    if isinstance(exc, subprocess.TimeoutExpired):
        return "The PDF build timed out."
    if isinstance(exc, OSError):
        return "Could not write the book. Check space and permissions. " + (exc.strerror or "")
    return f"Editor error ({type(exc).__name__}). The saved manuscript is safe."


class Editor:
    def __init__(self, course, model, effort, interval, memory=None, unit="exchanges"):
        self.memory = memory
        self.course, self.model, self.effort = course, model, effort
        self.interval, self.unit = interval, unit
        self.speed = "default"
        self.writer = None
        self.lock = threading.RLock()
        self.folder = course.root / ".folio"
        require(not self.folder.is_symlink(), "Use a regular .folio folder.")
        self.journal = self.folder / "editor.json"
        self.work = self.folder / "work.json"
        self.history = editions.History(course.root)
        raw = editions.local(self.journal)
        self.token = editions.fingerprint(raw)
        self.state = json.loads(raw or b"{}")
        if "cadence" in self.state:
            self.unit, self.interval = self.state["cadence"]
        self.offer = self.state.get("offer")
        self.shelf = self.state.get("shelf", [])
        self.messages = self.state.get("messages", [])
        self.cursor = min(self.state.get("cursor",0), len(course.events))
        self.last = self.state.get("last")
        self.head = self.state.get("head")
        self.memo = editions.notes(course)
        self.approved = baseline(course.sources, self.state)
        self.baseline = changed(self.approved,course.sources)
        self.pages = self.state.get("pages",[]) if self.baseline else []
        self.message = self.state.get("message","")
        self.failure = self.state.get("failure")
        self.pending = self.state.get("pending")
        self.clean = self.worker = self.cached = self.preview = None
        self.output = course.root / "book.pdf"
        self.busy = False
        self.job = self.state.get("job")
        if self.job:
            self.failure = dict(self.job, error="Interrupted review. Resume the saved work.", interrupted=True)
            self.message = self.failure["error"]
        if self.offer and self.offer["base"] != self.digest():
            self.offer = None
            self.message = "The book changed. Ask the editor to reconsider its recommendation."
        if self.pending and self.pending["base"] != self.digest():
            self.message = "The book changed outside Folio. The draft remains in version history."
            self.pending = None

    def digest(self):
        c = self.course
        return book.digest(c.meta,c.notation,c.sources)

    def check_state(self):
        require(editions.fingerprint(editions.local(self.journal)) == self.token and
                editions.notes(self.course) == self.memo,
                "Editorial state changed in another window. Restart Folio before updating.")
        require(not (self.folder/"publish.json").exists(), "Restart Folio to recover publication.")

    def save(self, *, publication=None, **changes):
        """Compare and swap. Keep volatile and durable state aligned even on a storage error."""
        data = dict(self.state, cursor=self.cursor, last=self.last, head=self.head, message=self.message,
                    failure=self.failure, pending=self.pending, pages=self.pages, job=self.job,
                    baseline=self.baseline, order=list(self.approved))
        data.update(offer=self.offer, shelf=self.shelf, messages=self.messages)
        data.update(changes)
        # In-flight jobs remain recoverable. Unsaved turns are never flushed on a later save.
        if len(data["messages"]) > len(self.messages) and self.memory and not self.memory.state().get("save",True):
            for row in data["messages"][len(self.messages):]:
                row["ephemeral"] = True
        raw = editions.encoded(dict(data, messages=[m for m in data["messages"] if not m.get("ephemeral")]))
        with editions.locked(self.course.root):
            self.check_state()
            if publication:
                sources, memo, pdf = publication
                self.course.check_disk(self.course.sources)
                editions.publish(self.course, sources, memo, raw, pdf)
                self.memo = memo
            else:
                book.atomic(self.journal,raw)
        self.token = editions.fingerprint(raw)
        self.state = data
        for field in ("cursor","last","head","message","failure","pending","pages","job","baseline","messages","offer","shelf"):
            setattr(self,field,data[field])
        self.approved = baseline(self.course.sources,data)

    def ensure_history(self):
        with editions.locked(self.course.root):
            self.check_state()
            self.course.check_disk(self.course.sources)
            if not self.head:
                self.head, before = self.history.import_book(self.course, self.memo)
                if self.last and self.last["after"] == self.digest():
                    if not before:
                        old = dict(self.course.sources, **{self.last["key"]:self.last["before"]})
                        before = self.history.save(old,self.memo,"Before last edit")
                    self.last = dict(before=before, after=self.digest(),diff=self.last["diff"])
            else:
                sources, memo = self.history.load(self.head)
                if list(sources.items()) != list(self.course.sources.items()) or memo != self.memo:
                    self.head = self.history.save(self.course.sources,self.memo,"External manuscript edits")
                    self.last = None

    def study_turns(self):
        return [e for e in self.course.events[self.cursor:] if not e.get("review_goals") and not e.get("redirect")]

    def progress(self):
        if self.unit == "sessions":
            return editorial.sittings(self.course.events, self.cursor)
        return len(self.study_turns())

    def close(self):
        if self.writer:
            self.writer.close()
            self.writer = None

    def revision(self):
        # Bind approval to the exact proposal, draft, current edition and decision state.
        return self.digest() + "-" + (self.token or "initial")

    def check_revision(self, revision):
        require(not self.busy and revision == self.revision(), "The book changed. Reopen the book to review it.")
        self.check_state()
        self.course.check_disk(self.course.sources)

    def configure(self, revision, unit, interval):
        with self.lock:
            self.check_revision(revision)
            require(unit in ("sessions","exchanges") and type(interval) is int and 0 <= interval <= 1000,
                    "Choose an interval from 1 to 1000, or manual reviews.")
            self.save(cadence=[unit,interval])
            self.unit,self.interval = unit,interval

    def status(self):
        with self.lock:
            c = self.course
            revision = self.digest()
            undo = bool(self.last and self.last["after"] == revision)
            proposal = self.pending["display"] if self.pending else None
            writer = self.writer
            return dict(busy=self.busy,message=self.message,interval=self.interval,
                        unreviewed=list(self.baseline),pages=self.pages,changes=diff(self.approved,c.sources),
                        models=writer.models if writer else [], model=writer.model if writer else self.model,
                        progress=self.progress() if self.interval else 0, unit=self.unit,
                        revision=self.revision(), pdf_version=revision, offer=self.offer, shelf=self.shelf,
                        dialogue=self.messages[-60:], older=max(0,len(self.messages)-60),
                        activity=writer.activity if self.busy and writer else (),
                        undo=undo, diff=self.last["diff"] if undo else "", proposal=proposal,
                        retry=bool(self.failure), failure=self.failure["error"] if self.failure else "",
                        versions=self.history.versions(), current=self.head, editorial=self.memo,
                        chapters=[dict(id=k,title=v) for k,v in c.titles.items()])

    def render(self, sources, compare, clean=None):
        c = self.course
        clean = clean or book.compile_pdf(c.root.name,c.meta,c.notation,sources)
        marked,pages = book.review_pdf(c.root.name,c.meta,c.notation,sources,clean,
                                       book.Comparison(compare) if changed(compare,sources) else {})
        return clean,marked,pages

    def pdf(self, preview=False):
        with self.lock:
            c = self.course
            if preview:
                require(self.pending, "This preview has expired.")
                if not self.preview:
                    sources,_ = self.history.load(self.pending["ref"])
                    self.preview = self.render(sources,self.comparison(sources))
                return self.preview[1]
            if self.cached is None:
                self.clean,self.cached,self.pages = self.render(c.sources,self.approved)
                with editions.locked(c.root):
                    self.check_state()
                    c.check_disk(c.sources)
                    book.atomic(self.output,self.cached)
            return self.cached

    def refresh_goal(self, pdf):
        try:
            clean,marked,pages = self.render(self.course.sources,self.approved,pdf)
            message = "Course updated. Previous drafts remain in history." if self.pending else self.message
            self.save(publication=(self.course.sources,self.memo,marked),pending=None,offer=None,pages=pages,message=message)
            self.clean,self.cached,self.preview = clean,marked,None
        except (OSError,ValueError):
            self.message = "Goal saved. Restart Folio to refresh the preface."

    def context(self, job, turns, conversation, skill, index):
        c = self.course
        notes = self.memory.status() if self.memory else {}
        fresh = not self.writer or not self.writer.thread or self.writer.compacted
        review = job["mode"] == "review"
        context = dict(project_instructions=c.preferences("EDITOR_AGENT"),
                       operation=job["mode"], key=job["key"], edit_request=job["request"],
                       learner=job["request"], suggestion=job["suggestion"], automatic=not job["manual"],
                       active_plan=self.offer, active_draft=self.pending["display"]["summary"] if self.pending else None,
                       current_edition=self.head, queued_ideas=[v["summary"] for v in self.shelf[-8:]],
                       recent_editorial_messages=self.messages[-12:] if fresh else self.messages[-2:])
        if fresh or review or conversation:
            budget = 28000
            recent = []
            for row in reversed(conversation):
                size = len(json.dumps(row,ensure_ascii=False))
                if recent and size > budget:
                    break
                recent.append(row)
                budget -= size
            context.update(conversation=recent[::-1], goal=c.meta["goal"], conventions=c.notation,
                           goals=[s["label"] for s in c.active().values()], contents=c.titles,
                           teaching_notes={k:notes[k] for k in ("learner","plan","updates") if k in notes},
                           commands=sorted(book.COMMANDS),environments=sorted(book.ENVIRONMENTS))
        if review or fresh:
            context.update(batch=index[:40], total_exchanges=len(index),
                           index_hint="Use study_index for later rows and search_exchanges with ref for text and plots.",
                           initializing=not self.memo["BOOK_PLAN.md"].strip())
            relevant = {skill, *(e["skill"] for e in turns[-40:])}
            context["skill_notes"] = {k:c.notebook.note(k)[:1500] for k in c.active() if k in relevant}
            if review and sum(map(len,c.sources.values())) <= 80000:
                context["manuscript"] = c.sources.copy()
        return context

    def schedule(self, skill, manual=False, conversation=(), chapter=None, request="", suggestion="",
                 retry=False, mode=None, revision=None):
        with self.lock:
            c = self.course
            if self.busy:
                if manual or retry:
                    raise ValueError("The editor is still working. Please send the message when it finishes.")
                return
            if revision is not None:
                self.check_revision(revision)
            saved = self.failure if retry else None
            require(not retry or saved, "No failed review to retry.")
            if not manual and not retry:
                if self.failure or self.pending or self.offer or not self.interval or self.progress()<self.interval:
                    return
            if saved:
                manual,chapter,request,suggestion = (saved[k] for k in ("manual","key","request","suggestion"))
                # Retrying a failed implementation always produces a preview.
                mode = saved.get("mode","preview" if manual else "review")
                if mode == "implement":
                    mode = "preview"
            mode = mode or ("preview" if manual else "review")
            require(mode in editorial.MODES, "Unknown editorial operation.")
            require(mode != "implement" or (manual and revision and self.offer and not self.pending),
                    "Select a current recommendation to approve.")
            require(mode != "review" or not (self.pending or self.offer),
                    "Discuss the proposal or set it aside before a new review.")
            end = min(len(c.events), saved["count"]) if saved and mode=="review" else len(c.events)
            turns = [e for e in c.events[self.cursor:end] if editorial.is_study(e)]
            if mode == "review":
                refs = {e.get("ref") for e in turns}
                conversation = [r for r in conversation if r.get("ref") in refs]
                hints = [e for e in turns if e.get("insight")]
                if hints:
                    suggestion = hints[-1]["insight"]
                if len(hints)==1:
                    chapter = hints[0].get("book_topic")
            key = chapter or "*"
            require((key in c.sources or key=="*") and isinstance(request,str) and len(request)<=6000,
                    "Choose a chapter or the whole manuscript and use up to 6,000 characters.")
            job = dict(key=key,manual=manual,request=request.strip(),suggestion=suggestion,mode=mode,
                       count=end if mode=="review" else self.cursor,id=uuid4().hex,base=self.digest())
            try:
                self.ensure_history()
                start = self.resume(saved) if saved else None
                if not start and self.pending:
                    start = self.history.load(self.pending["ref"])
                if self.writer and (self.model not in (self.writer.requested,self.writer.model) or
                                    self.writer.effort != self.effort or self.writer.instructions != instructions()):
                    self.close()
                index = editorial.index_rows(turns, self.memory)
                payload = self.context(job,turns,conversation,skill,index)
                if saved:
                    payload["previous_error"] = saved["error"]
                    payload["resuming_staged_work"] = bool(start)
                if not retry and job["request"]:
                    self.save(job=job, failure=None, messages=self.messages+[entry("You",job["request"])])
                else:
                    self.save(job=job, failure=None)
            except (ValueError,OSError) as exc:
                self.message = "Book review could not start. "+error_message(exc)
                if manual or retry:
                    raise ValueError(self.message) from exc
                return
            self.busy = True
            self.message = {"review":"Reviewing your study conversations…","discuss":"Considering your message…",
                            "preview":"Preparing a draft…","implement":"Preparing the approved revision…"}[mode]
            self.worker = threading.Thread(target=self._run,args=(job,payload,start,index),
                                           name="folio-editor",daemon=True)
            self.worker.start()

    def resume(self, saved):
        if saved["base"] != self.digest():
            return None
        if saved.get("interrupted") and self.work.exists():
            staged = json.loads(editions.local(self.work))
            if staged["id"] == saved["id"]:
                return staged["sources"],staged["memo"]
        if saved.get("ref"):
            return self.history.load(saved["ref"])

    def checkpoint(self, workshop):
        with self.lock, editions.locked(self.course.root):
            self.check_state()
            book.atomic(self.work,editions.encoded(dict(id=self.job["id"], sources=workshop.sources,
                                                        memo=workshop.memo)))
            self.message = "Editing the draft…" if workshop.sources != workshop.original else "Updating editorial notes…"

    def _run(self,job,payload,start,index):
        c = self.course
        workshop = editorial.Desk(self, job["mode"], index, diff)
        try:
            if start:
                workshop.sources, workshop.memo = start
                self.checkpoint(workshop)
                self.message = "Reviewing the draft…"
            payload.update(editorial=workshop.memo.copy(), references=workshop.reference_names(),
                           outline={k:book_tools.outline(v) for k,v in workshop.sources.items()})
            if not self.writer:
                self.writer = Codex(instructions(),self.model,self.effort)
            self.writer.speed = self.speed
            self.writer.compacted = False
            for attempt in range(2):
                result = draft(payload, self.writer, workshop)
                summary = (result if isinstance(result,str) else result["summary"]).strip() or "Book review complete."
                changes = changed(c.sources,workshop.sources)
                require(not changes or job["mode"]!="review","A review cannot edit the manuscript.")
                try:
                    if self.pending and changes:
                        # A follow-up about the same draft does not require recompilation.
                        previous, notes = self.history.load(self.pending["ref"])
                        if not changed(previous,workshop.sources) and notes==workshop.memo:
                            with self.lock:
                                require(job["base"]==self.digest(), "The book changed during discussion.")
                                c.check_disk(workshop.original)
                                self.save(messages=self.messages+[entry("Editor",summary)],job=None,
                                          message="Draft unchanged. Continue discussing it in Book.")
                            return
                    if changes:
                        self.message = "Checking cross-references and compiling the book…"
                    clean = workshop.compile() if changes else None
                    break
                except ValueError as exc:
                    if attempt:
                        raise
                    self.history.save(workshop.sources,workshop.memo,"Failed check · "+str(exc))
                    payload = dict(repair=str(exc), learner="", instruction="Fix the current staged copy and recheck it. "
                                   "If it cannot be fixed, leave it staged and explain the problem.")
            with self.lock:
                require(job["base"]==self.digest(), "The course or manuscript changed during the edit.")
                c.check_disk(workshop.original)
                self.finish(job,workshop,summary,changes,clean)
        except Exception as exc:
            self.close()
            with self.lock:
                message = error_message(exc)
                failure = dict(job, error=message)
                try:
                    if changed(workshop.original,workshop.sources) or workshop.memo != self.memo:
                        failure["ref"] = self.history.save(workshop.sources,workshop.memo,"Failed · "+message)
                    self.save(failure=failure, job=None, message="Book update failed. "+message)
                except (ValueError,OSError) as save_error:
                    self.failure = failure
                    self.message = "Book update failed. "+message+" "+error_message(save_error)
        finally:
            with self.lock:
                if self.writer:
                    self.writer.handler = None
                self.busy = False
                if not self.job:
                    try:
                        self.work.unlink(missing_ok=True)
                    except OSError:
                        pass

    def finish(self,job,w,summary,changes,clean):
        messages = self.messages + [entry("Editor",summary)]
        count = max(self.cursor,job["count"])
        if changes:
            ref = self.history.save(w.sources,w.memo,"Draft · "+summary)
            if job["mode"]=="implement" and self.offer and not w.hold:
                def labels(sources):
                    return {label for text in sources.values() for label in book.LABEL.findall(text)}
                if (set(changes) <= set(self.offer["chapters"]) and labels(w.original) <= labels(w.sources) and
                        list(w.sources)==list(w.original) and self.offer["base"]==self.digest()):
                    self.apply(w.sources,w.memo,summary,count,clean,manual=True,ref=ref,messages=messages)
                    return
                w.hold = "The revision affects additional chapters or changes the structure. Preview it first."
            if w.hold:
                messages.append(entry("Folio",w.hold))
            self.propose(ref,w.sources,w.memo,summary,job["key"],clean,count=count,
                         messages=messages,notice=w.hold)
            return
        if w.offer:
            w.offer.update(base=self.digest())
        offer = w.offer or (self.offer if job["mode"]!="review" else None)
        notice = "The editor has a recommendation." if w.offer else "The editor replied."
        if job["mode"]=="review" and not offer:
            notice = "Review complete. No changes recommended."
        if self.pending:
            self.preview = None
            notice = "Draft matches the current edition."
        self.save_notes(w.memo, messages=messages, job=None, cursor=count, pending=None,
                        offer=offer, message=notice)

    def save_notes(self, notes, **updates):
        if notes != self.memo:
            updates["head"] = self.history.save(self.course.sources, notes, "Editorial notes")
            updates["publication"] = (self.course.sources, notes, None)
        self.save(**updates)

    def comparison(self, sources):
        return self.course.sources

    def propose(self, ref, sources, memo, summary, key="*", clean=None, count=None, messages=None, notice=None):
        c = self.course
        book_tools.validate(sources,c.skills,c.sources,True)
        compare = self.comparison(sources)
        preview = self.render(sources,compare,clean)
        display = dict(summary=summary, key=key, keys=list(changed(c.sources,sources)),id=uuid4().hex,
                       diff=diff(compare,sources),notes=diff(self.memo,memo),pages=preview[2],
                       chapters=[dict(id=k,title=v) for k,v in book.index(sources).items()])
        pending = dict(ref=ref,base=self.digest(),display=display,
                       count=self.cursor if count is None else count)
        self.save(pending=pending,job=None,offer=None,messages=messages or self.messages,
                  message=notice or "A draft is ready for review.")
        self.preview = preview

    def apply(self, sources, memo, summary, count, clean, *, manual, ref=None, undo=False, messages=None):
        c = self.course
        c.check_disk(c.sources)
        book_tools.validate(sources,c.skills,c.sources,manual)
        touched = changed(c.sources,sources)
        approved = self.approved.copy()
        if undo:
            approved = baseline(sources,self.last.get("review",{}))
        if touched:
            clean,marked,pages = self.render(sources,approved,clean)
        else:
            clean,marked,pages = self.clean,self.cached or editions.local(self.output),self.pages
            if not marked:
                clean,marked,pages = self.render(sources,approved)
        if not ref:
            ref = self.history.save(sources,memo,("Undo · " if undo else "Accepted · ")+summary)
        last = self.last
        if touched or self.memo != memo:
            last = None if undo else dict(before=self.head,after=book.digest(c.meta,c.notation,sources),
                      diff=diff(c.sources,sources) or diff(self.memo,memo),
                      review=dict(baseline=self.baseline,order=list(self.approved)))
        self.save(publication=(sources,memo,marked),head=ref,last=last,job=None,
                  messages=(messages or self.messages)+[entry("Folio","Undid the last edit." if undo else
                            "Added to the book. Yellow highlights remain until you mark them reviewed.")],
                  offer=None, cursor=max(self.cursor,count),baseline=changed(approved,sources),order=list(approved),
                  pending=None,message="Restored the previous edition." if undo else "Added to book. "+summary[:240],pages=pages)
        self.clean,self.cached,self.preview = clean,marked,None

    def compare(self, ref):
        with self.lock:
            sources,memo = self.history.load(ref)
            return diff(self.course.sources,sources)+diff(self.memo,memo)

    def decide(self, action, revision, ref=None):
        with self.lock:
            c = self.course
            self.check_revision(revision)
            if action == "approve-book":
                require(self.baseline,"There is no current set of edits to approve.")
                clean = self.clean or book.compile_pdf(c.root.name,c.meta,c.notation,c.sources)
                self.save(publication=(c.sources,self.memo,clean),baseline={},order=list(c.sources),
                          pages=[],message="Changes marked reviewed.")
                self.clean = self.cached = clean
            elif action == "undo":
                require(self.status()["undo"] and not self.pending and not self.offer,"There is no current revision to undo.")
                self.ensure_history()
                require(self.last, "The source has changed. Use version history.")
                sources,memo = self.history.load(self.last["before"])
                self.apply(sources,memo,"Restored previous edition.",self.cursor,None,manual=True,undo=True)
            elif action == "restore":
                require(not self.pending and not self.offer,"Set aside the open proposal first.")
                self.ensure_history()
                sources,memo = self.history.load(ref)
                self.propose(ref,sources,memo,"Restore this saved edition, including its editorial notes.")
            elif action=="accept" and self.pending:
                sources,memo = self.history.load(self.pending["ref"])
                clean = self.preview[0] if self.preview else None
                self.apply(sources,memo,self.pending["display"]["summary"],self.pending["count"],clean,manual=True)
            elif action in ("discard","defer","dismiss") and (self.pending or self.offer):
                pending = self.pending
                item = pending["display"] if pending else self.offer
                summary = item["summary"]
                shelf = self.shelf.copy()
                if action=="defer":
                    shelf.append(dict(id=uuid4().hex, summary=summary, offer=self.offer, draft=pending))
                    description = "Deferred for later."
                else:
                    description = "Dismissed." if action=="dismiss" else "Draft discarded."
                self.save(pending=None,offer=None,shelf=shelf,message=description, failure=None,
                          messages=self.messages+[entry("Folio",description+" "+summary[:600])])
                self.preview = None
            elif action=="reopen":
                require(not self.offer and not self.pending,"Set aside the current proposal first.")
                item = next((v for v in self.shelf if v["id"]==ref),None)
                require(item, "This suggestion was already reopened.")
                active = item["draft"] or item["offer"]
                require(active["base"]==self.digest(),"The book changed. Discuss this idea again against the current text.")
                self.save(shelf=[v for v in self.shelf if v["id"]!=ref],offer=item["offer"],
                          pending=item["draft"], message="Reopened for discussion.",
                          messages=self.messages+[entry("Folio","Reopened. "+item["summary"][:600])])
            else:
                raise ValueError("There is no matching proposal to review.")
