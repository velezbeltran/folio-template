"""Context and constrained tools for the continuing editorial conversation."""
from datetime import datetime
from uuid import uuid4

from folio._util import require
from folio.agents.codex import validate_args
from folio.tools import editor as book_tools
from folio.tools.tutor import tool

MODES = ("review", "discuss", "preview", "implement")
WRITE = {"write_chapter", "move_section", "edit_passage", "order_chapters"}
EXTRA = [
    tool("propose_revision", "Offer or replace the recommendation. Give all changes, rationale and "
         "target chapter IDs, including any planned new IDs. This does not edit the book.",
         summary="string", chapters=dict(type="array", minItems=1, items=dict(type="string"))),
    tool("require_preview", "Keep broader changes as a preview for the learner. Explain why.", reason="string"),
    tool("search_editorial_history", "Search the private editorial discussion for earlier decisions. "
         "Omit query for recent messages.", query="string", optional=("query",)),
    tool("compare_draft", "Inspect differences between the live manuscript and working draft."),
    tool("read_edition", "List recent private versions or retrieve a chapter from one by version and chapter ID.",
         optional=("ref","chapter"), ref="string", chapter="string"),
    tool("study_index", "Page through the study batch. Use search_exchanges by ref for original text and figures.",
         offset="integer", optional=("offset",)),
]
TOOLS = book_tools.TOOLS + EXTRA
SPECS = {t["name"]:t["inputSchema"] for t in EXTRA}


def is_study(e):
    return not e.get("review_goals") and not e.get("redirect")


def sittings(events, cursor):
    """Count the start of each new chat or return after an hour, including across the review boundary."""
    last = previous = None
    count = 0
    for i,event in enumerate(events):
        if not is_study(event):
            continue
        stamp = event.get("study_time")
        if stamp is None:
            try:
                stamp = datetime.strptime(event.get("ref","")[:15], "%Y%m%d-%H%M%S").timestamp()
            except ValueError:
                pass
        key = event.get("transcript") or event.get("date")
        if i >= cursor and (i == 0 or previous is None or key != previous or
                            (stamp is not None and last is not None and stamp-last >= 3600)):
            count += 1
        last, previous = stamp, key
    return count


def index_rows(events, memory):
    """One read per saved session, even for long courses. Keep links to full source."""
    fields = ("ref","skill","book_topic","insight","note","evidence","date")
    archive = {}
    rows = []
    for event in events:
        item = {k:event[k] for k in fields if event.get(k)}
        session = event.get("transcript")
        if memory and session and event.get("ref"):
            if session not in archive:
                try:
                    archive[session] = {r["ref"]:r for r in memory.rows(session)}
                except (OSError, ValueError, KeyError):
                    archive[session] = {}
            row = archive[session].get(event["ref"])
            if row:
                item["learner"] = row["learner"][:500]
                item["tutor"] = row["tutor"][:650]
                if row.get("plots"):
                    item["figures"] = [p.get("title","Figure")[:120] for p in row["plots"]]
        rows.append(item)
    return rows


class Desk(book_tools.Workshop):
    """One turn on a private copy. Tool authority comes from the operation."""
    def __init__(self, editor, mode, index, compare):
        super().__init__(editor.course, editor.course.sources, editor.memo, editor.memory,
                         mode != "review", editor.checkpoint)
        self.mode, self.index, self.compare = mode, index, compare
        self.history, self.messages = editor.history, editor.messages
        self.offer = self.hold = None
        self.has_draft = bool(editor.pending)

    def call(self, name, args):
        if name in WRITE:
            require(self.mode != "review", "Reviews may recommend changes and update notes only.")
            require(not self.offer, "Finish the proposal before drafting.")
        if name not in SPECS:
            return super().call(name, args)
        validate_args(SPECS[name], args)
        if name == "propose_revision":
            require(not self.has_draft, "There is a draft open. Discuss it or revise it directly.")
            require(not WRITE.intersection(self.actions), "Use require_preview for an edited draft.")
            chapters = list(dict.fromkeys(args["chapters"]))
            summary = args["summary"].strip()
            require(0 < len(summary) <= 5000 and all(k and len(k) <= 100 for k in chapters),
                    "Include a concise plan with chapter IDs.")
            self.offer = dict(id=uuid4().hex, summary=summary, chapters=chapters)
            return dict(proposed=True)
        if name == "require_preview":
            self.hold = args["reason"].strip() or "Additional changes need review."
            return dict(preview=True)
        if name == "search_editorial_history":
            q = args.get("query", "").casefold()
            return [m for m in self.messages if q in m["text"].casefold()][-12:]
        if name == "compare_draft":
            return dict(diff=self.compare(self.original,self.sources)[:24000])
        if name == "study_index":
            offset = args.get("offset",0)
            require(offset >= 0, "Use a nonnegative offset.")
            return dict(total=len(self.index), rows=self.index[offset:offset+40])
        if name == "read_edition":
            if not args.get("ref"):
                return self.history.versions()
            sources,_ = self.history.load(args["ref"])
            key = args.get("chapter")
            require(key in sources,"Choose a chapter in this edition.")
            return dict(chapter=key, latex=sources[key])
