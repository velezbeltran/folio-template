"""Course tools are optional. Writes are staged until a successful tutor answer."""
import datetime as dt
import re

from codex_session import schema
import goals
from learning import require
from mastery import progress

TEXT = {"type": "string"}
IDS = {"type": "array", "items": TEXT}


def tool(name, description, *, optional=(), **fields):
    spec = schema(fields)
    spec["required"] = [k for k in fields if k not in optional]
    return dict(name=name, description=description, type="function", inputSchema=spec)


MAP_FIELDS = dict(id="string", area="string", label="string", target="integer", needs=IDS)
PLANNING = [tool("propose_curriculum",
                 "Preview a complete skill map for learner approval. Group observable criteria under "
                 "broad transferable areas. Use stable lowercase hyphenated IDs, prerequisite IDs in needs, "
                 "target 5 for core skills or 4 for supporting skills.",
                 criteria=dict(type="array", items=schema(MAP_FIELDS)))]
TOOLS = [
    tool("inspect_learning", "Get the full map, objective and scores. With a criterion ID, get its "
         "diagnostic, recent work, review date and supported score.", optional=("criterion",), criterion="string"),
    tool("search_history", "Find earlier exchanges by phrase, read one by ref, or list saved sessions.",
         optional=("query","ref"), query="string", ref="string"),
    tool("consult_book", "Get the chapter index or read one chapter by ID with shared notation.",
         optional=("chapter",), chapter="string"),
    tool("record_evidence", "Record work the learner showed on one criterion. Describe the reasoning "
         "and help in evidence. Reuse a short hyphenated problem ID for retries. Call separately for "
         "distinct criteria. Level 0–5 is an observation. Optional signals mean unaided recall, "
         "justified change of assumptions (edge), teaching from first principles (teach), or delayed review.",
         optional=("signals", "phase"), criterion="string", problem="string", task="string",
         evidence="string", outcome=["independent", "assisted", "missed"], level="integer",
         signals=dict(type="array", items=dict(type="string", enum=["recall","edge","teach","review"])),
         phase=["practice","final","integration"]),
    tool("update_mastery", "Propose a score of 0–5 for a criterion. Cite the supporting work in reason. "
         "Record any new evidence first. Lower only on evidence or correction.",
         criterion="string", points="integer", reason="string"),
    tool("update_goal", "Adjust the skill map on request or for a substantial learning need. Add with id, "
         "area, label, chapter ID, target (4 or 5) and optional prerequisite IDs in needs. Revise only "
         "changed fields. Archive or change the course objective (label) only on explicit request.",
         optional=tuple(MAP_FIELDS)+("chapter",), action=list(goals.ACTIONS[:-1]), reason="string",
         chapter="string", **MAP_FIELDS),
    tool("update_learner_model", "Remember a short observation, correction or hypothesis with its basis. "
         "Recent observations inform the next lesson and are consolidated by reflection.", note="string"),
    tool("update_plan", "Preserve an important next step or return point, optionally setting a new "
         "focus by criterion ID. Leave the plan alone during routine discussion.",
         optional=("focus",), next_step="string", focus="string"),
    tool("request_reflection", "Ask for a background review of the learner notes and priorities "
         "when evidence changes a diagnosis or the learner asks for a review of the notes."),
    tool("request_book_revision", "For an explicit edit request use draft for learner review. "
         "Otherwise use suggest to flag a specific improvement for the next automatic review. "
         "Identify the chapter by ID and what needs clarification.",
         chapter="string", mode=["draft","suggest"], suggestion="string"),
]
SPECS = {t["name"]: t["inputSchema"] for t in TOOLS + PLANNING}
READ = {"inspect_learning", "search_history", "consult_book"}


def validate_args(spec, args):
    require(isinstance(args, dict) and set(spec["required"]) <= set(args) <= set(spec["properties"]),
            "Use the documented arguments for this tool.")

    def valid(t, value):
        if t["type"] == "object":
            validate_args(t, value)
            return True
        if t["type"] == "array":
            return isinstance(value, list) and all(valid(t["items"], v) for v in value)
        return (type(value) is {"string": str, "integer": int}[t["type"]]
                and ("enum" not in t or value in t["enum"]))

    for key, value in args.items():
        require(valid(spec["properties"][key], value), f"Invalid {key}.")


