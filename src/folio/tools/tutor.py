"""Course tools are optional. Writes are staged until a successful tutor answer."""
from folio._util import require
from folio.agents.codex import schema, validate_args
from folio.assessment import goals
from folio.memory import skills as skill_memory
from folio.tools import plots


def tool(name, description, /, *, optional=(), **fields):
    spec = schema(fields)
    spec["required"] = [k for k in fields if k not in optional]
    return dict(name=name, description=description, type="function", inputSchema=spec)


MAP_FIELDS = dict(id="string", label="string", description="string")
PLANNING = [tool("propose_curriculum",
                 "Preview a short map of broad skills for approval. One entry per lasting ability. "
                 "Give it a stable lowercase hyphenated ID, a clear label and a description of mastery.",
                 skills=dict(type="array", items=schema(MAP_FIELDS)))]
TOOLS = [
    tool("plot", "Draw a 2D figure in the reply. Use the returned [[plot:N]] on a line between blank "
         "lines, or the figure follows your reply. Provide title, x_range and y_range as [min,max], "
         "and 1–6 labeled series. Each has label and either expression (e.g. exp(-x^2), sin(x), "
         "max(0,1-abs(x)), explicit * for multiplication) or points ([[x,y],...], mode line, dots or "
         "arrow with two endpoints). Use $...$ for math in labels. Pick bounds that show the idea.",
         **plots.FIELDS),
    tool("inspect_learning", "Get the skill map. With a skill ID, read its current notes and judgment, "
         "past work, source material and related chapters.", optional=("skill",), skill="string"),
    tool("search_history", "Find earlier exchanges by phrase, read one by ref, or list saved sessions.",
         optional=("query","ref"), query="string", ref="string"),
    tool("consult_book", "Get the chapter index or read one chapter by ID with shared notation.",
         optional=("chapter",), chapter="string"),
    tool("update_skill", "Update one broad skill when your understanding of the learner changes. "
         "notes replaces its short Markdown page. Read the current note first, keep corrections, "
         "and retire stale guesses. evidence can record a meaningful observation alone. "
         "Only supply points to change your judgment of the whole skill (1 to 5, 0 clears a rating). "
         "Then evidence must explain what the learner demonstrated and why that level fits. "
         "Omit anything unchanged.",
         optional=("notes","points","evidence"), skill="string", notes="string", points="integer", evidence="string"),
    tool("update_goal", "Change the curriculum only for a substantial need or on request. "
         "Add a broad skill with an ID, label, description and optional chapter. Revise changed fields "
         "by ID. Archive or change the course objective (label) only at the learner's request.",
         optional=tuple(MAP_FIELDS)+("chapter",), action=list(goals.ACTIONS[:-1]), reason="string",
         chapter="string", **MAP_FIELDS),
    tool("update_learner_model", "Remember a short observation, correction or hypothesis with its basis. "
         "Recent observations inform the next lesson and are consolidated by reflection.", note="string"),
    tool("update_plan", "Preserve an important next step or return point, optionally setting a new "
         "focus by skill ID. Leave the plan alone during routine discussion.",
         optional=("focus",), next_step="string", focus="string"),
    tool("request_reflection", "Ask for a background review of the learner notes and priorities "
         "when evidence changes a diagnosis or the learner asks for a review of the notes."),
    tool("request_book_revision", "For an explicit edit request use draft for learner review. "
         "Otherwise use suggest to flag a specific improvement for the next automatic review. "
         "Identify a starting chapter by ID or use * for the whole manuscript. Mention related sections.",
         chapter="string", mode=["draft","suggest"], suggestion="string"),
]
SPECS = {t["name"]: t["inputSchema"] for t in TOOLS + PLANNING}
READ = {"inspect_learning", "search_history", "consult_book"}


