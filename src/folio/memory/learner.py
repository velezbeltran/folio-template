"""Track learner notes and protect corrections from stale background writes."""
import hashlib
import json
import threading

from folio._util import require
from folio.agents import reflection
from folio.textbook.compilation import atomic

from .conversations import ConversationLog, read, stamp


class Memory(ConversationLog):
    def __init__(self, course):
        super().__init__(course)
        self.worker = None
        self.message = ""
        self.busy = False

    def status(self):
        with self.lock:
            meta = self.state()
            learner, plan = [read(self.c.storage.directory("tutor") / name) for name in ("LEARNER.md", "PLAN.md")]
            # A concurrent correction to a skill must invalidate an older reflection too.
            pages = {key:self.c.notebook.note(key) for key in self.c.active()}
            revision = hashlib.sha256(json.dumps([learner, plan, meta, pages]).encode()).hexdigest()
            cursor = meta.get("cursor", 0)
            note_start = max(cursor, meta.get("learner_edit", 0))
            plan_start = max(cursor, meta.get("plan_edit", 0))
            # Manual corrections supersede earlier observations without erasing evidence.
            notes = [dict(ref=e.get("ref",""), note=e["note"], priority="")
                     for e in self.c.events[note_start:] if e.get("note")][-5:]
            latest = next((e for e in reversed(self.c.events[plan_start:]) if e.get("priority")), None)
            if latest:
                if notes and notes[-1]["ref"] == latest.get("ref"):
                    notes[-1]["priority"] = latest["priority"]
                else:
                    notes.append(dict(ref=latest.get("ref",""), note="", priority=latest["priority"]))
            context_id = hashlib.sha256(json.dumps([learner,plan,notes,meta.get("plan_edit")]).encode()).hexdigest()
            return dict(learner=learner, plan=plan, revision=revision, context_id=context_id, updates=notes,
                        plan_edit=meta.get("plan_edit",0),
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
                    if "cursor" not in extra:
                        meta[key + "_edit"] = len(self.c.events)
                    atomic(self.c.storage.directory("tutor") / (key.upper()+".md"),body)
            atomic(self.meta,json.dumps(meta))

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
            payload = reflection.context(self, old)
            self.message, self.busy = "Reviewing learning history…", True

            def work():
                try:
                    notes = reflection.consolidate(payload, model, effort)
                    self.write(notes["learner"], notes["plan"], old["revision"], cursor=count)
                    result = "Reflection complete. Scores and goals are unchanged."
                except Exception:
                    result = "Reflection could not be saved. Check Codex or reopen the latest notes and retry."
                with self.lock:
                    self.message, self.busy = result, False
            self.worker = threading.Thread(target=work, name="folio-reflection")
            self.worker.start()