class CourseTools:
    def __init__(self, memory, editor, proposal):
        self.memory, self.c, self.editor = memory, memory.c, editor
        self.prepare_map = proposal
        self.start("opening", "")

    def start(self, mode, focus):
        self.mode, self.initial, self.focus = mode, focus, focus
        self.checks, self.decisions = {}, {}
        self.note = self.priority = self.insight = self.book_topic = self.chapter = ""
        self.reflect = False
        self.proposal = None

    def event(self):
        checks = list(self.checks.values())
        primary = checks[0] if checks else dict(skill=self.initial, outcome="discussion", level=0, phase="practice")
        return dict(primary, additional_checks=checks[1:], goal_updates=list(self.decisions.values()),
                    focus=self.focus, note=self.note, priority=self.priority, resume=self.priority,
                    insight=self.insight, book_topic=self.book_topic)

    def call(self, name, args):
        require(name in SPECS, "Unknown course tool.")
        validate_args(SPECS[name], args)
        with self.editor.lock:
            if self.mode == "planning":
                require(name == "propose_curriculum", "Propose the first map before studying.")
                self.proposal = self.prepare_map(args["criteria"])
                return dict(staged=True, criteria=len(self.proposal), needs_approval=True)
            if name in READ:
                return self.lookup(name, args)
            allowed = self.mode == "study" or (self.mode == "review" and name in
                      ("update_mastery","update_goal","update_plan","request_reflection")) or (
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
        key = args.get("criterion")
        snapshot = c.snapshot()
        if not key:
            return dict(goal=c.meta["goal"], criteria=list(c.skills.values()), mastery=snapshot["mastery"],
                        scores={k:v["level"] for k,v in snapshot["stats"].items()})
        require(key in snapshot["stats"], "Choose an active criterion from inspect_learning.")
        stat = snapshot["stats"][key]
        return dict(criterion=c.skills[key], points=stat["level"], due=stat["due"],
                    supported=stat["supported"], latest=stat["checks"][-6:],
                    diagnostic=c.prior.get("scores",{}).get(key))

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
            require(key in c.active(), "Use an active criterion ID.")
            self.priority = goals.clean(args["next_step"], "next step", 400)
            self.focus = key
        elif name == "request_reflection":
            require(self.memory.status()["auto"], "Background reflection is off. The learner can run it in Progress.")
            self.reflect = True
        elif name == "request_book_revision":
            key = args["chapter"]
            require(key in c.titles, "Use a listed chapter.")
            suggestion = goals.clean(args["suggestion"], "book suggestion", 650)
            if args["mode"] == "draft":
                require(not (self.checks or self.decisions or self.note or self.priority or self.reflect),
                        "Keep a draft request separate from learning updates.")
                require(not self.editor.busy and not self.editor.pending, "Finish the current draft first.")
                self.chapter = key
            else:
                require(self.editor.interval, "Automatic book review is off.")
            self.insight, self.book_topic = suggestion, key
        elif name == "record_evidence":
            return self.assess(args)
        elif name in ("update_mastery", "update_goal"):
            return self.decide(name, args)
        else:
            raise ValueError("Use this tool only when planning a new course.")

    def assess(self, args):
        key = args["criterion"]
        require(key in self.c.active(), "Use an active criterion ID.")
        require(self.c.skills[key].get("modality") not in ("speech", "listening"),
                "Cannot assess audio from text.")
        problem = args["problem"]
        require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", problem), "Use a short hyphenated problem ID.")
        require(key not in self.checks or problem == self.checks[key]["problem"],
                "One assessment per criterion per exchange.")
        outcome, level = args["outcome"], args["level"]
        require(0 <= level <= 5, "Use a level from 0 to 5.")
        signals = set(args.get("signals", []))
        check = dict(skill=key, problem=problem, outcome=outcome, level=level,
                     task=goals.clean(args["task"], "problem description", 650),
                     evidence=goals.clean(args["evidence"], "evidence", 650),
                     phase=args.get("phase", "practice"),
                     **{s: s in signals for s in ("recall","edge","teach","review")})
        self.checks[key] = check
        event, _, _ = self.c.prepare(self.event(), deferred=[])
        event["ratings"] = {}
        stats = progress(key, [*self.c.events, event], dt.date.today(), initial=self.c.initial_scores.get(key,0))
        return dict(current=stats["level"], supported=stats["supported"],
                    distinct=stats["demonstrations"], recall=stats["recalled"])

    def decide(self, name, args):
        if name == "update_mastery":
            action, key = "score", args["criterion"]
        else:
            action, key = args["action"], args.get("id", "")
            if action == "course":
                key = ""
        item = dict(action=action, id=key, reason=args["reason"], label="", area="", chapter="",
                    target=0, points=0, needs=[])
        if action == "revise":
            require(key in self.c.active(), "Revise an active criterion.")
            old = self.c.skills[key]
            item.update(label=old["label"], area=old.get("area",""), chapter=old["chapter"],
                        target=old.get("target",self.c.meta.get("target",4)), needs=old["needs"])
        for field in ("points","label","area","chapter","target","needs"):
            if field in args:
                item[field] = args[field]
        token = (key, action == "score")
        proposed = {**self.decisions, token:item}
        deferred = []
        event, _, _ = self.c.prepare(dict(self.event(), goal_updates=list(proposed.values())),
                                     review_goals=self.mode=="review", deferred=deferred)
        self.decisions = proposed
        return dict(changes=event["changes"], deferred=deferred)