class CourseTools:
    def __init__(self, memory, editor, proposal):
        self.memory, self.c, self.editor = memory, memory.c, editor
        self.prepare_map = proposal
        self.start("opening", "")

    def start(self, mode, focus):
        self.mode, self.initial, self.focus = mode, focus, focus
        self.checks, self.decisions = {}, {}
        self.pages = {}
        self.seen = {focus:self.c.notebook.note(focus)} if focus else {}
        self.note = self.priority = self.insight = self.book_topic = self.chapter = ""
        self.plots = []
        self.reflect = False
        self.proposal = None

    def event(self):
        checks = list(self.checks.values())
        primary = checks[0] if checks else dict(skill=self.initial, outcome="discussion")
        return dict(primary, additional_checks=checks[1:], goal_updates=list(self.decisions.values()),
                    focus=self.focus, note=self.note, priority=self.priority, resume=self.priority,
                    insight=self.insight, book_topic=self.book_topic)

    def call(self, name, args):
        require(name in SPECS, "Unknown course tool.")
        validate_args(SPECS[name], args)
        with self.editor.lock:
            if self.mode == "planning":
                require(name == "propose_curriculum", "Propose the first map before studying.")
                self.proposal = self.prepare_map(args["skills"])
                return dict(staged=True, skills=len(self.proposal), needs_approval=True)
            if name == "plot":
                require(len(self.plots) < 3, "Use up to three figures in a reply.")
                plots.figure(args)  # Give Codex validation feedback before it finishes.
                self.plots.append(args)
                return dict(marker=f"[[plot:{len(self.plots)}]]")
            if name in READ:
                return self.lookup(name, args)
            allowed = self.mode == "study" or (self.mode == "review" and name in
                      ("update_skill","update_goal","update_plan","request_reflection")) or (
                      self.mode == "redirect" and name == "update_plan")
            require(allowed, "Only lookups are available for this action.")
            require(not self.chapter or name == "request_book_revision",
                    "Finish the book request separately from study actions.")
            detail = self.stage(name, args)
            return dict(staged=True, **(detail or {}))

    def lookup(self, name, args):
        c = self.c
        if name == "search_history":
            if args.get("ref"):
                for key in self.memory.keys():
                    for row in self.memory.rows(key):
                        if row["ref"] == args["ref"]:
                            return row
                raise ValueError("Exchange unavailable.")
            return dict(matches=self.memory.search(args.get("query",""),8))
        if name == "consult_book":
            key = args.get("chapter")
            return dict(source=c.sources[key], notation=c.notation) if key else dict(chapters=c.titles)
        key = args.get("skill")
        snapshot = c.snapshot()
        if not key:
            return dict(goal=c.meta["goal"], skills=snapshot["areas"],
                        archived=[dict(id=k, name=s["label"]) for k,s in c.skills.items() if s.get("archived")])
        require(key in snapshot["stats"], "Choose an active skill from inspect_learning.")
        page = snapshot["stats"][key]
        self.seen.setdefault(key, page["notes"])
        return dict(skill=key, label=c.skills[key]["label"], description=c.skills[key].get("description",""),
                    chapter=c.skills[key]["chapter"], notes=self.pages.get(key, (page["notes"],))[0],
                    points=page["level"], judgment=page["judgment"] or page["initial"], observations=page["checks"][-6:],
                    previous_judgments=page["judgments"][-4:], diagnostic=page["diagnostic"],
                    background_topics=[dict(topic=x["label"], chapter=x["chapter"])
                                       for x in c.skills[key].get("sources", [])])

    def stage(self, name, args):
        c = self.c
        if name == "update_learner_model":
            note = goals.clean(args["note"], "observation", 650)
            if note not in self.note.splitlines():
                merged = "\n".join(filter(None, (self.note, note)))
                require(len(merged) <= 650, "Keep the turn's observations under 650 characters.")
                self.note = merged
        elif name == "update_plan":
            key = args.get("focus") or self.focus
            require(key in c.active(), "Use an active skill ID.")
            self.priority = goals.clean(args["next_step"], "next step", 400)
            self.focus = key
        elif name == "request_reflection":
            require(self.memory.status()["auto"], "Background reflection is off. The learner can run it in Progress.")
            self.reflect = True
        elif name == "request_book_revision":
            key = args["chapter"]
            require(key in c.titles or key == "*", "Use a listed chapter ID or * for the whole book.")
            suggestion = goals.clean(args["suggestion"], "book suggestion", 650)
            if args["mode"] == "draft":
                require(not (self.checks or self.decisions or self.pages or self.note or self.priority or self.reflect),
                        "Keep a draft request separate from learning updates.")
                require(not self.editor.busy, "The editor is working. Please try again shortly.")
                self.chapter = key
            else:
                require(self.editor.interval, "Automatic book review is off.")
            self.insight, self.book_topic = suggestion, key
        elif name == "update_skill":
            return self.update_skill(args)
        elif name == "update_goal":
            item = args.copy()
            if item["action"] == "add":
                item.setdefault("chapter", c.skills[self.focus]["chapter"])
            return self.decide(item)
        else:
            raise ValueError("Use this tool only when planning a new course.")

    def update_skill(self, args):
        key = args["skill"]
        require(key in self.c.active(), "Choose an active skill.")
        require(len(args) > 1, "Supply a note, evidence or a judgment.")
        note = None
        if "notes" in args:
            note = skill_memory.validate_note(args["notes"])
            require(note, "Keep a short note. Only the learner can erase a page.")
            require(key in self.seen or not self.c.notebook.note(key),
                    "Read this page with inspect_learning before revising it.")
        result = {}
        if "evidence" in args or "points" in args:
            evidence = goals.clean(args.get("evidence"), "evidence for this skill", 900)
            if "points" in args:
                result = self.decide(dict(action="score", id=key, points=args["points"], reason=evidence))
            elif self.mode == "study":
                self.checks[key] = dict(skill=key, outcome="observed", task="", evidence=evidence)
            else:
                require(note, "A review may update notes or revise a judgment using previous work.")
        if note is not None:
            self.pages[key] = (note, skill_memory.revision(self.seen.get(key, "")))
        return result

    def decide(self, item):
        token = (item.get("id", ""), item["action"] == "score")
        proposed = {**self.decisions, token:item}
        event, _, _ = self.c.prepare(dict(self.event(), goal_updates=list(proposed.values())),
                                     review_goals=self.mode=="review")
        self.decisions = proposed
        return dict(changes=event["changes"])
